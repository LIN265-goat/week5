"""Run the complete Week5 pipeline.

The readback is launched as a separate Python process, as required by Task 3.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    config = json.loads((root / "config" / "week5.json").read_text(encoding="utf-8"))
    reconstruct = bool(config["input"].get("reconstruct_points_from_bag", True))
    src = root / "src"
    logs = root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / "run_all.log"
    summary = []
    t0 = time.time()

    def run(step: str, script: str, args: list[str]) -> None:
        command = [sys.executable, str(src / script), *args]
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        started = datetime.now().astimezone().isoformat()
        t = time.time()
        completed = subprocess.run(
            command,
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        duration = time.time() - t
        header = (
            f"\n===== {step} =====\n"
            f"time: {started}\n"
            f"command: {' '.join(command)}\n"
            f"returncode: {completed.returncode}  duration: {duration:.2f}s\n"
        )
        output = completed.stdout + ("\n[stderr]\n" + completed.stderr if completed.stderr else "")
        (logs / f"{step}.log").write_text(header + output, encoding="utf-8")
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(header + output)
        print(f"\n===== {step} (rc={completed.returncode}, {duration:.2f}s) =====")
        print(completed.stdout.rstrip())
        if completed.stderr:
            print("[stderr]")
            print(completed.stderr.rstrip())
        summary.append(
            {
                "step": step,
                "command": command,
                "returncode": completed.returncode,
                "duration_s": duration,
                "started": started,
            }
        )
        if completed.returncode != 0:
            raise SystemExit(f"step {step} failed with return code {completed.returncode}")

    log_path.write_text(
        f"Week5 run_all started {datetime.now().astimezone().isoformat()} pid={os.getpid()}\n",
        encoding="utf-8",
    )

    grid = config["grid"]
    upd = config["update"]
    task3 = config["task3"]
    retest = config["retest"]
    fig = config["figures"]
    base_dir = root / "results" / "base_0.05"
    retest_dir = root / "results" / "retest_0.10"

    run("selftest", "selftest.py", [])
    if reconstruct:
        run(
            "extract_beam_table",
            "extract_beam_table.py",
            ["--scan-index", str(config["input"]["scan_index"])],
        )
    else:
        run(
            "bag_inventory",
            "extract_beam_table.py",
            [
                "--inventory-only",
                "--scan-index",
                str(config["input"]["scan_index"]),
                "--selection-json",
                str(root / "results" / "bag_scan_selection.json"),
                "--scan-meta-json",
                str(root / "results" / "bag_scan_meta.json"),
                "--inventory-json",
                str(root / "results" / "bag_inventory.json"),
            ],
        )
    task1_common_args = [
        "--beams",
        str(root / "data" / "points_base.csv"),
        "--out-dir",
        str(base_dir),
        "--resolution",
        str(grid["resolution_m"]),
        "--margin",
        str(grid["margin_m"]),
        "--reference-frame",
        str(grid["reference_frame"]),
        "--handcheck-beam-id",
        str(config["task1"]["handcheck_beam_id"]),
    ]
    task1_common_args += ["--scan-meta", str(root / "data" / "scan_meta.json")]
    run("task1_base_0.05", "run_task1.py", task1_common_args)
    run(
        "task2_base_0.05",
        "run_task2.py",
        [
            "--beams",
            str(root / "data" / "points_base.csv"),
            "--task1-dir",
            str(base_dir),
            "--out-dir",
            str(base_dir),
            "--figures-dir",
            str(root / "figures" / "base"),
            "--prior",
            str(upd["prior"]),
            "--l-occ",
            str(upd["l_occ"]),
            "--l-free",
            str(upd["l_free"]),
            "--l-min",
            str(upd["l_min"]),
            "--l-max",
            str(upd["l_max"]),
            "--handcheck-beam-id",
            str(config["task1"]["handcheck_beam_id"]),
            "--pixels-per-meter",
            str(fig["pixels_per_meter"]),
            "--zoom-pixels-per-meter",
            str(fig["zoom_pixels_per_meter"]),
        ],
    )
    run(
        "readback_base_0.05",
        "readback_task3.py",
        [
            "--map-dir",
            str(base_dir),
            "--beams",
            str(root / "data" / "points_base.csv"),
            "--out-dir",
            str(base_dir / "readback"),
            "--figures-dir",
            str(root / "figures" / "base"),
            "--scoring-beam-id",
            str(task3["scoring_beam_id"]),
            "--offset-x",
            str(task3["offset_x_m"]),
            "--offset-y",
            str(task3["offset_y_m"]),
            "--pixels-per-meter",
            str(fig["pixels_per_meter"]),
        ],
    )
    run(
        "algorithm_boundary",
        "run_boundary_tests.py",
        [
            "--map-dir",
            str(base_dir),
            "--out-dir",
            str(root / "results" / "algorithm_boundary"),
            "--figures-dir",
            str(root / "figures" / "boundary"),
            "--repeat-hits",
            str(task3["repeat_hits"]),
            "--opposite-free",
            str(task3["opposite_free"]),
        ],
    )
    task1_retest_args = [
        "--beams",
        str(root / "data" / "points_base.csv"),
        "--out-dir",
        str(retest_dir),
        "--resolution",
        str(retest["resolution_m"]),
        "--margin",
        str(grid["margin_m"]),
        "--reference-frame",
        str(grid["reference_frame"]),
        "--handcheck-beam-id",
        str(config["task1"]["handcheck_beam_id"]),
    ]
    task1_retest_args += ["--scan-meta", str(root / "data" / "scan_meta.json")]
    run("task1_retest_0.10", "run_task1.py", task1_retest_args)
    run(
        "task2_retest_0.10",
        "run_task2.py",
        [
            "--beams",
            str(root / "data" / "points_base.csv"),
            "--task1-dir",
            str(retest_dir),
            "--out-dir",
            str(retest_dir),
            "--figures-dir",
            str(root / "figures" / "retest"),
            "--prior",
            str(upd["prior"]),
            "--l-occ",
            str(upd["l_occ"]),
            "--l-free",
            str(upd["l_free"]),
            "--l-min",
            str(upd["l_min"]),
            "--l-max",
            str(upd["l_max"]),
            "--handcheck-beam-id",
            str(config["task1"]["handcheck_beam_id"]),
            "--pixels-per-meter",
            str(fig["pixels_per_meter"]),
            "--zoom-pixels-per-meter",
            str(fig["zoom_pixels_per_meter"]),
        ],
    )
    run(
        "readback_retest_0.10",
        "readback_task3.py",
        [
            "--map-dir",
            str(retest_dir),
            "--beams",
            str(root / "data" / "points_base.csv"),
            "--out-dir",
            str(retest_dir / "readback"),
            "--figures-dir",
            str(root / "figures" / "retest"),
            "--scoring-beam-id",
            str(task3["scoring_beam_id"]),
            "--offset-x",
            str(task3["offset_x_m"]),
            "--offset-y",
            str(task3["offset_y_m"]),
            "--pixels-per-meter",
            str(fig["pixels_per_meter"]),
        ],
    )
    run(
        "compare_resolutions",
        "compare_resolutions.py",
        [
            "--base-dir",
            str(base_dir),
            "--retest-dir",
            str(retest_dir),
            "--out-dir",
            str(root / "results" / "comparison"),
            "--figures-dir",
            str(root / "figures" / "compare"),
            "--beam-id",
            str(task3["scoring_beam_id"]),
            "--pixels-per-meter",
            str(fig["pixels_per_meter"]),
        ],
    )

    total = time.time() - t0
    payload = {
        "started": datetime.fromtimestamp(time.time() - total).astimezone().isoformat(),
        "finished": datetime.now().astimezone().isoformat(),
        "duration_s": total,
        "reconstruct_points_from_bag": reconstruct,
        "steps": summary,
        "config": config,
    }
    (logs / "run_all_summary.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"\nAll steps completed in {total:.1f}s. Log: {log_path}")


if __name__ == "__main__":
    main()
