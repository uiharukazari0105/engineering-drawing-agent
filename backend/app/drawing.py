"""真实图纸解析：矢量 PDF 优先，位图走 OpenCV + OCR 兜底。

流程：加载图纸 → 提取文字（PDF 文字层 / OCR）→ 检测轮廓（矩形外框 + 圆形孔）
→ 推断蓝图（尺寸、比例、孔位）→ 交给 parse.parse_blueprint 生成 Spec。

与人机协同设计一致：任何无法自动确定的量都带低置信度并交由用户确认。
"""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

try:  # PyMuPDF（新版本包名 pymupdf，旧名 fitz）
    import pymupdf as fitz
except Exception:  # pragma: no cover
    try:
        import fitz
    except Exception:
        fitz = None

try:  # OpenCV
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

_NUM = re.compile(r"\d+(?:\.\d+)?")
_DIA = re.compile(r"[DØΦφ]")


@dataclass
class TextItem:
    text: str
    x: float
    y: float
    w: float = 0.0
    h: float = 0.0
    confidence: float = 0.9
    page: int = 0


@dataclass
class RectItem:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def w(self) -> float:
        return abs(self.x1 - self.x0)

    @property
    def h(self) -> float:
        return abs(self.y1 - self.y0)

    @property
    def area(self) -> float:
        return self.w * self.h


@dataclass
class CircleItem:
    cx: float
    cy: float
    r: float


@dataclass
class LineItem:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def length(self) -> float:
        return ((self.x2 - self.x1) ** 2 + (self.y2 - self.y1) ** 2) ** 0.5


@dataclass
class ContourItem:
    points: list[tuple[float, float]]
    area: float
    closed: bool = True

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        xs = [point[0] for point in self.points]
        ys = [point[1] for point in self.points]
        return min(xs), min(ys), max(xs), max(ys)


@dataclass
class DrawingData:
    source: str
    page_count: int = 1
    texts: list[TextItem] = field(default_factory=list)
    rects: list[RectItem] = field(default_factory=list)
    circles: list[CircleItem] = field(default_factory=list)
    lines: list[LineItem] = field(default_factory=list)
    contours: list[ContourItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    text_backend: str = "none"
    scale_px_per_mm: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "page_count": self.page_count,
            "text_backend": self.text_backend,
            "scale_px_per_mm": round(self.scale_px_per_mm, 4) if self.scale_px_per_mm else None,
            "texts": [t.text for t in self.texts],
            "rects": [[round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)] for r in self.rects],
            "circles": [[round(c.cx, 1), round(c.cy, 1), round(c.r, 1)] for c in self.circles],
            "lines": [
                [round(line.x1, 1), round(line.y1, 1), round(line.x2, 1), round(line.y2, 1)]
                for line in self.lines
            ],
            "contours": [
                {
                    "points": [[round(x, 1), round(y, 1)] for x, y in contour.points],
                    "area": round(contour.area, 1),
                    "closed": contour.closed,
                }
                for contour in self.contours
            ],
            "notes": self.notes,
        }


# --------------------------------------------------------------------------- #
# 文字提取
# --------------------------------------------------------------------------- #
def _text_from_pdf(path: str, zoom: float) -> list[TextItem]:
    if fitz is None:
        return []
    doc = fitz.open(path)
    items: list[TextItem] = []
    y_offset = 0.0
    for page_index, page in enumerate(doc):
        for x0, y0, x1, y1, word, *_ in page.get_text("words"):
            items.append(TextItem(
                word,
                x0 * zoom,
                y0 * zoom + y_offset,
                (x1 - x0) * zoom,
                (y1 - y0) * zoom,
                0.9,
                page_index,
            ))
        y_offset += page.rect.height * zoom + 40.0
    doc.close()
    return items


def _text_from_raster(img: np.ndarray) -> tuple[list[TextItem], str]:
    """位图文字：pytesseract → 系统 tesseract → 无（交由人工录入）。"""
    try:
        import pytesseract  # type: ignore

        data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
        items: list[TextItem] = []
        for i, txt in enumerate(data["text"]):
            if txt.strip():
                items.append(TextItem(txt.strip(), float(data["left"][i]), float(data["top"][i]),
                                      float(data["width"][i]), float(data["height"][i]),
                                      min(0.95, max(0.3, float(data["conf"][i]) / 100))))
        return items, "pytesseract"
    except Exception:
        pass

    exe = shutil.which("tesseract")
    if exe:
        try:
            import tempfile

            with tempfile.TemporaryDirectory() as tmp:
                p = os.path.join(tmp, "img.png")
                cv2.imwrite(p, img)
                out = os.path.join(tmp, "out")
                subprocess.run([exe, p, out, "--psm", "11"],
                               capture_output=True, timeout=30, check=False)
                items: list[TextItem] = []
                txt_path = out + ".txt"
                if os.path.exists(txt_path):
                    for line in open(txt_path, encoding="utf-8", errors="ignore"):
                        for tok in line.split():
                            items.append(TextItem(tok, 0, 0, 0, 0, 0.6))
                return items, "tesseract-cli"
        except Exception:
            pass

    return [], "manual"


# --------------------------------------------------------------------------- #
# 图形检测
# --------------------------------------------------------------------------- #
def _dedupe(circles: list[CircleItem], min_dist: float = 14.0) -> list[CircleItem]:
    out: list[CircleItem] = []
    for c in sorted(circles, key=lambda c: -c.r):
        if all((c.cx - o.cx) ** 2 + (c.cy - o.cy) ** 2 > min_dist ** 2 for o in out):
            out.append(c)
    return out


def _cluster(circles: list[CircleItem], dist: float = 45.0) -> list[CircleItem]:
    """按邻近度聚类，每类取半径最大的圆作为代表（抑制 Hough 噪声）。"""
    reps: list[CircleItem] = []
    for c in sorted(circles, key=lambda c: -c.r):
        if not any((c.cx - o.cx) ** 2 + (c.cy - o.cy) ** 2 <= dist ** 2 for o in reps):
            reps.append(c)
    return reps


def _detect_shapes(
    img: np.ndarray,
) -> tuple[list[RectItem], list[CircleItem], list[LineItem], list[ContourItem]]:
    if cv2 is None:
        return [], [], [], []
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    blur = cv2.GaussianBlur(gray, (3, 3), 0)

    # Hough is useful for noisy scans, but it is particularly susceptible to
    # the glyphs in title blocks.  Keep its result as a fallback only.  Closed
    # near-circular contours are much more reliable for the clean raster
    # exports produced by the drawing tools (and for screenshots of them).
    hough_circles: list[CircleItem] = []
    hc = cv2.HoughCircles(blur, cv2.HOUGH_GRADIENT, dp=1.2, minDist=25,
                          param1=120, param2=18, minRadius=4, maxRadius=80)
    if hc is not None:
        for x, y, r in np.round(hc[0]).astype(int):
            hough_circles.append(CircleItem(float(x), float(y), float(r)))

    _, th = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    raw_contours, _ = cv2.findContours(th, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    rects: list[RectItem] = []
    contours: list[ContourItem] = []
    contour_circles: list[CircleItem] = []
    for c in raw_contours:
        x, y, w, h = cv2.boundingRect(c)
        if w > 40 and h > 40:
            rects.append(RectItem(float(x), float(y), float(x + w), float(y + h)))
        area = abs(float(cv2.contourArea(c)))
        if area < 25:
            continue
        perimeter = float(cv2.arcLength(c, True))
        epsilon = max(1.0, perimeter * 0.01)
        approx = cv2.approxPolyDP(c, epsilon, True)
        points = [(float(item[0][0]), float(item[0][1])) for item in approx[:64]]
        if len(points) >= 3:
            contours.append(ContourItem(points=points, area=area, closed=True))

        # A circular outline normally produces an outer and an inner contour.
        # Both are intentionally retained here; _dedupe below collapses them
        # to one centre.  The area check rejects letters such as O/0 and short
        # rounded line fragments without depending on OCR being installed.
        if 8 <= w <= 180 and 8 <= h <= 180:
            aspect = max(w, h) / max(1, min(w, h))
            ellipse_area = math.pi * (w / 2.0) * (h / 2.0)
            fill_ratio = area / ellipse_area if ellipse_area else 0.0
            if aspect <= 1.18 and 0.68 <= fill_ratio <= 1.2:
                contour_circles.append(CircleItem(
                    float(x + w / 2.0), float(y + h / 2.0),
                    float((w + h) / 4.0),
                ))

    # If a primary rectangular outline exists, only trust contour circles in
    # that outline.  This avoids treating title-block glyphs as holes.
    primary = max(rects, key=lambda item: item.area) if rects else None
    if primary is not None:
        contour_circles = [
            circle for circle in contour_circles
            if primary.x0 < circle.cx < primary.x1
            and primary.y0 < circle.cy < primary.y1
        ]
    circles = contour_circles or hough_circles

    edges = cv2.Canny(blur, 60, 160)
    detected = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180,
        threshold=45,
        minLineLength=30,
        maxLineGap=8,
    )
    lines: list[LineItem] = []
    if detected is not None:
        for x1, y1, x2, y2 in np.asarray(detected).reshape(-1, 4)[:300]:
            line = LineItem(float(x1), float(y1), float(x2), float(y2))
            if line.length >= 30:
                lines.append(line)
    contours = sorted(contours, key=lambda item: item.area, reverse=True)[:200]
    return rects, _dedupe(circles), lines, contours


# --------------------------------------------------------------------------- #
# 载入
# --------------------------------------------------------------------------- #
def _load_raster(path: str, dpi: int = 150) -> tuple[np.ndarray, float]:
    """返回 (BGR 图像, zoom)。PDF 用 zoom = dpi/72 渲染；位图 zoom = 1。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        if fitz is None:
            raise RuntimeError("解析 PDF 需要 PyMuPDF（pip install pymupdf）")
        doc = fitz.open(path)
        page = doc[0]
        pm = page.get_pixmap(dpi=dpi)
        img = np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width, pm.n)
        img = img[:, :, :3][:, :, ::-1].copy()  # RGB -> BGR
        doc.close()
        return img, dpi / 72.0
    if cv2 is None:
        raise RuntimeError("解析位图需要 OpenCV（pip install opencv-python）")
    img = cv2.imread(path)
    if img is None:
        raise RuntimeError(f"无法读取图像: {path}")
    return img, 1.0


def extract_drawing(path: str, dpi: int = 150) -> DrawingData:
    """提取图纸的文字与图形（统一坐标系）。"""
    img, zoom = _load_raster(path, dpi)
    dd = DrawingData(source=os.path.basename(path))

    if os.path.splitext(path)[1].lower() == ".pdf":
        dd.texts = _text_from_pdf(path, zoom)
        dd.text_backend = "pdf"
        if fitz is not None:
            doc = fitz.open(path)
            dd.page_count = len(doc)
            doc.close()
    else:
        dd.texts, dd.text_backend = _text_from_raster(img)
    if dd.text_backend == "manual":
        dd.notes.append("未检测到 OCR 能力：位图文字需人工录入（人机协同）")

    dd.rects, dd.circles, dd.lines, dd.contours = _detect_shapes(img)
    if not dd.rects:
        dd.notes.append("未检测到零件外轮廓")
    return dd


# --------------------------------------------------------------------------- #
# 推断蓝图
# --------------------------------------------------------------------------- #
def _numbers(texts: list[TextItem]) -> list[tuple[float, str, float]]:
    out: list[tuple[float, str, float]] = []
    for t in texts:
        for m in _NUM.findall(t.text):
            out.append((float(m), t.text, t.confidence))
    return out


def _diameter(texts: list[TextItem]) -> tuple[float | None, float]:
    for t in texts:
        if _DIA.search(t.text):
            nums = _NUM.findall(t.text)
            if nums:
                return float(nums[-1]), t.confidence
    for t in texts:
        for n in _NUM.findall(t.text):
            if "." in n:
                return float(n), t.confidence * 0.7
    return None, 0.0


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _geometry_preview_blueprint(dd: DrawingData) -> dict[str, Any] | None:
    """Build a clearly provisional plate preview when a raster has no OCR.

    A screenshot still carries reliable *relative* geometry: the outer profile
    and the hole centres.  Previously we discarded that geometry completely
    when OCR (and the optional vision model) was unavailable, which made a
    four-hole plate display as a solid/no model.  This path deliberately uses
    a conventional 120-mm reference side only to make the preview renderable;
    every resulting dimensional field is low-confidence and must be confirmed
    before the result is used as an engineering model.
    """
    from .families import plate_family_blueprint

    if not dd.rects:
        return None
    rect = max(dd.rects, key=lambda item: item.area)
    if rect.w <= 0 or rect.h <= 0 or not 1.15 <= rect.w / rect.h <= 4.0:
        return None

    candidates = [
        circle for circle in dd.circles
        if rect.x0 < circle.cx < rect.x1 and rect.y0 < circle.cy < rect.y1
        and 3.0 <= circle.r <= min(rect.w, rect.h) * 0.12
    ]
    if not candidates:
        return None

    # Retain the largest same-diameter family.  This rejects incidental round
    # marks while accepting a 3+ hole pattern even when one circle is missed.
    groups = [
        [
            other for other in candidates
            if abs(other.r - circle.r) <= max(1.5, circle.r * 0.20)
        ]
        for circle in candidates
    ]
    group = max(groups, key=len)
    if not group:
        return None
    group = _cluster(group, dist=max(8.0, _median([circle.r for circle in group])))
    if not group:
        return None

    # Pixel coordinates have no physical unit.  Normalising the long side
    # provides a useful visual model, while the source/confidence make it
    # impossible to confuse the preview with an OCR/vision-backed dimension.
    reference_length = 120.0
    scale = rect.w / reference_length
    if scale <= 0:
        return None
    length = reference_length
    width = round(rect.h / scale, 2)
    diameter = round(2.0 * _median([circle.r for circle in group]) / scale, 2)
    holes = sorted(
        [
            (
                round((circle.cx - rect.x0) / scale, 2),
                round((rect.y1 - circle.cy) / scale, 2),
            )
            for circle in group
        ],
        key=lambda point: (round(point[1], 2), point[0]),
    )
    margin = round(_median([
        min(x, y, length - x, width - y) for x, y in holes
    ]), 2)
    family = plate_family_blueprint(
        length=length,
        width=width,
        thickness=6.0,
        diameter=diameter,
        holes=holes,
        margin=max(diameter / 2.0, margin - 0.5),
        minimum_spacing=max(diameter + 2.0, diameter * 1.5),
    )
    confidence = 0.35
    params = [
        {
            "id": "plate.L", "value": length, "confidence": confidence,
            "status": "inferred", "source": "geometry:scale-normalized-preview",
            "note": "无 OCR/多模态尺寸证据；仅用于比例化预览",
        },
        {
            "id": "plate.W", "value": width, "confidence": confidence,
            "status": "inferred", "source": "geometry:scale-normalized-preview",
            "note": "无 OCR/多模态尺寸证据；仅用于比例化预览",
        },
        {
            "id": "plate.T", "value": 6.0, "confidence": confidence,
            "status": "inferred", "source": "geometry:default-thickness",
            "note": "图中未见侧视图；仅用于预览",
        },
        {
            "id": "hole.d", "value": diameter, "confidence": confidence,
            "status": "inferred", "source": "geometry:scale-normalized-preview",
            "note": "孔径由像素比例估计，需确认",
        },
        {
            "id": "margin", "value": margin, "confidence": confidence,
            "status": "inferred", "source": "geometry:scale-normalized-preview",
            "note": "孔边距由像素比例估计，需确认",
        },
    ]
    for index, (x, y) in enumerate(holes, start=1):
        params.extend([
            {
                "id": f"hole.x{index}", "value": x, "confidence": confidence,
                "status": "inferred", "source": "geometry:hole-center-preview",
                "note": "孔心由图形检测得到，需确认尺寸比例",
            },
            {
                "id": f"hole.y{index}", "value": y, "confidence": confidence,
                "status": "inferred", "source": "geometry:hole-center-preview",
                "note": "孔心由图形检测得到，需确认尺寸比例",
            },
        ])
    return {
        **family,
        "params": params,
        "drawing": dd.to_dict(),
        "preview_only": True,
    }


def _vision_has_usable_plate_dimensions(
    vision: dict[str, Any] | None,
    understanding: dict[str, Any],
) -> bool:
    """Whether multimodal candidates are sufficient to enter plate modelling.

    The deterministic IR intentionally blocks auto modelling when a bitmap has
    no OCR text.  A vision result with a matching plate classification and two
    positive overall dimensions is a valid replacement evidence source, so it
    must not be discarded by that OCR-only gate.
    """
    if not vision:
        return False
    params = vision.get("params") or {}
    try:
        length = float(params["plate.L"]["value"])
        width = float(params["plate.W"]["value"])
    except (KeyError, TypeError, ValueError):
        return False
    classification = (vision.get("understanding") or {}).get("classification") or {}
    model_family = str(classification.get("family") or "generic").lower()
    model_confidence = _num(classification.get("confidence")) or 0.0
    rule_family = str((understanding.get("classification") or {}).get("family") or "generic")
    return (
        length > 0
        and width > 0
        and model_family == "plate"
        and model_confidence >= 0.70
        and rule_family in {"plate", "generic"}
    )


_VISION_PROMPT = """你是资深机械制图工程师。请阅读这张二维机械工程图，完成通用语义理解，并提取可用于参数化建模的候选尺寸。

只输出一个 JSON 对象，不要输出解释、Markdown 或代码围栏。格式：
{
  "document": {
    "drawing_type": "part|assembly|unknown",
    "unit": "mm",
    "view_count": 1,
    "views": [{"id": "front", "kind": "front|top|side|section|detail|unknown", "confidence": 0.8}]
  },
  "classification": {
    "family": "plate|flange|bracket|shaft|generic",
    "confidence": 0.82,
    "evidence": ["矩形主轮廓和四个等径孔"]
  },
  "dimensions": [
    {"id": "overall_length", "raw": "120", "kind": "linear|diameter|radius|angle|thread|tolerance", "value": 120.0, "unit": "mm", "confidence": 0.9, "applies_to": "outer_profile"}
  ],
  "features": [
    {"id": "hole_pattern_1", "kind": "hole|slot|boss|pocket|fillet|chamfer|thread|pattern|profile|unknown", "count": 4, "confidence": 0.82, "evidence": "4x D6.5"}
  ],
  "technical_notes": [
    {"text": "未注公差按 GB/T ...", "kind": "material|tolerance|roughness|heat_treatment|process|other", "confidence": 0.8}
  ],
  "unit": "mm",
  "plate": {
    "L": {"value": 120.0, "confidence": 0.92},
    "W": {"value": 80.0, "confidence": 0.92},
    "T": {"value": 6.0, "confidence": 0.5}
  },
  "fillet_r": {"value": 5.0, "confidence": 0.6},
  "hole": {
    "d": {"value": 6.5, "confidence": 0.85},
    "centers": [
      {"x": 15.0, "y": 15.0, "confidence": 0.8},
      {"x": 105.0, "y": 15.0, "confidence": 0.8}
    ]
  },
  "margin": {"value": 15.0, "confidence": 0.6},
  "notes": ["图中未标注板厚，T 为推测值"]
}

规则：
1. 先按图纸可见内容描述视图、尺寸归属、特征和技术要求，不要假设图纸一定是板件。
2. classification.family 无法确定时必须填 generic，不要硬猜。
3. dimensions 中保留原始标注 raw，并指出尺寸作用对象 applies_to；无法关联时填 unknown。
4. features 只记录图中有证据的候选特征，confidence 必须反映不确定性。
5. plate/hole/margin 字段仅在图纸确实是矩形板件时填写；否则对应 value 使用 null。
6. L / W / T 单位为 mm，分别对应零件长度（X 向）、宽度（Y 向）、厚度。
7. 孔标注若为直径（φ、D、Ø），hole.d 直接填直径数值，不要填半径。
8. 孔中心坐标以零件左下角为原点，x 向右、y 向上，单位 mm；必须列出图中所有可辨识的孔中心，不能只返回一个代表孔。
9. 图纸未标注或看不清的项：value 填 null、confidence 填 0，并在 notes 说明原因。
10. 不要臆测未标注的厚度、圆角与孔位；没有依据就填 null。
11. confidence 是你对该结论的把握（0~1），请如实给出，不要一律填高。
12. dimensions 中已确定总体长宽时，同时写入 plate.L 和 plate.W；已确定孔径时同时写入 hole.d，便于建模器直接使用。
"""


def _num(value: Any) -> float | None:
    """安全转 float；过滤 None / bool / NaN / Inf。"""
    if value is None or isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return f


def _pair(item: Any) -> tuple[float, float] | None:
    """把 {"value":..,"confidence":..} 或裸数字归一为 (值, 置信度)。"""
    if item is None:
        return None
    if isinstance(item, (int, float)) and not isinstance(item, bool):
        v = _num(item)
        return (v, 0.6) if v is not None else None
    if isinstance(item, dict):
        v = _num(item.get("value"))
        if v is None:
            return None
        c = _num(item.get("confidence"))
        return (v, 0.6 if c is None else max(0.0, min(1.0, c)))
    return None


def _normalize_vision(data: dict[str, Any]) -> dict[str, Any]:
    """把模型输出归一为内部结构；不合法项直接丢弃（宁缺毋滥）。"""
    params: dict[str, dict[str, Any]] = {}
    plate = data.get("plate") if isinstance(data.get("plate"), dict) else {}

    for pid, item in (
        ("plate.L", plate.get("L", data.get("plate.L"))),
        ("plate.W", plate.get("W", data.get("plate.W"))),
        ("plate.T", plate.get("T", data.get("plate.T"))),
        ("fillet.r", data.get("fillet_r", data.get("fillet.r"))),
        ("margin", data.get("margin")),
    ):
        pair = _pair(item)
        if pair is not None and pair[0] > 0:
            params[pid] = {"value": round(pair[0], 4), "confidence": round(pair[1], 3)}

    hole = data.get("hole") if isinstance(data.get("hole"), dict) else {}
    hd = _pair(hole.get("d", data.get("hole.d")))
    if hd is not None and hd[0] > 0:
        params["hole.d"] = {"value": round(hd[0], 4), "confidence": round(hd[1], 3)}

    holes: list[dict[str, float]] = []
    for c in (hole.get("centers") or [])[:32]:
        if not isinstance(c, dict):
            continue
        x, y = _num(c.get("x")), _num(c.get("y"))
        if x is None or y is None or x < 0 or y < 0:
            continue
        conf = _num(c.get("confidence"))
        holes.append({
            "x": round(x, 2),
            "y": round(y, 2),
            "confidence": round(0.75 if conf is None else max(0.0, min(1.0, conf)), 3),
        })

    notes = [
        str(n)[:200]
        for n in (data.get("notes") or [])
        if isinstance(n, (str, int, float))
    ][:8]

    classification = data.get("classification") if isinstance(data.get("classification"), dict) else {}
    family = str(classification.get("family") or "generic").lower()
    if family not in {"plate", "flange", "bracket", "shaft", "generic"}:
        family = "generic"
    family_confidence = _num(classification.get("confidence"))
    family_confidence = 0.0 if family_confidence is None else max(0.0, min(1.0, family_confidence))
    family_evidence = [
        str(item)[:240]
        for item in (classification.get("evidence") or [])
        if isinstance(item, (str, int, float))
    ][:12]

    semantic_dimensions: list[dict[str, Any]] = []
    allowed_dimension_kinds = {"linear", "diameter", "radius", "angle", "thread", "tolerance"}
    for index, item in enumerate(data.get("dimensions") or []):
        if not isinstance(item, dict):
            continue
        value = _num(item.get("value", item.get("nominal")))
        if value is None:
            continue
        confidence = _num(item.get("confidence"))
        kind = str(item.get("kind") or "linear").lower()
        semantic_dimensions.append({
            "id": str(item.get("id") or f"model-dim-{index + 1}"),
            "raw": str(item.get("raw") or value)[:120],
            "kind": kind if kind in allowed_dimension_kinds else "linear",
            "nominal": round(value, 4),
            "unit": str(item.get("unit") or ("deg" if kind == "angle" else "mm"))[:16],
            "confidence": round(0.5 if confidence is None else max(0.0, min(1.0, confidence)), 3),
            "applies_to": str(item.get("applies_to") or "unknown")[:120],
            "source": "maas:vision",
        })

    if family == "plate":
        linear_dimensions = [
            item for item in semantic_dimensions if item["kind"] == "linear"
        ]

        def dimension_text(item: dict[str, Any]) -> str:
            return f"{item.get('id', '')} {item.get('applies_to', '')} {item.get('raw', '')}".lower()

        def add_plate_dimension(pid: str, item: dict[str, Any]) -> None:
            if pid in params:
                return
            params[pid] = {
                "value": round(float(item["nominal"]), 4),
                "confidence": round(float(item.get("confidence", 0.5)), 3),
            }

        if "plate.L" not in params:
            length_candidates = [
                item for item in linear_dimensions
                if any(key in dimension_text(item) for key in ("length", "overall", "长", "outer"))
            ] or sorted(
                linear_dimensions,
                key=lambda item: float(item["nominal"]),
                reverse=True,
            )[:1]
            if length_candidates:
                add_plate_dimension("plate.L", length_candidates[0])
        if "plate.W" not in params:
            width_candidates = [
                item for item in linear_dimensions
                if any(key in dimension_text(item) for key in ("width", "宽", "depth"))
            ] or sorted(
                [
                    item for item in linear_dimensions
                    if item.get("nominal") != params.get("plate.L", {}).get("value")
                ],
                key=lambda item: float(item["nominal"]),
                reverse=True,
            )[:1]
            if width_candidates:
                add_plate_dimension("plate.W", width_candidates[0])
        if "hole.d" not in params:
            diameter = next(
                (item for item in semantic_dimensions if item["kind"] == "diameter"),
                None,
            )
            if diameter:
                add_plate_dimension("hole.d", diameter)

    semantic_features: list[dict[str, Any]] = []
    for index, item in enumerate(data.get("features") or []):
        if not isinstance(item, dict):
            continue
        confidence = _num(item.get("confidence"))
        count = _num(item.get("count"))
        semantic_features.append({
            "id": str(item.get("id") or f"model-feature-{index + 1}"),
            "kind": str(item.get("kind") or "unknown")[:64],
            "count": max(1, int(count)) if count is not None else 1,
            "confidence": round(0.5 if confidence is None else max(0.0, min(1.0, confidence)), 3),
            "evidence": str(item.get("evidence") or "")[:240],
            "source": "maas:vision",
        })

    technical_notes: list[dict[str, Any]] = []
    for item in data.get("technical_notes") or []:
        if isinstance(item, str):
            technical_notes.append({"text": item[:300], "kind": "other", "confidence": 0.5})
        elif isinstance(item, dict) and item.get("text"):
            confidence = _num(item.get("confidence"))
            technical_notes.append({
                "text": str(item["text"])[:300],
                "kind": str(item.get("kind") or "other")[:40],
                "confidence": round(0.5 if confidence is None else max(0.0, min(1.0, confidence)), 3),
            })

    document = data.get("document") if isinstance(data.get("document"), dict) else {}
    model_understanding = {
        "classification": {
            "family": family,
            "confidence": round(family_confidence, 3),
            "evidence": family_evidence,
        },
        "document": {
            "drawing_type": str(document.get("drawing_type") or "unknown")[:32],
            "unit": str(document.get("unit") or data.get("unit") or "mm")[:16],
            "view_count": max(0, int(_num(document.get("view_count")) or 0)),
            "views": [item for item in (document.get("views") or []) if isinstance(item, dict)][:12],
        },
        "dimensions": semantic_dimensions,
        "features": semantic_features,
        "technical_notes": technical_notes,
    }

    if not params and not holes and not semantic_dimensions and not semantic_features and not family_confidence:
        return {}
    return {
        "params": params,
        "holes": holes,
        "notes": notes,
        "understanding": model_understanding,
        "raw": data,
    }


# 多模态熔断：连续失败 N 次后暂停调用一段时间，避免演示中因凭据失效/网络挂起
# 导致每次解析都阻塞到超时。
_VISION_GUARD_LOCK = threading.Lock()
_VISION_FAILS = 0
_VISION_COOLDOWN_UNTIL = 0.0
VISION_FAIL_THRESHOLD = 3
VISION_COOLDOWN_S = 60.0


def _vision_guard_blocked() -> bool:
    with _VISION_GUARD_LOCK:
        return time.time() < _VISION_COOLDOWN_UNTIL


def _vision_guard_record(ok: bool) -> None:
    """记录一次多模态调用结果，维护熔断状态。"""
    global _VISION_FAILS, _VISION_COOLDOWN_UNTIL
    with _VISION_GUARD_LOCK:
        if ok:
            _VISION_FAILS = 0
            return
        _VISION_FAILS += 1
        if _VISION_FAILS >= VISION_FAIL_THRESHOLD:
            _VISION_COOLDOWN_UNTIL = time.time() + VISION_COOLDOWN_S
            _VISION_FAILS = 0


def vision_candidates(
    path: str,
    llm_config: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """用 MaaS 多模态模型提取图纸候选尺寸。

    返回值为"候选证据"：调用方必须将其标记为 inferred 并交由确定性内核复核。
    未配置模型、图片编码失败或模型输出不合法时返回 None（不影响主流程）。
    连续失败达到阈值后进入冷却期，期间直接跳过，避免拖慢每次解析。
    """
    from .llm import complete_vision, extract_json, vision_available

    if not vision_available(llm_config):
        return None
    if _vision_guard_blocked():
        return None

    try:
        text = complete_vision(
            path, _VISION_PROMPT,
            system="你是严谨的机械制图专家，只依据图纸可见标注作答，只输出 JSON。",
            runtime=llm_config,
        )
    except Exception:
        _vision_guard_record(False)
        return None

    data = extract_json(text) if text else None
    if not isinstance(data, dict):
        _vision_guard_record(False)
        return None

    norm = _normalize_vision(data)
    if not norm:
        _vision_guard_record(False)
        return None

    _vision_guard_record(True)
    return norm


def infer_blueprint(dd: DrawingData, *, default_thickness: float = 6.0,
                    default_fillet: float = 5.0,
                    vision: dict[str, Any] | None = None) -> dict[str, Any]:
    """由提取结果推断蓝图（与 parse.parse_blueprint 兼容）。

    vision 为多模态模型给出的候选值（见 vision_candidates）。启用时其值以
    ``status="inferred"``、``source="maas:vision"`` 进入 Spec，仍由置信度模型
    与确定性内核复核——**模型只提候选，不参与最终裁决**。
    """
    from .families import plate_family_blueprint

    vparams: dict[str, dict[str, Any]] = (vision or {}).get("params") or {}

    def vget(pid: str) -> tuple[float, float] | None:
        item = vparams.get(pid)
        if not item:
            return None
        try:
            return float(item["value"]), float(item["confidence"])
        except (KeyError, TypeError, ValueError):
            return None

    vL, vW = vget("plate.L"), vget("plate.W")

    if not dd.rects and not (vL and vW):
        raise ValueError("未检测到零件外轮廓，无法推断整体尺寸")

    rect = max(dd.rects, key=lambda r: r.area) if dd.rects else None
    ocr_conf = 0.85 if dd.text_backend == "pdf" else 0.6

    # 整体尺寸：多模态候选优先，其次图纸文字
    if vL and vW:
        (L, conf_L), (W, conf_W) = vL, vW
        src_L = src_W = "maas:vision"
    else:
        nums = _numbers(dd.texts)
        ints = sorted({v for v, _, _ in nums if v >= 10}, reverse=True)
        if len(ints) < 2:
            raise ValueError("未能从图纸中识别出整体尺寸（长/宽），请人工录入")
        L, W = float(ints[0]), float(ints[1])
        conf_L = conf_W = ocr_conf
        src_L = src_W = "drawing:overall"

    vd = vget("hole.d")
    if vd:
        dia, dconf, dsrc = vd[0], vd[1], "maas:vision"
    else:
        dia, dconf = _diameter(dd.texts)
        dsrc = "drawing:hole_callout"
        if dia is None:
            dia, dconf = 6.5, 0.4
            dd.notes.append("未识别孔直径，暂用默认值 φ6.5（待确认）")

    # 比例尺：按外框长宽比与标注 L/W 的匹配度选择基准边（兼容竖版图纸）
    # 仅在"需要由像素换算孔位"时才是必需项；多模态已给出孔位时可跳过。
    scale: float | None = None
    scale_error: str | None = "未检测到零件外轮廓，无法推断整体尺寸"
    if rect is not None and rect.w > 0 and rect.h > 0 and L > 0 and W > 0:
        rw, rh = rect.w, rect.h
        ratio_rect = rw / rh
        ratio_lw = L / W

        if abs(ratio_rect - ratio_lw) <= 0.3 * ratio_lw:
            scale = rw / L                    # 横版：外框宽 = L
        elif abs((1.0 / ratio_rect) - ratio_lw) <= 0.3 * ratio_lw:
            scale = rh / L                    # 竖版：外框高 = L
            dd.notes.append("检测到竖版图纸，比例尺按外框高度换算")
        else:
            scale_error = (
                f"图纸长宽比({ratio_rect:.2f})与标注尺寸比({ratio_lw:.2f})"
                f"不匹配，请人工确认整体尺寸"
            )
        if scale is not None and scale <= 0:
            scale, scale_error = None, "图纸比例无法确定"
    elif L > 0 and W > 0:
        scale_error = "图纸比例无法确定"
    dd.scale_px_per_mm = scale

    holes: list[tuple[float, float]] = []
    hsrc, hconf = "drawing:hole_center", 0.8

    # 孔位：多模态候选优先（已是 mm 坐标，无需比例尺）
    vholes = (vision or {}).get("holes") or []
    for h in vholes[:32]:
        try:
            holes.append((round(float(h["x"]), 2), round(float(h["y"]), 2)))
        except (KeyError, TypeError, ValueError):
            continue
    if holes:
        hsrc = "maas:vision"
        confs = [float(h.get("confidence", 0.75)) for h in vholes[:len(holes)]]
        hconf = max(0.3, min(0.9, sum(confs) / len(confs)))

    if not holes:
        if scale is None or rect is None:
            raise ValueError(scale_error or "图纸比例无法确定")
        expected_r = (dia / 2) * scale if dia else 0.0
        cand = [c for c in dd.circles if rect.x0 < c.cx < rect.x1 and rect.y0 < c.cy < rect.y1]
        if expected_r > 0:
            # 用"期望孔半径"过滤异常圆（过大/过小），抑制 Hough 噪声
            cand = [c for c in cand if 0.6 * expected_r <= c.r <= 1.5 * expected_r]
        cand = _cluster(cand, dist=max(20.0, 1.2 * expected_r))
        cand = sorted(cand, key=lambda c: -c.r)[:64]

        for c in cand:
            x_mm = (c.cx - rect.x0) / scale
            y_mm = (rect.y1 - c.cy) / scale  # 图像 y 向下 -> 模型 y 向上
            holes.append((round(x_mm, 2), round(y_mm, 2)))
        holes = sorted(holes, key=lambda p: (round(p[1]), p[0]))
    if not holes:
        dd.notes.append("未识别到圆形孔；若图纸包含孔，请人工补充或确认特征类型")

    # 边距：多模态候选优先，否则取"每个孔到最近边距离"的中位数（多数孔一致的边距）
    per_min = [min(x, y, L - x, W - y) for x, y in holes]
    vm = vget("margin")
    if vm:
        margin, conf_M, src_M = vm[0], vm[1], "maas:vision"
    else:
        margin = round(_median(per_min), 1) if per_min else 15.0
        conf_M, src_M = 0.7, "rule:median_margin"
    outliers = [i for i, e in enumerate(per_min, start=1) if abs(e - margin) > 2.0]
    if outliers:
        dd.notes.append("孔位边距不一致（疑似标注冲突）：孔 " + ", ".join(f"h{i}" for i in outliers))

    # 板厚 / 圆角：多模态候选优先，否则沿用默认值（明确标注为推断）
    vT, vR = vget("plate.T"), vget("fillet.r")
    if vT:
        T, conf_T, src_T = vT[0], vT[1], "maas:vision"
    else:
        T, conf_T, src_T = default_thickness, 0.6, "no_side_view"
    if vR:
        fillet, conf_R, src_R = vR[0], vR[1], "maas:vision"
    else:
        fillet, conf_R, src_R = default_fillet, 0.6, "no_note"

    def _status_of(src: str) -> str:
        # 模型给出的值一律记为 inferred：它只是候选，需内核/人工复核
        return "inferred" if src == "maas:vision" else "observed"

    params: list[dict[str, Any]] = [
        {"id": "plate.L", "value": L, "confidence": conf_L, "status": _status_of(src_L), "source": src_L},
        {"id": "plate.W", "value": W, "confidence": conf_W, "status": _status_of(src_W), "source": src_W},
        {"id": "plate.T", "value": T, "confidence": conf_T, "status": "inferred", "source": src_T,
         "note": "" if vT else "图纸未提供厚度，暂用默认值"},
        {"id": "fillet.r", "value": fillet, "confidence": conf_R, "status": "inferred", "source": src_R,
         "note": "" if vR else "图纸未标注圆角，暂用默认值"},
        {"id": "hole.d", "value": dia, "confidence": dconf, "status": _status_of(dsrc), "source": dsrc},
        {"id": "margin", "value": margin, "confidence": conf_M, "status": "inferred", "source": src_M,
         "note": "" if vm else "由各孔最近边距离的中位数推断"},
    ]
    for i, (x, y) in enumerate(holes, start=1):
        params.append({"id": f"hole.x{i}", "value": x, "confidence": hconf,
                       "status": _status_of(hsrc), "source": hsrc})
        params.append({"id": f"hole.y{i}", "value": y, "confidence": hconf,
                       "status": _status_of(hsrc), "source": hsrc})

    family = plate_family_blueprint(
        length=L,
        width=W,
        thickness=T,
        diameter=dia,
        holes=holes,
        margin=max(dia / 2, margin - 0.5),
        minimum_spacing=max(dia + 2.0, dia * 1.5),
    )
    features = family["features"]
    constraints = family["constraints"]
    if len(holes) == 4:
        # 保留四孔北极星样例的稀疏依赖图，避免 A1 因全连接孔间距图
        # 把单孔修复误判为高影响操作；多孔图仍使用动态全量约束。
        from .demo import PLATE_BLUEPRINT

        features = [dict(item) for item in PLATE_BLUEPRINT["features"]]
        constraints = [dict(item) for item in PLATE_BLUEPRINT["constraints"]]
        for constraint in constraints:
            if constraint["id"] == "c_diam_eq":
                constraint["target"] = dia
            elif constraint["kind"] == "hole_inside":
                constraint["target"] = max(dia / 2, margin - 0.5)
            elif constraint["kind"] == "spacing_min":
                constraint["target"] = max(dia + 2.0, dia * 1.5)

    return {
        "kind": "plate",
        "params": params,
        "derived": [],
        "features": features,
        "constraints": constraints,
        "overrides": [],
        "drawing": dd.to_dict(),
        "vision": {
            "used": bool(vision),
            "params": (vision or {}).get("params") or {},
            "holes": (vision or {}).get("holes") or [],
        },
    }


def parse_drawing(
    path: str,
    preference: str = "auto",
    dpi: int = 150,
    use_vision: bool | None = None,
    llm_config: dict[str, Any] | None = None,
):
    """解析图纸文件 -> ParseResult。

    use_vision=None 表示自动：配置了 MaaS 多模态即启用；
    未配置模型时走本地 OCR/几何解析，清晰的孔阵列仍会生成待确认预览。
    """
    from .models import AutoMode
    from .llm import llm_available, vision_available
    from .parse import parse_blueprint
    from .understanding import fuse_understanding, generic_blueprint, understand_drawing

    dd = extract_drawing(path, dpi=dpi)
    understanding = understand_drawing(dd)

    vision: dict[str, Any] | None = None
    vision_requested = use_vision is not False
    vision_ready = vision_requested and vision_available(llm_config)
    if use_vision is not False:
        vision = vision_candidates(path, llm_config=llm_config)
        if vision:
            dd.notes.append("已启用 MaaS 多模态解析：模型值标记为 inferred，需确定性内核复核")
            for n in (vision.get("notes") or [])[:4]:
                dd.notes.append(f"多模态提示：{n}")
        elif vision_ready:
            dd.notes.append("视觉模型已配置但本次未返回可用结构；已降级到 OCR 与几何检测")
        else:
            dd.notes.append("未配置可用视觉模型；PNG 使用本地图形检测与可确认预览路径")

    understanding = fuse_understanding(
        understanding,
        (vision or {}).get("understanding") if vision else None,
    )
    if understanding["fusion"]["model_used"]:
        agreements = len(understanding["fusion"]["agreements"])
        conflicts = len(understanding["fusion"]["conflicts"])
        dd.notes.append(f"多模态与确定性证据已融合：一致 {agreements} 项，冲突 {conflicts} 项")

    # A valid multimodal result is evidence, not an unchecked final answer,
    # but it can supply the two overall dimensions that raster OCR lacks.
    # Without this exception the old OCR gate discarded both the model's hole
    # centres and OpenCV's circles, yielding a solid/generic result.
    vision_model = _vision_has_usable_plate_dimensions(vision, understanding)
    auto_model = bool(understanding["automation"]["can_auto_model"]) or vision_model
    if vision_model and not understanding["automation"]["can_auto_model"]:
        understanding["automation"]["can_auto_model"] = True
        understanding["automation"]["requires_confirmation"] = True
        understanding["automation"]["blockers"] = [
            blocker
            for blocker in understanding["automation"]["blockers"]
            if blocker != "缺少足够的整体尺寸证据"
        ]
        dd.notes.append("多模态已提供整体尺寸候选；孔位仍将由图形检测与规则复核")
    if auto_model:
        try:
            bp = infer_blueprint(dd, vision=vision)
            result = parse_blueprint(bp, preference=preference)
        except ValueError as exc:
            understanding["automation"]["can_auto_model"] = False
            understanding["automation"]["requires_confirmation"] = True
            understanding["automation"]["blockers"].append(str(exc))
            result = parse_blueprint(generic_blueprint(understanding), preference=preference)
    else:
        # No textual dimensions is not a reason to erase a clearly detected
        # repeated-hole pattern.  Render a low-confidence, scale-normalised
        # preview and require confirmation instead of returning a solid model.
        preview = _geometry_preview_blueprint(dd)
        if preview is not None:
            result = parse_blueprint(preview, preference=preference)
            dd.notes.append(
                "未获得 OCR/多模态尺寸证据：已生成比例化孔位预览；所有尺寸均需确认后使用"
            )
        else:
            result = parse_blueprint(generic_blueprint(understanding), preference=preference)

    if result.spec.kind == "generic":
        result.overall_mode = AutoMode.A2
        if "family.classification" not in result.pending:
            result.pending.insert(0, "family.classification")
        dd.notes.append("已生成通用工程图 IR；零件族或关键尺寸不足，已停止自动建模")
    result.notes = list(dd.notes)
    result.drawing = dd.to_dict()
    result.drawing["understanding"] = understanding
    result.drawing["llm"] = {
        "vision_requested": vision_requested,
        "vision_available": bool(
            vision_ready or (llm_available(llm_config) and use_vision is not False)
        ),
        "vision_used": bool(vision),
        "model": (
            str((llm_config or {}).get("vision_model") or (llm_config or {}).get("model"))
            if llm_config
            else None
        ),
    }
    if vision:
        result.drawing["vision"] = {
            "params": vision.get("params") or {},
            "holes": vision.get("holes") or [],
            "understanding": vision.get("understanding") or {},
        }
    return result
