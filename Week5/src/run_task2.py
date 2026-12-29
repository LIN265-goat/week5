"""Week5 Task 2: ray traversal, probability updates, statistics and figures."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np

from week5_core import (
    GridSpec,
    MapState,
    UpdateParams,
    apply_ray,
    logodds_to_prob,
    save_map,
    save_ray_paths,
)
from week5_io import dump_json, load_beams_csv, load_json, write_csv
from viz import render_occupancy_map


def spec_from_task1(grid_params: dict) -> GridSpec:
    return GridSpec(
        resolution=float(grid_params["resolution_m_per_cell"]),
        origin_x=float(grid_params["origin_xy_m"][0]),
        origin_y=float(grid_params["origin_xy_m"][1]),
        width=int(grid_params["width_cells"]),
        height=int(grid_params["height_cells"]),
        reference_frame=str(grid_params["reference_frame"]),
        margin_m=float(grid_params["margin_m"]),
    )


def zoom_crop(spec: GridSpec, path: list[tuple[int, int]], margin_m: float = 0.5) -> tuple[int, int, int, int]:
    rows = [r for r, _ in path]
    cols = [c for _, c in path]
    margin_cells = int(round(margin_m / spec.resolution))
    c0 = max(0, min(cols) - margin_cells)
    c1 = min(spec.width, max(cols) + margin_cells + 1)
    r0 = max(0, min(rows) - margin_cells)
    r1 = min(spec.height, max(rows) + margin_cells + 1)
    return (c0, c1, r0, r1)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--beams", type=Path, default=root / "data" / "points_base.csv")
    parser.add_argument("--task1-dir", type=Path, default=root / "results" / "base_0.05")
    parser.add_argument("--out-dir", type=Path, default=root / "results" / "base_0.05")
    parser.add_argument("--figures-dir", type=Path, default=root / "figures" / "base")
    parser.add_argument("--prior", type=float, default=0.5)
    parser.add_argument("--l-occ", type=float, default=0.8)
    parser.add_argument("--l-free", type=float, default=-0.4)
    parser.add_argument("--l-min", type=float, default=-4.0)
    parser.add_argument("--l-max", type=float, default=4.0)
    parser.add_argument("--handcheck-beam-id", type=int, default=5)
    parser.add_argument("--pixels-per-meter", type=float, default=25.0)
    parser.add_argument("--zoom-pixels-per-meter", type=float, default=100.0)
    parser.add_argument("--no-figures", action="store_true")
    args = parser.parse_args()

    beams = load_beams_csv(args.beams)
    beams.sort(key=lambda b: b["beam_id"])
    grid_params = load_json(args.task1_dir / "grid_params.json")
    spec = spec_from_task1(grid_params)
    params = UpdateParams(
        prior=args.prior,
        l_occ=args.l_occ,
        l_free=args.l_free,
        l_min=args.l_min,
        l_max=args.l_max,
    )
    state = MapState.empty(spec, params)
    update_log: list[tuple] = []
    path_log: list[tuple[int, list[tuple[int, int]]]] = []
    hit_updates: dict[int, tuple] = {}

    for beam in beams:
        beam_id = beam["beam_id"]
        apply_ray(
            state,
            beam_id,
            beam["origin_x_m"],
            beam["origin_y_m"],
            beam["hit_x_m"],
            beam["hit_y_m"],
            update_log=update_log,
            path_log=path_log,
        )
        hit_updates[beam_id] = update_log[-1]

    # ------------------------------------------------------------------
    # Persist map, paths and per-update evidence
    # ------------------------------------------------------------------
    meta_extra = {
        "beam_count": len(beams),
        "source_beams_csv": str(args.beams),
        "ray_paths": "ray_paths.npz",
        "ray_updates": "ray_updates.npz",
    }
    save_map(state, args.out_dir / "occupancy_grid.npz", args.out_dir / "map_metadata.json", extra=meta_extra)
    save_ray_paths(path_log, args.out_dir / "ray_paths.npz", spec.width)

    updates = np.array(update_log, dtype=object)
    beam_ids = np.array([int(row[0]) for row in update_log], dtype=np.int32)
    steps = np.array([int(row[1]) for row in update_log], dtype=np.int32)
    rows = np.array([int(row[2]) for row in update_log], dtype=np.int32)
    cols = np.array([int(row[3]) for row in update_log], dtype=np.int32)
    kinds = np.array([int(row[4]) for row in update_log], dtype=np.uint8)
    l_before = np.array([float(row[5]) for row in update_log], dtype=np.float64)
    l_after = np.array([float(row[6]) for row in update_log], dtype=np.float64)
    np.savez_compressed(
        args.out_dir / "ray_updates.npz",
        beam_id=beam_ids,
        step=steps,
        row=rows,
        col=cols,
        kind=kinds,
        l_before=l_before,
        p_before=logodds_to_prob(l_before),
        l_after=l_after,
        p_after=logodds_to_prob(l_after),
        n_free_after=np.array([int(row[7]) for row in update_log], dtype=np.int32),
        n_hit_after=np.array([int(row[8]) for row in update_log], dtype=np.int32),
        observed_after=np.array([bool(row[9]) for row in update_log], dtype=bool),
    )

    # ------------------------------------------------------------------
    # Per-beam summary and a full record for the checked beam
    # ------------------------------------------------------------------
    paths_by_beam = {beam_id: path for beam_id, path in path_log}
    summary_rows = []
    for beam in beams:
        beam_id = beam["beam_id"]
        path = paths_by_beam[beam_id]
        hit = hit_updates[beam_id]
        summary_rows.append(
            {
                "beam_id": beam_id,
                "origin_row": path[0][0],
                "origin_col": path[0][1],
                "hit_row": path[-1][0],
                "hit_col": path[-1][1],
                "path_cells": len(path),
                "free_updates": len(path) - 1,
                "hit_updates": 1,
                "start_equals_end": len(path) == 1,
                "hit_l_before": f"{hit[5]:.12f}",
                "hit_p_before": f"{float(logodds_to_prob(hit[5])):.12f}",
                "hit_l_after": f"{hit[6]:.12f}",
                "hit_p_after": f"{float(logodds_to_prob(hit[6])):.12f}",
                "hit_n_free_after": hit[7],
                "hit_n_hit_after": hit[8],
                "hit_observed_after": bool(hit[9]),
                "final_hit_probability": f"{float(state.probabilities[path[-1]]):.12f}",
            }
        )
    write_csv(args.out_dir / "beam_summary.csv", summary_rows, list(summary_rows[0].keys()))

    checked = next((r for r in beams if r["beam_id"] == args.handcheck_beam_id), None)
    if checked is None:
        checked = beams[0]
    checked_id = checked["beam_id"]
    checked_path = paths_by_beam[checked_id]
    checked_rows = []
    for row in update_log:
        if row[0] != checked_id:
            continue
        step, r, c = row[1], row[2], row[3]
        kind = "hit" if row[4] == 1 else "free"
        cx, cy = spec.cell_center(r, c)
        checked_rows.append(
            {
                "step": step,
                "row": r,
                "col": c,
                "kind": kind,
                "l_before": f"{row[5]:.12f}",
                "p_before": f"{float(logodds_to_prob(row[5])):.12f}",
                "l_after": f"{row[6]:.12f}",
                "p_after": f"{float(logodds_to_prob(row[6])):.12f}",
                "n_free_after": row[7],
                "n_hit_after": row[8],
                "observed_after": bool(row[9]),
                "cell_center_x_m": f"{cx:.9f}",
                "cell_center_y_m": f"{cy:.9f}",
            }
        )
    write_csv(
        args.out_dir / f"checked_beam_{checked_id}_updates.csv",
        checked_rows,
        list(checked_rows[0].keys()),
    )
    hit_steps = [r for r in checked_rows if r["kind"] == "hit"]
    checked_summary = {
        "beam_id": checked_id,
        "path_cells": len(checked_path),
        "free_steps": len(checked_path) - 1,
        "hit_steps": len(hit_steps),
        "start_cell": list(checked_path[0]),
        "hit_cell": list(checked_path[-1]),
        "last_step_is_hit": checked_rows[-1]["kind"] == "hit",
        "hit_appears_once": len(hit_steps) == 1,
        "hit_step": int(hit_steps[0]["step"]) if hit_steps else None,
        "hit_l_before": float(hit_steps[0]["l_before"]) if hit_steps else None,
        "hit_l_after": float(hit_steps[0]["l_after"]) if hit_steps else None,
        "hit_p_before": float(hit_steps[0]["p_before"]) if hit_steps else None,
        "hit_p_after": float(hit_steps[0]["p_after"]) if hit_steps else None,
        "checked_updates_csv": f"checked_beam_{checked_id}_updates.csv",
    }
    dump_json(args.out_dir / f"checked_beam_{checked_id}_summary.json", checked_summary)

    # ------------------------------------------------------------------
    # Statistics and checks
    # ------------------------------------------------------------------
    observed_count = int(np.count_nonzero(state.observed))
    total_cells = int(spec.cell_count)
    unknown_count = total_cells - observed_count
    free_only = int(np.count_nonzero(state.observed & (state.n_hit == 0) & (state.n_free > 0)))
    hit_only = int(np.count_nonzero(state.observed & (state.n_free == 0) & (state.n_hit > 0)))
    both = int(np.count_nonzero(state.observed & (state.n_hit > 0) & (state.n_free > 0)))
    neutral = int(np.count_nonzero(state.observed & (np.abs(state.log_odds - params.prior_log_odds) <= 1e-12)))
    visits_per_cell = state.n_free.astype(np.int64) + state.n_hit.astype(np.int64)
    total_visits = int(visits_per_cell.sum())
    max_visits = int(visits_per_cell.max())
    max_positions = np.argwhere(visits_per_cell == max_visits)
    most = (int(max_positions[0][0]), int(max_positions[0][1])) if len(max_positions) else None

    # top visited cells
    flat_order = np.argsort(visits_per_cell.ravel())[::-1]
    top_rows = []
    for flat in flat_order[:20]:
        row, col = spec.index_to_cell(int(flat))
        cx, cy = spec.cell_center(row, col)
        top_rows.append(
            {
                "row": row,
                "col": col,
                "cell_center_x_m": f"{cx:.9f}",
                "cell_center_y_m": f"{cy:.9f}",
                "n_free": int(state.n_free[row, col]),
                "n_hit": int(state.n_hit[row, col]),
                "visits": int(visits_per_cell[row, col]),
                "log_odds": f"{float(state.log_odds[row, col]):.12f}",
                "probability": f"{float(state.probabilities[row, col]):.12f}",
                "observed": bool(state.observed[row, col]),
            }
        )
    write_csv(args.out_dir / "most_visited_cells.csv", top_rows, list(top_rows[0].keys()))

    unknown_positions = np.argwhere(~state.observed)
    unknown_example = None
    if len(unknown_positions):
        # pick the unknown cell with the smallest row-major index; it is a real
        # unobserved cell, not an out-of-bounds placeholder.
        ur, uc = (int(unknown_positions[0][0]), int(unknown_positions[0][1]))
        unknown_example = {
            "row": ur,
            "col": uc,
            "cell_center_x_m": spec.cell_center(ur, uc)[0],
            "cell_center_y_m": spec.cell_center(ur, uc)[1],
            "observed": bool(state.observed[ur, uc]),
            "log_odds": float(state.log_odds[ur, uc]),
            "probability": float(state.probabilities[ur, uc]),
            "n_free": int(state.n_free[ur, uc]),
            "n_hit": int(state.n_hit[ur, uc]),
        }
    neutral_positions = np.argwhere(
        state.observed & (np.abs(state.log_odds - params.prior_log_odds) <= 1e-12)
    )
    neutral_example = None
    if len(neutral_positions):
        nr, nc = (int(neutral_positions[0][0]), int(neutral_positions[0][1]))
        neutral_example = {
            "row": nr,
            "col": nc,
            "cell_center_x_m": spec.cell_center(nr, nc)[0],
            "cell_center_y_m": spec.cell_center(nr, nc)[1],
            "observed": bool(state.observed[nr, nc]),
            "log_odds": float(state.log_odds[nr, nc]),
            "probability": float(state.probabilities[nr, nc]),
            "n_free": int(state.n_free[nr, nc]),
            "n_hit": int(state.n_hit[nr, nc]),
        }

    unknown_check = {
        "total_cells": total_cells,
        "observed_cells": observed_count,
        "unknown_cells": unknown_count,
        "observed_fraction": observed_count / total_cells,
        "unknown_fraction": unknown_count / total_cells,
        "free_only_cells": free_only,
        "hit_only_cells": hit_only,
        "both_evidence_cells": both,
        "observed_neutral_cells": neutral,
        "all_unknown_cells_have_prior_log_odds": bool(
            np.all(state.log_odds[~state.observed] == params.prior_log_odds)
        ),
        "all_unknown_cells_have_zero_evidence": bool(
            np.all(state.n_free[~state.observed] == 0) and np.all(state.n_hit[~state.observed] == 0)
        ),
        "all_unknown_cells_have_observed_false": bool(np.all(~state.observed[~state.observed])),
        "unknown_example": unknown_example,
        "observed_neutral_example": neutral_example,
        "neutral_note": "如果观测格的概率又回到 0.5，observed=True 仍会保留；边界测试会构造一个精确相抵的格子。",
    }
    dump_json(args.out_dir / "unknown_cell_check.json", unknown_check)

    same_cell_synthetic = None
    if 0 < spec.height and 0 < spec.width:
        row = spec.height // 2
        col = spec.width // 2
        cx, cy = spec.cell_center(row, col)
        half = 0.1 * spec.resolution
        synthetic_state = MapState.empty(spec, params)
        synthetic_path = apply_ray(
            synthetic_state,
            0,
            cx - half,
            cy - half,
            cx + half,
            cy + half,
        )
        same_cell_synthetic = {
            "cell": [int(row), int(col)],
            "start_xy_m": [cx - half, cy - half],
            "end_xy_m": [cx + half, cy + half],
            "path_cells": len(synthetic_path),
            "n_free": int(synthetic_state.n_free[row, col]),
            "n_hit": int(synthetic_state.n_hit[row, col]),
            "observed": bool(synthetic_state.observed[row, col]),
            "log_odds": float(synthetic_state.log_odds[row, col]),
            "probability": float(synthetic_state.probabilities[row, col]),
            "note": "独立空栅格上的合成同格射线，只计一次命中，不计空闲证据。",
        }
    same_cell_check = {
        "real_beams": len(beams),
        "real_beams_start_equals_end": sum(1 for r in summary_rows if r["start_equals_end"]),
        "synthetic_same_cell": same_cell_synthetic,
    }
    dump_json(args.out_dir / "same_cell_check.json", same_cell_check)

    most_visited = None
    if most is not None:
        row, col = most
        cx, cy = spec.cell_center(row, col)
        most_visited = {
            "row": row,
            "col": col,
            "cell_center_x_m": cx,
            "cell_center_y_m": cy,
            "n_free": int(state.n_free[row, col]),
            "n_hit": int(state.n_hit[row, col]),
            "visits": int(visits_per_cell[row, col]),
            "log_odds": float(state.log_odds[row, col]),
            "probability": float(state.probabilities[row, col]),
        }

    stats = {
        "beam_count": len(beams),
        "total_cells": total_cells,
        "observed_cells": observed_count,
        "unknown_cells": unknown_count,
        "observed_fraction": observed_count / total_cells,
        "unknown_fraction": unknown_count / total_cells,
        "free_only_cells": free_only,
        "hit_only_cells": hit_only,
        "both_evidence_cells": both,
        "observed_neutral_cells": neutral,
        "total_ray_cell_visits": total_visits,
        "free_updates": int(state.n_free.sum()),
        "hit_updates": int(state.n_hit.sum()),
        "duplicate_visits": total_visits - observed_count,
        "average_visits_per_observed_cell": total_visits / observed_count if observed_count else None,
        "most_visited_cell": most_visited,
        "probability_min_observed": float(np.min(state.probabilities[state.observed])) if observed_count else None,
        "probability_max_observed": float(np.max(state.probabilities[state.observed])) if observed_count else None,
        "probability_below_half": int(np.count_nonzero(state.observed & (state.log_odds < params.prior_log_odds))),
        "probability_above_half": int(np.count_nonzero(state.observed & (state.log_odds > params.prior_log_odds))),
        "probability_equal_half": neutral,
        "total_path_cells": int(sum(len(p) for _, p in path_log)),
        "start_equals_end_beams": sum(1 for r in summary_rows if r["start_equals_end"]),
    }
    dump_json(args.out_dir / "map_stats.json", stats)

    # update the map metadata with a few high-level numbers
    metadata = load_json(args.out_dir / "map_metadata.json")
    metadata["beam_count"] = len(beams)
    metadata["observed_cells"] = observed_count
    metadata["unknown_cells"] = unknown_count
    metadata["total_ray_cell_visits"] = total_visits
    metadata["duplicate_visits"] = total_visits - observed_count
    metadata["ray_paths"] = "ray_paths.npz"
    metadata["ray_updates"] = "ray_updates.npz"
    metadata["beam_summary"] = "beam_summary.csv"
    metadata["checked_beam_id"] = checked_id
    dump_json(args.out_dir / "map_metadata.json", metadata)

    # ------------------------------------------------------------------
    # Figures
    # ------------------------------------------------------------------
    if not args.no_figures:
        handcheck_path = args.task1_dir / "handcheck_beam.json"
        handcheck = load_json(handcheck_path) if handcheck_path.exists() else None
        handcheck_id = int(handcheck["beam_id"]) if handcheck else checked_id
        handcheck_row = next((r for r in beams if r["beam_id"] == handcheck_id), None)
        if handcheck_row is None:
            handcheck_row = checked
            handcheck_id = checked_id
        handcheck_path_cells = paths_by_beam[handcheck_id]
        origin_xy = (handcheck_row["origin_x_m"], handcheck_row["origin_y_m"])
        hit_xy = (handcheck_row["hit_x_m"], handcheck_row["hit_y_m"])
        title = f"Week5 任务2：逐束插入后的占据栅格（{spec.resolution:g} m/格）"
        subtitle = (
            f"{spec.reference_frame} | {len(beams)} 束 | {spec.width}×{spec.height} 格 | "
            f"已观测 {observed_count} / 未观测 {unknown_count} | x向右，y向上"
        )
        map_width_m = spec.x_max - spec.origin_x
        if map_width_m >= 15:
            scale_bar_m = 5.0
        elif map_width_m >= 8:
            scale_bar_m = 2.0
        elif map_width_m >= 3:
            scale_bar_m = 1.0
        else:
            scale_bar_m = 0.5
        render_occupancy_map(
            state,
            handcheck_path_cells,
            args.figures_dir / "occupancy_map.png",
            title=title,
            subtitle=subtitle,
            pixels_per_meter=args.pixels_per_meter,
            draw_path_cells=False,
            ray_label=f"beam {handcheck_id}",
            ray_start_xy=origin_xy,
            ray_end_xy=hit_xy,
            scale_bar_m=scale_bar_m,
        )
        crop = zoom_crop(spec, handcheck_path_cells)
        c0, c1, r0, r1 = crop
        crop_x0 = spec.origin_x + c0 * spec.resolution
        crop_x1 = spec.origin_x + c1 * spec.resolution
        crop_y0 = spec.origin_y + r0 * spec.resolution
        crop_y1 = spec.origin_y + r1 * spec.resolution
        render_occupancy_map(
            state,
            handcheck_path_cells,
            args.figures_dir / "checked_ray_zoom.png",
            title=f"所查射线 beam {handcheck_id}：{len(handcheck_path_cells)} 个格",
            subtitle=(
                f"放大区域 x∈[{crop_x0:.2f},{crop_x1:.2f}) m, y∈[{crop_y0:.2f},{crop_y1:.2f}) m；"
                "橙框为逐格遍历，红线为射线；1 格 = "
                f"{spec.resolution:g} m"
            ),
            crop=crop,
            pixels_per_meter=args.zoom_pixels_per_meter,
            draw_path_cells=True,
            ray_label="hit",
            ray_start_xy=origin_xy,
            ray_end_xy=hit_xy,
            scale_bar_m=1.0,
        )

    print(f"beams={len(beams)} grid={spec.width}x{spec.height} cells={spec.cell_count}")
    print(f"observed={observed_count} unknown={unknown_count} visits={total_visits} duplicates={total_visits-observed_count}")
    print(f"free_only={free_only} hit_only={hit_only} both={both} neutral={neutral}")
    print(f"most visited cell={most} visits={max_visits}")
    print(f"checked beam={checked_id} path={len(checked_path)} hit={checked_path[-1]}")
    print(f"wrote {args.out_dir}")
    if not args.no_figures:
        print(f"wrote figures to {args.figures_dir}")


if __name__ == "__main__":
    main()
