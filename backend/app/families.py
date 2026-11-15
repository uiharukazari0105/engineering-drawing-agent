"""Structured parameterized part-family blueprints for preset models."""
from __future__ import annotations

import math
from typing import Any


def _param(
    param_id: str,
    value: float,
    source: str,
    confidence: float = 0.95,
) -> dict[str, Any]:
    return {
        "id": param_id,
        "value": value,
        "confidence": confidence,
        "status": "observed",
        "source": source,
    }


def plate_family_blueprint(
    *,
    length: float,
    width: float,
    thickness: float,
    diameter: float,
    holes: list[tuple[float, float]],
    margin: float,
    minimum_spacing: float,
) -> dict[str, Any]:
    params = [
        _param("plate.L", length, "drawing:overall"),
        _param("plate.W", width, "drawing:overall"),
        _param("plate.T", thickness, "drawing:side-view"),
        _param("hole.d", diameter, "drawing:hole-callout"),
    ]
    for index, (x, y) in enumerate(holes, start=1):
        params.extend(
            [
                _param(f"hole.x{index}", x, "drawing:hole-center", 0.85),
                _param(f"hole.y{index}", y, "drawing:hole-center", 0.85),
            ]
        )
    constraints: list[dict[str, Any]] = [
        {"id": "c_L_pos", "kind": "geom_positive", "params": ["plate.L"]},
        {"id": "c_W_pos", "kind": "geom_positive", "params": ["plate.W"]},
        {"id": "c_T_pos", "kind": "geom_positive", "params": ["plate.T"]},
        {
            "id": "c_diam_eq",
            "kind": "equality",
            "params": ["hole.d"],
            "target": diameter,
            "tolerance": 0.01,
        },
    ]
    for index in range(1, len(holes) + 1):
        constraints.append(
            {
                "id": f"c_h{index}_inside",
                "kind": "hole_inside",
                "params": [
                    f"hole.x{index}",
                    f"hole.y{index}",
                    "plate.L",
                    "plate.W",
                ],
                "target": margin,
            }
        )
    for first in range(1, len(holes) + 1):
        for second in range(first + 1, len(holes) + 1):
            constraints.append(
                {
                    "id": f"c_sp_h{first}h{second}",
                    "kind": "spacing_min",
                    "params": [
                        f"hole.x{first}",
                        f"hole.y{first}",
                        f"hole.x{second}",
                        f"hole.y{second}",
                    ],
                    "target": minimum_spacing,
                }
            )
    return {
        "kind": "plate",
        "params": params,
        "derived": [],
        "features": [
            {
                "id": "plate_body",
                "kind": "extrude",
                "params": ["plate.L", "plate.W", "plate.T"],
            },
            *[
                {
                    "id": f"hole_h{index}",
                    "kind": "hole",
                    "params": [f"hole.x{index}", f"hole.y{index}", "hole.d"],
                    "depends_on": ["plate_body"],
                }
                for index in range(1, len(holes) + 1)
            ],
            {
                "id": "hole_pattern",
                "kind": "hole_pattern",
                "params": ["hole.d"],
                "depends_on": [f"hole_h{i}" for i in range(1, len(holes) + 1)],
            },
        ],
        "constraints": constraints,
        "overrides": [],
    }


def flange_blueprint() -> dict[str, Any]:
    outer = 140.0
    bolt_circle = 110.0
    params = [
        _param("flange.outer_d", outer, "drawing:outer-diameter"),
        _param("flange.inner_d", 50.0, "drawing:center-bore"),
        _param("flange.t", 12.0, "drawing:section"),
        _param("hole.d", 10.0, "drawing:bolt-hole"),
    ]
    for index in range(6):
        angle = math.radians(index * 60)
        params.extend(
            [
                _param(
                    f"hole.x{index + 1}",
                    outer / 2 + bolt_circle / 2 * math.cos(angle),
                    "drawing:bolt-pattern",
                    0.85,
                ),
                _param(
                    f"hole.y{index + 1}",
                    outer / 2 + bolt_circle / 2 * math.sin(angle),
                    "drawing:bolt-pattern",
                    0.85,
                ),
            ]
        )
    return {
        "kind": "flange",
        "params": params,
        "derived": [],
        "features": [
            {"id": "flange_body", "kind": "extrude", "params": ["flange.outer_d", "flange.t"]},
            {"id": "center_bore", "kind": "hole", "params": ["flange.inner_d"], "depends_on": ["flange_body"]},
            *[
                {
                    "id": f"hole_h{index}",
                    "kind": "hole",
                    "params": [f"hole.x{index}", f"hole.y{index}", "hole.d"],
                    "depends_on": ["flange_body"],
                }
                for index in range(1, 7)
            ],
        ],
        "constraints": [
            {"id": "c_flange_outer_pos", "kind": "geom_positive", "params": ["flange.outer_d"]},
            {"id": "c_flange_inner_pos", "kind": "geom_positive", "params": ["flange.inner_d"]},
            {"id": "c_flange_t_pos", "kind": "geom_positive", "params": ["flange.t"]},
            {
                "id": "c_flange_bore_ratio",
                "kind": "max_value_ratio",
                "params": ["flange.inner_d", "flange.outer_d"],
                "target": 0.75,
            },
            {
                "id": "c_flange_diam_eq",
                "kind": "equality",
                "params": ["hole.d"],
                "target": 10.0,
                "tolerance": 0.01,
            },
            *[
                {
                    "id": f"c_flange_h{index}_inside",
                    "kind": "hole_inside_circle",
                    "params": [f"hole.x{index}", f"hole.y{index}", "flange.outer_d"],
                    "fixable": False,
                }
                for index in range(1, 7)
            ],
        ],
        "overrides": [],
    }


def bracket_blueprint() -> dict[str, Any]:
    holes = [(20.0, 20.0), (100.0, 20.0), (20.0, 45.0), (100.0, 45.0)]
    params = [
        _param("bracket.length", 120.0, "drawing:overall"),
        _param("bracket.width", 60.0, "drawing:overall"),
        _param("bracket.height", 90.0, "drawing:side-view"),
        _param("bracket.thickness", 8.0, "drawing:section"),
        _param("hole.d", 8.0, "drawing:hole-callout"),
    ]
    for index, (x, y) in enumerate(holes, start=1):
        params.extend(
            [
                _param(f"hole.x{index}", x, "drawing:hole-center", 0.85),
                _param(f"hole.y{index}", y, "drawing:hole-center", 0.85),
            ]
        )
    return {
        "kind": "bracket",
        "params": params,
        "derived": [],
        "features": [
            {"id": "bracket_base", "kind": "extrude", "params": ["bracket.length", "bracket.width", "bracket.thickness"]},
            {"id": "bracket_wall", "kind": "extrude", "params": ["bracket.length", "bracket.height", "bracket.thickness"]},
            *[
                {
                    "id": f"hole_h{index}",
                    "kind": "hole",
                    "params": [f"hole.x{index}", f"hole.y{index}", "hole.d"],
                    "depends_on": ["bracket_base"],
                }
                for index in range(1, 5)
            ],
        ],
        "constraints": [
            {"id": "c_bracket_l_pos", "kind": "geom_positive", "params": ["bracket.length"]},
            {"id": "c_bracket_w_pos", "kind": "geom_positive", "params": ["bracket.width"]},
            {"id": "c_bracket_h_pos", "kind": "geom_positive", "params": ["bracket.height"]},
            {"id": "c_bracket_t_pos", "kind": "geom_positive", "params": ["bracket.thickness"]},
            {
                "id": "c_bracket_diam_eq",
                "kind": "equality",
                "params": ["hole.d"],
                "target": 8.0,
                "tolerance": 0.01,
            },
            *[
                {
                    "id": f"c_h{index}_inside",
                    "kind": "hole_inside",
                    "params": [
                        f"hole.x{index}",
                        f"hole.y{index}",
                        "bracket.length",
                        "bracket.width",
                    ],
                    "target": 12.0,
                }
                for index in range(1, 5)
            ],
        ],
        "overrides": [],
    }


def shaft_blueprint() -> dict[str, Any]:
    return {
        "kind": "shaft",
        "params": [
            _param("shaft.d1", 30.0, "drawing:step-one"),
            _param("shaft.l1", 80.0, "drawing:step-one"),
            _param("shaft.d2", 20.0, "drawing:step-two"),
            _param("shaft.l2", 50.0, "drawing:step-two"),
        ],
        "derived": [],
        "features": [
            {
                "id": "shaft_body",
                "kind": "revolve",
                "params": ["shaft.d1", "shaft.l1", "shaft.d2", "shaft.l2"],
            }
        ],
        "constraints": [
            {"id": "c_shaft_d1_pos", "kind": "geom_positive", "params": ["shaft.d1"]},
            {"id": "c_shaft_l1_pos", "kind": "geom_positive", "params": ["shaft.l1"]},
            {"id": "c_shaft_d2_pos", "kind": "geom_positive", "params": ["shaft.d2"]},
            {"id": "c_shaft_l2_pos", "kind": "geom_positive", "params": ["shaft.l2"]},
        ],
        "overrides": [],
    }
