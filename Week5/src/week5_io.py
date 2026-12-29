"""Small I/O helpers shared by the Week5 scripts."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np

REQUIRED_BEAM_COLUMNS = (
    "beam_id",
    "origin_x_m",
    "origin_y_m",
    "hit_x_m",
    "hit_y_m",
)


def load_beams_csv(path: str | Path) -> list[dict]:
    path = Path(path)
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in REQUIRED_BEAM_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path}: missing required columns {missing}")
        beams = []
        seen = set()
        for line_no, row in enumerate(reader, start=2):
            beam_id = int(row["beam_id"])
            if beam_id in seen:
                raise ValueError(f"{path}:{line_no}: duplicate beam_id {beam_id}")
            seen.add(beam_id)
            values = {c: float(row[c]) for c in REQUIRED_BEAM_COLUMNS[1:]}
            if not all(math.isfinite(v) for v in values.values()):
                raise ValueError(f"{path}:{line_no}: non-finite coordinate")
            beams.append({"beam_id": beam_id, **values})
    if not beams:
        raise ValueError(f"{path}: no beams")
    return beams


def write_csv(path: str | Path, rows: Iterable[dict], fieldnames: Sequence[str]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def load_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _json_default(obj):
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    raise TypeError(f"not JSON serializable: {type(obj).__name__}")


def dump_json(path: str | Path, payload: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default) + "\n",
        encoding="utf-8",
    )
