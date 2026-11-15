"""Declarative feature operations shared by the API and CadQuery evaluator."""
from __future__ import annotations

import uuid
from typing import Any

from .models import Evidence, EvidenceStatus, Feature, Param, Spec


def _field(
    label: str,
    default: float,
    *,
    min_value: float = 0.01,
    max_value: float = 10000.0,
    step: float = 1.0,
    integer: bool = False,
) -> dict[str, Any]:
    return {
        "label": label,
        "default": default,
        "min": min_value,
        "max": max_value,
        "step": step,
        "integer": integer,
    }


FEATURE_DEFINITIONS: dict[str, dict[str, Any]] = {
    "base_box": {
        "label": "基础长方体",
        "group": "base",
        "description": "从空白实体创建参数化长方体。",
        "fields": {
            "width": _field("宽度 X", 80, min_value=1),
            "depth": _field("深度 Y", 60, min_value=1),
            "height": _field("高度 Z", 24, min_value=0.5),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "z_offset": _field("Z 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "base_cylinder": {
        "label": "基础圆柱",
        "group": "base",
        "description": "从空白实体创建沿 Z 轴拉伸的参数化圆柱。",
        "fields": {
            "diameter": _field("直径", 50, min_value=0.5),
            "height": _field("高度", 80, min_value=0.5),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "z_offset": _field("Z 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "base_sphere": {
        "label": "基础球体",
        "group": "base",
        "description": "从空白实体创建参数化球体。",
        "fields": {
            "diameter": _field("直径", 60, min_value=0.5),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "z_offset": _field("Z 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "base_cone": {
        "label": "基础圆锥",
        "group": "base",
        "description": "从空白实体创建上下直径可变的圆锥或圆台。",
        "fields": {
            "bottom_diameter": _field("底部直径", 60, min_value=0.5),
            "top_diameter": _field("顶部直径", 20, min_value=0.1),
            "height": _field("高度", 80, min_value=0.5),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "z_offset": _field("Z 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "base_loft": {
        "label": "矩形放样",
        "group": "base",
        "description": "从两个不同尺寸的矩形截面创建矩形放样实体。",
        "fields": {
            "bottom_width": _field("底部宽度 X", 80, min_value=0.5),
            "bottom_depth": _field("底部深度 Y", 60, min_value=0.5),
            "top_width": _field("顶部宽度 X", 32, min_value=0.1),
            "top_depth": _field("顶部深度 Y", 24, min_value=0.1),
            "height": _field("放样高度", 50, min_value=0.5),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "z_offset": _field("Z 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "base_ring": {
        "label": "基础回转环",
        "group": "base",
        "description": "从空白实体创建带中心孔的回转环基础体。",
        "fields": {
            "outer_diameter": _field("外径", 60, min_value=1),
            "inner_diameter": _field("内径", 30, min_value=0.1),
            "height": _field("高度", 30, min_value=0.5),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "z_offset": _field("Z 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "extrude_boss": {
        "label": "拉伸凸台",
        "group": "create",
        "description": "在实体顶面创建矩形拉伸凸台，并与原实体布尔并集。",
        "fields": {
            "width": _field("宽度 X", 24, min_value=1),
            "depth": _field("深度 Y", 18, min_value=1),
            "height": _field("高度 Z", 12, min_value=0.5),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "loft_boss": {
        "label": "圆形放样",
        "group": "create",
        "description": "以两个不同直径的圆截面沿 Z 向放样，形成锥形或过渡凸台。",
        "fields": {
            "bottom_diameter": _field("底部直径", 28, min_value=1),
            "top_diameter": _field("顶部直径", 14, min_value=0.5),
            "height": _field("放样高度", 20, min_value=0.5),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "revolve_boss": {
        "label": "回转环",
        "group": "create",
        "description": "在顶面创建带中心孔的圆形回转凸台。",
        "fields": {
            "outer_diameter": _field("外径", 34, min_value=1),
            "inner_diameter": _field("内径", 16, min_value=0.5),
            "height": _field("高度", 12, min_value=0.5),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "center_hole": {
        "label": "中心通孔",
        "group": "modify",
        "description": "按指定 X/Y/Z 轴向创建贯穿实体的圆孔。",
        "fields": {
            "diameter": _field("孔径", 10, min_value=0.2),
            "axis": _field("轴向 0X/1Y/2Z/3面法向", 2, min_value=0, max_value=3, integer=True),
            "normal_x": _field("法向 X", 0, min_value=-1, max_value=1, step=0.01),
            "normal_y": _field("法向 Y", 0, min_value=-1, max_value=1, step=0.01),
            "normal_z": _field("法向 Z", 1, min_value=-1, max_value=1, step=0.01),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "z_offset": _field("Z 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "cross_hole": {
        "label": "横向贯穿孔",
        "group": "modify",
        "description": "沿 X 轴创建贯穿实体的横向圆孔。",
        "fields": {
            "diameter": _field("孔径", 5, min_value=0.2),
            "z_offset": _field("距底面高度", 20, min_value=0),
        },
    },
    "counterbore": {
        "label": "沉孔",
        "group": "modify",
        "description": "从顶面创建沉孔，包括贯穿小孔和上部扩孔。",
        "fields": {
            "diameter": _field("通孔径", 6, min_value=0.2),
            "counterbore_diameter": _field("沉孔直径", 12, min_value=0.5),
            "depth": _field("沉孔深度", 4, min_value=0.2),
            "x_offset": _field("X 偏移", 0, min_value=-5000, max_value=5000, step=1),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "fillet": {
        "label": "圆角",
        "group": "finish",
        "description": "对平行 Z 轴的竖直边创建恒定半径圆角。",
        "fields": {
            "radius": _field("半径", 2, min_value=0.1, max_value=100, step=0.5),
        },
    },
    "chamfer": {
        "label": "倒角",
        "group": "finish",
        "description": "对平行 Z 轴的竖直边创建等距倒角。",
        "fields": {
            "distance": _field("距离", 1, min_value=0.1, max_value=100, step=0.5),
        },
    },
    "shell": {
        "label": "抽壳",
        "group": "finish",
        "description": "移除顶面并保留指定壁厚的壳体。",
        "fields": {
            "thickness": _field("壁厚", 2, min_value=0.1, max_value=100, step=0.5),
        },
    },
    "linear_hole_pattern": {
        "label": "线性孔阵列",
        "group": "pattern",
        "description": "沿 X 方向创建等间距贯穿孔阵列。",
        "fields": {
            "diameter": _field("孔径", 4, min_value=0.2),
            "count": _field("数量", 4, min_value=2, max_value=100, integer=True),
            "spacing": _field("间距", 16, min_value=0.5),
            "y_offset": _field("Y 偏移", 0, min_value=-5000, max_value=5000, step=1),
        },
    },
    "circular_hole_pattern": {
        "label": "圆周孔阵列",
        "group": "pattern",
        "description": "围绕中心创建等角度贯穿孔阵列。",
        "fields": {
            "diameter": _field("孔径", 4, min_value=0.2),
            "count": _field("数量", 6, min_value=2, max_value=100, integer=True),
            "radius": _field("分布半径", 20, min_value=0.5),
        },
    },
}


FEATURE_OPERATION_IDS = tuple(FEATURE_DEFINITIONS)
BASE_FEATURE_OPERATION_IDS = tuple(
    operation
    for operation, definition in FEATURE_DEFINITIONS.items()
    if definition["group"] == "base"
)


def parameter_id(
    operation: str,
    field: str,
    feature_id: str | None = None,
) -> str:
    if feature_id:
        return f"{feature_id}.{field}"
    return f"op.{operation}.{field}"


def apply_feature_to_spec(
    spec: Spec,
    operation: str,
    parameters: dict[str, float],
    feature_id: str | None = None,
) -> dict[str, Any]:
    definition = FEATURE_DEFINITIONS.get(operation)
    if definition is None:
        raise ValueError(f"不支持的特征操作: {operation}")
    if definition["group"] == "base" and spec.kind != "construction":
        raise ValueError("基础体只能创建在空白实体中")
    fields: dict[str, dict[str, Any]] = definition["fields"]
    unknown = sorted(set(parameters) - set(fields))
    if unknown:
        raise ValueError(f"未知特征参数: {', '.join(unknown)}")

    normalized: dict[str, float] = {}
    for name, field in fields.items():
        value = float(parameters.get(name, field["default"]))
        if field.get("integer") and not float(value).is_integer():
            raise ValueError(f"{field['label']} 必须是整数")
        if value < field["min"] or value > field["max"]:
            raise ValueError(
                f"{field['label']} 必须在 {field['min']} 到 {field['max']} 之间"
            )
        normalized[name] = value

    if operation == "revolve_boss":
        if normalized["inner_diameter"] >= normalized["outer_diameter"]:
            raise ValueError("回转环内径必须小于外径")
    if operation == "counterbore":
        if normalized["counterbore_diameter"] <= normalized["diameter"]:
            raise ValueError("沉孔直径必须大于通孔径")
    if operation == "base_ring":
        if normalized["inner_diameter"] >= normalized["outer_diameter"]:
            raise ValueError("回转环内径必须小于外径")
    if operation == "center_hole" and int(normalized.get("axis", 2)) == 3:
        normal_length = (
            normalized.get("normal_x", 0) ** 2
            + normalized.get("normal_y", 0) ** 2
            + normalized.get("normal_z", 0) ** 2
        ) ** 0.5
        if normal_length < 1e-6:
            raise ValueError("面法向向量不能为零")

    existing = spec.features.get(feature_id) if feature_id else None
    if existing and existing.kind != operation:
        raise ValueError(f"特征 {feature_id} 的类型不是 {operation}")
    if not feature_id:
        feature_id = f"op_{operation}_{uuid.uuid4().hex[:8]}"
    param_ids: list[str] = []
    evidence = Evidence(
        source=f"user:feature:{operation}",
        status=EvidenceStatus.USER_CONFIRMED,
        confidence=1.0,
        note=definition["description"],
    )
    for name, value in normalized.items():
        pid = parameter_id(operation, name, feature_id)
        param_ids.append(pid)
        if pid in spec.params:
            spec.params[pid].value = value
            spec.params[pid].evidence.append(evidence)
        else:
            spec.add_param(
                Param(
                    id=pid,
                    value=value,
                    kind="geometry",
                    evidence=[evidence],
                )
            )

    ordered_ids = list(spec.features)
    spec.features[feature_id] = Feature(
        id=feature_id,
        kind=operation,
        params=param_ids,
        depends_on=list(existing.depends_on) if existing else [],
    )
    if existing:
        spec.features = {
            key: spec.features[key]
            for key in ordered_ids
            if key in spec.features
        }
    return {
        "id": feature_id,
        "operation": operation,
        "label": definition["label"],
        "parameters": normalized,
    }


def feature_operations(spec: Spec) -> list[tuple[str, dict[str, float]]]:
    operations: list[tuple[str, dict[str, float]]] = []
    for feature in spec.features.values():
        if not feature.id.startswith("op_") or feature.kind not in FEATURE_DEFINITIONS:
            continue
        fields = FEATURE_DEFINITIONS[feature.kind]["fields"]
        values: dict[str, float] = {}
        for name, definition in fields.items():
            current_id = parameter_id(feature.kind, name, feature.id)
            legacy_id = parameter_id(feature.kind, name)
            if current_id in spec.params:
                values[name] = spec.value(current_id)
            elif legacy_id in spec.params:
                values[name] = spec.value(legacy_id)
            else:
                values[name] = float(definition["default"])
        if len(values) == len(fields):
            operations.append((feature.kind, values))
    return operations


def feature_records(spec: Spec) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for feature in spec.features.values():
        if not feature.id.startswith("op_") or feature.kind not in FEATURE_DEFINITIONS:
            continue
        fields = FEATURE_DEFINITIONS[feature.kind]["fields"]
        values: dict[str, float] = {}
        for name, definition in fields.items():
            current_id = parameter_id(feature.kind, name, feature.id)
            legacy_id = parameter_id(feature.kind, name)
            if current_id in spec.params:
                values[name] = spec.value(current_id)
            elif legacy_id in spec.params:
                values[name] = spec.value(legacy_id)
            else:
                values[name] = float(definition["default"])
        records.append(
            {
                "id": feature.id,
                "operation": feature.kind,
                "parameters": values,
            }
        )
    return records
