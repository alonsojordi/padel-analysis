"""OpenCV window to mark court points by hand (fallback when automatic calibration fails).

Not covered by automated tests (needs a screen); the geometry it feeds is.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt

from padel.court.geometry import KEYPOINT_LABELS, KeypointName, Point

Image = npt.NDArray[Any]
WINDOW = "padel - calibrar pista"
ORDER: tuple[KeypointName, ...] = (
    "NST", "NL", "NR", "FL", "FR", "FST", "FSL", "FSR", "NSL", "NSR", "CL", "CR",
)  # fmt: skip
HELP = (
    "Clic: marcar | Intro: aceptar propuesta | S: no se ve | U: deshacer"
    " | F: terminar | Esc: cancelar"
)


def _ascii(text: str) -> str:
    """OpenCV's Hershey fonts have no accents."""
    table = str.maketrans("áéíóúñÁÉÍÓÚÑ", "aeiounAEIOUN")
    return text.translate(table)


SEMI_ORDER: tuple[KeypointName, ...] = ("NL", "NR", "FL", "FR")


SIDE_ORDER: tuple[str, ...] = ("LA", "LB", "RA", "RB")
SIDE_LABELS: dict[str, str] = {
    "LA": "borde del cesped a la izquierda, junto al borde de la imagen (donde acaba el cesped)",
    "LB": "borde del cesped a la izquierda, cerca de la red",
    "RA": "borde del cesped a la derecha, junto al borde de la imagen",
    "RB": "borde del cesped a la derecha, cerca de la red",
}


def mark_sides(frame: Image) -> dict[str, Point] | None:
    """Optional clicks on the grass edge along both side walls (S = it is not visible)."""
    marked = _mark(frame, SIDE_ORDER, SIDE_LABELS, {}, 0)
    return marked or None


def mark_points(
    frame: Image,
    proposal: dict[KeypointName, Point] | None = None,
    order: tuple[KeypointName, ...] | None = None,
) -> dict[KeypointName, Point] | None:
    """Ask the user for each keypoint. Returns the marked points or ``None`` if cancelled."""
    order = order or ORDER
    min_points = 4 if order is ORDER else len(order)
    result: dict[KeypointName, Point] | None = _mark(
        frame, order, KEYPOINT_LABELS, proposal or {}, min_points
    )
    return result


def _mark(
    frame: Image,
    order: tuple[Any, ...],
    labels: Mapping[Any, str],
    proposal: Mapping[Any, Point],
    min_points: int,
) -> Any:
    """Shared click loop. Returns a dict of marked points or ``None`` if cancelled."""
    marked: dict[Any, Point] = {}
    history: list[Any] = []
    mouse: list[tuple[int, int]] = [(0, 0)]
    clicks: list[tuple[int, int]] = []

    def on_mouse(event: int, x: int, y: int, _flags: int, _param: object) -> None:
        mouse[0] = (x, y)
        if event == cv2.EVENT_LBUTTONDOWN:
            clicks.append((x, y))

    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
    cv2.setMouseCallback(WINDOW, on_mouse)
    i = 0
    try:
        while i < len(order):
            name = order[i]
            view = frame.copy()
            for n, (u, v) in marked.items():
                cv2.circle(view, (int(u), int(v)), 5, (0, 0, 255), 2)
                cv2.putText(view, n, (int(u) + 6, int(v) - 6), cv2.FONT_HERSHEY_SIMPLEX,
                            0.45, (0, 0, 255), 1, cv2.LINE_AA)  # fmt: skip
            if name in proposal:
                u, v = proposal[name]
                cv2.circle(view, (int(u), int(v)), 8, (0, 255, 255), 1, cv2.LINE_AA)
            # Magnifier (x4) around the cursor, top-right corner.
            mx, my = mouse[0]
            h, w = view.shape[:2]
            r = 30
            x0, y0 = int(np.clip(mx - r, 0, w - 2 * r)), int(np.clip(my - r, 0, h - 2 * r))
            zoom = cv2.resize(frame[y0 : y0 + 2 * r, x0 : x0 + 2 * r], (8 * r, 8 * r),
                              interpolation=cv2.INTER_NEAREST)  # fmt: skip
            cv2.drawMarker(zoom, (4 * r, 4 * r), (0, 0, 255), cv2.MARKER_CROSS, 20, 1)
            view[10 : 10 + 8 * r, w - 10 - 8 * r : w - 10] = zoom
            prompt = _ascii(f"Marca: {labels[name]} ({name})")
            for text, y in ((prompt, 30), (HELP, h - 15)):
                cv2.putText(view, text, (12, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4)
                cv2.putText(view, text, (12, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
            cv2.imshow(WINDOW, view)
            key = cv2.waitKey(30) & 0xFF
            if clicks:
                cx, cy = clicks.pop()
                clicks.clear()
                marked[name] = (float(cx), float(cy))
                history.append(name)
                i += 1
            elif key in (13, 10) and name in proposal:
                marked[name] = proposal[name]
                history.append(name)
                i += 1
            elif key in (ord("s"), ord("S")):
                i += 1
            elif key in (ord("u"), ord("U")) and history:
                last = history.pop()
                marked.pop(last, None)
                i = order.index(last)
            elif key in (ord("f"), ord("F")) and len(marked) >= min_points:
                break
            elif key == 27:
                return None
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                return None
        return marked
    finally:
        cv2.destroyWindow(WINDOW)
