"""Phase 7: learning path + failure-scenario labs."""
import copy
from app.labs import LABS, get_lab, list_labs, public_lab, validate_lab


def test_learning_path_metadata():
    labs = list_labs()
    assert len(labs) == 11
    assert all(l["track"] and l["level"] in (1, 2, 3) for l in labs)
    assert public_lab(get_lab("stopped-vm-failure"))["track"] == "Failure scenarios"


def test_stopped_vm_lab_fails_then_passes_when_started():
    lab = get_lab("stopped-vm-failure")
    topo = copy.deepcopy(lab["initial_topology"])
    assert validate_lab(lab["id"], topo)["passed"] is False
    for r in topo["resources"]:
        if r["id"] == "vm-b":
            r["config"]["power_state"] = "running"
    result = validate_lab(lab["id"], topo)
    assert result["passed"] and result["score"] == result["max_score"]


def test_nic_nsg_lab_fails_then_passes_when_rule_removed():
    lab = get_lab("nic-nsg-troubleshooting")
    topo = copy.deepcopy(lab["initial_topology"])
    assert validate_lab(lab["id"], topo)["passed"] is False
    for r in topo["resources"]:
        if r["type"] == "azure.networkSecurityGroup":
            r["config"]["rules"] = []
    result = validate_lab(lab["id"], topo)
    assert result["passed"] and result["score"] == result["max_score"]
