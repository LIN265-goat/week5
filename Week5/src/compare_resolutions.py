"""Compare the first 0.05 m round with the 0.10 m single-variable retest."""

from __future__ import annotations

import argparse
from pathlib import Path

from week5_core import load_map
from week5_io import dump_json, load_json, write_csv
from viz import render_resolution_comparison, render_score_bars


def comparison_row(map_dir: Path, label: str, beam_id: int) -> dict:
    grid = load_json(map_dir / "grid_params.json")
    stats = load_json(map_dir / "map_stats.json")
    score = load_json(map_dir / "readback" / "beam_score_compare.json")
    original = score["original"]
    offset = score["offset"]
    return {
        "round": label,
        "resolution_m_per_cell": grid["resolution_m_per_cell"],
        "width_cells": grid["width_cells"],
        "height_cells": grid["height_cells"],
        "total_cells": grid["total_cells"],
        "origin_x_m": grid["origin_xy_m"][0],
        "origin_y_m": grid["origin_xy_m"][1],
        "x_max_m": grid["x_max_m"],
        "y_max_m": grid["y_max_m"],
        "beam_count": grid["beam_count"],
        "observed_cells": stats["observed_cells"],
        "unknown_cells": stats["unknown_cells"],
        "observed_fraction": stats["observed_fraction"],
        "beam_id": beam_id,
        "scoring_beam_path_cells": score["path_cells"],
        "hit_cell_row": original["hit_cell_row"],
        "hit_cell_col": original["hit_cell_col"],
        "original_hit_probability": original["hit_probability"],
        "original_free_mean_probability": original["free_mean_probability"],
        "original_score": original["score"],
        "offset_x_m": offset["offset_x_m"],
        "offset_y_m": offset["offset_y_m"],
        "offset_rows": offset["offset_rows"],
        "offset_cols": offset["offset_cols"],
        "offset_hit_probability": offset["hit_probability"],
        "offset_free_mean_probability": offset["free_mean_probability"],
        "offset_score": offset["score"],
        "offset_hit_status": offset["hit_status"],
        "offset_free_cells_used": offset["free_cells_used"],
        "offset_free_cells_unknown": offset["free_cells_unknown"],
        "offset_free_cells_out_of_bounds": offset["free_cells_out_of_bounds"],
        "first_round_preserved": label == "first_round_0.05",
    }


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=root / "results" / "base_0.05")
    parser.add_argument("--retest-dir", type=Path, default=root / "results" / "retest_0.10")
    parser.add_argument("--out-dir", type=Path, default=root / "results" / "comparison")
    parser.add_argument("--figures-dir", type=Path, default=root / "figures" / "compare")
    parser.add_argument("--beam-id", type=int, default=5)
    parser.add_argument("--pixels-per-meter", type=float, default=120.0)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.figures_dir.mkdir(parents=True, exist_ok=True)

    rows = [
        comparison_row(args.base_dir, "first_round_0.05", args.beam_id),
        comparison_row(args.retest_dir, "retest_0.10", args.beam_id),
    ]
    write_csv(args.out_dir / "resolution_compare.csv", rows, list(rows[0].keys()))
    payload = {
        "beam_id": args.beam_id,
        "single_variable": "resolution (0.05 -> 0.10 m/cell); beams, margin, update parameters, scoring beam and physical offset are unchanged",
        "first_round_dir": "results/base_0.05",
        "retest_dir": "results/retest_0.10",
        "rows": rows,
        "note": "首轮结果保留在 results/base_0.05，复测结果单独保存在 results/retest_0.10；未覆盖首轮。",
    }
    dump_json(args.out_dir / "resolution_compare.json", payload)

    base_loaded = load_map(
        args.base_dir / "occupancy_grid.npz", args.base_dir / "map_metadata.json"
    )
    retest_loaded = load_map(
        args.retest_dir / "occupancy_grid.npz", args.retest_dir / "map_metadata.json"
    )
    render_resolution_comparison(
        base_loaded.state,
        retest_loaded.state,
        caption_a=(
            f"0.05 m/格：{rows[0]['width_cells']}×{rows[0]['height_cells']}"
            f"={rows[0]['total_cells']}，已观测 {rows[0]['observed_cells']}"
        ),
        caption_b=(
            f"0.10 m/格：{rows[1]['width_cells']}×{rows[1]['height_cells']}"
            f"={rows[1]['total_cells']}，已观测 {rows[1]['observed_cells']}"
        ),
        out_path=args.figures_dir / "resolution_side_by_side.png",
        pixels_per_meter=args.pixels_per_meter,
    )

    plot_rows = []
    for r in rows:
        plot_rows.append(
            {
                "label": f"{r['resolution_m_per_cell']:g} 原位置",
                "hit_probability": r["original_hit_probability"],
                "free_mean_probability": r["original_free_mean_probability"],
                "score": r["original_score"],
            }
        )
        plot_rows.append(
            {
                "label": f"{r['resolution_m_per_cell']:g} 偏移",
                "hit_probability": r["offset_hit_probability"],
                "free_mean_probability": r["offset_free_mean_probability"],
                "score": r["offset_score"],
            }
        )
    render_score_bars(
        plot_rows,
        args.figures_dir / "score_by_resolution.png",
        title=f"同一束 beam {args.beam_id}：两种分辨率下的原位置/偏移评分",
        subtitle="偏移均为同一物理位移；评分 = p(hit) - mean(p(free))",
    )

    print("resolution comparison")
    for r in rows:
        print(
            f"{r['round']}: res={r['resolution_m_per_cell']} grid={r['width_cells']}x{r['height_cells']} "
            f"cells={r['total_cells']} observed={r['observed_cells']} path={r['scoring_beam_path_cells']} "
            f"score={r['original_score']:.6f}/{r['offset_score']:.6f}"
        )
    print(f"wrote {args.out_dir}")
    print(f"wrote {args.figures_dir}")


if __name__ == "__main__":
    main()
