from __future__ import annotations

import os
import uuid

from app import drawing
from app.api import _TASKS, _create_task_from_drawing_file, get_understanding
from app.drawing import CircleItem, DrawingData, RectItem, TextItem, infer_blueprint
from app.understanding import fuse_understanding, parse_dimensions, understand_drawing


def test_dimension_parser_covers_common_engineering_notation():
    items = [
        TextItem("4x Ø10", 10, 10, confidence=0.94),
        TextItem("R5", 20, 10, confidence=0.9),
        TextItem("50±0.1", 30, 10, confidence=0.88),
        TextItem("M8x1.25", 40, 10, confidence=0.86),
        TextItem("45°", 50, 10, confidence=0.91),
    ]
    result = parse_dimensions(items)
    by_kind = {item["kind"]: item for item in result}

    assert by_kind["diameter"]["nominal"] == 10
    assert by_kind["diameter"]["count"] == 4
    assert by_kind["radius"]["nominal"] == 5
    assert by_kind["linear"]["tolerance_upper"] == 0.1
    assert by_kind["linear"]["tolerance_lower"] == -0.1
    assert by_kind["thread"]["nominal"] == 8
    assert by_kind["thread"]["pitch"] == 1.25
    assert by_kind["angle"]["unit"] == "deg"


def test_generic_understanding_emits_family_views_and_features():
    dd = DrawingData(source="six-hole.png", text_backend="pdf")
    dd.rects = [RectItem(0, 0, 180, 100)]
    dd.circles = [
        CircleItem(20, 20, 4),
        CircleItem(90, 20, 4),
        CircleItem(160, 20, 4),
        CircleItem(20, 80, 4),
        CircleItem(90, 80, 4),
        CircleItem(160, 80, 4),
    ]
    dd.texts = [TextItem("180", 0, 0), TextItem("100", 0, 10), TextItem("6x Ø8", 0, 20)]

    understood = understand_drawing(dd)

    assert understood["schema"] == "engineering-drawing-ir/v1"
    assert understood["classification"]["family"] == "plate"
    assert understood["summary"]["view_count"] >= 1
    assert understood["summary"]["dimension_count"] == 3
    assert any(feature["kind"] == "repeated_circular_pattern" for feature in understood["features"])
    assert understood["automation"]["can_auto_model"] is True


def test_flange_hypothesis_uses_concentric_and_bolt_circles():
    dd = DrawingData(source="flange.png", text_backend="pdf")
    dd.circles = [
        CircleItem(100, 100, 70),
        CircleItem(100, 100, 25),
        CircleItem(145, 100, 5),
        CircleItem(100, 145, 5),
        CircleItem(55, 100, 5),
        CircleItem(100, 55, 5),
    ]
    dd.texts = [TextItem("Ø140", 0, 0), TextItem("Ø50", 0, 10), TextItem("4x Ø10", 0, 20)]

    understood = understand_drawing(dd)

    assert understood["classification"]["family"] == "flange"
    assert understood["automation"]["can_auto_model"] is False
    assert understood["automation"]["requires_confirmation"] is True


def test_unknown_drawing_returns_reviewable_generic_task(monkeypatch):
    dd = DrawingData(source="unknown.png", text_backend="manual")
    dd.texts = [TextItem("材料 45钢", 0, 0, confidence=0.6)]
    monkeypatch.setattr(drawing, "extract_drawing", lambda *_args, **_kwargs: dd)

    result = drawing.parse_drawing("unused.png", use_vision=False)

    assert result.spec.kind == "generic"
    assert result.overall_mode.value == "A2"
    assert "family.classification" in result.pending
    assert result.drawing["understanding"]["automation"]["requires_confirmation"] is True


def test_raster_plate_without_ocr_keeps_detected_holes_as_preview(monkeypatch):
    """Lack of local OCR must not turn a clear hole pattern into a solid."""
    dd = DrawingData(source="plate-screenshot.png", text_backend="manual")
    dd.rects = [RectItem(0, 0, 600, 400)]
    dd.circles = [
        CircleItem(75, 75, 16), CircleItem(525, 75, 16),
        CircleItem(75, 325, 16), CircleItem(525, 325, 16),
    ]
    monkeypatch.setattr(drawing, "extract_drawing", lambda *_args, **_kwargs: dd)

    result = drawing.parse_drawing("unused.png", use_vision=False)

    assert result.spec.kind == "plate"
    assert result.overall_mode.value == "A2"
    assert result.spec.value("hole.d") > 0
    assert all(f"hole.x{i}" in result.spec.params for i in range(1, 5))
    assert any("比例化孔位预览" in note for note in result.notes)


def test_single_hole_png_still_creates_reviewable_model(monkeypatch):
    dd = DrawingData(source="single-hole.png", text_backend="manual")
    dd.rects = [RectItem(0, 0, 600, 400)]
    dd.circles = [CircleItem(300, 200, 18)]
    monkeypatch.setattr(drawing, "extract_drawing", lambda *_args, **_kwargs: dd)

    result = drawing.parse_drawing("unused.png", use_vision=False)

    assert result.spec.kind == "plate"
    assert result.spec.value("hole.d") > 0
    assert result.spec.value("hole.x1") > 0
    assert result.spec.value("hole.y1") > 0
    assert result.overall_mode.value == "A2"


def test_vision_dimensions_bypass_the_raster_ocr_gate(monkeypatch):
    """Vision dimensions and centres are candidates for a reviewable model."""
    dd = DrawingData(source="plate-screenshot.png", text_backend="manual")
    dd.rects = [RectItem(0, 0, 600, 400)]
    dd.circles = [
        CircleItem(75, 75, 16), CircleItem(525, 75, 16),
        CircleItem(75, 325, 16), CircleItem(525, 325, 16),
    ]
    vision = {
        "params": {
            "plate.L": {"value": 120.0, "confidence": 0.91},
            "plate.W": {"value": 80.0, "confidence": 0.91},
            "hole.d": {"value": 6.5, "confidence": 0.88},
        },
        "holes": [
            {"x": 15.0, "y": 15.0, "confidence": 0.86},
            {"x": 105.0, "y": 15.0, "confidence": 0.86},
            {"x": 15.0, "y": 65.0, "confidence": 0.86},
            {"x": 105.0, "y": 65.0, "confidence": 0.86},
        ],
        "understanding": {
            "classification": {"family": "plate", "confidence": 0.91, "evidence": ["矩形板和四孔"]},
            "document": {"drawing_type": "part", "unit": "mm", "view_count": 1, "views": []},
            "dimensions": [], "features": [], "technical_notes": [],
        },
    }
    monkeypatch.setattr(drawing, "extract_drawing", lambda *_args, **_kwargs: dd)
    monkeypatch.setattr(drawing, "vision_candidates", lambda *_args, **_kwargs: vision)

    result = drawing.parse_drawing("unused.png")

    assert result.spec.kind == "plate"
    assert result.spec.value("plate.L") == 120.0
    assert result.spec.value("hole.d") == 6.5
    assert result.spec.value("hole.x4") == 105.0
    assert "family.classification" not in result.pending


def test_plate_blueprint_keeps_more_than_four_detected_holes():
    dd = DrawingData(source="six-hole.pdf", text_backend="pdf")
    dd.rects = [RectItem(0, 0, 180, 100)]
    dd.circles = [
        CircleItem(20, 20, 4),
        CircleItem(90, 20, 4),
        CircleItem(160, 20, 4),
        CircleItem(20, 80, 4),
        CircleItem(90, 80, 4),
        CircleItem(160, 80, 4),
    ]
    dd.texts = [TextItem("180", 0, 0), TextItem("100", 0, 10), TextItem("6x D8", 0, 20)]

    blueprint = infer_blueprint(dd)
    ids = {item["id"] for item in blueprint["params"]}
    constraint_ids = {item["id"] for item in blueprint["constraints"]}

    assert "hole.x6" in ids and "hole.y6" in ids
    assert "c_h6_inside" in constraint_ids


def test_uploaded_task_exposes_understanding_endpoint():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sample = os.path.join(root, "samples", "plate_normal.pdf")
    task_id = f"T-IR-{uuid.uuid4().hex[:8]}"
    try:
        response = _create_task_from_drawing_file(sample, task_id=task_id, use_vision=False)
        payload = get_understanding(task_id)
        assert response["parse"]["drawing"]["understanding"]["schema"] == "engineering-drawing-ir/v1"
        assert payload["understanding"]["classification"]["family"] == "plate"
    finally:
        _TASKS.pop(task_id, None)


def test_model_and_deterministic_evidence_are_fused():
    dd = DrawingData(source="plate.png", text_backend="pdf")
    dd.rects = [RectItem(0, 0, 120, 80)]
    dd.circles = [CircleItem(15, 15, 3.25), CircleItem(105, 15, 3.25)]
    dd.texts = [TextItem("120", 0, 0), TextItem("80", 0, 10), TextItem("2x Ø6.5", 0, 20)]
    deterministic = understand_drawing(dd)
    model = {
        "classification": {
            "family": "plate",
            "confidence": 0.9,
            "evidence": ["矩形轮廓与两个等径通孔"],
        },
        "document": {"drawing_type": "part", "unit": "mm", "views": []},
        "dimensions": [
            {
                "id": "overall_length",
                "raw": "120",
                "kind": "linear",
                "nominal": 120.0,
                "unit": "mm",
                "confidence": 0.92,
                "applies_to": "outer_profile",
            }
        ],
        "features": [
            {"id": "holes", "kind": "hole", "count": 2, "confidence": 0.85}
        ],
        "technical_notes": [{"text": "去毛刺", "kind": "process", "confidence": 0.8}],
    }

    fused = fuse_understanding(deterministic, model)

    assert fused["fusion"]["model_used"] is True
    assert "family:plate" in fused["fusion"]["agreements"]
    assert any(item.startswith("dimension:") for item in fused["fusion"]["agreements"])
    assert "去毛刺" in fused["technical_notes"]
    assert fused["classification"]["source"] == "fused"


def test_family_conflict_blocks_auto_modeling():
    dd = DrawingData(source="plate.png", text_backend="pdf")
    dd.rects = [RectItem(0, 0, 120, 80)]
    dd.texts = [TextItem("120", 0, 0), TextItem("80", 0, 10)]
    deterministic = understand_drawing(dd)
    model = {
        "classification": {"family": "shaft", "confidence": 0.91, "evidence": ["回转体"]},
        "document": {},
        "dimensions": [],
        "features": [],
        "technical_notes": [],
    }

    fused = fuse_understanding(deterministic, model)

    assert fused["fusion"]["conflicts"][0]["field"] == "family"
    assert fused["automation"]["can_auto_model"] is False
    assert "规则分类与多模态模型分类冲突" in fused["automation"]["blockers"]
