"""Curated preset drawing library for demos, tests and training."""
from __future__ import annotations

import copy
import io
from typing import Any

from .demo import plate_blueprint
from .families import (
    bracket_blueprint,
    flange_blueprint,
    plate_family_blueprint,
    shaft_blueprint,
)

PRESETS: list[dict[str, Any]] = [
    {
        "id": "plate_standard",
        "name": "标准安装板 120×80",
        "category": "correct",
        "description": "四孔对称矩形板，全部尺寸和约束合法。",
        "expected_issues": [],
    },
    {
        "id": "plate_wide",
        "name": "宽型安装板 180×100",
        "category": "correct",
        "description": "不同长宽比例的合法安装板，用于解析泛化。",
        "expected_issues": [],
        "overrides": [
            {"id": "plate.L", "value": 180.0, "confidence": 0.95},
            {"id": "plate.W", "value": 100.0, "confidence": 0.95},
        ],
    },
    {
        "id": "plate_square",
        "name": "方形安装板 100×100",
        "category": "correct",
        "description": "方形板与对称孔阵列。",
        "expected_issues": [],
        "overrides": [
            {"id": "plate.L", "value": 100.0, "confidence": 0.95},
            {"id": "plate.W", "value": 100.0, "confidence": 0.95},
        ],
    },
    {
        "id": "plate_hole_outside",
        "name": "孔位越界冲突",
        "category": "error",
        "description": "右上孔 X 标注为 115，与板宽和边距链冲突。",
        "expected_issues": ["c_h4_inside"],
        "overrides": [
            {
                "id": "hole.x4",
                "value": 115.0,
                "confidence": 0.6,
                "status": "observed",
                "source": "dimension:115",
                "note": "与默认边距 15 冲突",
            }
        ],
    },
    {
        "id": "plate_tight_margin",
        "name": "最小边距不足",
        "category": "error",
        "description": "边距参数被标为 5，四个孔同时违反最小边距。",
        "expected_issues": [f"c_h{i}_inside" for i in range(1, 5)],
        "overrides": [
            {
                "id": "margin",
                "value": 5.0,
                "confidence": 0.75,
                "status": "observed",
                "source": "dimension:margin-5",
            }
        ],
    },
    {
        "id": "plate_spacing_conflict",
        "name": "孔间距冲突",
        "category": "error",
        "description": "第三孔移动到 (20,20)，与第一孔距离小于 20。",
        "expected_issues": ["c_sp_h1h3"],
        "overrides": [
            {"id": "hole.x3", "value": 20.0, "confidence": 0.8},
            {"id": "hole.y3", "value": 20.0, "confidence": 0.8},
        ],
    },
    {
        "id": "plate_fillet_over",
        "name": "圆角超出规则上限",
        "category": "error",
        "description": "圆角半径 10.2 大于首版规则上限 10。",
        "expected_issues": ["c_fillet_max"],
        "overrides": [
            {
                "id": "fillet.r",
                "value": 10.2,
                "confidence": 0.9,
                "status": "observed",
                "source": "note:R10.2",
            }
        ],
    },
    {
        "id": "plate_low_confidence",
        "name": "低置信孔位",
        "category": "boundary",
        "description": "孔位存在越界，但识别置信度仅 0.4，应拒绝自动修复。",
        "expected_issues": ["c_h4_inside"],
        "overrides": [
            {
                "id": "hole.x4",
                "value": 115.0,
                "confidence": 0.4,
                "status": "inferred",
                "source": "ocr:low-confidence",
            }
        ],
    },
    {
        "id": "plate_thickness_unknown",
        "name": "板厚信息不足",
        "category": "boundary",
        "description": "板厚只有低置信推断值，需要人工确认。",
        "expected_issues": [],
        "overrides": [
            {
                "id": "plate.T",
                "value": 6.0,
                "confidence": 0.35,
                "status": "inferred",
                "source": "rule:default-thickness",
                "note": "图纸未标注板厚",
            }
        ],
    },
    {
        "id": "plate_two_hole",
        "name": "双孔长安装板 160×60",
        "category": "correct",
        "description": "双孔长板，验证非四孔孔阵列。",
        "expected_issues": [],
        "builder": "plate_two_hole",
    },
    {
        "id": "plate_six_hole",
        "name": "六孔安装板 200×120",
        "category": "correct",
        "description": "六孔两排布局，验证较多孔阵列。",
        "expected_issues": [],
        "builder": "plate_six_hole",
    },
    {
        "id": "flange_six_bolt",
        "name": "六螺栓圆形法兰",
        "category": "correct",
        "description": "中心孔加六个均布螺栓孔。",
        "expected_issues": [],
        "builder": "flange",
    },
    {
        "id": "bracket_l",
        "name": "四孔 L 型支架",
        "category": "correct",
        "description": "带安装孔和立墙的 L 型支架。",
        "expected_issues": [],
        "builder": "bracket",
    },
    {
        "id": "shaft_stepped",
        "name": "双段阶梯轴",
        "category": "correct",
        "description": "两种直径与长度组成的阶梯轴。",
        "expected_issues": [],
        "builder": "shaft",
    },
]

_PRESET_MAP = {item["id"]: item for item in PRESETS}
_PART_KIND = {
    "plate_two_hole": "plate",
    "plate_six_hole": "plate",
    "flange": "flange",
    "bracket": "bracket",
    "shaft": "shaft",
}


def _with_part_kind(item: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(item)
    result["part_kind"] = _PART_KIND.get(item.get("builder"), "plate")
    return result


def list_presets() -> list[dict[str, Any]]:
    return [_with_part_kind(item) for item in PRESETS]


def get_preset(preset_id: str) -> dict[str, Any] | None:
    item = _PRESET_MAP.get(preset_id)
    return _with_part_kind(item) if item else None


def build_preset_blueprint(preset_id: str) -> dict[str, Any] | None:
    preset = get_preset(preset_id)
    if preset is None:
        return None
    builder = preset.get("builder")
    if builder == "plate_two_hole":
        blueprint = plate_family_blueprint(
            length=160,
            width=60,
            thickness=8,
            diameter=9,
            holes=[(20, 30), (140, 30)],
            margin=16,
            minimum_spacing=40,
        )
    elif builder == "plate_six_hole":
        blueprint = plate_family_blueprint(
            length=200,
            width=120,
            thickness=6,
            diameter=8,
            holes=[
                (20, 20),
                (100, 20),
                (180, 20),
                (20, 100),
                (100, 100),
                (180, 100),
            ],
            margin=16,
            minimum_spacing=30,
        )
    elif builder == "flange":
        blueprint = flange_blueprint()
    elif builder == "bracket":
        blueprint = bracket_blueprint()
    elif builder == "shaft":
        blueprint = shaft_blueprint()
    else:
        blueprint = plate_blueprint(with_defect=False)
        blueprint["overrides"] = preset.get("overrides", [])
    blueprint["preset"] = {
        "id": preset["id"],
        "name": preset["name"],
        "category": preset["category"],
        "part_kind": preset["part_kind"],
    }
    return blueprint


def preset_pdf(preset_id: str) -> bytes | None:
    """Render a lightweight vector PDF preview with dimensions and notes."""
    preset = get_preset(preset_id)
    if preset is None:
        return None
    try:
        import pymupdf
    except Exception:  # pragma: no cover
        return None

    blueprint = build_preset_blueprint(preset_id)
    if blueprint is None:
        return None
    param_values = {item["id"]: float(item["value"]) for item in blueprint["params"]}
    kind = blueprint.get("kind", "plate")
    if kind == "flange":
        length = param_values["flange.outer_d"]
        width = length
    elif kind == "bracket":
        length = param_values["bracket.length"]
        width = param_values["bracket.width"]
    elif kind == "shaft":
        length = param_values["shaft.l1"] + param_values["shaft.l2"]
        width = max(param_values["shaft.d1"], param_values["shaft.d2"])
    else:
        length = param_values["plate.L"]
        width = param_values["plate.W"]
    fillet = param_values.get("fillet.r", 5.0)
    margin = param_values.get("margin", 15.0)
    hole_points = []
    index = 1
    while f"hole.x{index}" in param_values and f"hole.y{index}" in param_values:
        hole_points.append((param_values[f"hole.x{index}"], param_values[f"hole.y{index}"]))
        index += 1

    out = io.BytesIO()
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=300)
    page.insert_text((24, 24), "EDM-01 / PRESET DRAWING", fontsize=9, fontname="helv")
    page.insert_text((24, 40), preset["name"], fontsize=13, fontname="china-s")
    page.insert_text((24, 56), preset["description"], fontsize=7.5, fontname="china-s")

    max_width = 300.0
    max_height = 165.0
    scale = min(max_width / length, max_height / width)
    rect_width = length * scale
    rect_height = width * scale
    x0 = 50 + (max_width - rect_width) / 2
    y0 = 78 + (max_height - rect_height) / 2
    shape = page.new_shape()
    center_x = x0 + rect_width / 2
    center_y = y0 + rect_height / 2

    if kind == "flange":
        shape.draw_circle((center_x, center_y), rect_width / 2)
        shape.draw_circle(
            (center_x, center_y),
            0.5 * param_values["flange.inner_d"] * scale,
        )
    elif kind == "shaft":
        d1 = param_values["shaft.d1"]
        l1 = param_values["shaft.l1"]
        d2 = param_values["shaft.d2"]
        segment_x = x0
        for diameter, segment_length in (
            (d1, l1),
            (d2, param_values["shaft.l2"]),
        ):
            segment_width = segment_length * scale
            half_height = 0.5 * diameter * scale
            shape.draw_rect(
                pymupdf.Rect(
                    segment_x,
                    center_y - half_height,
                    segment_x + segment_width,
                    center_y + half_height,
                )
            )
            segment_x += segment_width
        shape.draw_line(
            (x0 - 8, center_y),
            (x0 + rect_width + 8, center_y),
        )
    else:
        shape.draw_rect(pymupdf.Rect(x0, y0, x0 + rect_width, y0 + rect_height))

    if not hole_points and kind == "plate":
        hole_points = [
            (margin, margin),
            (length - margin, margin),
            (margin, width - margin),
            (length - margin, width - margin),
        ]
    for x, y in hole_points:
        cx = x0 + x * scale
        cy = y0 + (width - y) * scale
        shape.draw_circle((cx, cy), 0.5 * param_values.get("hole.d", 6.5) * scale)
    shape.finish(color=(0.12, 0.2, 0.25), width=0.8)
    shape.commit()

    page.insert_text((x0, y0 + rect_height + 16), f"{length:g}", fontsize=8, fontname="helv")
    page.insert_text((x0 - 42, y0 + rect_height / 2), f"{width:g}", fontsize=8, fontname="helv")
    page.insert_text(
        (x0, 72),
        f"{len(hole_points)}x D{param_values.get('hole.d', 0):g}"
        if hole_points
        else f"{kind.upper()} / NO HOLES",
        fontsize=8,
        fontname="helv",
    )
    if kind == "plate" and "fillet.r" in param_values:
        page.insert_text(
            (x0 + rect_width - 64, y0 - 8),
            f"R{fillet:g}",
            fontsize=8,
            fontname="helv",
        )
    elif kind == "shaft":
        page.insert_text(
            (x0, y0 + rect_height + 28),
            f"D1 {param_values['shaft.d1']:g} / L1 {param_values['shaft.l1']:g}"
            f"  |  D2 {param_values['shaft.d2']:g} / L2 {param_values['shaft.l2']:g}",
            fontsize=8,
            fontname="helv",
        )
    page.insert_text(
        (24, 278),
        f"CATEGORY: {preset['category'].upper()} | EXPECTED: "
        + (", ".join(preset["expected_issues"]) or "NONE"),
        fontsize=7,
        fontname="cour",
    )
    page.draw_rect(pymupdf.Rect(330, 18, 398, 60), color=(0.25, 0.3, 0.34), width=0.7)
    page.insert_text((338, 34), "EDM-01", fontsize=8, fontname="cour")
    page.insert_text((338, 47), preset["category"].upper(), fontsize=7, fontname="cour")
    pdf = doc.tobytes()
    doc.close()
    return pdf
