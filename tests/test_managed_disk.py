"""M3 Managed Disk + data disk attachment.

Disk = own canvas/registry resource (azure.managedDisk, disk_type +
size_gb); attachment lives on the VM/NIC config data_disks[]
{disk_id, lun, host_caching}. Validation: one VM per disk, unique LUN
per VM, type/size bounds, caching vocabulary. OS disk fields unchanged.
Pricing: registry maps to catalog disk-storage with no baseline meter,
so cost stays MISSING (never guessed from size/type).
"""
import copy, json, os, tempfile
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
from fastapi.testclient import TestClient

from app.main import app
from app.registry import build_registry
from app.resource_config import SCHEMAS
from app.simcore import collect_issues, validate_topology

client = TestClient(app)
CATALOG = json.load(open(os.path.join(os.path.dirname(__file__), "..",
                                      "app", "catalog.json")))

TOPO = {"resources": [
    {"id": "v", "type": "azure.virtualNetwork",
     "config": {"address_spaces": ["10.0.0.0/16"]}},
    {"id": "s", "type": "azure.subnet", "parent_id": "v",
     "config": {"prefix": "10.0.1.0/24"}},
    {"id": "vm-a", "type": "azure.networkInterface", "parent_id": "s",
     "config": {"private_ip": "10.0.1.4", "os_disk_type": "Premium SSD",
                "os_disk_size_gb": 30,
                "data_disks": [{"disk_id": "disk-1", "lun": 0,
                                "host_caching": "ReadOnly"}]}},
    {"id": "vm-b", "type": "azure.networkInterface", "parent_id": "s",
     "config": {"private_ip": "10.0.1.5"}},
    {"id": "disk-1", "type": "azure.managedDisk",
     "config": {"disk_type": "Standard SSD", "size_gb": 256}},
], "connections": []}


def _codes(topo):
    return [i["code"] for i in collect_issues(copy.deepcopy(topo))]


def test_registry_managed_disk_entry():
    reg = build_registry(CATALOG, SCHEMAS)
    entry = next(t for t in reg["types"] if t["type"] == "azure.managedDisk")
    assert entry["display_name"] == "Managed Disk"
    assert entry["capabilities"] == ["VISUAL", "CONFIGURABLE", "CONNECTABLE"]
    assert entry["arm_type"] == "Microsoft.Compute/disks"
    assert entry["config_schema_keys"] == ["disk_type", "size_gb",
                                           "host_caching"]
    fields = {f["key"]: f for f in entry["config_schema"]}
    assert fields["disk_type"]["options"] == [
        "Premium SSD", "Standard SSD", "Standard HDD"]
    assert fields["size_gb"]["min"] == 1
    assert fields["size_gb"]["max"] == 32767
    assert fields["host_caching"]["options"] == [
        "None", "ReadOnly", "ReadWrite"]
    # No baseline meter mapped -> pricing MISSING, never guessed.
    assert entry["pricing"]["status"] == "MISSING"
    assert entry["pricing"]["catalog_service"] == "disk-storage"
    vm = next(t for t in reg["types"] if t["type"] == "azure.virtualMachine")
    assert "data_disks" in vm["config_schema_keys"]
    assert "os_disk_type" in vm["config_schema_keys"]  # OS disk remains
    assert any(p["id"] == "data-disk"
               and p["accepts"] == ["azure.managedDisk"]
               for p in vm["ports"])


def test_valid_attachment_has_no_issues():
    assert validate_topology(copy.deepcopy(TOPO)) == []
    assert collect_issues(copy.deepcopy(TOPO)) == []
    r = client.post("/api/validate-topology", json={"topology": TOPO})
    assert r.status_code == 200 and r.json() == {"valid": True, "issues": []}


def test_disk_attached_to_two_vms_is_invalid():
    topo = copy.deepcopy(TOPO)
    topo["resources"][3]["config"]["data_disks"] = [
        {"disk_id": "disk-1", "lun": 0, "host_caching": "None"}]
    issues = collect_issues(topo)
    hit = [i for i in issues if i["code"] == "disk-multiple-vms"]
    assert len(hit) == 1 and hit[0]["resource_id"] == "disk-1"
    assert "only one VM" in hit[0]["message"]


def test_size_bounds_and_type():
    for bad in (0, -5, 32768, "big", True):
        topo = copy.deepcopy(TOPO)
        topo["resources"][4]["config"]["size_gb"] = bad
        assert "invalid-config" in _codes(topo), bad
    for good in (1, 32767):
        topo = copy.deepcopy(TOPO)
        topo["resources"][4]["config"]["size_gb"] = good
        assert collect_issues(topo) == [], good
    topo = copy.deepcopy(TOPO)
    topo["resources"][4]["config"]["disk_type"] = "Ultra SSD"
    assert "invalid-config" in _codes(topo)


def test_attachment_shape_lun_and_caching():
    # Duplicate LUN on one VM.
    topo = copy.deepcopy(TOPO)
    topo["resources"].append(
        {"id": "disk-2", "type": "azure.managedDisk",
         "config": {"disk_type": "Premium SSD", "size_gb": 128}})
    topo["resources"][2]["config"]["data_disks"].append(
        {"disk_id": "disk-2", "lun": 0, "host_caching": "None"})
    issues = collect_issues(topo)
    assert any("LUNs must be unique" in i["message"] for i in issues)
    # Missing disk, bad LUN, bad caching, non-list.
    topo = copy.deepcopy(TOPO)
    topo["resources"][2]["config"]["data_disks"] = [
        {"disk_id": "ghost", "lun": -1, "host_caching": "WriteBack"}]
    codes = _codes(topo)
    assert "association-missing" in codes
    assert codes.count("invalid-config") == 2
    topo = copy.deepcopy(TOPO)
    topo["resources"][2]["config"]["data_disks"] = "disk-1"
    assert "invalid-config" in _codes(topo)


def test_project_save_import_roundtrip_with_disk():
    doc = {"name": "disk lab", "schema_version": 3, "topology": TOPO,
           "layout": {"disk-1": {"x": 720, "y": 60, "name": "data-disk"},
                      "vm-a": {"x": 40, "y": 70, "name": "vm-a"}}}
    r = client.post("/api/projects", json=doc)
    assert r.status_code == 201, r.text
    got = client.get(f"/api/projects/{r.json()['id']}").json()
    res = {x["id"]: x for x in got["topology"]["resources"]}
    assert res["disk-1"]["type"] == "azure.managedDisk"
    assert res["disk-1"]["config"] == {"disk_type": "Standard SSD",
                                       "size_gb": 256}
    assert res["vm-a"]["config"]["data_disks"] == [
        {"disk_id": "disk-1", "lun": 0, "host_caching": "ReadOnly"}]
    assert res["vm-a"]["config"]["os_disk_size_gb"] == 30
    # Export -> re-import verbatim keeps the attachment.
    again = client.post("/api/projects", json=got)
    assert again.status_code == 201, again.text
    got2 = client.get(f"/api/projects/{again.json()['id']}").json()
    assert got2["topology"] == got["topology"]


def test_cost_disk_line_is_missing_not_guessed():
    r = client.post("/api/cost", json={
        "nodes": [{"service": "disk-storage"}], "region": "indonesiacentral"})
    assert r.status_code == 200, r.text
    line = r.json()["lines"][0]
    assert line["service"] == "disk-storage"
    assert line["status"] == "missing" and line["monthly"] is None
    assert "MISSING" in line["note"]
