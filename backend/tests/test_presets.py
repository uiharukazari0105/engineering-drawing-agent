"""Preset drawing library tests."""
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api import (
    BlankTaskReq,
    CoaxialHoleReq,
    CreateTaskReq,
    FeatureApplyReq,
    add_coaxial_hole,
    apply_parametric_feature,
    create_blank_task,
    create_task,
    get_model,
)
from app.analysis import analysis_scope
from app.assembly import check_assembly
from app.audit import audit
from app.parse import parse_blueprint
from app.presets import build_preset_blueprint, list_presets, preset_pdf
from app.cad import geometry_summary
from app.models import Spec
from app.validation import validate_model


def test_preset_catalog_contains_correct_and_error_cases():
    presets = list_presets()
    categories = {item["category"] for item in presets}
    assert {"correct", "error", "boundary"} <= categories
    assert len(presets) >= 8
    assert any(not item["expected_issues"] for item in presets if item["category"] == "correct")
    assert any(item["expected_issues"] for item in presets if item["category"] == "error")


def test_preset_blueprint_detects_expected_issue():
    blueprint = build_preset_blueprint("plate_hole_outside")
    assert blueprint is not None
    parsed = parse_blueprint(blueprint)
    issues = {item.constraint_id for item in audit(parsed.spec)}
    assert "c_h4_inside" in issues


def test_preset_task_uses_catalog_blueprint():
    tid = f"T-{uuid4().hex[:8]}"
    response = create_task(CreateTaskReq(preset_id="plate_fillet_over", task_id=tid))
    assert response["preset"]["id"] == "plate_fillet_over"
    assert response["analysis"]["rule_pack"] == "plate_v1"
    assert any(item["constraint_id"] == "c_fillet_max" for item in response["issues"])


def test_non_plate_preset_exposes_matching_scope():
    tid = f"T-{uuid4().hex[:8]}"
    response = create_task(CreateTaskReq(preset_id="flange_six_bolt", task_id=tid))
    assert response["preset"]["part_kind"] == "flange"
    assert response["analysis"]["rule_pack"] == "flange_v1"
    assert "中心通孔" in response["analysis"]["supported_features"]


def test_preset_pdf_preview_is_vector_pdf():
    data = preset_pdf("plate_standard")
    assert data is not None
    assert data.startswith(b"%PDF")
    assert len(data) > 1000


def test_each_part_family_has_type_specific_preview_and_scope():
    expected_scope = {
        "plate_two_hole": ("plate", "plate_v1"),
        "flange_six_bolt": ("flange", "flange_v1"),
        "bracket_l": ("bracket", "bracket_v1"),
        "shaft_stepped": ("shaft", "shaft_v1"),
    }
    presets = {item["id"]: item for item in list_presets()}
    for preset_id, (kind, rule_pack) in expected_scope.items():
        assert presets[preset_id]["part_kind"] == kind
        assert analysis_scope(kind)["rule_pack"] == rule_pack
        data = preset_pdf(preset_id)
        assert data is not None
        assert data.startswith(b"%PDF")
        assert len(data) > 1000


def test_multi_model_presets_build_valid_geometry():
    expectations = {
        "plate_two_hole": ("plate", 2),
        "plate_six_hole": ("plate", 6),
        "flange_six_bolt": ("flange", 6),
        "bracket_l": ("bracket", 4),
        "shaft_stepped": ("shaft", 0),
    }
    for preset_id, (kind, hole_count) in expectations.items():
        blueprint = build_preset_blueprint(preset_id)
        assert blueprint is not None
        parsed = parse_blueprint(blueprint)
        assert parsed.spec.kind == kind
        assert blueprint["preset"]["part_kind"] == kind
        summary = geometry_summary(parsed.spec)
        assert summary["part_kind"] == kind
        assert summary["hole_count"] == hole_count
        validation = validate_model(parsed.spec, use_kernel=True)
        assert validation["valid"], (preset_id, validation["issues"])


def test_shaft_is_not_misread_as_a_mounting_thickness():
    plate_blueprint = build_preset_blueprint("plate_two_hole")
    shaft_blueprint = build_preset_blueprint("shaft_stepped")
    assert plate_blueprint is not None
    assert shaft_blueprint is not None
    plate = parse_blueprint(plate_blueprint).spec
    shaft = parse_blueprint(shaft_blueprint).spec
    result = check_assembly(
        [
            {"task_id": "plate", "name": "安装板", "spec": plate},
            {"task_id": "shaft", "name": "阶梯轴", "spec": shaft},
        ]
    )
    codes = {item["code"] for item in result["findings"]}
    assert "thickness_mismatch" not in codes
    assert "unsupported_interface_geometry" in codes


def test_shaft_can_receive_a_coaxial_through_hole():
    tid = f"T-{uuid4().hex[:8]}"
    created = create_task(CreateTaskReq(preset_id="shaft_stepped", task_id=tid))
    before_volume = geometry_summary(Spec.from_dict(created["spec"]))["volume"]
    response = add_coaxial_hole(tid, CoaxialHoleReq(diameter_mm=10))
    model = response["model"]
    assert model["coaxial_hole_diameter"] == 10
    assert model["hole_count"] == 1
    assert response["params"]["shaft.hole_d"] == 10
    assert response["validation"]["valid"] is True
    assert model["volume"] < before_volume
    assert any(field["id"] == "shaft.hole_d" for field in response["parse"]["fields"])
    assert "shaft_coaxial_hole" in response["spec"]["features"]


def test_coaxial_hole_rejects_insufficient_shaft_wall():
    tid = f"T-{uuid4().hex[:8]}"
    create_task(CreateTaskReq(preset_id="shaft_stepped", task_id=tid))
    with pytest.raises(HTTPException) as exc:
        add_coaxial_hole(tid, CoaxialHoleReq(diameter_mm=19.5))
    assert exc.value.status_code == 422


def test_generic_loft_feature_rebuilds_real_geometry():
    tid = f"T-{uuid4().hex[:8]}"
    created = create_task(CreateTaskReq(preset_id="plate_wide", task_id=tid))
    before_volume = geometry_summary(Spec.from_dict(created["spec"]))["volume"]
    response = apply_parametric_feature(
        tid,
        FeatureApplyReq(
            operation="loft_boss",
            parameters={
                "bottom_diameter": 28,
                "top_diameter": 14,
                "height": 20,
                "x_offset": 0,
                "y_offset": 0,
            },
        ),
    )
    assert response["feature"]["operation"] == "loft_boss"
    assert response["model"]["feature_operations"] == ["loft_boss"]
    assert response["model"]["volume"] > before_volume
    assert response["validation"]["valid"] is True
    assert response["feature"]["id"] in response["spec"]["features"]


def test_blank_construction_can_start_from_primitive_and_cut_explicit_axis():
    tid = f"T-{uuid4().hex[:8]}"
    create_blank_task(BlankTaskReq(task_id=tid))
    empty_model = get_model(tid)
    assert empty_model["buildable"] is False

    base = apply_parametric_feature(
        tid,
        FeatureApplyReq(
            operation="base_box",
            parameters={
                "width": 80,
                "depth": 50,
                "height": 20,
                "x_offset": 0,
                "y_offset": 0,
                "z_offset": 0,
            },
        ),
    )
    assert base["model"]["part_kind"] == "construction"
    assert base["model"]["volume"] == pytest.approx(80000, rel=1e-5)

    cut = apply_parametric_feature(
        tid,
        FeatureApplyReq(
            operation="center_hole",
            parameters={
                "diameter": 10,
                "axis": 0,
                "x_offset": 0,
                "y_offset": 0,
                "z_offset": 0,
            },
        ),
    )
    assert cut["model"]["volume"] < base["model"]["volume"]
    assert cut["model"]["feature_operations"] == ["base_box", "center_hole"]
    assert cut["validation"]["valid"] is True
    hole_feature_id = cut["feature"]["id"]

    custom_normal = apply_parametric_feature(
        tid,
        FeatureApplyReq(
            operation="center_hole",
            parameters={
                "diameter": 8,
                "axis": 3,
                "normal_x": 0.8,
                "normal_y": 0.6,
                "normal_z": 0,
                "x_offset": 0,
                "y_offset": 0,
                "z_offset": 0,
            },
            feature_id=hole_feature_id,
        ),
    )
    assert custom_normal["params"][f"{hole_feature_id}.axis"] == 3
    assert custom_normal["validation"]["valid"] is True


def test_repeated_bosses_chain_on_current_top_face():
    tid = f"T-{uuid4().hex[:8]}"
    create_blank_task(BlankTaskReq(task_id=tid))
    base = apply_parametric_feature(
        tid,
        FeatureApplyReq(
            operation="base_box",
            parameters={
                "width": 60,
                "depth": 40,
                "height": 20,
                "x_offset": 0,
                "y_offset": 0,
                "z_offset": 0,
            },
        ),
    )
    boss_volumes = []
    for _ in range(2):
        boss = apply_parametric_feature(
            tid,
            FeatureApplyReq(
                operation="extrude_boss",
                parameters={
                    "width": 18,
                    "depth": 14,
                    "height": 10,
                    "x_offset": 0,
                    "y_offset": 0,
                },
            ),
        )
        boss_volumes.append(boss["model"]["volume"])
    task_model = get_model(tid)
    boss_ids = [
        feature["id"]
        for feature in task_model["feature_details"]
        if feature["operation"] == "extrude_boss"
    ]
    assert len(boss_ids) == 2
    assert len(set(boss_ids)) == 2
    assert base["model"]["volume"] < boss_volumes[0] < boss_volumes[1]
