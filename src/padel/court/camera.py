"""Pinhole camera model for the court and a small Levenberg-Marquardt fit.

A phone behind the near wall sees few court references (the near service line, the
centre line and the net). A bare homography (8 unknowns) is under-determined with them,
but a physical camera has only 7: focal length, three angles and position. With weak
priors on a phone on a tripod this is solvable and always physically plausible.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
from pydantic import BaseModel, ConfigDict

from padel.court.geometry import CENTER_X, Point
from padel.court.homography import FloatArray, Homography, ImageLine

Point3 = tuple[float, float, float]
Segment3 = tuple[Point3, Point3]


class CameraParams(BaseModel):
    """Focal length in pixels, angles in degrees, position in court metres."""

    model_config = ConfigDict(frozen=True)

    focal_px: float
    yaw_deg: float
    pitch_deg: float
    roll_deg: float
    x: float
    y: float
    z: float

    def as_vector(self) -> FloatArray:
        return np.array(
            [self.focal_px, self.yaw_deg, self.pitch_deg, self.roll_deg, self.x, self.y, self.z]
        )

    @classmethod
    def from_vector(cls, v: FloatArray) -> CameraParams:
        return cls(
            focal_px=float(v[0]),
            yaw_deg=float(v[1]),
            pitch_deg=float(v[2]),
            roll_deg=float(v[3]),
            x=float(v[4]),
            y=float(v[5]),
            z=float(v[6]),
        )


def rotation(yaw_deg: float, pitch_deg: float, roll_deg: float) -> FloatArray:
    """World (x right, y along court, z up) -> camera (x right, y down, z forward)."""
    base = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])
    yw, p, r = np.deg2rad([yaw_deg, pitch_deg, roll_deg])
    yaw = np.array([[np.cos(yw), 0, -np.sin(yw)], [0, 1, 0], [np.sin(yw), 0, np.cos(yw)]])
    pitch = np.array([[1, 0, 0], [0, np.cos(p), -np.sin(p)], [0, np.sin(p), np.cos(p)]])
    roll = np.array([[np.cos(r), -np.sin(r), 0], [np.sin(r), np.cos(r), 0], [0, 0, 1]])
    result: FloatArray = roll @ pitch @ yaw @ base
    return result


@dataclass(frozen=True)
class Camera:
    params: CameraParams
    image_size: tuple[int, int]  # (width, height)

    def k(self) -> FloatArray:
        w, h = self.image_size
        f = self.params.focal_px
        return np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])

    def r(self) -> FloatArray:
        p = self.params
        return rotation(p.yaw_deg, p.pitch_deg, p.roll_deg)

    def centre(self) -> FloatArray:
        p = self.params
        return np.array([p.x, p.y, p.z])

    def project(self, points: Sequence[Point3] | FloatArray) -> tuple[FloatArray, FloatArray]:
        """Pixels and depth (positive = in front of the camera) of 3D points."""
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        cam = (pts - self.centre()) @ self.r().T
        depth = cam[:, 2]
        safe = np.where(np.abs(depth) < 1e-9, 1e-9, depth)
        pix = (cam @ self.k().T)[:, :2] / safe[:, None]
        return pix, depth

    def homography(self) -> Homography:
        r = self.r()
        t = -r @ self.centre()
        h = self.k() @ np.column_stack([r[:, 0], r[:, 1], t])
        return Homography(court_to_image=(h / h[2, 2]).tolist())


@dataclass(frozen=True)
class LineObservation:
    """A detected image line that must contain the projection of a 3D court segment."""

    segment: Segment3
    line: ImageLine
    weight: float = 1.0
    samples: int = 5


@dataclass(frozen=True)
class PointObservation:
    point: Point3
    pixel: Point
    weight: float = 1.0


@dataclass(frozen=True)
class SideObservation:
    """A pixel the user marked on a side wall base: it must lie on the line ``x = x_wall``."""

    x_wall: float
    pixel: Point
    weight: float = 1.0


@dataclass(frozen=True)
class Prior:
    """Soft Gaussian prior on one parameter (index into the 7-vector)."""

    index: int
    mean: float
    sigma: float


# Phone on a tripod or held behind the near wall, roughly centred.
DEFAULT_PRIORS: tuple[Prior, ...] = (
    Prior(3, 0.0, 3.0),  # roll
    Prior(4, CENTER_X, 2.0),  # x
    Prior(5, -1.0, 2.0),  # y (behind the near wall)
    Prior(6, 1.5, 1.5),  # height
)


def _residuals(
    v: FloatArray,
    image_size: tuple[int, int],
    lines: Sequence[LineObservation],
    points: Sequence[PointObservation],
    priors: Sequence[Prior],
    sides: Sequence[SideObservation] = (),
) -> FloatArray:
    cam = Camera(CameraParams.from_vector(v), image_size)
    res: list[float] = []
    for side in sides:
        pix, depth = cam.project([(side.x_wall, 1.0, 0.0), (side.x_wall, 10.0, 0.0)])
        if np.all(depth > 0.1):
            d = pix[1] - pix[0]
            n = np.array([-d[1], d[0]]) / max(float(np.hypot(*d)), 1e-9)
            res.append(side.weight * float((np.asarray(side.pixel) - pix[0]) @ n))
        else:
            res.append(1e3)
    for obs in lines:
        a, b = np.asarray(obs.segment[0]), np.asarray(obs.segment[1])
        ts = np.linspace(0.0, 1.0, obs.samples)
        pts = a[None, :] + ts[:, None] * (b - a)[None, :]
        pix, depth = cam.project(pts)
        la, lb, lc = obs.line
        for (u, w), d in zip(pix, depth, strict=True):
            res.append(obs.weight * (la * u + lb * w + lc) if d > 0.1 else 1e3)
    for p in points:
        pix, depth = cam.project([p.point])
        if depth[0] > 0.1:
            res.extend((p.weight * (pix[0] - np.asarray(p.pixel))).tolist())
        else:
            res.extend([1e3, 1e3])
    for prior in priors:
        res.append((v[prior.index] - prior.mean) / prior.sigma)
    return np.asarray(res, dtype=np.float64)


def levenberg_marquardt(
    fun: Callable[[FloatArray], FloatArray],
    x0: FloatArray,
    *,
    max_iter: int = 60,
    steps: FloatArray | None = None,
) -> tuple[FloatArray, float]:
    """Minimise ``sum(fun(x)**2)`` with a numeric Jacobian. Returns (x, cost)."""
    x = x0.astype(np.float64).copy()
    eps = steps if steps is not None else np.full_like(x, 1e-4)
    lam = 1e-3
    r = fun(x)
    cost = float(r @ r)
    for _ in range(max_iter):
        jac = np.empty((len(r), len(x)))
        for j in range(len(x)):
            dx = np.zeros_like(x)
            dx[j] = eps[j]
            jac[:, j] = (fun(x + dx) - r) / eps[j]
        jtj = jac.T @ jac
        g = jac.T @ r
        improved = False
        for _ in range(10):
            try:
                delta = np.linalg.solve(jtj + lam * np.diag(np.diag(jtj) + 1e-12), -g)
            except np.linalg.LinAlgError:
                lam *= 10
                continue
            r_new = fun(x + delta)
            cost_new = float(r_new @ r_new)
            if cost_new < cost:
                x, r, lam = x + delta, r_new, max(lam / 3, 1e-9)
                improved = cost - cost_new > 1e-10 * max(cost, 1.0)
                cost = cost_new
                break
            lam *= 10
        if not improved:
            break
    return x, cost


@dataclass(frozen=True)
class CameraFit:
    camera: Camera
    cost: float
    line_rms_px: float


def fit_camera(
    image_size: tuple[int, int],
    lines: Sequence[LineObservation],
    points: Sequence[PointObservation] = (),
    priors: Sequence[Prior] = DEFAULT_PRIORS,
    sides: Sequence[SideObservation] = (),
) -> CameraFit:
    """Multi-start fit of the 7 camera parameters to line/point observations."""
    w, _ = image_size

    def fun(v: FloatArray) -> FloatArray:
        return _residuals(v, image_size, lines, points, priors, sides)

    steps = np.array([0.5, 1e-3, 1e-3, 1e-3, 1e-4, 1e-4, 1e-4])
    best: tuple[float, FloatArray] | None = None
    for f_rel in (0.45, 0.7, 1.0, 1.4):
        for z in (0.8, 1.5, 2.5):
            for pitch in (0.0, 6.0, 15.0):
                x0 = np.array([f_rel * w, 0.0, pitch, 0.0, CENTER_X, -1.0, z])
                x, cost = levenberg_marquardt(fun, x0, steps=steps)
                if x[0] > 0 and (best is None or cost < best[0]):
                    best = (cost, x)
    if best is None:
        raise ValueError("camera fit failed")
    cost, x = best
    cam = Camera(CameraParams.from_vector(x), image_size)
    line_res = _residuals(x, image_size, lines, [], [])
    rms = float(np.sqrt(np.mean(line_res**2))) if len(line_res) else 0.0
    return CameraFit(camera=cam, cost=cost, line_rms_px=rms)
