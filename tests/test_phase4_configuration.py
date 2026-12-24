"""Phase 4 VM/NIC configuration validation (24 Dec 2026)."""
from app.simcore import validate_topology

def topo(cfg):
    return {"resources": [
        {"id": "vnet-a", "type": "azure.virtualNetwork",
         "config": {"address_spaces": ["10.0.0.0/16"]}},
        {"id": "sn-web", "type": "azure.subnet", "parent_id": "vnet-a",
         "config": {"prefix": "10.0.1.0/24"}},
        {"id": "nic-a", "type": "azure.networkInterface", "parent_id": "sn-web",
         "config": {"private_ip": "10.0.1.4", **cfg}},
    ], "connections": []}

def test_valid_vm_config_no_findings():
    cfg = {"os": "Linux", "size": "Standard_D2s_v5", "power_state": "running",
           "os_disk_type": "Premium SSD", "os_disk_size_gb": 30,
           "private_ip_allocation": "Static"}
    assert validate_topology(topo(cfg)) == []

def test_invalid_vm_config_values_flagged():
    cfg = {"power_state": "paused", "private_ip_allocation": "Manual",
           "os": "macOS", "os_disk_type": "NVMe", "os_disk_size_gb": 0}
    codes = [f["code"] for f in validate_topology(topo(cfg))]
    assert codes.count("invalid-config") == 5
