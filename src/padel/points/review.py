"""Review of the detected points (flow F6, task A3): corrections the user makes by hand.

``revision.json`` in the match folder holds every point with its start and end, whether the user
has reviewed it, who won it, how it ended and who hit last. The detected points (``points.json``)
are never touched: the review starts as a copy and is edited on its own. Every change is saved at
once and can be undone. When the user finishes, the reviewed points are written as a reference
(``points_truth_revision.csv``) for the regression bank; the older ``points_truth.csv`` is never
overwritten.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from padel.points.segment import Point, load_points

REVIEW_FILE = "revision.json"
TRUTH_FILE = "points_truth_revision.csv"
MIN_POINT_S = 0.5
DOUBT_BELOW = 0.6  # confidence under this is shown as doubtful
HISTORY_MAX = 30
NEW_POINT_S = 10.0

Pair = Literal["A", "B"]  # A = J1 and J2, B = J3 and J4
Result = Literal["winner", "unforced", "forced", "unknown"]
Hitter = Literal["J1", "J2", "J3", "J4", "unknown"]
Status = Literal["pending", "reviewed"]


class ReviewError(Exception):
    """The change cannot be made. The message is in Spanish and safe to show."""


class RPoint(BaseModel):
    model_config = ConfigDict(frozen=False)

    id: int
    start: float
    end: float
    confidence: float = 1.0
    origin: Literal["auto", "manual"] = "auto"
    status: Status = "pending"
    deleted: bool = False
    winner: Pair | None = None
    result: Result | None = None
    last_hitter: Hitter | None = None


class Review(BaseModel):
    model_config = ConfigDict(frozen=False)

    version: int = 1
    next_id: int = 1
    finished: bool = False
    points: list[RPoint] = []
    history: list[list[RPoint]] = []  # earlier states of ``points``, newest last


EDITABLE = ("start", "end", "winner", "result", "last_hitter", "status")


def _from_detected(points: list[Point]) -> Review:
    rpoints = [
        RPoint(id=k, start=p.start, end=p.end, confidence=p.confidence)
        for k, p in enumerate(points, 1)
    ]
    return Review(next_id=len(rpoints) + 1, points=rpoints)


def load_review(match_dir: Path) -> Review | None:
    """The saved review, or a fresh copy of the detected points. ``None`` if there are none."""
    path = match_dir / REVIEW_FILE
    if path.is_file():
        try:
            return Review.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, ValidationError):
            pass
    detected = load_points(match_dir)
    return _from_detected(detected) if detected is not None else None


def has_review(match_dir: Path) -> bool:
    return (match_dir / REVIEW_FILE).is_file()


def save_review(match_dir: Path, review: Review) -> None:
    tmp = match_dir / f"{REVIEW_FILE}.tmp"
    tmp.write_text(review.model_dump_json(), encoding="utf-8")
    tmp.replace(match_dir / REVIEW_FILE)


def _find(review: Review, point_id: int) -> RPoint:
    for p in review.points:
        if p.id == point_id and not p.deleted:
            return p
    raise ReviewError("No encuentro ese punto.")


def _snapshot(review: Review) -> None:
    review.history.append([p.model_copy() for p in review.points])
    del review.history[:-HISTORY_MAX]
    review.finished = False  # changing something reopens a finished review


def _check_range(start: float, end: float, duration: float) -> None:
    if start < 0 or (duration > 0 and end > duration + 0.01):
        raise ReviewError("El punto se sale del vídeo.")
    if end - start < MIN_POINT_S:
        raise ReviewError("El punto es demasiado corto.")


def _sorted(review: Review) -> None:
    review.points.sort(key=lambda p: p.start)


def update_point(review: Review, point_id: int, fields: dict[str, object], duration: float) -> None:
    p = _find(review, point_id)
    unknown = set(fields) - set(EDITABLE)
    if unknown:
        raise ReviewError("Cambio no permitido.")
    new = p.model_copy(update=fields)
    try:
        checked = RPoint.model_validate(new.model_dump())
    except ValidationError:
        raise ReviewError("Valor no válido.") from None
    _check_range(checked.start, checked.end, duration)
    _snapshot(review)
    for name in fields:
        setattr(p, name, getattr(checked, name))
    _sorted(review)


def split_point(review: Review, point_id: int, t: float, duration: float) -> None:
    p = _find(review, point_id)
    if t - p.start < MIN_POINT_S or p.end - t < MIN_POINT_S:
        raise ReviewError("Parte el punto en un momento de su interior.")
    _snapshot(review)
    second = RPoint(id=review.next_id, start=t, end=p.end, confidence=p.confidence, origin=p.origin)
    review.next_id += 1
    p.end = t
    p.status = "pending"
    review.points.append(second)
    _sorted(review)


def join_with_next(review: Review, point_id: int) -> None:
    p = _find(review, point_id)
    later = [q for q in review.points if not q.deleted and q.start > p.start and q.id != p.id]
    if not later:
        raise ReviewError("No hay un punto siguiente para unir.")
    nxt = min(later, key=lambda q: q.start)
    _snapshot(review)
    p.end = max(p.end, nxt.end)
    p.confidence = min(p.confidence, nxt.confidence)
    p.status = "pending"
    nxt.deleted = True


def delete_point(review: Review, point_id: int) -> None:
    p = _find(review, point_id)
    _snapshot(review)
    p.deleted = True


def add_point(review: Review, start: float, end: float, duration: float) -> int:
    _check_range(start, end, duration)
    _snapshot(review)
    new = RPoint(id=review.next_id, start=start, end=end, origin="manual")
    review.next_id += 1
    review.points.append(new)
    _sorted(review)
    return new.id


def undo(review: Review) -> None:
    if not review.history:
        raise ReviewError("No hay nada que deshacer.")
    review.points = review.history.pop()
    review.finished = False


def live_points(review: Review) -> list[RPoint]:
    return [p for p in review.points if not p.deleted]


def next_to_review(review: Review, after_id: int | None, doubtful_first: bool) -> int | None:
    """The point to look at next: the most doubtful unreviewed one, or the next in time."""
    pending = [p for p in live_points(review) if p.status == "pending"]
    if not pending:
        return None
    if doubtful_first:
        return min(pending, key=lambda p: (p.confidence, p.start)).id
    current = next((p.start for p in review.points if p.id == after_id), -1.0)
    later = [p for p in pending if p.start > current]
    return min(later or pending, key=lambda p: p.start).id


def summary(review: Review) -> dict[str, int]:
    live = live_points(review)
    return {
        "total": len(live),
        "reviewed": sum(p.status == "reviewed" for p in live),
        "won_a": sum(p.winner == "A" for p in live),
        "won_b": sum(p.winner == "B" for p in live),
    }


def finish(match_dir: Path, review: Review) -> Path:
    """Mark the review finished and write the reference for the regression bank."""
    review.finished = True
    save_review(match_dir, review)
    path = match_dir / TRUTH_FILE
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["start_s", "end_s"])
        for p in live_points(review):
            writer.writerow([f"{p.start:.2f}", f"{p.end:.2f}"])
    return path


def effective_points(match_dir: Path) -> list[Point] | None:
    """Points for the report: the reviewed ones if there is a review, else the detected ones."""
    if has_review(match_dir):
        review = load_review(match_dir)
        if review is not None:
            return [Point(p.start, p.end, p.confidence, 0.0) for p in live_points(review)]
    return load_points(match_dir)
