"""Reconstruct the Week4 ``points_base.csv`` table from the supplied ROS bag.

The Week5 zip did not contain the student's Week4 CSV.  This script provides a
transparent, repeatable reconstruction from one real ``/scan`` frame and the
``base_link -> laser_frame`` TF at that time.  It also dumps a full bag/TF
inventory that is useful for the Week6 handover.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rosbag_lite import (
    LaserScan,
    Odometry,
    TransformStamped,
    iter_bag_messages,
    parse_laserscan,
    parse_odometry,
    parse_tfmessage,
    quaternion_yaw,
    transform_point_2d,
)

LOCAL_TZ = timezone(timedelta(hours=8))


def iso_time(sec: int, nsec: int | None = None) -> str:
    return datetime.fromtimestamp(sec + (nsec or 0) * 1e-9, tz=LOCAL_TZ).isoformat()


def normalise_frame(name: str) -> str:
    return name.lstrip("/")


def parse_bag(path: Path) -> dict:
    scans: list[LaserScan] = []
    tfs: list[TransformStamped] = []
    tf_statics: list[TransformStamped] = []
    odoms: list[Odometry] = []
    topic_stats: dict[str, dict] = {}

    for msg in iter_bag_messages(path):
        stats = topic_stats.setdefault(
            msg.topic,
            {
                "count": 0,
                "type": msg.msg_type,
                "first_bag_time": None,
                "last_bag_time": None,
                "first_bag_ns": None,
                "last_bag_ns": None,
            },
        )
        stats["count"] += 1
        if stats["first_bag_ns"] is None or msg.bag_time_ns < stats["first_bag_ns"]:
            stats["first_bag_ns"] = msg.bag_time_ns
            stats["first_bag_time"] = [msg.bag_time_sec, msg.bag_time_nsec]
        if stats["last_bag_ns"] is None or msg.bag_time_ns > stats["last_bag_ns"]:
            stats["last_bag_ns"] = msg.bag_time_ns
            stats["last_bag_time"] = [msg.bag_time_sec, msg.bag_time_nsec]

        if msg.topic == "/scan":
            scans.append(parse_laserscan(msg.data))
        elif msg.topic == "/tf":
            tfs.extend(parse_tfmessage(msg.data))
        elif msg.topic == "/tf_static":
            tf_statics.extend(parse_tfmessage(msg.data))
        elif msg.topic == "/odom":
            odoms.append(parse_odometry(msg.data))
    return {
        "scans": scans,
        "tfs": tfs,
        "tf_statics": tf_statics,
        "odoms": odoms,
        "topic_stats": topic_stats,
    }


def choose_transform(
    scan: LaserScan, transforms: list[TransformStamped]
) -> tuple[TransformStamped, int, bool]:
    scan_frame = normalise_frame(scan.frame_id)
    candidates = [
        t
        for t in transforms
        if normalise_frame(t.child) == scan_frame
        and normalise_frame(t.parent) == "base_link"
    ]
    if not candidates:
        raise RuntimeError(f"no base_link -> {scan_frame} transform in the bag")
    before = [t for t in candidates if t.stamp_ns <= scan.stamp_ns]
    covered = bool(before)
    chosen = (
        max(before, key=lambda t: t.stamp_ns)
        if covered
        else min(candidates, key=lambda t: t.stamp_ns)
    )
    return chosen, len(candidates), covered


def transform_audit(tfs: list[TransformStamped]) -> dict:
    by_pair: dict[tuple[str, str], list[TransformStamped]] = defaultdict(list)
    for t in tfs:
        by_pair[(normalise_frame(t.parent), normalise_frame(t.child))].append(t)
    pairs = {}
    for (parent, child), items in sorted(by_pair.items()):
        timestamps = [t.stamp_ns for t in items]
        trans = {
            (round(t.tx, 9), round(t.ty, 9), round(t.tz, 9)) for t in items
        }
        quats = {
            (round(t.qx, 9), round(t.qy, 9), round(t.qz, 9), round(t.qw, 9))
            for t in items
        }
        pairs[f"{parent}->{child}"] = {
            "count": len(items),
            "unique_translations": len(trans),
            "unique_rotations": len(quats),
            "translation": list(next(iter(trans))) if len(trans) == 1 else None,
            "quaternion": list(next(iter(quats))) if len(quats) == 1 else None,
            "yaw_rad": quaternion_yaw(*next(iter(quats))) if len(quats) == 1 else None,
            "first_header_stamp": iso_time(*divmod(min(timestamps), 1_000_000_000)),
            "last_header_stamp": iso_time(*divmod(max(timestamps), 1_000_000_000)),
        }
    return pairs


def build_inventory(bag_path: Path, bag: dict) -> dict:
    scans: list[LaserScan] = bag["scans"]
    odoms: list[Odometry] = bag["odoms"]
    tfs: list[TransformStamped] = bag["tfs"]
    tf_statics: list[TransformStamped] = bag["tf_statics"]

    topics = {}
    for topic, stats in sorted(bag["topic_stats"].items()):
        topics[topic] = {
            "count": stats["count"],
            "type": stats["type"],
            "first_bag_time": stats["first_bag_time"],
            "last_bag_time": stats["last_bag_time"],
            "first_bag_time_local": iso_time(*stats["first_bag_time"]),
            "last_bag_time_local": iso_time(*stats["last_bag_time"]),
        }

    def valid_count(scan: LaserScan) -> int:
        return sum(
            1
            for r in scan.ranges
            if math.isfinite(r) and scan.range_min <= r <= scan.range_max
        )

    scan_valid = [valid_count(s) for s in scans]
    first_odom, last_odom = odoms[0], odoms[-1]
    start_x, start_y = first_odom.x, first_odom.y
    max_disp = max(math.hypot(o.x - start_x, o.y - start_y) for o in odoms)

    frames = sorted(
        {
            normalise_frame(frame)
            for scan in scans
            for frame in [scan.frame_id]
        }
        | {normalise_frame(t.parent) for t in tfs + tf_statics}
        | {normalise_frame(t.child) for t in tfs + tf_statics}
        | {normalise_frame(o.frame_id) for o in odoms}
        | {normalise_frame(o.child_frame_id) for o in odoms}
    )

    static_items = [
        {
            "parent": normalise_frame(t.parent),
            "child": normalise_frame(t.child),
            "translation": [t.tx, t.ty, t.tz],
            "quaternion": [t.qx, t.qy, t.qz, t.qw],
            "yaw_rad": quaternion_yaw(t.qx, t.qy, t.qz, t.qw),
            "header_stamp": iso_time(t.stamp_sec, t.stamp_nsec),
        }
        for t in tf_statics
    ]

    return {
        "bag": {
            "file": bag_path.name,
            "size_bytes": bag_path.stat().st_size,
            "path_in_package": str(bag_path),
        },
        "topics": topics,
        "frames": frames,
        "scan_summary": {
            "count": len(scans),
            "frame_ids": sorted({s.frame_id for s in scans}),
            "time_first": iso_time(scans[0].stamp_sec, scans[0].stamp_nsec),
            "time_last": iso_time(scans[-1].stamp_sec, scans[-1].stamp_nsec),
            "duration_s": (
                scans[-1].stamp_sec
                + scans[-1].stamp_nsec * 1e-9
                - scans[0].stamp_sec
                - scans[0].stamp_nsec * 1e-9
            ),
            "beams_per_scan": len(scans[0].ranges),
            "angle_min_rad": scans[0].angle_min,
            "angle_max_rad": scans[0].angle_max,
            "angle_increment_rad": scans[0].angle_increment,
            "range_min_m": scans[0].range_min,
            "range_max_m": scans[0].range_max,
            "valid_beams_min": min(scan_valid),
            "valid_beams_max": max(scan_valid),
            "valid_beams_mean": sum(scan_valid) / len(scan_valid),
            "valid_beams_first": scan_valid[0],
            "valid_beams_per_scan": scan_valid,
        },
        "odometry_summary": {
            "count": len(odoms),
            "frame": normalise_frame(first_odom.frame_id),
            "child_frame": normalise_frame(first_odom.child_frame_id),
            "time_first": iso_time(first_odom.stamp_sec, first_odom.stamp_nsec),
            "time_last": iso_time(last_odom.stamp_sec, last_odom.stamp_nsec),
            "start_xy_m": [first_odom.x, first_odom.y],
            "start_yaw_rad": quaternion_yaw(
                first_odom.qx, first_odom.qy, first_odom.qz, first_odom.qw
            ),
            "end_xy_m": [last_odom.x, last_odom.y],
            "end_yaw_rad": quaternion_yaw(
                last_odom.qx, last_odom.qy, last_odom.qz, last_odom.qw
            ),
            "max_xy_displacement_m": max_disp,
        },
        "tf_pairs": transform_audit(tfs),
        "tf_static": static_items,
        "handover_placeholders": {
            "采集人": "待组长填写",
            "场地": "待组长填写",
            "录制日期": "以 bag 时间戳为准",
            "备注": "Week5 压缩包未附采集人/场地信息；本文件给出可从 bag 核对的帧名、时间覆盖与外参。",
        },
    }


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bag", type=Path, default=root / "data" / "week5_laser.bag")
    parser.add_argument(
        "--scan-index",
        type=int,
        default=2,
        help="scan index to reconstruct Week4 table from; default 2 is the first frame with a preceding base_link->laser_frame TF in this bag",
    )
    parser.add_argument("--out-csv", type=Path, default=root / "data" / "points_base.csv")
    parser.add_argument(
        "--selection-json", type=Path, default=root / "data" / "scan_selection.json"
    )
    parser.add_argument("--scan-meta-json", type=Path, default=root / "data" / "scan_meta.json")
    parser.add_argument(
        "--inventory-json", type=Path, default=root / "results" / "bag_inventory.json"
    )
    parser.add_argument(
        "--inventory-only",
        action="store_true",
        help="only write bag inventory/selection metadata; do not overwrite points_base.csv or scan_meta.json",
    )
    args = parser.parse_args()
    if args.inventory_only:
        # Never let an inventory-only run overwrite the personal Week4 table
        # or its metadata when the caller used the defaults.
        if args.selection_json == root / "data" / "scan_selection.json":
            args.selection_json = root / "results" / "bag_scan_selection.json"
        if args.scan_meta_json == root / "data" / "scan_meta.json":
            args.scan_meta_json = root / "results" / "bag_scan_meta.json"

    bag = parse_bag(args.bag)
    scans: list[LaserScan] = bag["scans"]
    if not (0 <= args.scan_index < len(scans)):
        raise SystemExit(f"scan index {args.scan_index} outside 0..{len(scans)-1}")
    scan = scans[args.scan_index]
    laser_tf, candidate_count, tf_covered = choose_transform(scan, bag["tfs"])
    tf_lag_s = (scan.stamp_ns - laser_tf.stamp_ns) / 1e9
    laser_yaw = quaternion_yaw(laser_tf.qx, laser_tf.qy, laser_tf.qz, laser_tf.qw)

    origin_x, origin_y = transform_point_2d(
        0.0,
        0.0,
        laser_tf.tx,
        laser_tf.ty,
        laser_tf.qx,
        laser_tf.qy,
        laser_tf.qz,
        laser_tf.qw,
    )

    rows = []
    invalid = []
    for beam_id, r in enumerate(scan.ranges):
        if not (math.isfinite(r) and scan.range_min <= r <= scan.range_max):
            invalid.append(
                {
                    "beam_id": beam_id,
                    "range_m": r if math.isfinite(r) else str(r),
                    "reason": "non-finite"
                    if not math.isfinite(r)
                    else "outside range_min/range_max",
                }
            )
            continue
        angle = scan.angle_min + beam_id * scan.angle_increment
        lx = r * math.cos(angle)
        ly = r * math.sin(angle)
        hit_x, hit_y = transform_point_2d(
            lx,
            ly,
            laser_tf.tx,
            laser_tf.ty,
            laser_tf.qx,
            laser_tf.qy,
            laser_tf.qz,
            laser_tf.qw,
        )
        rows.append(
            {
                "beam_id": beam_id,
                "origin_x_m": origin_x,
                "origin_y_m": origin_y,
                "hit_x_m": hit_x,
                "hit_y_m": hit_y,
            }
        )

    if not args.inventory_only:
        args.out_csv.parent.mkdir(parents=True, exist_ok=True)
        with args.out_csv.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=["beam_id", "origin_x_m", "origin_y_m", "hit_x_m", "hit_y_m"],
                lineterminator="\n",
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        "beam_id": row["beam_id"],
                        "origin_x_m": f"{row['origin_x_m']:.9f}",
                        "origin_y_m": f"{row['origin_y_m']:.9f}",
                        "hit_x_m": f"{row['hit_x_m']:.9f}",
                        "hit_y_m": f"{row['hit_y_m']:.9f}",
                    }
                )

    valid_values = [r for r in scan.ranges if math.isfinite(r) and scan.range_min <= r <= scan.range_max]
    selection = {
        "source": {
            "bag": str(args.bag.relative_to(root)) if args.bag.is_relative_to(root) else str(args.bag),
            "bag_size_bytes": args.bag.stat().st_size,
            "note": (
                f"从本 bag 的第 {args.scan_index} 帧 /scan 按 Week4 规则重建的参考射线表"
                "（默认选首个有前置 base_link->laser_frame TF 的帧）；Week5 主任务使用的是本人 "
                "Week4 表 data/points_base.csv，本结果只用于 bag 审计/Week6 交接。"
            ),
        },
        "selected_scan": {
            "index_in_bag": args.scan_index,
            "seq": scan.seq,
            "stamp_sec": scan.stamp_sec,
            "stamp_nsec": scan.stamp_nsec,
            "stamp_local": iso_time(scan.stamp_sec, scan.stamp_nsec),
            "frame_id": scan.frame_id,
            "beams": len(scan.ranges),
            "valid_beams": len(rows),
            "invalid_beams": len(invalid),
            "angle_min_rad": scan.angle_min,
            "angle_max_rad": scan.angle_max,
            "angle_increment_rad": scan.angle_increment,
            "scan_time_s": scan.scan_time,
            "range_min_m": scan.range_min,
            "range_max_m": scan.range_max,
            "valid_range_min_m": min(valid_values) if valid_values else None,
            "valid_range_max_m": max(valid_values) if valid_values else None,
            "invalid_reasons": Counter(i["reason"] for i in invalid),
        },
        "laser_transform": {
            "parent": laser_tf.parent,
            "child": laser_tf.child,
            "header_stamp_local": iso_time(laser_tf.stamp_sec, laser_tf.stamp_nsec),
            "translation_m": [laser_tf.tx, laser_tf.ty, laser_tf.tz],
            "quaternion": [laser_tf.qx, laser_tf.qy, laser_tf.qz, laser_tf.qw],
            "yaw_rad": laser_yaw,
            "candidate_count": candidate_count,
            "tf_stamp_at_or_before_scan": tf_covered,
            "tf_lag_s": tf_lag_s,
            "selection_rule": "latest base_link->laser_frame header stamp <= scan header stamp; if none exists, earliest transform (constant extrinsic in this bag)",
        },
        "output": {
            "csv": None
            if args.inventory_only
            else (
                str(args.out_csv.relative_to(root))
                if args.out_csv.is_relative_to(root)
                else str(args.out_csv)
            ),
            "columns": ["beam_id", "origin_x_m", "origin_y_m", "hit_x_m", "hit_y_m"],
            "row_count": len(rows),
            "beam_ids_are_original": True,
            "written": not args.inventory_only,
        },
    }
    selection["selected_scan"]["invalid_reasons"] = dict(selection["selected_scan"]["invalid_reasons"])

    args.selection_json.parent.mkdir(parents=True, exist_ok=True)
    args.selection_json.write_text(
        json.dumps(selection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    scan_meta = {
        "scan_index": args.scan_index,
        "seq": scan.seq,
        "stamp_sec": scan.stamp_sec,
        "stamp_nsec": scan.stamp_nsec,
        "frame_id": scan.frame_id,
        "angle_min_rad": scan.angle_min,
        "angle_max_rad": scan.angle_max,
        "angle_increment_rad": scan.angle_increment,
        "time_increment_s": scan.time_increment,
        "scan_time_s": scan.scan_time,
        "range_min_m": scan.range_min,
        "range_max_m": scan.range_max,
        "beams": len(scan.ranges),
        "valid_beams": len(rows),
    }
    args.scan_meta_json.parent.mkdir(parents=True, exist_ok=True)
    args.scan_meta_json.write_text(
        json.dumps(scan_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    inventory = build_inventory(args.bag, bag)
    inventory["selected_scan"] = selection["selected_scan"]
    inventory["laser_transform"] = selection["laser_transform"]
    args.inventory_json.parent.mkdir(parents=True, exist_ok=True)
    args.inventory_json.write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"bag messages: { {k: v['count'] for k, v in inventory['topics'].items()} }")
    print(
        f"selected scan index={args.scan_index} seq={scan.seq} "
        f"valid={len(rows)}/{len(scan.ranges)}"
    )
    print(
        f"laser transform: t=({laser_tf.tx:.6f},{laser_tf.ty:.6f},{laser_tf.tz:.6f}) "
        f"yaw={laser_yaw:.9f} rad ({math.degrees(laser_yaw):.6f} deg)"
    )
    if not args.inventory_only:
        print(f"wrote {args.out_csv} ({len(rows)} rows)")
    else:
        print("inventory-only mode: points CSV was not written")
    print(f"wrote {args.selection_json}")
    print(f"wrote {args.scan_meta_json}")
    print(f"wrote {args.inventory_json}")


if __name__ == "__main__":
    main()
