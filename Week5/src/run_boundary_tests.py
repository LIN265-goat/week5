"""Week5 algorithm boundary tests (independent copies; never writes back)."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np

from week5_core import MapState, load_map, probability_trace
from week5_io import dump_json, load_json, write_csv
from viz import render_probability_trace, render_unknown_vs_conflict


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map-dir", type=Path, default=root / "results" / "base_0.05")
    parser.add_argument("--out-dir", type=Path, default=root / "results" / "algorithm_boundary")
    parser.add_argument("--figures-dir", type=Path, default=root / "figures" / "boundary")
    parser.add_argument("--repeat-hits", type=int, default=40)
    parser.add_argument("--opposite-free", type=int, default=60)
    parser.add_argument("--unknown-row", type=int, default=None)
    parser.add_argument("--unknown-col", type=int, default=None)
    parser.add_argument("--no-figures", action="store_true")
    args = parser.parse_args()

    loaded = load_map(
        args.map_dir / "occupancy_grid.npz",
        args.map_dir / "map_metadata.json",
    )
    state = loaded.state
    spec = state.spec
    params = state.params
    args.out_dir.mkdir(parents=True, exist_ok=True)

    # An independent copy is used for every operation below.  The chosen cell
    # is unobserved so that the run starts at the prior, p=0.5.
    unknown_positions = np.argwhere(~state.observed)
    if args.unknown_row is not None and args.unknown_col is not None:
        cell = (args.unknown_row, args.unknown_col)
        if state.observed[cell]:
            raise SystemExit("requested boundary-test cell is already observed")
    else:
        cell = (int(unknown_positions[0][0]), int(unknown_positions[0][1]))
    row, col = cell

    operations = ["hit"] * args.repeat_hits + ["free"] * args.opposite_free
    records = probability_trace(state, row, col, operations)
    write_csv(args.out_dir / "repeat_conflict.csv", records, list(records[0].keys()))

    hit_records = records[: args.repeat_hits]
    free_records = records[args.repeat_hits :]
    first_hit_saturation = next(
        (
            r["step"]
            for r in hit_records
            if r["saturated"] and abs(r["l_after"] - params.l_max) <= 1e-12
        ),
        None,
    )
    first_free_saturation = next(
        (
            r["step"]
            for r in free_records
            if r["saturated"] and abs(r["l_after"] - params.l_min) <= 1e-12
        ),
        None,
    )
    summary = {
        "label": "algorithm_boundary",
        "purpose": "同一格重复命中后再加入相反证据，观察概率累积、饱和与观测标记",
        "map_dir": str(args.map_dir),
        "cell": {"row": row, "col": col},
        "independent_copy": True,
        "written_back_to_main_map": False,
        "initial_state": {
            "observed": bool(state.observed[row, col]),
            "log_odds": float(state.log_odds[row, col]),
            "probability": float(state.probabilities[row, col]),
            "n_free": int(state.n_free[row, col]),
            "n_hit": int(state.n_hit[row, col]),
        },
        "update_params": params.to_dict(),
        "operations": {"repeat_hits": args.repeat_hits, "opposite_free": args.opposite_free},
        "after_repeated_hits": {
            "log_odds": hit_records[-1]["l_after"],
            "probability": hit_records[-1]["p_after"],
            "observed": hit_records[-1]["observed_after"],
            "n_hit": hit_records[-1]["n_hit_after"],
            "n_free": hit_records[-1]["n_free_after"],
        },
        "after_opposite_free": {
            "log_odds": free_records[-1]["l_after"],
            "probability": free_records[-1]["p_after"],
            "observed": free_records[-1]["observed_after"],
            "n_hit": free_records[-1]["n_hit_after"],
            "n_free": free_records[-1]["n_free_after"],
        },
        "saturation": {
            "p_max": params.p_max,
            "p_min": params.p_min,
            "first_hit_saturation_step": first_hit_saturation,
            "first_free_saturation_step": first_free_saturation,
            "hit_saturated": any(r["saturated"] for r in hit_records),
            "free_saturated": any(r["saturated"] for r in free_records),
        },
        "note": "本测试只使用独立副本；主图 occupancy_grid.npz 没有被改写。",
    }
    dump_json(args.out_dir / "repeat_conflict_summary.json", summary)

    # Exact-cancellation comparison.  The main map happens to contain a natural
    # neutral cell; we also construct one on a fresh copy of the map.
    unknown_example = None
    neutral_example = None
    unknown_check_path = args.map_dir / "unknown_cell_check.json"
    if unknown_check_path.exists():
        unknown_check = load_json(unknown_check_path)
        unknown_example = unknown_check.get("unknown_example")
        neutral_example = unknown_check.get("observed_neutral_example")

    synthetic_neutral = None
    synthetic_positions = np.argwhere(~state.observed)
    synthetic_cell = None
    if len(synthetic_positions) > 1:
        # pick a different unobserved cell from the repeated-test cell
        for candidate in synthetic_positions:
            candidate_tuple = (int(candidate[0]), int(candidate[1]))
            if candidate_tuple != cell:
                synthetic_cell = candidate_tuple
                break
    elif len(synthetic_positions) == 1:
        synthetic_cell = (int(synthetic_positions[0][0]), int(synthetic_positions[0][1]))
    if synthetic_cell is not None:
        sr, sc = synthetic_cell
        synthetic_state = state.copy()
        synthetic_state.apply_cell(sr, sc, "hit")
        synthetic_state.apply_cell(sr, sc, "free")
        synthetic_state.apply_cell(sr, sc, "free")
        synthetic_neutral = {
            "cell": {"row": sr, "col": sc},
            "row": sr,
            "col": sc,
            "cell_center_x_m": spec.cell_center(sr, sc)[0],
            "cell_center_y_m": spec.cell_center(sr, sc)[1],
            "observed": bool(synthetic_state.observed[sr, sc]),
            "log_odds": float(synthetic_state.log_odds[sr, sc]),
            "probability": float(synthetic_state.probabilities[sr, sc]),
            "n_free": int(synthetic_state.n_free[sr, sc]),
            "n_hit": int(synthetic_state.n_hit[sr, sc]),
            "operations": ["hit", "free", "free"],
            "note": "独立副本上的精确相抵：+0.8 -0.4 -0.4 = 0；observed 仍为 True。",
        }

    figure_neutral = neutral_example if neutral_example is not None else synthetic_neutral
    unknown_vs_conflict = {
        "label": "algorithm_boundary",
        "unknown_cell": unknown_example,
        "natural_observed_neutral_cell": neutral_example,
        "synthetic_observed_neutral_cell": synthetic_neutral,
        "neutral_cell_used_for_figure": (
            "natural" if neutral_example is not None else "synthetic"
        ),
        "interpretation": "未知格与证据相抵格都可能显示 p=0.5；observed 掩码和 n_free/n_hit 计数使二者可区分。",
    }
    dump_json(args.out_dir / "unknown_vs_conflict.json", unknown_vs_conflict)
    if unknown_example and figure_neutral and not args.no_figures:
        render_unknown_vs_conflict(
            unknown_example,
            figure_neutral,
            args.figures_dir / "unknown_vs_conflict.png",
        )

    if not args.no_figures:
        render_probability_trace(
            records,
            args.figures_dir / "repeat_conflict.png",
            title="算法边界测试：重复命中后再加入相反证据",
            switch_step=args.repeat_hits,
        )

    print(f"boundary cell={cell} initial observed={state.observed[row, col]}")
    print(f"after {args.repeat_hits} hits: p={hit_records[-1]['p_after']:.6f} l={hit_records[-1]['l_after']:.6f} observed={hit_records[-1]['observed_after']}")
    print(f"first hit saturation step={first_hit_saturation}; first free saturation step={first_free_saturation}")
    print(f"after {args.opposite_free} free updates: p={free_records[-1]['p_after']:.6f} l={free_records[-1]['l_after']:.6f} observed={free_records[-1]['observed_after']}")
    print(f"natural neutral cell={neutral_example}")
    print(f"synthetic neutral cell={synthetic_neutral}")
    print(f"wrote {args.out_dir}")


if __name__ == "__main__":
    main()
