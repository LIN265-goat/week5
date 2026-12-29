"""Core geometry, ray traversal, occupancy update and scoring for Week5."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np


# ---------------------------------------------------------------------------
# Grid specification
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class GridSpec:
    """A 2-D occupancy grid in a metric frame.

    The grid is half-open: the lower-left cell is ``[origin_x, origin_x+res)``.
    ``col`` corresponds to x, ``row`` corresponds to y.  Array shape is
    (height, width), and ``array[row, col]`` is the cell storage convention.
    """

    resolution: float
    origin_x: float
    origin_y: float
    width: int
    height: int
    reference_frame: str = "base_link"
    margin_m: float = 0.5

    @property
    def x_max(self) -> float:
        return self.origin_x + self.width * self.resolution

    @property
    def y_max(self) -> float:
        return self.origin_y + self.height * self.resolution

    @property
    def cell_count(self) -> int:
        return self.width * self.height

    def xy_to_cell(self, x: float, y: float) -> tuple[int, int]:
        """Return (row, col) using floor; values may be out of bounds."""
        col = int(math.floor((x - self.origin_x) / self.resolution))
        row = int(math.floor((y - self.origin_y) / self.resolution))
        return row, col

    def xy_to_cells(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        col = np.floor((np.asarray(x, dtype=np.float64) - self.origin_x) / self.resolution)
        row = np.floor((np.asarray(y, dtype=np.float64) - self.origin_y) / self.resolution)
        return row.astype(np.int64), col.astype(np.int64)

    def in_bounds(self, row: int, col: int) -> bool:
        return 0 <= row < self.height and 0 <= col < self.width

    def in_bounds_array(self, row: np.ndarray, col: np.ndarray) -> np.ndarray:
        row = np.asarray(row)
        col = np.asarray(col)
        return (row >= 0) & (row < self.height) & (col >= 0) & (col < self.width)

    def cell_center(self, row: int, col: int) -> tuple[float, float]:
        return (
            self.origin_x + (col + 0.5) * self.resolution,
            self.origin_y + (row + 0.5) * self.resolution,
        )

    def cell_centers(self, row: np.ndarray, col: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return (
            self.origin_x + (np.asarray(col) + 0.5) * self.resolution,
            self.origin_y + (np.asarray(row) + 0.5) * self.resolution,
        )

    def flat_index(self, row: int, col: int) -> int:
        return row * self.width + col

    def index_to_cell(self, index: int) -> tuple[int, int]:
        row, col = divmod(int(index), self.width)
        return row, col

    def to_dict(self) -> dict:
        d = asdict(self)
        d.update(
            {
                "x_max": self.x_max,
                "y_max": self.y_max,
                "cell_count": self.cell_count,
                "indexing": {
                    "x": "column = floor((x-origin_x)/resolution)",
                    "y": "row = floor((y-origin_y)/resolution)",
                    "storage": "array[row, col], row=y, col=x",
                    "cell_center": "origin + (index+0.5)*resolution",
                },
            }
        )
        return d


def grid_from_points(
    x: np.ndarray,
    y: np.ndarray,
    resolution: float,
    margin_m: float = 0.5,
    reference_frame: str = "base_link",
) -> GridSpec:
    """Build a grid that strictly contains all points plus ``margin_m``."""
    if resolution <= 0:
        raise ValueError("resolution must be positive")
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    if x.size == 0 or y.size == 0:
        raise ValueError("no points")

    x_lo = float(np.min(x)) - margin_m
    y_lo = float(np.min(y)) - margin_m
    x_hi = float(np.max(x)) + margin_m
    y_hi = float(np.max(y)) + margin_m

    origin_x = math.floor(x_lo / resolution) * resolution
    origin_y = math.floor(y_lo / resolution) * resolution
    # floor(...)+1 guarantees the upper edge is strictly beyond x_hi/y_hi.
    width = int(math.floor((x_hi - origin_x) / resolution)) + 1
    height = int(math.floor((y_hi - origin_y) / resolution)) + 1
    return GridSpec(
        resolution=float(resolution),
        origin_x=float(origin_x),
        origin_y=float(origin_y),
        width=width,
        height=height,
        reference_frame=reference_frame,
        margin_m=float(margin_m),
    )


# ---------------------------------------------------------------------------
# Ray traversal
# ---------------------------------------------------------------------------
def traverse_segment_cells(
    spec: GridSpec, x0: float, y0: float, x1: float, y1: float
) -> list[tuple[int, int]]:
    """Return every cell crossed by the segment, including both endpoints.

    This is the Amanatides--Woo grid traversal.  A segment that crosses a grid
    corner steps both axes at the same parameter value.  The caller must check
    that the endpoints are in bounds before indexing any array.
    """
    row0, col0 = spec.xy_to_cell(x0, y0)
    row1, col1 = spec.xy_to_cell(x1, y1)
    if not spec.in_bounds(row0, col0) or not spec.in_bounds(row1, col1):
        raise IndexError("ray endpoint outside the grid")

    cells = [(row0, col0)]
    if (row0, col0) == (row1, col1):
        return cells

    dx = x1 - x0
    dy = y1 - y0
    res = spec.resolution

    if dx > 0:
        step_col = 1
        t_max_x = (spec.origin_x + (col0 + 1) * res - x0) / dx
        t_delta_x = res / dx
    elif dx < 0:
        step_col = -1
        t_max_x = (spec.origin_x + col0 * res - x0) / dx
        t_delta_x = -res / dx
    else:
        step_col = 0
        t_max_x = math.inf
        t_delta_x = math.inf

    if dy > 0:
        step_row = 1
        t_max_y = (spec.origin_y + (row0 + 1) * res - y0) / dy
        t_delta_y = res / dy
    elif dy < 0:
        step_row = -1
        t_max_y = (spec.origin_y + row0 * res - y0) / dy
        t_delta_y = -res / dy
    else:
        step_row = 0
        t_max_y = math.inf
        t_delta_y = math.inf

    row, col = row0, col0
    max_iterations = abs(row1 - row0) + abs(col1 - col0) + 4
    for _ in range(max_iterations):
        if (row, col) == (row1, col1):
            break
        eps = 1e-12
        if t_max_x < t_max_y - eps:
            col += step_col
            t_max_x += t_delta_x
        elif t_max_y < t_max_x - eps:
            row += step_row
            t_max_y += t_delta_y
        else:
            if step_col:
                col += step_col
            if step_row:
                row += step_row
            t_max_x += t_delta_x
            t_max_y += t_delta_y
        if not spec.in_bounds(row, col):
            raise IndexError("ray traversal left the grid")
        cells.append((row, col))
    else:
        raise RuntimeError("ray traversal did not reach the endpoint")

    if cells[-1] != (row1, col1):
        raise RuntimeError("ray traversal ended in the wrong cell")
    return cells


# ---------------------------------------------------------------------------
# Probability model and map state
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class UpdateParams:
    prior: float = 0.5
    l_occ: float = 0.8
    l_free: float = -0.4
    l_min: float = -4.0
    l_max: float = 4.0

    def __post_init__(self) -> None:
        if not (0.0 < self.prior < 1.0):
            raise ValueError("prior must be in (0,1)")
        if self.l_occ <= 0 or self.l_free >= 0:
            raise ValueError("occupancy evidence must be positive, free evidence negative")
        if self.l_min >= self.l_max:
            raise ValueError("bad log-odds bounds")

    @property
    def prior_log_odds(self) -> float:
        return math.log(self.prior / (1.0 - self.prior))

    @property
    def p_min(self) -> float:
        return logodds_to_prob(self.l_min)

    @property
    def p_max(self) -> float:
        return logodds_to_prob(self.l_max)

    @property
    def occ_probability(self) -> float:
        return logodds_to_prob(self.l_occ)

    @property
    def free_probability(self) -> float:
        return logodds_to_prob(self.l_free)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.update(
            {
                "prior_log_odds": self.prior_log_odds,
                "p_min": self.p_min,
                "p_max": self.p_max,
                "occ_probability": self.occ_probability,
                "free_probability": self.free_probability,
                "probability_formula": "p = 1/(1+exp(-log_odds))",
                "update": "log_odds := clip(log_odds + delta, l_min, l_max)",
                "initialization": "log_odds = prior_log_odds; observed = false",
            }
        )
        return d


def logodds_to_prob(log_odds: np.ndarray | float) -> np.ndarray | float:
    x = np.asarray(log_odds, dtype=np.float64)
    p = 1.0 / (1.0 + np.exp(-x))
    return float(p) if p.ndim == 0 else p


def prob_to_logodds(prob: float) -> float:
    return math.log(prob / (1.0 - prob))


@dataclass
class MapState:
    spec: GridSpec
    params: UpdateParams
    log_odds: np.ndarray
    observed: np.ndarray
    n_free: np.ndarray
    n_hit: np.ndarray

    @classmethod
    def empty(cls, spec: GridSpec, params: UpdateParams) -> "MapState":
        shape = (spec.height, spec.width)
        return cls(
            spec=spec,
            params=params,
            log_odds=np.full(shape, params.prior_log_odds, dtype=np.float64),
            observed=np.zeros(shape, dtype=bool),
            n_free=np.zeros(shape, dtype=np.int32),
            n_hit=np.zeros(shape, dtype=np.int32),
        )

    @property
    def probabilities(self) -> np.ndarray:
        return logodds_to_prob(self.log_odds)

    def copy(self) -> "MapState":
        return MapState(
            spec=self.spec,
            params=self.params,
            log_odds=self.log_odds.copy(),
            observed=self.observed.copy(),
            n_free=self.n_free.copy(),
            n_hit=self.n_hit.copy(),
        )

    def apply_cell(self, row: int, col: int, kind: str) -> tuple[float, float]:
        if not self.spec.in_bounds(row, col):
            raise IndexError(f"cell ({row},{col}) outside grid")
        if kind not in ("free", "hit"):
            raise ValueError("kind must be 'free' or 'hit'")
        before = float(self.log_odds[row, col])
        if kind == "hit":
            self.n_hit[row, col] += 1
            delta = self.params.l_occ
        else:
            self.n_free[row, col] += 1
            delta = self.params.l_free
        after = float(np.clip(before + delta, self.params.l_min, self.params.l_max))
        self.log_odds[row, col] = after
        self.observed[row, col] = True
        return before, after


def apply_ray(
    state: MapState,
    beam_id: int,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    update_log: list[tuple] | None = None,
    path_log: list[tuple[int, list[tuple[int, int]]]] | None = None,
) -> list[tuple[int, int]]:
    """Update one beam: free cells first, then exactly one hit update.

    ``update_log`` entries are
    ``(beam_id, step, row, col, kind, log_odds_before, log_odds_after,
       n_free_after, n_hit_after, observed_after)``
    where kind=0 is free and kind=1 is hit.  If start and end are the same cell,
    the returned path has one cell and only the hit update is applied.
    """
    path = traverse_segment_cells(state.spec, x0, y0, x1, y1)
    for step, (row, col) in enumerate(path[:-1]):
        before, after = state.apply_cell(row, col, "free")
        if update_log is not None:
            update_log.append(
                (
                    beam_id,
                    step,
                    row,
                    col,
                    0,
                    before,
                    after,
                    int(state.n_free[row, col]),
                    int(state.n_hit[row, col]),
                    bool(state.observed[row, col]),
                )
            )
    row, col = path[-1]
    before, after = state.apply_cell(row, col, "hit")
    if update_log is not None:
        update_log.append(
            (
                beam_id,
                len(path) - 1,
                row,
                col,
                1,
                before,
                after,
                int(state.n_free[row, col]),
                int(state.n_hit[row, col]),
                bool(state.observed[row, col]),
            )
        )
    if path_log is not None:
        path_log.append((beam_id, path))
    return path


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------
def map_to_npz_dict(state: MapState) -> dict[str, np.ndarray]:
    spec = state.spec
    params = state.params
    return {
        "log_odds": state.log_odds,
        "probabilities": state.probabilities,
        "observed": state.observed,
        "n_free": state.n_free,
        "n_hit": state.n_hit,
        "resolution": np.float64(spec.resolution),
        "origin": np.array([spec.origin_x, spec.origin_y], dtype=np.float64),
        "width": np.int32(spec.width),
        "height": np.int32(spec.height),
        "margin_m": np.float64(spec.margin_m),
        "reference_frame": np.array(spec.reference_frame),
        "prior": np.float64(params.prior),
        "l_occ": np.float64(params.l_occ),
        "l_free": np.float64(params.l_free),
        "l_min": np.float64(params.l_min),
        "l_max": np.float64(params.l_max),
        "p_min": np.float64(params.p_min),
        "p_max": np.float64(params.p_max),
    }


def save_map(state: MapState, npz_path: str | Path, meta_path: str | Path, extra: dict | None = None) -> None:
    npz_path = Path(npz_path)
    meta_path = Path(meta_path)
    npz_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(npz_path, **map_to_npz_dict(state))
    meta = {
        "format": "week5_occupancy_grid_v1",
        "reference_frame": state.spec.reference_frame,
        "resolution": state.spec.resolution,
        "origin": [state.spec.origin_x, state.spec.origin_y],
        "width": state.spec.width,
        "height": state.spec.height,
        "margin_m": state.spec.margin_m,
        "x_max": state.spec.x_max,
        "y_max": state.spec.y_max,
        "indexing": {
            "x": "column = floor((x-origin_x)/resolution)",
            "y": "row = floor((y-origin_y)/resolution)",
            "storage": "array[row, col]; row=y, col=x",
        },
        "update_params": state.params.to_dict(),
        "arrays": {
            "log_odds": "float64 clipped log-odds evidence",
            "probabilities": "float64 p=1/(1+exp(-log_odds))",
            "observed": "bool observation mask",
            "n_free": "int32 free-evidence update count",
            "n_hit": "int32 hit-evidence update count",
        },
        "grid_cells": state.spec.cell_count,
        "observed_cells": int(np.count_nonzero(state.observed)),
        "unknown_cells": int(state.observed.size - np.count_nonzero(state.observed)),
        "npz": str(npz_path.name),
    }
    if extra:
        meta.update(extra)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@dataclass
class LoadedMap:
    state: MapState
    meta: dict
    npz_fields: list[str]


def load_map(npz_path: str | Path, meta_path: str | Path) -> LoadedMap:
    npz_path = Path(npz_path)
    meta_path = Path(meta_path)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    with np.load(npz_path, allow_pickle=False) as data:
        fields = list(data.files)
        spec = GridSpec(
            resolution=float(data["resolution"]),
            origin_x=float(data["origin"][0]),
            origin_y=float(data["origin"][1]),
            width=int(data["width"]),
            height=int(data["height"]),
            reference_frame=str(data["reference_frame"]),
            margin_m=float(data["margin_m"]),
        )
        params = UpdateParams(
            prior=float(data["prior"]),
            l_occ=float(data["l_occ"]),
            l_free=float(data["l_free"]),
            l_min=float(data["l_min"]),
            l_max=float(data["l_max"]),
        )
        state = MapState(
            spec=spec,
            params=params,
            log_odds=np.array(data["log_odds"], dtype=np.float64),
            observed=np.array(data["observed"], dtype=bool),
            n_free=np.array(data["n_free"], dtype=np.int32),
            n_hit=np.array(data["n_hit"], dtype=np.int32),
        )
    return LoadedMap(state=state, meta=meta, npz_fields=fields)


def save_ray_paths(
    path_log: Sequence[tuple[int, list[tuple[int, int]]]],
    npz_path: str | Path,
    width: int,
) -> None:
    """Save ragged paths compactly as offsets + flat cell indices."""
    offsets = [0]
    flat_cells: list[int] = []
    beam_ids: list[int] = []
    hit_cells: list[int] = []
    start_cells: list[int] = []
    for beam_id, path in path_log:
        beam_ids.append(int(beam_id))
        start_cells.append(path[0][0] * width + path[0][1])
        hit_cells.append(path[-1][0] * width + path[-1][1])
        flat_cells.extend(row * width + col for row, col in path)
        offsets.append(len(flat_cells))
    npz_path = Path(npz_path)
    npz_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        npz_path,
        beam_ids=np.asarray(beam_ids, dtype=np.int32),
        offsets=np.asarray(offsets, dtype=np.int64),
        cells=np.asarray(flat_cells, dtype=np.int32),
        start_cells=np.asarray(start_cells, dtype=np.int32),
        hit_cells=np.asarray(hit_cells, dtype=np.int32),
    )


def load_ray_paths(npz_path: str | Path) -> dict[str, np.ndarray]:
    with np.load(npz_path, allow_pickle=False) as data:
        return {name: np.array(data[name]) for name in data.files}


# ---------------------------------------------------------------------------
# Scoring one beam
# ---------------------------------------------------------------------------
def score_path(
    state: MapState,
    path: Sequence[tuple[int, int]],
    offset_rows: int = 0,
    offset_cols: int = 0,
) -> dict:
    """Score a beam's hit cell against its observed free-space cells.

    The hit cell and all free cells are translated by an integer cell offset.
    Unknown free cells are skipped (they are not evidence).  An unknown or
    out-of-bounds hit is reported as invalid (NaN), never silently treated as
    free.  Score = p_occ(hit) - mean(p_occ(free)).
    """
    spec = state.spec
    probs = state.probabilities
    observed = state.observed
    log_odds = state.log_odds

    hit_row, hit_col = path[-1]
    hit_row += offset_rows
    hit_col += offset_cols
    if not spec.in_bounds(hit_row, hit_col):
        hit_status = "out_of_bounds"
        hit_prob = math.nan
        hit_log_odds = math.nan
    elif not observed[hit_row, hit_col]:
        hit_status = "unknown"
        hit_prob = math.nan
        hit_log_odds = math.nan
    else:
        hit_status = "observed"
        hit_prob = float(probs[hit_row, hit_col])
        hit_log_odds = float(log_odds[hit_row, hit_col])

    free_used = 0
    free_unknown = 0
    free_out_of_bounds = 0
    free_prob_sum = 0.0
    free_log_odds_sum = 0.0
    for row, col in path[:-1]:
        row += offset_rows
        col += offset_cols
        if not spec.in_bounds(row, col):
            free_out_of_bounds += 1
            continue
        if not observed[row, col]:
            free_unknown += 1
            continue
        free_used += 1
        free_prob_sum += float(probs[row, col])
        free_log_odds_sum += float(log_odds[row, col])

    free_mean = free_prob_sum / free_used if free_used else math.nan
    free_log_odds_mean = free_log_odds_sum / free_used if free_used else math.nan
    if hit_status == "observed" and free_used:
        score = hit_prob - free_mean
        log_odds_score = hit_log_odds - free_log_odds_mean
    else:
        score = math.nan
        log_odds_score = math.nan

    return {
        "offset_rows": int(offset_rows),
        "offset_cols": int(offset_cols),
        "offset_x_m": float(offset_cols * spec.resolution),
        "offset_y_m": float(offset_rows * spec.resolution),
        "hit_cell_row": int(hit_row),
        "hit_cell_col": int(hit_col),
        "hit_status": hit_status,
        "hit_probability": hit_prob,
        "hit_log_odds": hit_log_odds,
        "free_cells_total": int(len(path) - 1),
        "free_cells_used": int(free_used),
        "free_cells_unknown": int(free_unknown),
        "free_cells_out_of_bounds": int(free_out_of_bounds),
        "free_mean_probability": free_mean,
        "free_mean_log_odds": free_log_odds_mean,
        "score": score,
        "log_odds_score": log_odds_score,
    }


def translate_path(
    path: Sequence[tuple[int, int]], offset_rows: int, offset_cols: int
) -> list[tuple[int, int]]:
    return [(row + offset_rows, col + offset_cols) for row, col in path]


def offset_cells_for_metres(
    resolution: float, offset_x_m: float, offset_y_m: float
) -> tuple[int, int]:
    """Convert a translation to integer cell offsets; require exact multiples."""
    cols_f = offset_x_m / resolution
    rows_f = offset_y_m / resolution
    cols = round(cols_f)
    rows = round(rows_f)
    if abs(cols_f - cols) > 1e-9 or abs(rows_f - rows) > 1e-9:
        raise ValueError(
            f"offset ({offset_x_m},{offset_y_m}) is not an integer number of cells at resolution {resolution}"
        )
    return rows, cols


def probability_trace(
    state: MapState,
    row: int,
    col: int,
    operations: Iterable[str],
    start_state: MapState | None = None,
) -> list[dict]:
    """Apply a sequence of 'hit'/'free' to one cell on an independent copy.

    Returns one record per step with before/after values and saturation flags.
    """
    work = (start_state or state).copy()
    if not work.spec.in_bounds(row, col):
        raise IndexError("boundary-test cell outside grid")
    records = []
    for step, kind in enumerate(operations, start=1):
        before_l = float(work.log_odds[row, col])
        before_p = float(logodds_to_prob(before_l))
        before_f = int(work.n_free[row, col])
        before_h = int(work.n_hit[row, col])
        before_obs = bool(work.observed[row, col])
        work.apply_cell(row, col, kind)
        after_l = float(work.log_odds[row, col])
        after_p = float(logodds_to_prob(after_l))
        saturated = (
            abs(after_l - work.params.l_max) <= 1e-12
            or abs(after_l - work.params.l_min) <= 1e-12
        )
        records.append(
            {
                "step": step,
                "kind": kind,
                "l_before": before_l,
                "p_before": before_p,
                "l_after": after_l,
                "p_after": after_p,
                "delta_l": after_l - before_l,
                "n_free_before": before_f,
                "n_hit_before": before_h,
                "n_free_after": int(work.n_free[row, col]),
                "n_hit_after": int(work.n_hit[row, col]),
                "observed_before": before_obs,
                "observed_after": bool(work.observed[row, col]),
                "saturated": bool(saturated),
            }
        )
    return records
