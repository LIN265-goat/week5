"""Week5 Task 3: separate-process readback, consistency checks and scoring."""

from __future__ import annotations

import argparse
import csv
import math
import os
import platform
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

from week5_core import (
    MapState,
    load_map,
    load_ray_paths,
    logodds_to_prob,
    offset_cells_for_metres,
    save_map,
    score_path,
)
from week5_io import dump_json, load_beams_csv, load_json, write_csv
from viz import render_score_bars


def read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map-dir", type=Path, default=root / "results" / "base_0.05")
    parser.add_argument("--beams", type=Path, default=root / "data" / "points_base.csv")
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--figures-dir", type=Path, default=root / "figures" / "base")
    parser.add_argument("--scoring-beam-id", type=int, default=5)
    parser.add_argument("--offset-x", type=float, default=-0.1)
    parser.add_argument("--offset-y", type=float, default=-0.1)
    parser.add_argument("--pixels-per-meter", type=float, default=25.0)
    parser.add_argument("--no-figures", action="store_true")
    args = parser.parse_args()
    out_dir = args.out_dir or args.map_dir / "readback"
    out_dir.mkdir(parents=True, exist_ok=True)

    npz_path = args.map_dir / "occupancy_grid.npz"
    meta_path = args.map_dir / "map_metadata.json"
    loaded = load_map(npz_path, meta_path)
    state = loaded.state
    meta = loaded.meta
    spec = state.spec
    params = state.params

    # ------------------------------------------------------------------
    # Geometry / metadata checks
    # ------------------------------------------------------------------
    meta_params = meta["update_params"]
    geometry = {
        "npz_resolution": spec.resolution,
        "meta_resolution": meta["resolution"],
        "npz_origin": [spec.origin_x, spec.origin_y],
        "meta_origin": meta["origin"],
        "npz_width": spec.width,
        "meta_width": meta["width"],
        "npz_height": spec.height,
        "meta_height": meta["height"],
        "npz_reference_frame": spec.reference_frame,
        "meta_reference_frame": meta["reference_frame"],
        "max_abs_geometry_diff": max(
            abs(spec.resolution - meta["resolution"]),
            abs(spec.origin_x - meta["origin"][0]),
            abs(spec.origin_y - meta["origin"][1]),
            abs(spec.width - meta["width"]),
            abs(spec.height - meta["height"]),
        ),
    }
    geometry_ok = (
        geometry["max_abs_geometry_diff"] <= 1e-12
        and spec.reference_frame == meta["reference_frame"]
    )
    params_check = {
        "prior": [params.prior, meta_params["prior"]],
        "l_occ": [params.l_occ, meta_params["l_occ"]],
        "l_free": [params.l_free, meta_params["l_free"]],
        "l_min": [params.l_min, meta_params["l_min"]],
        "l_max": [params.l_max, meta_params["l_max"]],
        "max_abs_diff": max(
            abs(params.prior - meta_params["prior"]),
            abs(params.l_occ - meta_params["l_occ"]),
            abs(params.l_free - meta_params["l_free"]),
            abs(params.l_min - meta_params["l_min"]),
            abs(params.l_max - meta_params["l_max"]),
        ),
    }
    params_ok = params_check["max_abs_diff"] <= 1e-12

    # ------------------------------------------------------------------
    # Array checks and probability re-computation
    # ------------------------------------------------------------------
    shapes = {
        "log_odds": list(state.log_odds.shape),
        "probabilities": list(state.probabilities.shape),
        "observed": list(state.observed.shape),
        "n_free": list(state.n_free.shape),
        "n_hit": list(state.n_hit.shape),
    }
    expected_shape = [spec.height, spec.width]
    recomputed = logodds_to_prob(state.log_odds)
    with np.load(npz_path, allow_pickle=False) as stored:
        stored_probabilities = np.array(stored["probabilities"])
    arrays_ok = (
        all(shape == expected_shape for shape in shapes.values())
        and list(stored_probabilities.shape) == expected_shape
        and state.log_odds.dtype == np.float64
        and stored_probabilities.dtype == np.float64
        and state.observed.dtype == bool
        and state.n_free.dtype == np.int32
        and state.n_hit.dtype == np.int32
    )
    probability_diff = float(np.max(np.abs(recomputed - stored_probabilities)))
    probability_ok = probability_diff <= 1e-12
    p_min = float(np.min(state.probabilities))
    p_max = float(np.max(state.probabilities))
    range_ok = (
        p_min >= params.p_min - 1e-12
        and p_max <= params.p_max + 1e-12
    )

    observed_count = int(np.count_nonzero(state.observed))
    unknown_count = int(state.observed.size - observed_count)
    unknown_l_ok = bool(np.all(state.log_odds[~state.observed] == params.prior_log_odds))
    unknown_counts_ok = bool(
        np.all(state.n_free[~state.observed] == 0)
        and np.all(state.n_hit[~state.observed] == 0)
    )
    unknown_ok = unknown_l_ok and unknown_counts_ok
    counts_match_meta = (
        observed_count == int(meta.get("observed_cells", -1))
        and unknown_count == int(meta.get("unknown_cells", -1))
    )
    observed_rows, observed_cols = np.nonzero(state.observed)
    observed_bbox = {
        "row_min": int(observed_rows.min()),
        "row_max": int(observed_rows.max()),
        "col_min": int(observed_cols.min()),
        "col_max": int(observed_cols.max()),
        "x_min_m": spec.origin_x + int(observed_cols.min()) * spec.resolution,
        "x_max_m": spec.origin_x + (int(observed_cols.max()) + 1) * spec.resolution,
        "y_min_m": spec.origin_y + int(observed_rows.min()) * spec.resolution,
        "y_max_m": spec.origin_y + (int(observed_rows.max()) + 1) * spec.resolution,
    }

    # ------------------------------------------------------------------
    # Beam table and ray path checks
    # ------------------------------------------------------------------
    beams = load_beams_csv(args.beams)
    table = read_csv(args.map_dir / "beam_grid_table.csv")
    table_by_id = {int(r["beam_id"]): r for r in table}
    cell_mismatches = 0
    table_oob = 0
    for beam in beams:
        row = table_by_id.get(beam["beam_id"])
        if row is None:
            cell_mismatches += 1
            continue
        er, ec = spec.xy_to_cell(beam["origin_x_m"], beam["origin_y_m"])
        hr, hc = spec.xy_to_cell(beam["hit_x_m"], beam["hit_y_m"])
        if (er, ec) != (int(row["origin_row"]), int(row["origin_col"])):
            cell_mismatches += 1
        if (hr, hc) != (int(row["hit_row"]), int(row["hit_col"])):
            cell_mismatches += 1
        if not (spec.in_bounds(er, ec) and spec.in_bounds(hr, hc)):
            table_oob += 1
    table_ok = len(table) == len(beams) and cell_mismatches == 0 and table_oob == 0

    ray_paths = load_ray_paths(args.map_dir / "ray_paths.npz")
    path_ids = ray_paths["beam_ids"]
    offsets = ray_paths["offsets"]
    cells = ray_paths["cells"]
    path_offsets_ok = (
        len(offsets) == len(path_ids) + 1
        and offsets[0] == 0
        and offsets[-1] == len(cells)
    )
    path_cells_in_bounds = bool(np.all((cells >= 0) & (cells < spec.cell_count)))
    id_to_index = {int(b): i for i, b in enumerate(path_ids)}
    path_endpoint_mismatches = 0
    path_lengths = []
    for beam in beams:
        idx = id_to_index.get(beam["beam_id"])
        if idx is None:
            path_endpoint_mismatches += 1
            continue
        start = int(offsets[idx])
        end = int(offsets[idx + 1])
        path_lengths.append(end - start)
        start_cell = int(cells[start])
        hit_cell = int(cells[end - 1])
        row = table_by_id[beam["beam_id"]]
        expected_start = int(row["origin_row"]) * spec.width + int(row["origin_col"])
        expected_hit = int(row["hit_row"]) * spec.width + int(row["hit_col"])
        if start_cell != expected_start or hit_cell != expected_hit:
            path_endpoint_mismatches += 1
    ray_paths_ok = (
        path_offsets_ok
        and path_cells_in_bounds
        and path_endpoint_mismatches == 0
        and len(path_ids) == len(beams)
    )

    # ------------------------------------------------------------------
    # Update log checks
    # ------------------------------------------------------------------
    updates = load_ray_paths(args.map_dir / "ray_updates.npz")
    updates_ok = True
    updates_detail = {}
    if "beam_id" in updates:
        n_updates = int(len(updates["beam_id"]))
        kind = updates["kind"]
        hit_updates = int(np.count_nonzero(kind == 1))
        free_updates = int(np.count_nonzero(kind == 0))
        expected_updates = int(sum(path_lengths))
        p_before_diff = float(
            np.max(np.abs(updates["p_before"] - logodds_to_prob(updates["l_before"])))
        )
        p_after_diff = float(
            np.max(np.abs(updates["p_after"] - logodds_to_prob(updates["l_after"])))
        )
        rows_ok = bool(
            np.all(updates["row"] >= 0)
            and np.all(updates["row"] < spec.height)
            and np.all(updates["col"] >= 0)
            and np.all(updates["col"] < spec.width)
        )
        updates_ok = (
            n_updates == expected_updates
            and hit_updates == len(beams)
            and free_updates == expected_updates - len(beams)
            and p_before_diff <= 1e-12
            and p_after_diff <= 1e-12
            and rows_ok
        )
        updates_detail = {
            "updates": n_updates,
            "expected_updates_from_paths": expected_updates,
            "hit_updates": hit_updates,
            "free_updates": free_updates,
            "p_before_recompute_max_diff": p_before_diff,
            "p_after_recompute_max_diff": p_after_diff,
            "indices_in_bounds": rows_ok,
        }
    else:
        updates_ok = False
        updates_detail = {"error": "ray_updates.npz has no beam_id field"}

    check = {
        "process": {
            "pid": os.getpid(),
            "python": sys.version,
            "platform": platform.platform(),
            "script": str(Path(__file__).resolve()),
            "cwd": str(Path.cwd()),
            "argv": sys.argv,
            "time": datetime.now().astimezone().isoformat(),
        },
        "files": {
            "npz": str(npz_path),
            "metadata": str(meta_path),
            "npz_fields": loaded.npz_fields,
        },
        "geometry": geometry,
        "geometry_ok": geometry_ok,
        "update_params": params_check,
        "update_params_ok": params_ok,
        "array_shapes": shapes,
        "arrays_ok": arrays_ok,
        "probability_recompute_max_abs_diff": probability_diff,
        "probability_ok": probability_ok,
        "probability_range": {"min": p_min, "max": p_max, "expected_min": params.p_min, "expected_max": params.p_max},
        "probability_range_ok": range_ok,
        "observed_cells": observed_count,
        "unknown_cells": unknown_count,
        "unknown_cells_prior_log_odds_ok": unknown_l_ok,
        "unknown_cells_zero_evidence_ok": unknown_counts_ok,
        "unknown_cells_ok": unknown_ok,
        "observed_counts_match_metadata": counts_match_meta,
        "observed_bbox": observed_bbox,
        "beam_count_csv": len(beams),
        "beam_grid_table": {
            "rows": len(table),
            "cell_mismatches": cell_mismatches,
            "out_of_bounds": table_oob,
            "ok": table_ok,
        },
        "ray_paths": {
            "paths": int(len(path_ids)),
            "cells": int(len(cells)),
            "offsets_ok": path_offsets_ok,
            "cells_in_bounds": path_cells_in_bounds,
            "endpoint_mismatches": path_endpoint_mismatches,
            "ok": ray_paths_ok,
        },
        "ray_updates": updates_detail,
        "ray_updates_ok": updates_ok,
    }
    all_ok = all(
        [
            geometry_ok,
            params_ok,
            arrays_ok,
            probability_ok,
            range_ok,
            unknown_ok,
            counts_match_meta,
            table_ok,
            ray_paths_ok,
            updates_ok,
        ]
    )
    check["all_ok"] = all_ok
    dump_json(out_dir / "readback_check.json", check)

    # ------------------------------------------------------------------
    # Demonstrate that the read-back map can still be updated (on a copy)
    # ------------------------------------------------------------------
    unknown_positions = np.argwhere(~state.observed)
    unknown_cell = tuple(int(v) for v in unknown_positions[0]) if len(unknown_positions) else None
    neutral_positions = np.argwhere(
        state.observed & (np.abs(state.log_odds - params.prior_log_odds) <= 1e-12)
    )
    neutral_cell = tuple(int(v) for v in neutral_positions[0]) if len(neutral_positions) else None
    updated = state.copy()
    update_records = []
    if unknown_cell is not None:
        r, c = unknown_cell
        before = {
            "observed": bool(updated.observed[r, c]),
            "n_free": int(updated.n_free[r, c]),
            "n_hit": int(updated.n_hit[r, c]),
            "log_odds": float(updated.log_odds[r, c]),
            "probability": float(updated.probabilities[r, c]),
        }
        updated.apply_cell(r, c, "free")
        after = {
            "observed": bool(updated.observed[r, c]),
            "n_free": int(updated.n_free[r, c]),
            "n_hit": int(updated.n_hit[r, c]),
            "log_odds": float(updated.log_odds[r, c]),
            "probability": float(updated.probabilities[r, c]),
        }
        update_records.append({"cell": [r, c], "kind": "free", "before": before, "after": after})
    if neutral_cell is not None:
        r, c = neutral_cell
        before = {
            "observed": bool(updated.observed[r, c]),
            "n_free": int(updated.n_free[r, c]),
            "n_hit": int(updated.n_hit[r, c]),
            "log_odds": float(updated.log_odds[r, c]),
            "probability": float(updated.probabilities[r, c]),
        }
        updated.apply_cell(r, c, "hit")
        after = {
            "observed": bool(updated.observed[r, c]),
            "n_free": int(updated.n_free[r, c]),
            "n_hit": int(updated.n_hit[r, c]),
            "log_odds": float(updated.log_odds[r, c]),
            "probability": float(updated.probabilities[r, c]),
        }
        update_records.append({"cell": [r, c], "kind": "hit", "before": before, "after": after})

    continued_npz = out_dir / "continued_update_grid.npz"
    continued_meta = out_dir / "continued_update_metadata.json"
    save_map(
        updated,
        continued_npz,
        continued_meta,
        extra={"purpose": "readback continued-update test; not the submitted map"},
    )
    reloaded = load_map(continued_npz, continued_meta)
    roundtrip_ok = True
    for record in update_records:
        r, c = record["cell"]
        expected_p = float(logodds_to_prob(record["after"]["log_odds"]))
        actual_p = float(reloaded.state.probabilities[r, c])
        expected_observed = bool(record["after"]["observed"])
        if abs(actual_p - expected_p) > 1e-12 or bool(reloaded.state.observed[r, c]) != expected_observed:
            roundtrip_ok = False
    can_update = {
        "note": "在内存副本上继续更新，并另存/重读；不覆盖提交的 occupancy_grid.npz。",
        "updates": update_records,
        "roundtrip_save_reload_ok": roundtrip_ok,
        "continued_update_grid": str(continued_npz),
        "continued_update_metadata": str(continued_meta),
    }
    dump_json(out_dir / "readback_can_update.json", can_update)

    # ------------------------------------------------------------------
    # Single-beam scoring
    # ------------------------------------------------------------------
    scoring_idx = id_to_index.get(args.scoring_beam_id)
    if scoring_idx is None:
        raise SystemExit(f"beam {args.scoring_beam_id} not found in ray_paths.npz")
    start = int(offsets[scoring_idx])
    end = int(offsets[scoring_idx + 1])
    path = [spec.index_to_cell(int(cell)) for cell in cells[start:end]]
    offset_rows, offset_cols = offset_cells_for_metres(spec.resolution, args.offset_x, args.offset_y)
    original = score_path(state, path, 0, 0)
    shifted = score_path(state, path, offset_rows, offset_cols)
    score_rows = []
    for label, row in [("original", original), ("offset", shifted)]:
        score_rows.append(
            {
                "label": label,
                "beam_id": args.scoring_beam_id,
                "path_cells": len(path),
                **row,
            }
        )
    write_csv(out_dir / "beam_score_compare.csv", score_rows, list(score_rows[0].keys()))
    score_payload = {
        "beam_id": args.scoring_beam_id,
        "path_cells": len(path),
        "offset_requested_m": [args.offset_x, args.offset_y],
        "offset_cells_rows_cols": [offset_rows, offset_cols],
        "offset_actual_m": [offset_cols * spec.resolution, offset_rows * spec.resolution],
        "score_definition": "score = p(hit) - mean(p(free)); hit and free cells are the true beam cells translated by an integer cell offset",
        "unknown_policy": "hit unknown/out-of-bounds -> NaN (invalid); unknown free cells skipped; out-of-bounds free cells skipped and counted",
        "original": original,
        "offset": shifted,
        "self_check_note": "该评分使用同一幅建图观测做自查，不能据此推断独立定位精度。",
    }
    dump_json(out_dir / "beam_score_compare.json", score_payload)

    if not args.no_figures:
        plot_rows = []
        for item in score_rows:
            label = item["label"]
            plot_rows.append({**item, "label": "原位置" if label == "original" else "偏移位置"})
        render_score_bars(
            plot_rows,
            args.figures_dir / "beam_score_compare.png",
            title=f"单束评分：beam {args.scoring_beam_id}，{spec.resolution:g} m/格",
            subtitle=(
                f"p(hit) - mean(p(free))；偏移 dx={args.offset_x:+.2f} m, dy={args.offset_y:+.2f} m；"
                "未知命中或越界记为无效"
            ),
        )

    print(f"readback process pid={os.getpid()}")
    print(f"geometry_ok={geometry_ok} params_ok={params_ok} arrays_ok={arrays_ok}")
    print(f"probability_ok={probability_ok} range_ok={range_ok} unknown_ok={unknown_ok}")
    print(f"beam_table_ok={table_ok} ray_paths_ok={ray_paths_ok} ray_updates_ok={updates_ok}")
    print(f"observed={observed_count} unknown={unknown_count}")
    print(f"original score={original['score']:.6f} hit={original['hit_probability']:.6f} free_mean={original['free_mean_probability']:.6f}")
    print(f"offset   score={shifted['score']:.6f} hit={shifted['hit_probability']:.6f} free_mean={shifted['free_mean_probability']:.6f}")
    print(f"readback all_ok={all_ok} can_update_roundtrip={roundtrip_ok}")
    print(f"wrote {out_dir}")
    if not all_ok:
        raise SystemExit("readback checks failed")


if __name__ == "__main__":
    main()
