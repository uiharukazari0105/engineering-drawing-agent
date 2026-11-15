"""Deterministic assembly-interface checks for mounted part families."""
from __future__ import annotations

import math
from typing import Any

from .cad import geometry_summary, hole_ids
from .models import Spec


def _hole_centers(spec: Spec) -> list[tuple[float, float]]:
    return sorted(
        [(spec.value(f"hole.x{i}"), spec.value(f"hole.y{i}")) for i in hole_ids(spec)],
        key=lambda point: (round(point[1], 3), round(point[0], 3)),
    )


def check_assembly(
    parts: list[dict[str, Any]],
    *,
    position_tolerance: float = 0.05,
    thickness_tolerance: float = 0.01,
) -> dict[str, Any]:
    """Check basic mating interfaces without mutating any part."""
    findings: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []

    if len(parts) < 2:
        return {
            "passed": False,
            "findings": [
                {
                    "code": "insufficient_parts",
                    "severity": "warning",
                    "message": "组合检查至少需要两个零件",
                    "evidence": [],
                }
            ],
            "parts": summaries,
        }

    for part in parts:
        spec: Spec = part["spec"]
        summaries.append(
            {
                "task_id": part["task_id"],
                "name": part.get("name") or part["task_id"],
                **geometry_summary(spec),
            }
        )

    unsupported = [part for part in summaries if part["part_kind"] == "shaft"]
    interface_parts = [part for part in summaries if part["part_kind"] != "shaft"]
    if unsupported:
        findings.append(
            {
                "code": "unsupported_interface_geometry",
                "severity": "warning",
                "message": "部分零件没有可核对的安装接口",
                "evidence": [part["name"] for part in unsupported],
            }
        )
    if len(interface_parts) < 2:
        findings.append(
            {
                "code": "insufficient_interface_parts",
                "severity": "warning",
                "message": "可核对安装接口的零件不足两个",
                "evidence": [],
            }
        )

    thicknesses = [
        float(
            part["base_thickness"]
            if part["part_kind"] == "bracket"
            else part["bbox"]["height"]
        )
        for part in interface_parts
    ]
    if thicknesses and max(thicknesses) - min(thicknesses) > thickness_tolerance:
        findings.append(
            {
                "code": "thickness_mismatch",
                "severity": "warning",
                "message": "零件板厚不一致",
                "evidence": [
                    f"{part['name']}="
                    f"{part['base_thickness'] if part['part_kind'] == 'bracket' else part['bbox']['height']}"
                    " mm"
                    for part in interface_parts
                ],
            }
        )

    diameters = {
        round(float(hole["d"]), 3)
        for part in interface_parts
        for hole in part["holes"]
        if hole.get("d") is not None
    }
    if len(diameters) > 1:
        findings.append(
            {
                "code": "hole_diameter_mismatch",
                "severity": "warning",
                "message": "安装孔径规格不一致",
                "evidence": [f"{value:.3f} mm" for value in sorted(diameters)],
            }
        )

    hole_counts = {int(part["hole_count"]) for part in interface_parts}
    if len(hole_counts) > 1:
        findings.append(
            {
                "code": "hole_count_mismatch",
                "severity": "warning",
                "message": "安装孔数量不一致",
                "evidence": [
                    f"{part['name']}={part['hole_count']} 孔" for part in summaries
                    if part["part_kind"] != "shaft"
                ],
            }
        )

    interface_sources = [
        part for part in parts if part["spec"].kind != "shaft"
    ]
    if len(interface_sources) < 2:
        baseline_centers = []
        offset_sources = []
    else:
        baseline_centers = _hole_centers(interface_sources[0]["spec"])
        offset_sources = interface_sources[1:]
    for part in offset_sources:
        centers = _hole_centers(part["spec"])
        if len(centers) != len(baseline_centers):
            continue
        deviations = [
            math.hypot(a[0] - b[0], a[1] - b[1])
            for a, b in zip(baseline_centers, centers)
        ]
        if deviations and max(deviations) > position_tolerance:
            findings.append(
                {
                    "code": "hole_pattern_offset",
                    "severity": "error",
                    "message": "安装孔阵列位置偏差超过容差",
                    "evidence": [
                        f"最大偏差 {max(deviations):.3f} mm > {position_tolerance:.3f} mm",
                        f"{interface_sources[0].get('name', interface_sources[0]['task_id'])}"
                        f" ↔ {part.get('name', part['task_id'])}",
                    ],
                }
            )

    return {
        "passed": not any(item["severity"] == "error" for item in findings),
        "findings": findings,
        "parts": summaries,
        "tolerances": {
            "position_mm": position_tolerance,
            "thickness_mm": thickness_tolerance,
        },
    }
