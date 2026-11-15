"""Professional closure tests: model validation, modes, editing and assembly."""
from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api import (
    AssemblyCheckReq,
    CreateTaskReq,
    ParamUpdateReq,
    RegisterTaskReq,
    check_project_assembly,
    create_task,
    fix_task,
    register_task,
    update_task_params,
)
from app.assembly import check_assembly
from app.audit import audit
from app.demo import build_plate_spec
from app.models import AutoMode
from app.propagate import set_param
from app.state import run_repair_loop


def test_repair_rebuilds_and_validates_model():
    result = run_repair_loop(build_plate_spec(True), budget=5, mode=AutoMode.A0)
    assert result["state"] == "DONE"
    assert result["final_validation"]["valid"] is True
    fix = result["fixes"][0]
    assert fix["model_rebuilt"] is True
    assert fix["geometry_valid"] is True
    assert fix["validation_evidence"]


def test_a2_never_modifies_without_approval():
    spec = build_plate_spec(True)
    before = spec.value("hole.x4")
    result = run_repair_loop(spec, budget=5, mode=AutoMode.A2)
    assert result["budget"]["used"] == 0
    assert result["state"] == "STOPPED"
    assert spec.value("hole.x4") == before
    assert any(item["reason"] == "manual_mode" for item in result["pending_confirmation"])


def test_issues_include_explicit_rule_source():
    issue = next(item for item in audit(build_plate_spec(True)) if item.constraint_id)
    assert issue.evidence[0].startswith("规则来源:")


def test_a2_approved_issue_can_continue():
    spec = build_plate_spec(True)
    issue = next(item for item in audit(spec) if item.constraint_id == "c_h4_inside")
    result = run_repair_loop(
        spec,
        budget=5,
        mode=AutoMode.A2,
        approved_issue_ids={issue.id},
    )
    assert result["state"] == "DONE"
    assert result["budget"]["used"] == 1


def test_parameter_update_is_transactional():
    tid = f"T-{uuid4().hex[:8]}"
    create_task(CreateTaskReq(with_defect=False, task_id=tid))
    response = update_task_params(tid, ParamUpdateReq(params={"plate.L": 140}))
    assert response["params"]["plate.L"] == 140
    assert response["validation"]["valid"] is True

    with pytest.raises(HTTPException) as exc:
        update_task_params(tid, ParamUpdateReq(params={"plate.L": -10}))
    assert exc.value.status_code == 422


def test_assembly_interface_mismatch_is_detected():
    first = build_plate_spec(False)
    second = build_plate_spec(False)
    set_param(second, "hole.x4", 116.0)
    result = check_assembly(
        [
            {"task_id": "P1", "name": "part-1", "spec": first},
            {"task_id": "P2", "name": "part-2", "spec": second},
        ]
    )
    assert result["passed"] is False
    assert any(item["code"] == "hole_pattern_offset" for item in result["findings"])


def test_assembly_api_uses_project_tasks():
    first = f"T-{uuid4().hex[:8]}"
    second = f"T-{uuid4().hex[:8]}"
    create_task(CreateTaskReq(with_defect=False, task_id=first))
    create_task(CreateTaskReq(with_defect=False, task_id=second))
    result = check_project_assembly(AssemblyCheckReq(task_ids=[first, second]))
    assert result["passed"] is True
    assert len(result["parts"]) == 2


def test_persisted_task_can_be_reregistered_before_fix():
    from app import api as api_mod

    tid = f"T-{uuid4().hex[:8]}"
    response = create_task(CreateTaskReq(with_defect=True, task_id=tid))
    saved_spec = response["spec"]
    api_mod._TASKS.clear()

    restored = register_task(
        tid,
        RegisterTaskReq(spec=saved_spec, parse=response["parse"], budget=5),
    )
    assert restored["registered"] is True
    fixed = fix_task(tid, api_mod.FixReq(budget=5, mode=AutoMode.A0))
    assert fixed["state"] == "DONE"


def test_legacy_preset_task_without_spec_restores_family_from_preset_id():
    from app import api as api_mod

    tid = f"T-{uuid4().hex[:8]}"
    response = register_task(
        tid,
        RegisterTaskReq(
            preset_id="flange_six_bolt",
            parse={"overall_mode": "A0", "fields": [], "pending": [], "notes": []},
            budget=5,
        ),
    )
    assert response["registered"] is True
    task = api_mod._get(tid)
    assert task["spec"].kind == "flange"
    assert task["analysis"]["rule_pack"] == "flange_v1"
