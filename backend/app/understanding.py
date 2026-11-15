"""通用工程图理解中间层。

该模块不假设零件属于某个固定模板。它把 OCR/矢量文字与二维图元整理为
可审阅的通用 IR，包括尺寸、视图、轮廓、特征候选、技术要求和零件族假设。
零件族置信度不足时，调用方必须停在人工确认阶段，不能强行生成三维模型。
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from types import SimpleNamespace
from typing import Any

_NUMBER = r"[-+]?\d+(?:\.\d+)?"
_COUNT = re.compile(r"(?P<count>\d+)\s*[xX×]\s*")
_THREAD = re.compile(rf"\bM\s*(?P<nominal>{_NUMBER})(?:\s*[xX×]\s*(?P<pitch>{_NUMBER}))?", re.I)
_DIAMETER = re.compile(rf"(?:[ØΦφ⌀]|(?:^|\s)D)\s*(?P<nominal>{_NUMBER})", re.I)
_RADIUS = re.compile(rf"(?:^|\s)R\s*(?P<nominal>{_NUMBER})", re.I)
_ANGLE = re.compile(rf"(?P<nominal>{_NUMBER})\s*(?:°|DEG\b)", re.I)
_SYMMETRIC_TOL = re.compile(
    rf"(?P<nominal>{_NUMBER})\s*(?:±|\+/-)\s*(?P<tolerance>\d+(?:\.\d+)?)"
)
_ASYMMETRIC_TOL = re.compile(
    rf"(?P<nominal>{_NUMBER})\s*\+(?P<upper>\d+(?:\.\d+)?)\s*/\s*-(?P<lower>\d+(?:\.\d+)?)"
)
_ANY_NUMBER = re.compile(_NUMBER)
_NOTE_KEYWORDS = (
    "材料",
    "材质",
    "material",
    "公差",
    "tolerance",
    "粗糙度",
    "ra",
    "热处理",
    "heat treatment",
    "hrc",
    "未注",
    "倒角",
    "去毛刺",
    "表面处理",
)


def _round(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(float(value), digits)


def _dimension_from_text(item: Any, index: int) -> dict[str, Any] | None:
    raw = str(item.text).strip()
    if not raw:
        return None
    normalized = raw.replace("，", ",").replace("＋", "+").replace("－", "-")
    count_match = _COUNT.search(normalized)
    count = int(count_match.group("count")) if count_match else 1
    kind = "linear"
    nominal: float | None = None
    pitch: float | None = None

    match = _THREAD.search(normalized)
    if match:
        kind = "thread"
        nominal = float(match.group("nominal"))
        pitch = float(match.group("pitch")) if match.group("pitch") else None
    else:
        match = _DIAMETER.search(normalized)
        if match:
            kind = "diameter"
            nominal = float(match.group("nominal"))
        else:
            match = _RADIUS.search(normalized)
            if match:
                kind = "radius"
                nominal = float(match.group("nominal"))
            else:
                match = _ANGLE.search(normalized)
                if match:
                    kind = "angle"
                    nominal = float(match.group("nominal"))

    tolerance_upper: float | None = None
    tolerance_lower: float | None = None
    tolerance_match = _SYMMETRIC_TOL.search(normalized)
    if tolerance_match:
        nominal = float(tolerance_match.group("nominal"))
        tolerance_upper = float(tolerance_match.group("tolerance"))
        tolerance_lower = -tolerance_upper
    else:
        tolerance_match = _ASYMMETRIC_TOL.search(normalized)
        if tolerance_match:
            nominal = float(tolerance_match.group("nominal"))
            tolerance_upper = float(tolerance_match.group("upper"))
            tolerance_lower = -float(tolerance_match.group("lower"))

    if nominal is None:
        numbers = _ANY_NUMBER.findall(normalized)
        if len(numbers) != 1:
            return None
        nominal = float(numbers[0])

    if not math.isfinite(nominal) or abs(nominal) > 1_000_000:
        return None
    confidence = max(0.0, min(1.0, float(getattr(item, "confidence", 0.5))))
    if kind == "linear" and not any(symbol in normalized for symbol in ("±", "+/-", "mm", "MM")):
        confidence *= 0.78
    return {
        "id": f"dim-{index:03d}",
        "raw": raw,
        "kind": kind,
        "nominal": _round(nominal),
        "unit": "deg" if kind == "angle" else "mm",
        "count": count,
        "pitch": _round(pitch),
        "tolerance_upper": _round(tolerance_upper),
        "tolerance_lower": _round(tolerance_lower),
        "confidence": round(confidence, 3),
        "source": "drawing:text",
        "location": {
            "x": _round(float(getattr(item, "x", 0.0)), 2),
            "y": _round(float(getattr(item, "y", 0.0)), 2),
            "w": _round(float(getattr(item, "w", 0.0)), 2),
            "h": _round(float(getattr(item, "h", 0.0)), 2),
            "page": int(getattr(item, "page", 0)),
        },
    }


def parse_dimensions(texts: list[Any]) -> list[dict[str, Any]]:
    """Extract normalized dimensions without assigning them to a part template."""
    ordered = sorted(
        texts,
        key=lambda item: (
            int(getattr(item, "page", 0)),
            round(float(getattr(item, "y", 0.0)) / 8.0),
            float(getattr(item, "x", 0.0)),
        ),
    )
    merged: list[Any] = []
    index = 0
    count_only = re.compile(r"^\s*\d+\s*[xX×]\s*$")
    while index < len(ordered):
        current = ordered[index]
        if count_only.match(str(current.text)) and index + 1 < len(ordered):
            following = ordered[index + 1]
            same_page = int(getattr(current, "page", 0)) == int(getattr(following, "page", 0))
            same_line = abs(float(getattr(current, "y", 0.0)) - float(getattr(following, "y", 0.0))) <= max(
                12.0,
                float(getattr(current, "h", 0.0)),
                float(getattr(following, "h", 0.0)),
            )
            gap = float(getattr(following, "x", 0.0)) - (
                float(getattr(current, "x", 0.0)) + float(getattr(current, "w", 0.0))
            )
            if same_page and same_line and -4.0 <= gap <= 120.0:
                merged.append(
                    SimpleNamespace(
                        text=f"{current.text} {following.text}",
                        x=float(getattr(current, "x", 0.0)),
                        y=float(getattr(current, "y", 0.0)),
                        w=max(0.0, float(getattr(following, "x", 0.0)) + float(getattr(following, "w", 0.0)) - float(getattr(current, "x", 0.0))),
                        h=max(float(getattr(current, "h", 0.0)), float(getattr(following, "h", 0.0))),
                        confidence=min(float(getattr(current, "confidence", 0.5)), float(getattr(following, "confidence", 0.5))),
                        page=int(getattr(current, "page", 0)),
                    )
                )
                index += 2
                continue
        merged.append(current)
        index += 1

    dimensions: list[dict[str, Any]] = []
    seen: set[tuple[str, float, int, int]] = set()
    for item in merged:
        parsed = _dimension_from_text(item, len(dimensions) + 1)
        if parsed is None:
            continue
        location = parsed["location"]
        key = (
            parsed["raw"].lower(),
            float(parsed["nominal"]),
            round(float(location["x"] or 0)),
            round(float(location["y"] or 0)),
        )
        if key in seen:
            continue
        seen.add(key)
        dimensions.append(parsed)
    return dimensions


def _drawing_bounds(dd: Any) -> list[float] | None:
    boxes: list[tuple[float, float, float, float]] = []
    boxes.extend((rect.x0, rect.y0, rect.x1, rect.y1) for rect in dd.rects)
    boxes.extend(
        (circle.cx - circle.r, circle.cy - circle.r, circle.cx + circle.r, circle.cy + circle.r)
        for circle in dd.circles
    )
    boxes.extend((line.x1, line.y1, line.x2, line.y2) for line in getattr(dd, "lines", []))
    if not boxes:
        return None
    return [
        round(min(min(box[0], box[2]) for box in boxes), 2),
        round(min(min(box[1], box[3]) for box in boxes), 2),
        round(max(max(box[0], box[2]) for box in boxes), 2),
        round(max(max(box[1], box[3]) for box in boxes), 2),
    ]


def _view_regions(dd: Any) -> list[dict[str, Any]]:
    rects = sorted(dd.rects, key=lambda item: item.area, reverse=True)
    candidates: list[Any] = []
    maximum_area = rects[0].area if rects else 0.0
    for rect in rects:
        if rect.w < 40 or rect.h < 40:
            continue
        if maximum_area and rect.area < maximum_area * 0.08:
            continue
        duplicate = any(
            abs(rect.x0 - old.x0) < 5
            and abs(rect.y0 - old.y0) < 5
            and abs(rect.x1 - old.x1) < 5
            and abs(rect.y1 - old.y1) < 5
            for old in candidates
        )
        if not duplicate:
            candidates.append(rect)
        if len(candidates) >= 6:
            break
    if not candidates:
        bounds = _drawing_bounds(dd)
        return [] if bounds is None else [{"id": "view-01", "kind": "unknown", "bbox": bounds}]

    views: list[dict[str, Any]] = []
    for index, rect in enumerate(candidates, start=1):
        circle_count = sum(
            1
            for circle in dd.circles
            if rect.x0 <= circle.cx <= rect.x1 and rect.y0 <= circle.cy <= rect.y1
        )
        views.append(
            {
                "id": f"view-{index:02d}",
                "kind": "primary" if index == 1 else "projected",
                "bbox": [round(rect.x0, 2), round(rect.y0, 2), round(rect.x1, 2), round(rect.y1, 2)],
                "circle_count": circle_count,
                "confidence": 0.78 if index == 1 else 0.62,
            }
        )
    return views


def _structural_circles(dd: Any, dimensions: list[dict[str, Any]]) -> list[Any]:
    circles = list(dd.circles)
    if not circles:
        return []
    rect = max(dd.rects, key=lambda item: item.area) if dd.rects else None
    if rect is not None:
        circles = [
            circle
            for circle in circles
            if rect.x0 < circle.cx < rect.x1 and rect.y0 < circle.cy < rect.y1
        ]
    diameters = [
        float(item["nominal"])
        for item in dimensions
        if item["kind"] in {"diameter", "thread"} and float(item["nominal"]) > 0
    ]
    declared_counts = [
        int(item.get("count", 1))
        for item in dimensions
        if item["kind"] in {"diameter", "thread"} and int(item.get("count", 1)) > 1
    ]
    linear = sorted(
        [float(item["nominal"]) for item in dimensions if item["kind"] == "linear" and float(item["nominal"]) > 0],
        reverse=True,
    )
    if rect is not None and diameters and linear:
        scale = max(rect.w, rect.h) / linear[0]
        expected = min(diameters) / 2 * scale
        filtered = [circle for circle in circles if 0.72 * expected <= circle.r <= 1.35 * expected]
        if filtered:
            if declared_counts:
                filtered = sorted(filtered, key=lambda circle: abs(circle.r - expected))[: max(declared_counts)]
            return filtered
    groups: dict[int, list[Any]] = defaultdict(list)
    for circle in circles:
        groups[max(1, round(circle.r / 3.0))].append(circle)
    dominant = max(groups.values(), key=len, default=[])
    return dominant if len(dominant) >= 2 else circles[:32]


def _feature_candidates(dd: Any, dimensions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = []
    rects = sorted(dd.rects, key=lambda item: item.area, reverse=True)
    for index, rect in enumerate(rects[:8], start=1):
        features.append(
            {
                "id": f"profile-{index:02d}",
                "kind": "rectangular_profile",
                "bbox": [round(rect.x0, 2), round(rect.y0, 2), round(rect.x1, 2), round(rect.y1, 2)],
                "confidence": 0.72 if index == 1 else 0.55,
                "source": "drawing:contour",
            }
        )
    structural_circles = _structural_circles(dd, dimensions)
    for index, circle in enumerate(sorted(structural_circles, key=lambda item: -item.r), start=1):
        features.append(
            {
                "id": f"circle-{index:02d}",
                "kind": "circular_feature",
                "center": [round(circle.cx, 2), round(circle.cy, 2)],
                "radius_px": round(circle.r, 2),
                "confidence": 0.72,
                "source": "drawing:hough-circle",
            }
        )

    radius_groups = [
        [
            other
            for other in structural_circles
            if abs(other.r - circle.r) <= max(2.0, max(other.r, circle.r) * 0.16)
        ]
        for circle in structural_circles
    ]
    repeated = max(radius_groups, key=len, default=[])
    if len(repeated) >= 2:
        features.append(
            {
                "id": "pattern-01",
                "kind": "repeated_circular_pattern",
                "members": len(repeated),
                "mean_radius_px": round(sum(item.r for item in repeated) / len(repeated), 2),
                "confidence": min(0.92, 0.62 + len(repeated) * 0.04),
                "source": "rule:similar-radius",
            }
        )

    slot_index = 1
    for contour in getattr(dd, "contours", []):
        x0, y0, x1, y1 = contour.bbox
        width, height = x1 - x0, y1 - y0
        if min(width, height) <= 3:
            continue
        aspect = max(width, height) / min(width, height)
        if 2.0 <= aspect <= 12.0 and len(contour.points) >= 5:
            features.append(
                {
                    "id": f"slot-{slot_index:02d}",
                    "kind": "slot_candidate",
                    "bbox": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                    "confidence": 0.56,
                    "source": "drawing:contour-aspect",
                }
            )
            slot_index += 1
            if slot_index > 12:
                break
    return features


def _family_candidates(dd: Any, dimensions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    rect_count = len(dd.rects)
    circles = sorted(_structural_circles(dd, dimensions), key=lambda item: -item.r)
    raw_circles = sorted(dd.circles, key=lambda item: -item.r)
    diameter_count = sum(item["kind"] in {"diameter", "thread"} for item in dimensions)

    flange_confidence = 0.0
    if len(raw_circles) >= 3:
        first, second = raw_circles[0], raw_circles[1]
        center_distance = math.hypot(first.cx - second.cx, first.cy - second.cy)
        if center_distance <= max(6.0, min(first.r, second.r) * 0.15):
            flange_confidence = min(0.94, 0.72 + min(0.18, (len(raw_circles) - 2) * 0.03))
    if flange_confidence:
        candidates.append(
            {
                "family": "flange",
                "confidence": round(flange_confidence, 3),
                "evidence": ["检测到同心圆轮廓", f"检测到 {len(raw_circles)} 个圆形图元"],
            }
        )

    plate_confidence = 0.0
    if rect_count:
        plate_confidence = 0.58 + min(0.28, len(circles) * 0.045)
        candidates.append(
            {
                "family": "plate",
                "confidence": round(min(0.9, plate_confidence), 3),
                "evidence": ["检测到矩形主轮廓", f"检测到 {len(circles)} 个圆形特征"],
            }
        )

    shaft_confidence = 0.0
    if diameter_count >= 2 and rect_count and len(circles) <= 2:
        shaft_confidence = min(0.86, 0.58 + diameter_count * 0.08)
        candidates.append(
            {
                "family": "shaft",
                "confidence": round(shaft_confidence, 3),
                "evidence": [f"检测到 {diameter_count} 项直径或螺纹尺寸", "轮廓具有回转件候选特征"],
            }
        )

    raw_text = " ".join(str(item.text).lower() for item in dd.texts)
    if any(keyword in raw_text for keyword in ("支架", "bracket", "l型", "l 型")):
        candidates.append(
            {
                "family": "bracket",
                "confidence": 0.78,
                "evidence": ["技术文本包含支架类别信息"],
            }
        )

    if not candidates:
        candidates.append(
            {
                "family": "generic",
                "confidence": 0.35,
                "evidence": ["未找到足够证据映射到现有零件族"],
            }
        )
    return sorted(candidates, key=lambda item: item["confidence"], reverse=True)


def understand_drawing(dd: Any) -> dict[str, Any]:
    """Build the generic, evidence-bearing engineering drawing IR."""
    dimensions = parse_dimensions(dd.texts)
    features = _feature_candidates(dd, dimensions)
    families = _family_candidates(dd, dimensions)
    structural_circles = _structural_circles(dd, dimensions)
    technical_notes = [
        str(item.text).strip()
        for item in dd.texts
        if any(keyword in str(item.text).lower() for keyword in _NOTE_KEYWORDS)
    ]
    views = _view_regions(dd)
    top = families[0]
    primitive_count = len(dd.rects) + len(dd.circles) + len(getattr(dd, "lines", []))
    geometry_score = min(1.0, primitive_count / 12.0)
    dimension_score = min(1.0, len(dimensions) / 6.0)
    text_score = 0.85 if dd.text_backend == "pdf" else 0.62 if dd.texts else 0.25
    overall = round(0.45 * geometry_score + 0.35 * dimension_score + 0.20 * text_score, 3)
    can_auto_model = top["family"] == "plate" and top["confidence"] >= 0.58 and len(dimensions) >= 2
    blockers: list[str] = []
    if top["family"] == "generic":
        blockers.append("无法可靠判定零件族")
    elif top["family"] != "plate":
        blockers.append(f"{top['family']} 已完成理解，但当前自动映射器尚未从任意图纸生成该族参数")
    if len(dimensions) < 2:
        blockers.append("缺少足够的整体尺寸证据")
    if overall < 0.55:
        blockers.append("图纸理解置信度不足")

    return {
        "schema": "engineering-drawing-ir/v1",
        "source": dd.source,
        "text_backend": dd.text_backend,
        "summary": {
            "page_count": int(getattr(dd, "page_count", 1)),
            "view_count": len(views),
            "dimension_count": len(dimensions),
            "feature_count": len(features),
            "line_count": len(getattr(dd, "lines", [])),
            "circle_count": len(structural_circles),
            "raw_circle_count": len(dd.circles),
            "contour_count": len(getattr(dd, "contours", [])),
            "overall_confidence": overall,
        },
        "bounds": _drawing_bounds(dd),
        "views": views,
        "dimensions": dimensions,
        "features": features,
        "technical_notes": list(dict.fromkeys(technical_notes))[:30],
        "family_candidates": families,
        "classification": {
            "family": top["family"],
            "confidence": top["confidence"],
            "evidence": top["evidence"],
        },
        "automation": {
            "can_auto_model": can_auto_model and overall >= 0.45,
            "blockers": list(dict.fromkeys(blockers)),
            "requires_confirmation": not (can_auto_model and overall >= 0.45),
        },
    }


def _dimension_match(rule_item: dict[str, Any], model_item: dict[str, Any]) -> bool:
    if rule_item.get("kind") != model_item.get("kind"):
        return False
    left = float(rule_item.get("nominal", 0.0))
    right = float(model_item.get("nominal", 0.0))
    tolerance = max(0.05, abs(left) * 0.005, abs(right) * 0.005)
    return abs(left - right) <= tolerance


def fuse_understanding(
    deterministic: dict[str, Any],
    model: dict[str, Any] | None,
) -> dict[str, Any]:
    """Fuse CV/OCR rules with model semantics while preserving provenance.

    The model may enrich view semantics, feature names, dimension ownership and
    technical notes. It cannot silently override deterministic evidence. Any
    disagreement is recorded in ``fusion.conflicts`` and blocks auto-modeling
    when it affects the selected family.
    """
    fused = {
        **deterministic,
        "dimensions": [dict(item) for item in deterministic.get("dimensions", [])],
        "features": [dict(item) for item in deterministic.get("features", [])],
        "technical_notes": list(deterministic.get("technical_notes", [])),
        "family_candidates": [dict(item) for item in deterministic.get("family_candidates", [])],
        "automation": {
            **deterministic.get("automation", {}),
            "blockers": list(deterministic.get("automation", {}).get("blockers", [])),
        },
    }
    fusion = {
        "strategy": "deterministic-gated-evidence-fusion/v1",
        "model_used": bool(model),
        "agreements": [],
        "conflicts": [],
        "model_only": [],
        "deterministic_only": [],
    }
    if not model:
        fusion["deterministic_only"] = [
            item["id"] for item in fused["dimensions"]
        ]
        fused["fusion"] = fusion
        return fused

    rule_classification = deterministic.get("classification") or {}
    model_classification = model.get("classification") or {}
    rule_family = str(rule_classification.get("family") or "generic")
    model_family = str(model_classification.get("family") or "generic")
    rule_confidence = float(rule_classification.get("confidence") or 0.0)
    model_confidence = float(model_classification.get("confidence") or 0.0)

    if rule_family == model_family and rule_family != "generic":
        family_confidence = min(0.99, 0.65 * rule_confidence + 0.35 * model_confidence + 0.08)
        evidence = list(rule_classification.get("evidence") or [])
        evidence.extend(f"模型证据：{item}" for item in model_classification.get("evidence") or [])
        fused["classification"] = {
            "family": rule_family,
            "confidence": round(family_confidence, 3),
            "evidence": list(dict.fromkeys(evidence)),
            "source": "fused",
        }
        fusion["agreements"].append(f"family:{rule_family}")
    elif rule_family == "generic" and model_family != "generic" and model_confidence >= 0.85:
        fused["classification"] = {
            "family": model_family,
            "confidence": round(model_confidence * 0.72, 3),
            "evidence": [f"模型高置信候选：{item}" for item in model_classification.get("evidence") or []],
            "source": "model-provisional",
        }
        fusion["model_only"].append(f"family:{model_family}")
    elif model_family != "generic" and rule_family != model_family:
        fusion["conflicts"].append({
            "field": "family",
            "deterministic": {"value": rule_family, "confidence": rule_confidence},
            "model": {"value": model_family, "confidence": model_confidence},
        })

    rule_dimensions = fused["dimensions"]
    matched_model_ids: set[str] = set()
    for rule_item in rule_dimensions:
        matches = [item for item in model.get("dimensions", []) if _dimension_match(rule_item, item)]
        if matches:
            best = max(matches, key=lambda item: float(item.get("confidence", 0.0)))
            matched_model_ids.add(str(best.get("id")))
            rule_item["evidence_sources"] = ["deterministic", "maas:vision"]
            rule_item["model_applies_to"] = best.get("applies_to", "unknown")
            rule_item["confidence"] = round(
                min(0.99, 0.7 * float(rule_item.get("confidence", 0.0)) + 0.3 * float(best.get("confidence", 0.0)) + 0.05),
                3,
            )
            fusion["agreements"].append(f"dimension:{rule_item['id']}")
        else:
            rule_item["evidence_sources"] = ["deterministic"]
            fusion["deterministic_only"].append(f"dimension:{rule_item['id']}")

    for item in model.get("dimensions", []):
        if str(item.get("id")) in matched_model_ids:
            continue
        model_item = {
            **item,
            "id": f"model::{item.get('id', len(rule_dimensions) + 1)}",
            "status": "inferred",
            "evidence_sources": ["maas:vision"],
        }
        rule_dimensions.append(model_item)
        fusion["model_only"].append(f"dimension:{model_item['id']}")

    existing_feature_signatures = {
        (str(item.get("kind")), int(item.get("count", item.get("members", 1))))
        for item in fused["features"]
    }
    for item in model.get("features", []):
        signature = (str(item.get("kind")), int(item.get("count", 1)))
        if signature in existing_feature_signatures:
            fusion["agreements"].append(f"feature:{item.get('id')}")
            continue
        fused["features"].append({
            **item,
            "id": f"model::{item.get('id', len(fused['features']) + 1)}",
            "status": "inferred",
        })
        fusion["model_only"].append(f"feature:{item.get('id')}")

    for note in model.get("technical_notes", []):
        text = str(note.get("text") or "").strip()
        if text and text not in fused["technical_notes"]:
            fused["technical_notes"].append(text)
            fusion["model_only"].append(f"technical_note:{len(fused['technical_notes'])}")

    document = model.get("document") or {}
    fused["model_semantics"] = {
        "drawing_type": document.get("drawing_type", "unknown"),
        "unit": document.get("unit", "mm"),
        "views": document.get("views", []),
    }
    fused["summary"]["dimension_count"] = len(fused["dimensions"])
    fused["summary"]["feature_count"] = len(fused["features"])

    selected_family = fused.get("classification", {}).get("family", "generic")
    family_conflict = any(item.get("field") == "family" for item in fusion["conflicts"])
    sufficient_plate_params = selected_family == "plate" and len(model.get("dimensions", [])) >= 2
    deterministic_auto = bool(deterministic.get("automation", {}).get("can_auto_model"))
    fused["automation"]["can_auto_model"] = bool(
        not family_conflict and (deterministic_auto or sufficient_plate_params)
    )
    fused["automation"]["requires_confirmation"] = not fused["automation"]["can_auto_model"]
    if family_conflict:
        fused["automation"]["blockers"].append("规则分类与多模态模型分类冲突")
    fused["automation"]["blockers"] = list(dict.fromkeys(fused["automation"]["blockers"]))
    fused["fusion"] = fusion
    return fused


def generic_blueprint(understanding: dict[str, Any]) -> dict[str, Any]:
    """Convert understood dimensions to a non-buildable, reviewable Spec."""
    params: list[dict[str, Any]] = []
    for dimension in understanding.get("dimensions", []):
        nominal = dimension.get("nominal")
        if not isinstance(nominal, (int, float)):
            continue
        params.append(
            {
                "id": f"generic.{dimension['id']}",
                "value": float(nominal),
                "confidence": float(dimension.get("confidence", 0.5)),
                "status": "observed",
                "source": "drawing:text",
                "note": str(dimension.get("raw", "")),
            }
        )
    return {
        "kind": "generic",
        "params": params,
        "derived": [],
        "features": [],
        "constraints": [],
        "overrides": [],
        "understanding": understanding,
    }
