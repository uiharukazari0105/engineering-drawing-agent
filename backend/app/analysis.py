"""Explicit analysis scopes for every supported structured part family."""
from __future__ import annotations

from typing import Any

_COMMON = {
    "constraint_sources": ["图纸尺寸", "用户确认参数", "结构化零件族规则"],
    "deterministic_checks": [
        "正尺寸",
        "模型实体合法性",
        "单一连续实体",
        "图纸 Spec 与重建模型一致性",
    ],
    "assumptions": ["单位 mm", "单视图零件图", "非装配体", "结构化参数输入"],
    "limitations": [
        "未识别特征不会自动判定为模型错误",
        "自由曲面、螺纹孔、沉孔、公差链和复杂装配暂不支持",
        "仅对当前零件族规则包声明的特征执行确定性审查",
    ],
}

_SCOPES: dict[str, dict[str, Any]] = {
    "generic": {
        "rule_pack": "generic_ir_v1",
        "domain": "通用二维工程图理解",
        "supported_features": [
            "多视图区域候选",
            "直线、圆、矩形与闭合轮廓",
            "线性、直径、半径、角度、螺纹与公差尺寸",
            "重复圆特征与槽候选",
            "材料、公差、粗糙度和工艺文本",
        ],
        "constraint_sources": ["图纸文字", "二维图元", "规则分类证据", "用户确认"],
        "deterministic_checks": [
            "文件与图元可读性",
            "尺寸格式归一化",
            "特征候选证据完整性",
            "零件族分类置信度门控",
        ],
        "assumptions": ["二维机械工程图", "尺寸默认以 mm 解释", "模型候选必须经人工或规则包确认"],
        "limitations": [
            "通用理解结果不等同于可制造三维模型",
            "无法可靠分类或缺少关键尺寸时停止自动建模",
            "任意自由曲面、复杂剖视关系和完整 GD&T 语义仍需专用解析器",
        ],
    },
    "plate": {
        "rule_pack": "plate_v1",
        "domain": "矩形机械安装板",
        "supported_features": ["矩形拉伸板", "通孔", "孔阵列", "恒定半径圆角"],
        "constraint_sources": _COMMON["constraint_sources"],
        "deterministic_checks": [
            *(_COMMON["deterministic_checks"]),
            "孔径一致",
            "孔完整位于板内",
            "最小孔间距",
            "圆角上限",
        ],
        "assumptions": [*_COMMON["assumptions"], "孔为通孔"],
        "limitations": [
            *_COMMON["limitations"],
            "板厚或圆角未标注时只能作为低置信推断并等待确认",
        ],
    },
    "flange": {
        "rule_pack": "flange_v1",
        "domain": "圆形螺栓法兰",
        "supported_features": ["圆形拉伸盘", "中心通孔", "均布螺栓孔"],
        "constraint_sources": _COMMON["constraint_sources"],
        "deterministic_checks": [
            *(_COMMON["deterministic_checks"]),
            "螺栓孔径一致",
            "中心孔与外形比例",
            "螺栓孔位于内外轮廓之间",
        ],
        "assumptions": [*_COMMON["assumptions"], "螺栓孔为轴向通孔", "孔心沿同一分度圆"],
        "limitations": [
            *_COMMON["limitations"],
            "不支持密封槽、圆角、倒角和螺栓预紧校核",
        ],
    },
    "bracket": {
        "rule_pack": "bracket_v1",
        "domain": "L 型机械支架",
        "supported_features": ["L 型双拉伸体", "底板安装孔"],
        "constraint_sources": _COMMON["constraint_sources"],
        "deterministic_checks": [
            *(_COMMON["deterministic_checks"]),
            "底板孔径一致",
            "安装孔完整位于底板内",
        ],
        "assumptions": [*_COMMON["assumptions"], "立墙沿底板全宽布置", "安装孔为通孔"],
        "limitations": [
            *_COMMON["limitations"],
            "不支持加强筋、折弯半径、焊接变形和立墙孔",
        ],
    },
    "shaft": {
        "rule_pack": "shaft_v1",
        "domain": "双段回转阶梯轴",
        "supported_features": ["两段同轴圆柱", "分段直径与长度", "同轴贯穿孔"],
        "constraint_sources": _COMMON["constraint_sources"],
        "deterministic_checks": [
            *(_COMMON["deterministic_checks"]),
            "分段直径与长度为正",
            "同轴孔直径与最小壁厚",
            "回转体体积一致性",
        ],
        "assumptions": [*_COMMON["assumptions"], "两段轴线重合", "同轴孔沿整轴贯穿"],
        "limitations": [
            *_COMMON["limitations"],
            "不支持键槽、退刀槽、倒角、横向孔和复杂公差链",
        ],
    },
    "construction": {
        "rule_pack": "construction_v1",
        "domain": "空白参数化实体",
        "supported_features": [
            "长方体",
            "圆柱",
            "球体",
            "圆锥",
            "矩形放样",
            "回转环",
            "多轴贯穿孔",
            "沉孔",
            "圆角与倒角",
            "抽壳",
            "线性与圆周孔阵列",
            "拉伸、圆形放样和回转凸台",
        ],
        "constraint_sources": _COMMON["constraint_sources"],
        "deterministic_checks": [
            *(_COMMON["deterministic_checks"]),
            "基础体存在性",
            "特征参数范围",
            "布尔运算后实体合法性",
            "内核体积与模型摘要一致性",
        ],
        "assumptions": [*_COMMON["assumptions"], "基础特征先于修饰特征"],
        "limitations": [
            *_COMMON["limitations"],
            "暂不支持任意草图曲线、自由曲面、装配约束和完整面级推拉历史",
        ],
    },
}


def analysis_scope(kind: str | None) -> dict[str, Any]:
    """Return an isolated scope payload for the requested part family."""
    scope = _SCOPES.get(kind or "generic", _SCOPES["generic"])
    return {
        key: list(value) if isinstance(value, list) else value
        for key, value in scope.items()
    }


ANALYSIS_SCOPE = analysis_scope("plate")
