"""几何内核适配层（CadQuery 可选）。

CadQuery 可用时构建真实实体并导出 STEP/STL；不可用时退化为确定性几何摘要，
保证"审查/修复/验证闭环"不依赖几何内核即可运行。

孔数量由 Spec 中**实际存在的** hole.x{i}/hole.y{i} 决定，不假设固定 4 孔
（真实图纸可能只识别出 2~3 个孔）。
"""
from __future__ import annotations

import importlib
import itertools
import json
import math
import os
from typing import Any

from .feature_ops import (
    BASE_FEATURE_OPERATION_IDS,
    feature_operations,
    feature_records,
)
from .models import Spec

_CQ_IMPORT_CACHE: bool | None = None


def cadquery_available() -> bool:
    """真实尝试导入一次并缓存结果（仅 find_spec 无法发现"装坏"的内核）。"""
    global _CQ_IMPORT_CACHE
    if _CQ_IMPORT_CACHE is None:
        try:
            importlib.import_module("cadquery")
            _CQ_IMPORT_CACHE = True
        except Exception:
            _CQ_IMPORT_CACHE = False
    return _CQ_IMPORT_CACHE


def hole_ids(spec: Spec) -> list[int]:
    """返回实际存在的孔序号（连续到第一个缺失为止）。"""
    ids: list[int] = []
    for i in itertools.count(1):
        if f"hole.x{i}" in spec.params and f"hole.y{i}" in spec.params:
            ids.append(i)
        else:
            break
    return ids


def _hole_diameter(spec: Spec) -> float | None:
    p = spec.params.get("hole.d")
    return p.value if p is not None else None


def _plate_summary(spec: Spec) -> dict[str, Any]:
    L = spec.value("plate.L")
    W = spec.value("plate.W")
    T = spec.value("plate.T")
    d = _hole_diameter(spec)

    holes = [
        {"id": f"hole_h{i}", "x": spec.value(f"hole.x{i}"),
         "y": spec.value(f"hole.y{i}"), "d": d}
        for i in hole_ids(spec)
    ]
    hole_area = len(holes) * math.pi * (d / 2) ** 2 if d else 0.0
    volume = L * W * T - hole_area * T

    summary: dict[str, Any] = {
        "part_kind": "plate",
        "kernel": "cadquery" if cadquery_available() else "none",
        "bbox": {"length": L, "width": W, "height": T},
        "volume": round(volume, 4),
        "hole_count": len(holes),
        "holes": holes,
    }
    if d is None:
        summary["note"] = "未识别孔直径（hole.d 缺失），体积按无孔计算"
    return summary


def _flange_summary(spec: Spec) -> dict[str, Any]:
    outer = spec.value("flange.outer_d")
    inner = spec.value("flange.inner_d")
    thickness = spec.value("flange.t")
    hole_d = _hole_diameter(spec)
    holes = [
        {
            "id": f"hole_h{i}",
            "x": spec.value(f"hole.x{i}"),
            "y": spec.value(f"hole.y{i}"),
            "d": hole_d,
        }
        for i in hole_ids(spec)
    ]
    volume = math.pi * ((outer / 2) ** 2 - (inner / 2) ** 2) * thickness
    if hole_d:
        volume -= len(holes) * math.pi * (hole_d / 2) ** 2 * thickness
    return {
        "part_kind": "flange",
        "kernel": "cadquery" if cadquery_available() else "none",
        "bbox": {"length": outer, "width": outer, "height": thickness},
        "volume": round(volume, 4),
        "hole_count": len(holes),
        "holes": holes,
        "outer_diameter": outer,
        "inner_diameter": inner,
    }


def _bracket_summary(spec: Spec) -> dict[str, Any]:
    length = spec.value("bracket.length")
    width = spec.value("bracket.width")
    height = spec.value("bracket.height")
    thickness = spec.value("bracket.thickness")
    hole_d = _hole_diameter(spec)
    holes = [
        {
            "id": f"hole_h{i}",
            "x": spec.value(f"hole.x{i}"),
            "y": spec.value(f"hole.y{i}"),
            "d": hole_d,
        }
        for i in hole_ids(spec)
    ]
    base_volume = length * width * thickness
    wall_volume = length * thickness * max(0.0, height - thickness)
    hole_volume = (
        len(holes) * math.pi * (hole_d / 2) ** 2 * thickness if hole_d else 0.0
    )
    return {
        "part_kind": "bracket",
        "kernel": "cadquery" if cadquery_available() else "none",
        "bbox": {"length": length, "width": width, "height": height},
        "volume": round(base_volume + wall_volume - hole_volume, 4),
        "hole_count": len(holes),
        "holes": holes,
        "base_thickness": thickness,
        "wall_thickness": thickness,
    }


def _shaft_summary(spec: Spec) -> dict[str, Any]:
    d1 = spec.value("shaft.d1")
    l1 = spec.value("shaft.l1")
    d2 = spec.value("shaft.d2")
    l2 = spec.value("shaft.l2")
    hole_param = spec.params.get("shaft.hole_d")
    hole_d = hole_param.value if hole_param is not None else None
    volume = math.pi * ((d1 / 2) ** 2 * l1 + (d2 / 2) ** 2 * l2)
    if hole_d:
        volume -= math.pi * (hole_d / 2) ** 2 * (l1 + l2)
    return {
        "part_kind": "shaft",
        "kernel": "cadquery" if cadquery_available() else "none",
        "bbox": {"length": l1 + l2, "width": max(d1, d2), "height": max(d1, d2)},
        "volume": round(volume, 4),
        "hole_count": 1 if hole_d else 0,
        "holes": [],
        "diameters": [d1, d2],
        "segment_lengths": [l1, l2],
        **({"coaxial_hole_diameter": hole_d} if hole_d else {}),
    }


def _construction_base_volume(
    operations: list[tuple[str, dict[str, float]]],
) -> float:
    volume = 0.0
    for operation, values in operations:
        if operation == "base_box":
            volume += values["width"] * values["depth"] * values["height"]
        elif operation == "base_cylinder":
            volume += math.pi * (values["diameter"] / 2) ** 2 * values["height"]
        elif operation == "base_sphere":
            volume += 4 / 3 * math.pi * (values["diameter"] / 2) ** 3
        elif operation == "base_cone":
            r1 = values["bottom_diameter"] / 2
            r2 = values["top_diameter"] / 2
            volume += math.pi * values["height"] / 3 * (r1 * r1 + r1 * r2 + r2 * r2)
        elif operation == "base_loft":
            bottom_area = values["bottom_width"] * values["bottom_depth"]
            top_area = values["top_width"] * values["top_depth"]
            volume += values["height"] / 3 * (
                bottom_area
                + math.sqrt(bottom_area * top_area)
                + top_area
            )
        elif operation == "base_ring":
            volume += (
                math.pi
                * (
                    (values["outer_diameter"] / 2) ** 2
                    - (values["inner_diameter"] / 2) ** 2
                )
                * values["height"]
            )
    return volume


def _construction_summary(spec: Spec) -> dict[str, Any]:
    operations = feature_operations(spec)
    base_operations = [
        item for item in operations if item[0] in BASE_FEATURE_OPERATION_IDS
    ]
    if not base_operations:
        return {
            "part_kind": "construction",
            "kernel": "cadquery" if cadquery_available() else "none",
            "bbox": {"length": 0.0, "width": 0.0, "height": 0.0},
            "volume": 0.0,
            "hole_count": 0,
            "holes": [],
            "buildable": False,
            "feature_operations": [],
            "feature_details": [],
        }
    xmin, xmax, ymin, ymax, zmin, zmax = _base_bounds(spec)
    return {
        "part_kind": "construction",
        "kernel": "cadquery" if cadquery_available() else "none",
        "bbox": {
            "length": xmax - xmin,
            "width": ymax - ymin,
            "height": zmax - zmin,
        },
        "volume": round(_construction_base_volume(base_operations), 4),
        "hole_count": 0,
        "holes": [],
        "buildable": True,
    }


def _generic_summary(spec: Spec) -> dict[str, Any]:
    return {
        "part_kind": "generic",
        "kernel": "none",
        "bbox": {"length": 0.0, "width": 0.0, "height": 0.0},
        "volume": 0.0,
        "hole_count": 0,
        "holes": [],
        "buildable": False,
        "note": "通用工程图理解已完成；需要确认零件族与关键尺寸后才能建模",
    }


def geometry_summary(spec: Spec) -> dict[str, Any]:
    """不依赖内核的确定性几何摘要。"""
    if spec.kind == "generic":
        summary = _generic_summary(spec)
    elif spec.kind == "construction":
        summary = _construction_summary(spec)
    elif spec.kind == "flange":
        summary = _flange_summary(spec)
    elif spec.kind == "bracket":
        summary = _bracket_summary(spec)
    elif spec.kind == "shaft":
        summary = _shaft_summary(spec)
    else:
        summary = _plate_summary(spec)

    operations = feature_operations(spec)
    if not operations:
        return summary
    summary["feature_operations"] = [operation for operation, _ in operations]
    summary["feature_details"] = feature_records(spec)
    modifier_operations = [
        item for item in operations if item[0] not in BASE_FEATURE_OPERATION_IDS
    ]
    summary["volume"] = round(
        max(0.0, summary["volume"] + _feature_volume_delta(spec, modifier_operations)),
        4,
    )
    if cadquery_available():
        wp = build_part(spec)
        if wp is not None:
            summary["volume"] = round(float(wp.val().Volume()), 4)
            summary["volume_source"] = "kernel"
    return summary


def analyze_step_model(path: str) -> dict[str, Any] | None:
    """Summarize an edited STEP and count concave cylindrical hole axes."""
    if not cadquery_available():
        return None
    import cadquery as cq
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    try:
        shape = cq.importers.importStep(path)
        solid = shape.val()
    except Exception:
        return None

    axis_groups: dict[tuple[float, ...], dict[str, Any]] = {}
    for face in shape.faces().vals():
        if face.geomType() != "CYLINDER":
            continue
        try:
            adaptor = BRepAdaptor_Surface(face.wrapped)
            first_u = float(adaptor.FirstUParameter())
            last_u = float(adaptor.LastUParameter())
            u = (first_u + last_u) / 2
            v = (float(adaptor.FirstVParameter()) + float(adaptor.LastVParameter())) / 2
            sample = adaptor.Value(u, v)
            normal = face.normalAt(cq.Vector(sample.X(), sample.Y(), sample.Z()))
            cylinder = face._geomAdaptor().Cylinder()
            axis = cylinder.Axis()
            location = axis.Location()
            direction = axis.Direction()
        except Exception:
            continue

        radial = (
            sample.X() - location.X(),
            sample.Y() - location.Y(),
            sample.Z() - location.Z(),
        )
        projection = (
            radial[0] * direction.X()
            + radial[1] * direction.Y()
            + radial[2] * direction.Z()
        )
        radial = (
            radial[0] - direction.X() * projection,
            radial[1] - direction.Y() * projection,
            radial[2] - direction.Z() * projection,
        )
        radial_length = math.sqrt(sum(value * value for value in radial))
        if radial_length <= 1e-9:
            continue
        radial_unit = tuple(value / radial_length for value in radial)
        normal_radial_dot = (
            normal.x * radial_unit[0]
            + normal.y * radial_unit[1]
            + normal.z * radial_unit[2]
        )
        if normal_radial_dot >= -0.5:
            continue

        direction_values = [direction.X(), direction.Y(), direction.Z()]
        for value in direction_values:
            if abs(value) > 1e-9:
                if value < 0:
                    direction_values = [-item for item in direction_values]
                break
        moment = (
            location.Y() * direction_values[2] - location.Z() * direction_values[1],
            location.Z() * direction_values[0] - location.X() * direction_values[2],
            location.X() * direction_values[1] - location.Y() * direction_values[0],
        )
        key = tuple(
            round(value, 3)
            for value in (*direction_values, *moment)
        )
        group = axis_groups.setdefault(
            key,
            {"angle": 0.0, "diameters": set()},
        )
        group["angle"] += abs(last_u - first_u)
        group["diameters"].add(round(float(cylinder.Radius()) * 2, 4))

    hole_axes = [
        group
        for group in axis_groups.values()
        if float(group["angle"]) >= math.pi * 1.5
    ]
    box = solid.BoundingBox()
    return {
        "bbox": {
            "length": round(float(box.xlen), 4),
            "width": round(float(box.ylen), 4),
            "height": round(float(box.zlen), 4),
        },
        "volume": round(float(solid.Volume()), 4),
        "hole_count": len(hole_axes),
        "hole_diameters": sorted(
            {
                diameter
                for group in hole_axes
                for diameter in group["diameters"]
            }
        ),
        "source": "step-brep",
    }


def build_plate(spec: Spec):
    """用 CadQuery 构建真实实体；内核不可用时返回 None。"""
    if not cadquery_available():
        return None
    import cadquery as cq

    L = spec.value("plate.L")
    W = spec.value("plate.W")
    T = spec.value("plate.T")
    r = spec.params["fillet.r"].value if "fillet.r" in spec.params else 0.0
    d = _hole_diameter(spec)

    wp = cq.Workplane("XY").box(L, W, T)
    if r > 0:
        try:
            wp = wp.edges("|Z").fillet(min(r, min(L, W) / 2 - 1e-3))
        except Exception:
            pass
    if d:
        for i in hole_ids(spec):
            wp = (wp.faces(">Z").workplane()
                  .pushPoints([(spec.value(f"hole.x{i}") - L / 2,
                                spec.value(f"hole.y{i}") - W / 2)])
                  .hole(d))
    return wp


def build_flange(spec: Spec):
    if not cadquery_available():
        return None
    import cadquery as cq

    outer = spec.value("flange.outer_d")
    inner = spec.value("flange.inner_d")
    thickness = spec.value("flange.t")
    d = _hole_diameter(spec)
    center = outer / 2
    wp = cq.Workplane("XY").circle(outer / 2).extrude(thickness)
    wp = wp.faces(">Z").workplane().hole(inner)
    if d:
        points = [
            (spec.value(f"hole.x{i}") - center, spec.value(f"hole.y{i}") - center)
            for i in hole_ids(spec)
        ]
        wp = wp.faces(">Z").workplane().pushPoints(points).hole(d)
    return wp


def build_bracket(spec: Spec):
    if not cadquery_available():
        return None
    import cadquery as cq

    length = spec.value("bracket.length")
    width = spec.value("bracket.width")
    height = spec.value("bracket.height")
    thickness = spec.value("bracket.thickness")
    d = _hole_diameter(spec)
    base = cq.Workplane("XY").box(length, width, thickness, centered=False)
    if d:
        points = [
            (spec.value(f"hole.x{i}"), spec.value(f"hole.y{i}"))
            for i in hole_ids(spec)
        ]
        base = base.faces(">Z").workplane().pushPoints(points).hole(d)
    wall = (
        cq.Workplane("XY")
        .box(length, thickness, height, centered=False)
        .translate((0, width - thickness, 0))
    )
    return base.union(wall)


def build_shaft(spec: Spec):
    if not cadquery_available():
        return None
    import cadquery as cq

    d1 = spec.value("shaft.d1")
    l1 = spec.value("shaft.l1")
    d2 = spec.value("shaft.d2")
    l2 = spec.value("shaft.l2")
    first = cq.Workplane("XY").circle(d1 / 2).extrude(l1)
    second = cq.Workplane("XY").workplane(offset=l1).circle(d2 / 2).extrude(l2)
    shaft = first.union(second)
    hole_param = spec.params.get("shaft.hole_d")
    if hole_param is not None and hole_param.value > 0:
        cutter = (
            cq.Workplane("XY")
            .workplane(offset=-1.0)
            .circle(hole_param.value / 2)
            .extrude(l1 + l2 + 2.0)
        )
        shaft = shaft.cut(cutter)
    return shaft


def _build_construction_base(spec: Spec):
    if not cadquery_available():
        return None
    import cadquery as cq

    operations = [
        item
        for item in feature_operations(spec)
        if item[0] in BASE_FEATURE_OPERATION_IDS
    ]
    if not operations:
        return None

    result = None
    for operation, values in operations:
        x = values.get("x_offset", 0.0)
        y = values.get("y_offset", 0.0)
        z = values.get("z_offset", 0.0)
        if operation == "base_box":
            shape = (
                cq.Workplane("XY")
                .box(
                    values["width"],
                    values["depth"],
                    values["height"],
                    centered=(True, True, False),
                )
                .translate((x, y, z))
            )
        elif operation == "base_cylinder":
            shape = (
                cq.Workplane("XY")
                .workplane(offset=z)
                .circle(values["diameter"] / 2)
                .extrude(values["height"])
                .translate((x, y, 0))
            )
        elif operation == "base_sphere":
            shape = (
                cq.Workplane("XY")
                .sphere(values["diameter"] / 2)
                .translate((x, y, z))
            )
        elif operation == "base_cone":
            shape = (
                cq.Workplane("XY")
                .workplane(offset=z)
                .circle(values["bottom_diameter"] / 2)
                .workplane(offset=values["height"])
                .circle(values["top_diameter"] / 2)
                .loft()
                .translate((x, y, 0))
            )
        elif operation == "base_loft":
            shape = (
                cq.Workplane("XY")
                .workplane(offset=z)
                .rect(values["bottom_width"], values["bottom_depth"])
                .workplane(offset=values["height"])
                .rect(values["top_width"], values["top_depth"])
                .loft()
                .translate((x, y, 0))
            )
        elif operation == "base_ring":
            outer = (
                cq.Workplane("XY")
                .workplane(offset=z)
                .circle(values["outer_diameter"] / 2)
                .extrude(values["height"])
            )
            inner = (
                cq.Workplane("XY")
                .workplane(offset=z - 0.1)
                .circle(values["inner_diameter"] / 2)
                .extrude(values["height"] + 0.2)
            )
            shape = outer.cut(inner).translate((x, y, 0))
        else:
            continue
        result = shape if result is None else result.union(shape)
    return result


def _build_base_part(spec: Spec):
    if spec.kind == "generic":
        return None
    if spec.kind == "construction":
        return _build_construction_base(spec)
    if spec.kind == "flange":
        return build_flange(spec)
    if spec.kind == "bracket":
        return build_bracket(spec)
    if spec.kind == "shaft":
        return build_shaft(spec)
    return build_plate(spec)


def _base_bounds(spec: Spec) -> tuple[float, float, float, float, float, float]:
    if spec.kind == "construction":
        operations = feature_operations(spec)
        base_operations = [
            item for item in operations if item[0] in BASE_FEATURE_OPERATION_IDS
        ]
        if not base_operations:
            return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
        bounds: list[tuple[float, float, float, float, float, float]] = []
        for operation, values in base_operations:
            x = values.get("x_offset", 0.0)
            y = values.get("y_offset", 0.0)
            z = values.get("z_offset", 0.0)
            if operation == "base_box":
                bounds.append(
                    (
                        x - values["width"] / 2,
                        x + values["width"] / 2,
                        y - values["depth"] / 2,
                        y + values["depth"] / 2,
                        z,
                        z + values["height"],
                    )
                )
            elif operation == "base_cylinder":
                radius = values["diameter"] / 2
                bounds.append(
                    (x - radius, x + radius, y - radius, y + radius, z, z + values["height"])
                )
            elif operation == "base_sphere":
                radius = values["diameter"] / 2
                bounds.append(
                    (x - radius, x + radius, y - radius, y + radius, z - radius, z + radius)
                )
            elif operation in {"base_cone", "base_loft"}:
                if operation == "base_cone":
                    width = max(values["bottom_diameter"], values["top_diameter"])
                    depth = width
                else:
                    width = max(values["bottom_width"], values["top_width"])
                    depth = max(values["bottom_depth"], values["top_depth"])
                bounds.append(
                    (
                        x - width / 2,
                        x + width / 2,
                        y - depth / 2,
                        y + depth / 2,
                        z,
                        z + values["height"],
                    )
                )
            elif operation == "base_ring":
                radius = values["outer_diameter"] / 2
                bounds.append(
                    (x - radius, x + radius, y - radius, y + radius, z, z + values["height"])
                )
        if not bounds:
            return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
        return (
            min(item[0] for item in bounds),
            max(item[1] for item in bounds),
            min(item[2] for item in bounds),
            max(item[3] for item in bounds),
            min(item[4] for item in bounds),
            max(item[5] for item in bounds),
        )
    if spec.kind == "flange":
        outer = spec.value("flange.outer_d")
        return (
            -outer / 2,
            outer / 2,
            -outer / 2,
            outer / 2,
            0.0,
            spec.value("flange.t"),
        )
    if spec.kind == "bracket":
        return (
            0.0,
            spec.value("bracket.length"),
            0.0,
            spec.value("bracket.width"),
            0.0,
            spec.value("bracket.height"),
        )
    if spec.kind == "shaft":
        diameter = max(spec.value("shaft.d1"), spec.value("shaft.d2"))
        return (
            -diameter / 2,
            diameter / 2,
            -diameter / 2,
            diameter / 2,
            0.0,
            spec.value("shaft.l1") + spec.value("shaft.l2"),
        )
    length = spec.value("plate.L")
    width = spec.value("plate.W")
    thickness = spec.value("plate.T")
    return (
        -length / 2,
        length / 2,
        -width / 2,
        width / 2,
        -thickness / 2,
        thickness / 2,
    )


def _feature_volume_delta(
    spec: Spec,
    operations: list[tuple[str, dict[str, float]]],
) -> float:
    xmin, xmax, ymin, ymax, zmin, zmax = _base_bounds(spec)
    x_extent = xmax - xmin
    z_extent = zmax - zmin
    delta = 0.0
    for operation, values in operations:
        if operation == "extrude_boss":
            delta += values["width"] * values["depth"] * values["height"]
        elif operation == "loft_boss":
            r1 = values["bottom_diameter"] / 2
            r2 = values["top_diameter"] / 2
            delta += math.pi * values["height"] / 3 * (
                r1 * r1 + r1 * r2 + r2 * r2
            )
        elif operation == "revolve_boss":
            delta += (
                math.pi
                * (
                    (values["outer_diameter"] / 2) ** 2
                    - (values["inner_diameter"] / 2) ** 2
                )
                * values["height"]
            )
        elif operation == "center_hole":
            axis = int(values.get("axis", 2))
            span = (
                x_extent
                if axis == 0
                else (
                    ymax - ymin
                    if axis == 1
                    else (
                        z_extent
                        if axis == 2
                        else (
                            x_extent**2 + (ymax - ymin) ** 2 + z_extent**2
                        )
                        ** 0.5
                    )
                )
            )
            delta -= math.pi * (values["diameter"] / 2) ** 2 * span
        elif operation == "cross_hole":
            delta -= math.pi * (values["diameter"] / 2) ** 2 * x_extent
        elif operation == "counterbore":
            delta -= math.pi * (values["diameter"] / 2) ** 2 * z_extent
            delta -= math.pi * (
                (values["counterbore_diameter"] / 2) ** 2
                - (values["diameter"] / 2) ** 2
            ) * values["depth"]
        elif operation == "shell":
            thickness = values["thickness"]
            cavity = max(0.0, x_extent - 2 * thickness) * max(
                0.0, ymax - ymin - 2 * thickness
            ) * max(0.0, z_extent - thickness)
            delta -= cavity
        elif operation == "linear_hole_pattern":
            delta -= (
                values["count"]
                * math.pi
                * (values["diameter"] / 2) ** 2
                * z_extent
            )
        elif operation == "circular_hole_pattern":
            delta -= (
                values["count"]
                * math.pi
                * (values["diameter"] / 2) ** 2
                * z_extent
            )
    return delta


def _cut_vertical_hole(
    wp,
    cq,
    *,
    x: float,
    y: float,
    diameter: float,
    zmin: float,
    zmax: float,
):
    cutter = (
        cq.Workplane("XY")
        .workplane(offset=zmin - 1.0)
        .circle(diameter / 2)
        .extrude(zmax - zmin + 2.0)
        .translate((x, y, 0))
    )
    return wp.cut(cutter)


def _apply_feature_operations(wp, spec: Spec):
    operations = feature_operations(spec)
    if not operations:
        return wp
    import cadquery as cq

    xmin, xmax, ymin, ymax, zmin, zmax = _base_bounds(spec)
    center_x = (xmin + xmax) / 2
    center_y = (ymin + ymax) / 2
    z_extent = zmax - zmin
    current_xmin, current_xmax = xmin, xmax
    current_ymin, current_ymax = ymin, ymax
    current_zmin, current_zmax = zmin, zmax

    def refresh_current_bounds():
        nonlocal current_xmin, current_xmax, current_ymin, current_ymax
        nonlocal current_zmin, current_zmax
        box = wp.val().BoundingBox()
        current_xmin, current_xmax = float(box.xmin), float(box.xmax)
        current_ymin, current_ymax = float(box.ymin), float(box.ymax)
        current_zmin, current_zmax = float(box.zmin), float(box.zmax)

    for operation, values in operations:
        if operation == "extrude_boss":
            x = center_x + values["x_offset"]
            y = center_y + values["y_offset"]
            boss = (
                cq.Workplane("XY")
                .box(
                    values["width"],
                    values["depth"],
                    values["height"] + 0.4,
                    centered=(True, True, False),
                )
                .translate((x, y, current_zmax - 0.2))
            )
            wp = wp.union(boss)
            refresh_current_bounds()
        elif operation == "loft_boss":
            boss = (
                cq.Workplane("XY")
                .workplane(offset=current_zmax - 0.2)
                .circle(values["bottom_diameter"] / 2)
                .workplane(offset=values["height"] + 0.2)
                .circle(values["top_diameter"] / 2)
                .loft()
                .translate(
                    (
                        center_x + values["x_offset"],
                        center_y + values["y_offset"],
                        0,
                    )
                )
            )
            wp = wp.union(boss)
            refresh_current_bounds()
        elif operation == "revolve_boss":
            x = center_x + values["x_offset"]
            y = center_y + values["y_offset"]
            outer = (
                cq.Workplane("XY")
                .workplane(offset=current_zmax - 0.2)
                .circle(values["outer_diameter"] / 2)
                .extrude(values["height"] + 0.2)
                .translate((x, y, 0))
            )
            inner = (
                cq.Workplane("XY")
                .workplane(offset=current_zmax - 0.4)
                .circle(values["inner_diameter"] / 2)
                .extrude(values["height"] + 0.6)
                .translate((x, y, 0))
            )
            wp = wp.union(outer.cut(inner))
            refresh_current_bounds()
        elif operation == "center_hole":
            axis = int(values.get("axis", 2))
            x = center_x + values.get("x_offset", 0.0)
            y = center_y + values.get("y_offset", 0.0)
            z = (current_zmin + current_zmax) / 2 + values.get("z_offset", 0.0)
            radius = values["diameter"] / 2
            if axis == 0:
                cutter = cq.Workplane(
                    obj=cq.Solid.makeCylinder(
                        radius,
                        current_xmax - current_xmin + 2.0,
                        cq.Vector(current_xmin - 1.0, y, z),
                        cq.Vector(1, 0, 0),
                    )
                )
            elif axis == 1:
                cutter = cq.Workplane(
                    obj=cq.Solid.makeCylinder(
                        radius,
                        current_ymax - current_ymin + 2.0,
                        cq.Vector(x, current_ymin - 1.0, z),
                        cq.Vector(0, 1, 0),
                    )
                )
            elif axis == 2:
                cutter = cq.Workplane(
                    obj=cq.Solid.makeCylinder(
                        radius,
                        current_zmax - current_zmin + 2.0,
                        cq.Vector(x, y, current_zmin - 1.0),
                        cq.Vector(0, 0, 1),
                    )
                )
            else:
                direction = cq.Vector(
                    values.get("normal_x", 0),
                    values.get("normal_y", 0),
                    values.get("normal_z", 1),
                ).normalized()
                span = (
                    (current_xmax - current_xmin) ** 2
                    + (current_ymax - current_ymin) ** 2
                    + (current_zmax - current_zmin) ** 2
                ) ** 0.5 * 1.2 + 2.0
                start = cq.Vector(x, y, z).sub(direction.multiply(span / 2))
                cutter = cq.Workplane(
                    obj=cq.Solid.makeCylinder(
                        radius,
                        span,
                        start,
                        direction,
                    )
                )
            wp = wp.cut(cutter)
        elif operation == "cross_hole":
            cutter = (
                cq.Workplane("YZ")
                .circle(values["diameter"] / 2)
                .extrude(current_xmax - current_xmin + 2.0)
                .translate(
                    (
                        current_xmin - 1.0,
                        center_y,
                        current_zmin + values["z_offset"],
                    )
                )
            )
            wp = wp.cut(cutter)
        elif operation == "counterbore":
            x = center_x + values["x_offset"]
            y = center_y + values["y_offset"]
            wp = _cut_vertical_hole(
                wp,
                cq,
                x=x,
                y=y,
                diameter=values["diameter"],
                zmin=current_zmin,
                zmax=current_zmax,
            )
            counterbore = (
                cq.Workplane("XY")
                .workplane(offset=current_zmax - values["depth"])
                .circle(values["counterbore_diameter"] / 2)
                .extrude(values["depth"] + 1.0)
                .translate((x, y, 0))
            )
            wp = wp.cut(counterbore)
        elif operation == "fillet":
            selectors = ["|Z", ">Z", "<Z"]
            if spec.kind in {"flange", "shaft"}:
                selectors = ["%CIRCLE", "|Z"]
            last_error: Exception | None = None
            for selector in selectors:
                try:
                    wp = wp.edges(selector).fillet(values["radius"])
                    last_error = None
                    break
                except Exception as exc:
                    last_error = exc
            if last_error is not None:
                raise last_error
        elif operation == "chamfer":
            selectors = ["|Z", ">Z", "<Z"]
            if spec.kind in {"flange", "shaft"}:
                selectors = ["%CIRCLE", "|Z"]
            last_error = None
            for selector in selectors:
                try:
                    wp = wp.edges(selector).chamfer(values["distance"])
                    last_error = None
                    break
                except Exception as exc:
                    last_error = exc
            if last_error is not None:
                raise last_error
        elif operation == "shell":
            wp = wp.faces(">Z").shell(-values["thickness"])
        elif operation == "linear_hole_pattern":
            count = int(values["count"])
            spacing = values["spacing"]
            start = center_x - (count - 1) * spacing / 2
            for index in range(count):
                wp = _cut_vertical_hole(
                    wp,
                    cq,
                    x=start + index * spacing,
                    y=center_y + values["y_offset"],
                    diameter=values["diameter"],
                    zmin=current_zmin,
                    zmax=current_zmax,
                )
        elif operation == "circular_hole_pattern":
            count = int(values["count"])
            for index in range(count):
                angle = 2 * math.pi * index / count
                wp = _cut_vertical_hole(
                    wp,
                    cq,
                    x=center_x + values["radius"] * math.cos(angle),
                    y=center_y + values["radius"] * math.sin(angle),
                    diameter=values["diameter"],
                    zmin=current_zmin,
                    zmax=current_zmax,
                )
    return wp


def build_part(spec: Spec):
    base = _build_base_part(spec)
    if base is None:
        return None
    return _apply_feature_operations(base, spec)


def export_step_stl(spec: Spec, outdir: str) -> dict[str, str]:
    """导出模型。内核不可用时仅输出几何摘要 JSON。"""
    os.makedirs(outdir, exist_ok=True)
    wp = build_part(spec)
    paths: dict[str, str] = {}

    if wp is None:
        paths["kernel_warning"] = "CadQuery 未安装，仅输出几何摘要 JSON"
        p = os.path.join(outdir, "model_summary.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(geometry_summary(spec), fh, ensure_ascii=False, indent=2)
        paths["json"] = p
        return paths

    from cadquery import exporters

    step = os.path.join(outdir, "model.step")
    stl = os.path.join(outdir, "model.stl")
    exporters.export(wp, step)
    exporters.export(wp, stl)
    paths["step"] = step
    paths["stl"] = stl
    return paths
