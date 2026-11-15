"""Deterministic and kernel-backed model validation."""
from __future__ import annotations

from typing import Any

from .cad import cadquery_available, geometry_summary
from .models import Spec


def _issue(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"code": code, "message": message, "details": details}


def validate_model(spec: Spec, *, use_kernel: bool = True) -> dict[str, Any]:
    """Build and validate the current parameter set without mutating it."""
    issues: list[dict[str, Any]] = []
    kernel_checked = False
    kernel_available = cadquery_available()
    summary: dict[str, Any]

    try:
        summary = geometry_summary(spec)
    except Exception as exc:
        return {
            "valid": False,
            "kernel_available": kernel_available,
            "kernel_checked": False,
            "issues": [_issue("summary_failed", f"{type(exc).__name__}: {exc}")],
            "summary": None,
        }

    if spec.kind == "generic":
        return {
            "valid": False,
            "kernel_available": kernel_available,
            "kernel_checked": False,
            "issues": [
                _issue(
                    "model_requires_confirmation",
                    "通用图纸理解已完成，但零件族或关键尺寸尚未确认，未生成三维实体",
                )
            ],
            "summary": summary,
        }

    bbox = summary["bbox"]
    if spec.kind == "construction" and not summary.get("buildable", False):
        issues.append(
            _issue(
                "missing_base_feature",
                "空白实体需要先创建至少一个基础体",
            )
        )
    if min(bbox["length"], bbox["width"], bbox["height"]) <= 0:
        issues.append(
            _issue(
                "non_positive_bbox",
                "模型包围盒存在非正尺寸",
                bbox=bbox,
            )
        )
    if summary["volume"] <= 0:
        issues.append(
            _issue(
                "non_positive_volume",
                "确定性体积计算结果不大于零",
                volume=summary["volume"],
            )
        )

    hole_diameter = spec.params.get("hole.d")
    if hole_diameter and hole_diameter.value <= 0:
        issues.append(
            _issue(
                "non_positive_hole_diameter",
                "孔直径必须大于零",
                diameter=hole_diameter.value,
            )
        )

    if spec.kind == "shaft":
        coaxial_hole = spec.params.get("shaft.hole_d")
        if coaxial_hole is not None:
            minimum_diameter = min(
                spec.value("shaft.d1"),
                spec.value("shaft.d2"),
            )
            if coaxial_hole.value <= 0:
                issues.append(
                    _issue(
                        "non_positive_coaxial_hole",
                        "同轴孔直径必须大于零",
                        diameter=coaxial_hole.value,
                    )
                )
            elif minimum_diameter - coaxial_hole.value < 1.0:
                issues.append(
                    _issue(
                        "coaxial_hole_wall_too_thin",
                        "同轴孔直径过大，最小径向壁厚小于 0.5 mm",
                        hole_diameter=coaxial_hole.value,
                        minimum_shaft_diameter=minimum_diameter,
                    )
                )

    if use_kernel and kernel_available:
        try:
            from .cad import build_part

            wp = build_part(spec)
            if wp is None:
                issues.append(_issue("kernel_build_empty", "几何内核未返回实体"))
            else:
                shape = wp.val()
                kernel_checked = True
                valid = bool(shape.isValid())
                solids = len(wp.solids().vals())
                volume = float(shape.Volume())
                if not valid:
                    issues.append(_issue("kernel_invalid", "CadQuery 实体校验失败"))
                if solids != 1:
                    issues.append(
                        _issue(
                            "solid_count",
                            "预期单一连续实体",
                            solid_count=solids,
                        )
                    )
                if volume <= 0:
                    issues.append(
                        _issue("kernel_zero_volume", "几何内核返回非正体积", volume=volume)
                    )
                summary["kernel_volume"] = round(volume, 4)
                if summary["volume"] > 0:
                    relative_error = abs(volume - summary["volume"]) / summary["volume"]
                    summary["volume_delta_ratio"] = round(relative_error, 6)
                    if relative_error > 0.08:
                        issues.append(
                            _issue(
                                "volume_mismatch",
                                "内核体积与确定性体积偏差超过 8%",
                                kernel_volume=round(volume, 4),
                                expected_volume=summary["volume"],
                            )
                        )
        except Exception as exc:
            kernel_checked = True
            issues.append(
                _issue(
                    "kernel_exception",
                    f"CadQuery 重建失败: {type(exc).__name__}: {exc}",
                )
            )

    return {
        "valid": not issues,
        "kernel_available": kernel_available,
        "kernel_checked": kernel_checked,
        "issues": issues,
        "summary": summary,
    }
