"""Week5 Task 1: convert actual beams to grid cells and test the boundaries."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np

from week5_core import GridSpec, grid_from_points, traverse_segment_cells
from week5_io import dump_json, load_beams_csv, load_json, write_csv


def build_boundary_cases(spec: GridSpec) -> list[dict]:
    col_one = int(round(1.0 / spec.resolution))
    cases = [
        ("lower_left_corner", spec.origin_x, spec.origin_y, 0, 0, True),
        (
            "negative_base_link_interior",
            -0.313,
            -0.217,
            math.floor((-0.313 - spec.origin_x) / spec.resolution),
            math.floor((-0.217 - spec.origin_y) / spec.resolution),
            True,
        ),
        ("below_origin_x", spec.origin_x - 1e-9, spec.origin_y + 1.0, -1, col_one, False),
        ("below_origin_y", spec.origin_x + 1.0, spec.origin_y - 1e-9, col_one, -1, False),
        (
            "below_origin_xy",
            spec.origin_x - 1e-9,
            spec.origin_y - 1e-9,
            -1,
            -1,
            False,
        ),
        (
            "upper_right_inside",
            spec.x_max - 1e-9,
            spec.y_max - 1e-9,
            spec.width - 1,
            spec.height - 1,
            True,
        ),
        (
            "upper_right_boundary",
            spec.x_max,
            spec.y_max,
            spec.width,
            spec.height,
            False,
        ),
        (
            "upper_right_outside",
            spec.x_max + 1e-9,
            spec.y_max + 1e-9,
            spec.width,
            spec.height,
            False,
        ),
        ("beyond_right", spec.x_max, spec.origin_y + 1.0, spec.width, col_one, False),
        ("beyond_top", spec.origin_x + 1.0, spec.y_max, col_one, spec.height, False),
        (
            "far_negative",
            spec.origin_x - 10.0123,
            spec.origin_y - 10.0171,
            int(math.floor(-10.0123 / spec.resolution)),
            int(math.floor(-10.0171 / spec.resolution)),
            False,
        ),
        (
            "negative_one_index_guard",
            spec.origin_x - 1e-9,
            spec.origin_y + 1.0,
            -1,
            col_one,
            False,
        ),
    ]
    rows = []
    for name, x, y, expected_col, expected_row, expected_in_bounds in cases:
        row, col = spec.xy_to_cell(x, y)
        in_bounds = spec.in_bounds(row, col)
        passed = (
            row == expected_row
            and col == expected_col
            and in_bounds == expected_in_bounds
        )
        rows.append(
            {
                "case": name,
                "x_m": f"{x:.12f}",
                "y_m": f"{y:.12f}",
                "row": row,
                "col": col,
                "in_bounds": in_bounds,
                "expected_row": expected_row,
                "expected_col": expected_col,
                "expected_in_bounds": expected_in_bounds,
                "pass": passed,
            }
        )
    if not all(r["pass"] for r in rows):
        raise AssertionError("a Task1 boundary test failed")
    return rows


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--beams", type=Path, default=root / "data" / "points_base.csv")
    parser.add_argument(
        "--scan-meta",
        type=Path,
        default=None,
        help="optional scan metadata used only for the informational angle/range columns",
    )
    parser.add_argument("--out-dir", type=Path, default=root / "results" / "base_0.05")
    parser.add_argument("--resolution", type=float, default=0.05)
    parser.add_argument("--margin", type=float, default=0.5)
    parser.add_argument("--reference-frame", default="base_link")
    parser.add_argument("--handcheck-beam-id", type=int, default=5)
    args = parser.parse_args()

    beams = load_beams_csv(args.beams)
    x = np.array(
        [b["origin_x_m"] for b in beams] + [b["hit_x_m"] for b in beams],
        dtype=np.float64,
    )
    y = np.array(
        [b["origin_y_m"] for b in beams] + [b["hit_y_m"] for b in beams],
        dtype=np.float64,
    )
    spec = grid_from_points(
        x,
        y,
        resolution=args.resolution,
        margin_m=args.margin,
        reference_frame=args.reference_frame,
    )
    if not spec.in_bounds(*spec.xy_to_cell(0.19, 0.0)):
        raise AssertionError("laser origin is not inside the grid")

    scan_meta = (
        load_json(args.scan_meta)
        if args.scan_meta is not None and args.scan_meta.exists()
        else None
    )

    table_rows = []
    max_origin_error = 0.0
    max_hit_error = 0.0
    same_cell_count = 0
    path_cells = []
    for beam in beams:
        ox, oy = beam["origin_x_m"], beam["origin_y_m"]
        hx, hy = beam["hit_x_m"], beam["hit_y_m"]
        origin_row, origin_col = spec.xy_to_cell(ox, oy)
        hit_row, hit_col = spec.xy_to_cell(hx, hy)
        if not (spec.in_bounds(origin_row, origin_col) and spec.in_bounds(hit_row, hit_col)):
            raise AssertionError(f"beam {beam['beam_id']} outside grid")
        origin_cx, origin_cy = spec.cell_center(origin_row, origin_col)
        hit_cx, hit_cy = spec.cell_center(hit_row, hit_col)
        origin_dx = ox - origin_cx
        origin_dy = oy - origin_cy
        hit_dx = hx - hit_cx
        hit_dy = hy - hit_cy
        origin_error = max(abs(origin_dx), abs(origin_dy))
        hit_error = max(abs(hit_dx), abs(hit_dy))
        if origin_error > max_origin_error:
            max_origin_error = origin_error
        if hit_error > max_hit_error:
            max_hit_error = hit_error
        path = traverse_segment_cells(spec, ox, oy, hx, hy)
        path_cells.append(len(path))
        same = origin_row == hit_row and origin_col == hit_col
        if same:
            same_cell_count += 1

        if scan_meta is not None and 0 <= beam["beam_id"] < scan_meta["beams"]:
            angle = scan_meta["angle_min_rad"] + beam["beam_id"] * scan_meta["angle_increment_rad"]
        else:
            angle = math.atan2(hy - oy, hx - ox)
        range_m = math.hypot(hx - ox, hy - oy)
        table_rows.append(
            {
                "beam_id": beam["beam_id"],
                "angle_rad": f"{angle:.9f}",
                "range_m": f"{range_m:.9f}",
                "origin_x_m": f"{ox:.9f}",
                "origin_y_m": f"{oy:.9f}",
                "hit_x_m": f"{hx:.9f}",
                "hit_y_m": f"{hy:.9f}",
                "origin_row": origin_row,
                "origin_col": origin_col,
                "hit_row": hit_row,
                "hit_col": hit_col,
                "origin_center_x_m": f"{origin_cx:.9f}",
                "origin_center_y_m": f"{origin_cy:.9f}",
                "origin_center_error_x_m": f"{abs(origin_dx):.9f}",
                "origin_center_error_y_m": f"{abs(origin_dy):.9f}",
                "origin_center_error_max_axis_m": f"{origin_error:.9f}",
                "hit_center_x_m": f"{hit_cx:.9f}",
                "hit_center_y_m": f"{hit_cy:.9f}",
                "hit_center_error_x_m": f"{abs(hit_dx):.9f}",
                "hit_center_error_y_m": f"{abs(hit_dy):.9f}",
                "hit_center_error_max_axis_m": f"{hit_error:.9f}",
                "path_cells": len(path),
                "start_equals_end": same,
            }
        )

    boundary_rows = build_boundary_cases(spec)

    raw_bounds = {
        "x_min": float(np.min(x)),
        "x_max": float(np.max(x)),
        "y_min": float(np.min(y)),
        "y_max": float(np.max(y)),
    }
    expanded_bounds = {
        "x_min": raw_bounds["x_min"] - args.margin,
        "x_max": raw_bounds["x_max"] + args.margin,
        "y_min": raw_bounds["y_min"] - args.margin,
        "y_max": raw_bounds["y_max"] + args.margin,
    }

    grid_params = {
        "reference_frame": args.reference_frame,
        "resolution_m_per_cell": spec.resolution,
        "margin_m": spec.margin_m,
        "beam_count": len(beams),
        "raw_point_bounds_m": raw_bounds,
        "expanded_bounds_before_alignment_m": expanded_bounds,
        "origin_xy_m": [spec.origin_x, spec.origin_y],
        "width_cells": spec.width,
        "height_cells": spec.height,
        "total_cells": spec.cell_count,
        "x_max_m": spec.x_max,
        "y_max_m": spec.y_max,
        "axis_mapping": {
            "x": "col = floor((x-origin_x)/resolution)",
            "y": "row = floor((y-origin_y)/resolution)",
            "storage": "array[row, col]; row=y, col=x",
        },
        "origin_rule": "origin_x=floor((x_min-margin)/res)*res; origin_y likewise",
        "size_rule": "width=floor((x_max+margin-origin_x)/res)+1; height likewise",
        "origin_center_readback": {
            "row_0_col_0_center_xy_m": list(spec.cell_center(0, 0)),
            "note": "cell index 0 is the lower-left cell; its center is not the origin corner",
        },
        "checks": {
            "all_beam_cells_in_bounds": True,
            "same_cell_beams": same_cell_count,
            "max_origin_center_error_axis_m": max_origin_error,
            "max_hit_center_error_axis_m": max_hit_error,
            "half_cell_m": spec.resolution / 2.0,
            "center_error_within_half_cell_per_axis": max(max_origin_error, max_hit_error)
            <= spec.resolution / 2.0,
            "path_cells_total": int(sum(path_cells)),
            "path_cells_min": int(min(path_cells)),
            "path_cells_max": int(max(path_cells)),
        },
        "boundary_tests": {
            "file": "boundary_tests.csv",
            "all_pass": all(row["pass"] for row in boundary_rows),
            "wrap_guard": {
                "col_minus_1_in_bounds": spec.in_bounds(0, -1),
                "col_width_in_bounds": spec.in_bounds(0, spec.width),
                "row_minus_1_in_bounds": spec.in_bounds(-1, 0),
                "row_height_in_bounds": spec.in_bounds(spec.height, 0),
                "note": "week5_core rejects out-of-bounds indices before array access; NumPy negative-index wrapping cannot occur.",
            },
        },
    }

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    dump_json(out_dir / "grid_params.json", grid_params)
    write_csv(
        out_dir / "beam_grid_table.csv",
        table_rows,
        list(table_rows[0].keys()),
    )
    write_csv(
        out_dir / "boundary_tests.csv",
        boundary_rows,
        list(boundary_rows[0].keys()),
    )

    # Hand-calculation beam: configured one if present, otherwise a beam that
    # hits negative base_link coordinates with a mid-length path.
    hand_row = next((r for r in table_rows if r["beam_id"] == args.handcheck_beam_id), None)
    if hand_row is None:
        hand_row = next(
            r
            for r in table_rows
            if float(r["hit_x_m"]) < 0
            and float(r["hit_y_m"]) < 0
            and 80 <= int(r["path_cells"]) <= 200
        )
    handcheck = {
        "beam_id": hand_row["beam_id"],
        "angle_rad_laser": float(hand_row["angle_rad"]),
        "range_m": float(hand_row["range_m"]),
        "origin_xy_m": [float(hand_row["origin_x_m"]), float(hand_row["origin_y_m"])],
        "hit_xy_m": [float(hand_row["hit_x_m"]), float(hand_row["hit_y_m"])],
        "origin_row_col": [int(hand_row["origin_row"]), int(hand_row["origin_col"])],
        "hit_row_col": [int(hand_row["hit_row"]), int(hand_row["hit_col"])],
        "origin_center_xy_m": [
            float(hand_row["origin_center_x_m"]),
            float(hand_row["origin_center_y_m"]),
        ],
        "hit_center_xy_m": [
            float(hand_row["hit_center_x_m"]),
            float(hand_row["hit_center_y_m"]),
        ],
        "origin_center_error_x_m": float(hand_row["origin_center_error_x_m"]),
        "origin_center_error_y_m": float(hand_row["origin_center_error_y_m"]),
        "origin_center_error_max_axis_m": float(hand_row["origin_center_error_max_axis_m"]),
        "hit_center_error_x_m": float(hand_row["hit_center_error_x_m"]),
        "hit_center_error_y_m": float(hand_row["hit_center_error_y_m"]),
        "hit_center_error_max_axis_m": float(hand_row["hit_center_error_max_axis_m"]),
        "path_cells": int(hand_row["path_cells"]),
        "start_equals_end": bool(hand_row["start_equals_end"]),
        "negative_coordinate_examples": [
            {
                "x_m": -0.313,
                "y_m": -0.217,
                "row": math.floor((-0.217 - spec.origin_y) / spec.resolution),
                "col": math.floor((-0.313 - spec.origin_x) / spec.resolution),
                "in_bounds": spec.in_bounds(
                    math.floor((-0.217 - spec.origin_y) / spec.resolution),
                    math.floor((-0.313 - spec.origin_x) / spec.resolution),
                ),
                "comment": "both base_link coordinates are negative but the map origin is more negative",
            }
        ],
        "formula_zero_based": "col=floor((x-origin_x)/res); row=floor((y-origin_y)/res)",
    }
    dump_json(out_dir / "handcheck_beam.json", handcheck)

    print(f"resolution={spec.resolution} m/cell margin={spec.margin_m} m")
    print(f"origin=({spec.origin_x:.6f},{spec.origin_y:.6f}) width={spec.width} height={spec.height}")
    print(f"grid cells={spec.cell_count} beams={len(beams)}")
    print(f"max per-axis origin/hit center error={max_origin_error:.6f}/{max_hit_error:.6f} m (half cell={spec.resolution/2:.6f})")
    print(f"boundary tests all pass: {all(row['pass'] for row in boundary_rows)}")
    print(f"handcheck beam={hand_row['beam_id']} cells={hand_row['path_cells']}")
    print(f"wrote {out_dir}")


if __name__ == "__main__":
    main()
