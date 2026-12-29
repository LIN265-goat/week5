"""Small deterministic self-tests for the Week5 core algorithms."""

from __future__ import annotations

import json
import math
from pathlib import Path

from week5_core import (
    GridSpec,
    MapState,
    UpdateParams,
    apply_ray,
    logodds_to_prob,
    offset_cells_for_metres,
    probability_trace,
    traverse_segment_cells,
)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    results: list[dict] = []

    def check(name: str, condition: bool, detail: dict | None = None) -> None:
        results.append(
            {
                "name": name,
                "pass": bool(condition),
                "detail": detail or {},
            }
        )

    grid = GridSpec(1.0, 0.0, 0.0, 10, 10)
    check(
        "grid_floor_and_half_open_boundary",
        grid.xy_to_cell(0.0, 0.0) == (0, 0)
        and grid.xy_to_cell(9.999, 9.999) == (9, 9)
        and grid.xy_to_cell(10.0, 10.0) == (10, 10)
        and not grid.in_bounds(10, 10),
    )
    check(
        "grid_negative_index_guard",
        not grid.in_bounds(0, -1)
        and not grid.in_bounds(0, 10)
        and not grid.in_bounds(-1, 0)
        and not grid.in_bounds(10, 0),
    )
    check(
        "grid_cell_center_error_half_cell",
        all(
            abs(x - grid.cell_center(row, col)[0]) <= 0.5 + 1e-12
            and abs(y - grid.cell_center(row, col)[1]) <= 0.5 + 1e-12
            for x, y in [(0.0, 0.0), (0.5, 0.5), (9.999, 9.999)]
            for row, col in [grid.xy_to_cell(x, y)]
        ),
    )

    horizontal = traverse_segment_cells(grid, 0.5, 0.5, 9.5, 0.5)
    vertical = traverse_segment_cells(grid, 0.5, 0.5, 0.5, 9.5)
    diagonal = traverse_segment_cells(grid, 0.5, 0.5, 9.5, 9.5)
    corner = traverse_segment_cells(grid, 0.2, 0.2, 3.9, 3.9)
    check(
        "ray_traverse_horizontal_vertical_diagonal",
        len(horizontal) == 10
        and horizontal[0] == (0, 0)
        and horizontal[-1] == (0, 9)
        and len(vertical) == 10
        and vertical[-1] == (9, 0)
        and len(diagonal) == 10
        and diagonal[-1] == (9, 9),
    )
    check(
        "ray_traverse_corner_and_endpoint",
        corner[0] == (0, 0) and corner[-1] == (3, 3) and len(corner) == 4,
    )
    same_path = traverse_segment_cells(grid, 0.2, 0.2, 0.3, 0.3)
    check("ray_traverse_start_equals_end", same_path == [(0, 0)])

    params = UpdateParams()
    tiny = MapState.empty(GridSpec(1.0, 0.0, 0.0, 1, 1), params)
    path = apply_ray(tiny, 0, 0.2, 0.2, 0.3, 0.3)
    check(
        "same_cell_counts_one_hit_only",
        len(path) == 1
        and int(tiny.n_hit[0, 0]) == 1
        and int(tiny.n_free[0, 0]) == 0
        and bool(tiny.observed[0, 0])
        and math.isclose(float(tiny.log_odds[0, 0]), params.l_occ),
    )

    conflict = MapState.empty(GridSpec(1.0, 0.0, 0.0, 1, 1), params)
    conflict.apply_cell(0, 0, "hit")
    conflict.apply_cell(0, 0, "free")
    conflict.apply_cell(0, 0, "free")
    check(
        "exact_evidence_cancellation_keeps_observed",
        bool(conflict.observed[0, 0])
        and int(conflict.n_hit[0, 0]) == 1
        and int(conflict.n_free[0, 0]) == 2
        and abs(float(conflict.log_odds[0, 0])) < 1e-12
        and math.isclose(float(logodds_to_prob(conflict.log_odds[0, 0])), 0.5),
    )

    trace = probability_trace(
        MapState.empty(GridSpec(1.0, 0.0, 0.0, 1, 1), params),
        0,
        0,
        ["hit"] * 40 + ["free"] * 60,
    )
    check(
        "probability_saturation_bound",
        abs(trace[39]["p_after"] - params.p_max) < 1e-12
        and abs(trace[-1]["p_after"] - params.p_min) < 1e-12
        and trace[39]["saturated"]
        and trace[-1]["saturated"],
    )
    check(
        "offset_cells_integer",
        offset_cells_for_metres(0.05, 0.1, 0.3) == (6, 2)
        and offset_cells_for_metres(0.1, 0.1, 0.3) == (3, 1),
    )

    passed = sum(1 for r in results if r["pass"])
    payload = {
        "tests": results,
        "passed": passed,
        "total": len(results),
        "all_pass": passed == len(results),
    }
    out_path = root / "logs" / "selftest.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"selftest: {passed}/{len(results)} passed")
    for item in results:
        print(f"  [{'PASS' if item['pass'] else 'FAIL'}] {item['name']}")
    if not payload["all_pass"]:
        raise SystemExit("selftest failed")


if __name__ == "__main__":
    main()
