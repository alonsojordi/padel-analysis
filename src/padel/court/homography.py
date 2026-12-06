"""Image <-> court homography, reprojection error and court mask."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import cv2
import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict

from padel.court.geometry import KEYPOINTS, KeypointName, Point, Segment, court_outline

FloatArray = npt.NDArray[np.float64]

MIN_POINTS = 4
DEFAULT_MASK_MARGIN_M = 1.5


class CalibrationError(Exception):
    """The given points cannot produce a usable homography."""


class Homography(BaseModel):
    """3x3 matrix mapping court metres to image pixels (and its inverse)."""

    model_config = ConfigDict(frozen=True)

    court_to_image: list[list[float]]

    def matrix(self) -> FloatArray:
        return np.asarray(self.court_to_image, dtype=np.float64)

    def inverse(self) -> FloatArray:
        return np.linalg.inv(self.matrix())

    def to_image(self, points: Sequence[Point] | FloatArray) -> FloatArray:
        return _apply(self.matrix(), points)

    def to_court(self, points: Sequence[Point] | FloatArray) -> FloatArray:
        return _apply(self.inverse(), points)


def _apply(matrix: FloatArray, points: Sequence[Point] | FloatArray) -> FloatArray:
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    homogeneous = np.hstack([pts, np.ones((len(pts), 1))]) @ matrix.T
    w = homogeneous[:, 2:3]
    if np.any(np.abs(w) < 1e-12):
        raise CalibrationError("Hay puntos en el horizonte de la homografía.")
    return homogeneous[:, :2] / w


def _check_not_collinear(court_pts: FloatArray) -> None:
    centred = court_pts - court_pts.mean(axis=0)
    singular = np.linalg.svd(centred, compute_uv=False)
    if singular[-1] < 1e-6 * max(singular[0], 1e-12):
        raise CalibrationError("Los puntos marcados están en una misma línea.")


def fit_homography(image_points: Mapping[KeypointName, Point]) -> Homography:
    """Least-squares homography from at least 4 non-collinear named keypoints."""
    if len(image_points) < MIN_POINTS:
        raise CalibrationError(
            f"Hacen falta al menos {MIN_POINTS} puntos de la pista; hay {len(image_points)}."
        )
    names = list(image_points)
    court = np.array([KEYPOINTS[n] for n in names], dtype=np.float64)
    image = np.array([image_points[n] for n in names], dtype=np.float64)
    _check_not_collinear(court)
    matrix, _ = cv2.findHomography(court, image, method=0)
    if matrix is None or not np.all(np.isfinite(matrix)):
        raise CalibrationError("No se ha podido calcular la homografía con estos puntos.")
    matrix = matrix / matrix[2, 2]
    return Homography(court_to_image=matrix.tolist())


def reprojection_errors(
    homography: Homography, image_points: Mapping[KeypointName, Point]
) -> dict[KeypointName, float]:
    """Pixel distance between each marked point and the projected court keypoint."""
    names = list(image_points)
    projected = homography.to_image([KEYPOINTS[n] for n in names])
    marked = np.array([image_points[n] for n in names], dtype=np.float64)
    distances = np.linalg.norm(projected - marked, axis=1)
    return {n: float(d) for n, d in zip(names, distances, strict=True)}


def _clip_in_front(homography: Homography, polygon: Sequence[Point]) -> list[Point]:
    """Clip a court-plane polygon to the half-plane in front of the camera.

    Points behind the camera would project to the wrong side of the image. The plane is
    ``w(x, y) = h31 x + h32 y + h33``; the court centre is assumed visible (``w > 0`` side).
    """
    m = homography.matrix()
    sign = np.sign(m[2, 0] * 5.0 + m[2, 1] * 10.0 + m[2, 2]) or 1.0
    w_centre = abs(m[2, 0] * 5.0 + m[2, 1] * 10.0 + m[2, 2])
    eps = 0.02 * w_centre

    def w(p: Point) -> float:
        return float(sign * (m[2, 0] * p[0] + m[2, 1] * p[1] + m[2, 2]))

    out: list[Point] = []
    n = len(polygon)
    for i in range(n):
        cur, nxt = polygon[i], polygon[(i + 1) % n]
        wc, wn = w(cur), w(nxt)
        if wc >= eps:
            out.append(cur)
        if (wc >= eps) != (wn >= eps):
            t = (eps - wc) / (wn - wc)
            out.append((cur[0] + t * (nxt[0] - cur[0]), cur[1] + t * (nxt[1] - cur[1])))
    return out


def court_mask(
    homography: Homography,
    image_size: tuple[int, int],
    margin_m: float = DEFAULT_MASK_MARGIN_M,
) -> npt.NDArray[np.uint8]:
    """Binary mask (255 inside) of the court grown by ``margin_m`` metres, in image pixels.

    ``image_size`` is ``(width, height)``. Only the part of the polygon in front of the
    camera is drawn.
    """
    width, height = image_size
    mask = np.zeros((height, width), dtype=np.uint8)
    visible = _clip_in_front(homography, court_outline(margin_m))
    if len(visible) < 3:
        return mask
    polygon = np.clip(homography.to_image(visible), -1e6, 1e6)
    cv2.fillPoly(mask, [np.round(polygon).astype(np.int32)], 255)
    return mask


ImageLine = tuple[float, float, float]  # a*x + b*y + c = 0 in pixels


def line_through(p1: Point, p2: Point) -> ImageLine:
    """Homogeneous image line through two pixel points, normalised so a^2 + b^2 = 1."""
    v = np.cross([p1[0], p1[1], 1.0], [p2[0], p2[1], 1.0])
    n = float(np.hypot(v[0], v[1]))
    if n < 1e-12:
        raise CalibrationError("Los dos puntos de la línea coinciden.")
    return (float(v[0] / n), float(v[1] / n), float(v[2] / n))


def _normaliser(points: FloatArray) -> FloatArray:
    centre = points.mean(axis=0)
    scale = np.sqrt(2) / max(float(np.mean(np.linalg.norm(points - centre, axis=1))), 1e-12)
    return np.array(
        [[scale, 0, -scale * centre[0]], [0, scale, -scale * centre[1]], [0, 0, 1]],
        dtype=np.float64,
    )


def fit_homography_mixed(
    points: Sequence[tuple[Point, Point]],
    lines: Sequence[tuple[Segment, ImageLine]] = (),
) -> Homography:
    """Normalised DLT from point and line correspondences.

    ``points``: ``(court_xy, image_xy)`` pairs. ``lines``: ``(court_segment, image_line)``;
    both ends of the court segment must project onto the image line. Each point gives two
    equations and each line two, so at least 8 equations in general position are needed.
    """
    if 2 * len(points) + 2 * len(lines) < 8:
        raise CalibrationError("Faltan referencias de la pista para calcular la homografía.")
    court_all = [c for c, _ in points] + [p for seg, _ in lines for p in seg]
    image_all = [i for _, i in points]
    t_court = _normaliser(np.asarray(court_all, dtype=np.float64))
    t_image = _normaliser(np.asarray(image_all, dtype=np.float64)) if image_all else np.eye(3)
    t_image_inv_t = np.linalg.inv(t_image).T

    rows: list[FloatArray] = []
    for court, image in points:
        x, y, _ = t_court @ [court[0], court[1], 1.0]
        u, v, _ = t_image @ [image[0], image[1], 1.0]
        rows.append(np.array([-x, -y, -1, 0, 0, 0, u * x, u * y, u]))
        rows.append(np.array([0, 0, 0, -x, -y, -1, v * x, v * y, v]))
    for segment, image_line in lines:
        ln = t_image_inv_t @ np.asarray(image_line, dtype=np.float64)
        for p in segment:
            x, y, _ = t_court @ [p[0], p[1], 1.0]
            # l^T H p = 0  ->  sum_ij l_i H_ij p_j = 0
            rows.append(np.concatenate([ln[0] * np.array([x, y, 1.0]),
                                        ln[1] * np.array([x, y, 1.0]),
                                        ln[2] * np.array([x, y, 1.0])]))  # fmt: skip
    a = np.vstack(rows)
    _, singular, vt = np.linalg.svd(a)
    if len(singular) >= 8 and singular[7] < 1e-9 * singular[0]:
        raise CalibrationError("Las referencias de la pista no bastan (están alineadas).")
    h_norm = vt[-1].reshape(3, 3)
    matrix = np.linalg.inv(t_image) @ h_norm @ t_court
    if abs(matrix[2, 2]) < 1e-12:
        raise CalibrationError("No se ha podido calcular la homografía.")
    return Homography(court_to_image=(matrix / matrix[2, 2]).tolist())
