"""Regulation padel court geometry in metres.

Coordinate system (see CLAUDE.md): ``x`` 0-10 m across the court, ``y`` 0-20 m along it,
``y = 0`` at the camera end, net at ``y = 10``. Seen from the camera, ``x = 0`` is on the
left.
"""

from __future__ import annotations

from typing import Final, Literal

Point = tuple[float, float]
Segment = tuple[Point, Point]

WIDTH: Final = 10.0
LENGTH: Final = 20.0
NET_Y: Final = 10.0
SERVICE_FROM_NET: Final = 6.95
NEAR_SERVICE_Y: Final = NET_Y - SERVICE_FROM_NET  # 3.05
FAR_SERVICE_Y: Final = NET_Y + SERVICE_FROM_NET  # 16.95
CENTER_X: Final = WIDTH / 2

KeypointName = Literal["FL", "FR", "FSL", "FST", "FSR", "NL", "NR", "NSL", "NST", "NSR", "CL", "CR"]

# Court keypoints that a user (or the automatic detector) can locate on the floor.
KEYPOINTS: Final[dict[KeypointName, Point]] = {
    "FL": (0.0, LENGTH),
    "FR": (WIDTH, LENGTH),
    "FSL": (0.0, FAR_SERVICE_Y),
    "FST": (CENTER_X, FAR_SERVICE_Y),
    "FSR": (WIDTH, FAR_SERVICE_Y),
    "NL": (0.0, NET_Y),
    "NR": (WIDTH, NET_Y),
    "NSL": (0.0, NEAR_SERVICE_Y),
    "NST": (CENTER_X, NEAR_SERVICE_Y),
    "NSR": (WIDTH, NEAR_SERVICE_Y),
    "CL": (0.0, 0.0),
    "CR": (WIDTH, 0.0),
}

# Human-readable labels in Spanish, for prompts shown to the user.
KEYPOINT_LABELS: Final[dict[KeypointName, str]] = {
    "FL": "esquina del fondo lejano, izquierda",
    "FR": "esquina del fondo lejano, derecha",
    "FSL": "línea de saque lejana, izquierda",
    "FST": "línea de saque lejana, centro (T)",
    "FSR": "línea de saque lejana, derecha",
    "NL": "red en el suelo, izquierda",
    "NR": "red en el suelo, derecha",
    "NSL": "línea de saque cercana, izquierda",
    "NST": "línea de saque cercana, centro (T)",
    "NSR": "línea de saque cercana, derecha",
    "CL": "esquina del fondo cercano, izquierda",
    "CR": "esquina del fondo cercano, derecha",
}

# Painted lines plus the court outline (walls meet the floor there) and the net base.
LINES: Final[dict[str, Segment]] = {
    "left": ((0.0, 0.0), (0.0, LENGTH)),
    "right": ((WIDTH, 0.0), (WIDTH, LENGTH)),
    "near_end": ((0.0, 0.0), (WIDTH, 0.0)),
    "far_end": ((0.0, LENGTH), (WIDTH, LENGTH)),
    "near_service": ((0.0, NEAR_SERVICE_Y), (WIDTH, NEAR_SERVICE_Y)),
    "far_service": ((0.0, FAR_SERVICE_Y), (WIDTH, FAR_SERVICE_Y)),
    "center": ((CENTER_X, NEAR_SERVICE_Y), (CENTER_X, FAR_SERVICE_Y)),
    "net": ((0.0, NET_Y), (WIDTH, NET_Y)),
}


def court_outline(margin: float = 0.0) -> list[Point]:
    """Court rectangle corners (counter-clockwise), optionally grown by ``margin`` metres."""
    return [
        (-margin, -margin),
        (WIDTH + margin, -margin),
        (WIDTH + margin, LENGTH + margin),
        (-margin, LENGTH + margin),
    ]
