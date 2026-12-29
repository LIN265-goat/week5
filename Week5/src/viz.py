"""Pillow-based figures for the Week5 report (no matplotlib required)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from week5_core import GridSpec, MapState, logodds_to_prob

# label ids: 0 unknown, 1 free, 2 occupied, 3 observed neutral/conflict
COLORS = {
    0: (112, 112, 112),
    1: (250, 250, 250),
    2: (0, 0, 0),
    3: (70, 130, 180),
}
LEGEND_ITEMS = [
    (COLORS[0], "未知（未观测）"),
    (COLORS[1], "空闲（p<0.5）"),
    (COLORS[2], "占用（p>0.5）"),
    (COLORS[3], "已观测但证据相抵（p=0.5）"),
]

FONT_CANDIDATES = {
    False: [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\arial.ttf",
    ],
    True: [
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ],
}


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES[bold]:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def classify_map(state: MapState) -> np.ndarray:
    labels = np.zeros((state.spec.height, state.spec.width), dtype=np.uint8)
    observed = state.observed
    prior = state.params.prior_log_odds
    l = state.log_odds
    labels[observed & (l < prior - 1e-12)] = 1
    labels[observed & (l > prior + 1e-12)] = 2
    labels[observed & (np.abs(l - prior) <= 1e-12)] = 3
    return labels


def _class_rgb(labels: np.ndarray) -> np.ndarray:
    rgb = np.zeros((labels.shape[0], labels.shape[1], 3), dtype=np.uint8)
    for key, color in COLORS.items():
        rgb[labels == key] = color
    return rgb


def _crop_box(spec: GridSpec, crop: tuple[int, int, int, int] | None) -> tuple[int, int, int, int]:
    if crop is None:
        return (0, spec.width, 0, spec.height)
    c0, c1, r0, r1 = crop
    if not (0 <= c0 < c1 <= spec.width and 0 <= r0 < r1 <= spec.height):
        raise ValueError(f"invalid crop {crop} for grid {spec.width}x{spec.height}")
    return crop


def _panel_image(
    state: MapState, crop: tuple[int, int, int, int], pixels_per_meter: float
) -> tuple[Image.Image, float, float, tuple[int, int, int, int]]:
    """Return a cropped class image and its px/cell scales."""
    c0, c1, r0, r1 = crop
    labels = classify_map(state)
    sub = labels[r0:r1, c0:c1]
    rgb = _class_rgb(sub)
    # row 0 is the bottom; flip so image y grows downward.
    img = Image.fromarray(np.flipud(rgb), mode="RGB")
    target_w = max(1, int(round((c1 - c0) * state.spec.resolution * pixels_per_meter)))
    target_h = max(1, int(round((r1 - r0) * state.spec.resolution * pixels_per_meter)))
    if img.size != (target_w, target_h):
        img = img.resize((target_w, target_h), Image.Resampling.NEAREST)
    return img, target_w / (c1 - c0), target_h / (r1 - r0), crop


def _world_to_pixel(
    spec: GridSpec, crop: tuple[int, int, int, int], scale_x: float, scale_y: float, x: float, y: float
) -> tuple[float, float]:
    c0, c1, r0, r1 = crop
    col = (x - spec.origin_x) / spec.resolution
    row = (y - spec.origin_y) / spec.resolution
    return (col - c0) * scale_x, (r1 - row) * scale_y


def _draw_legend(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    font_regular: ImageFont.ImageFont,
    extra_items: Sequence[tuple[tuple[int, int, int], str]] = (),
    swatch: int = 18,
    row_height: int = 28,
    max_width: int | None = None,
) -> int:
    items = list(LEGEND_ITEMS) + list(extra_items)
    line_items: list[list[tuple[tuple[int, int, int], str]]] = []
    current: list[tuple[tuple[int, int, int], str]] = []
    current_width = 0
    text_font = font_regular
    for color, label in items:
        text_w = draw.textlength(label, font=text_font)
        width = swatch + 8 + text_w + 28
        if max_width is not None and current and current_width + width > max_width:
            line_items.append(current)
            current = []
            current_width = 0
        current.append((color, label))
        current_width += width
    if current:
        line_items.append(current)
    cursor_y = y
    for line in line_items:
        cursor_x = x
        for color, label in line:
            draw.rectangle(
                [cursor_x, cursor_y, cursor_x + swatch, cursor_y + swatch],
                fill=color,
                outline=(60, 60, 60),
            )
            draw.text(
                (cursor_x + swatch + 8, cursor_y - 2),
                label,
                fill=(20, 20, 20),
                font=text_font,
            )
            cursor_x += swatch + 8 + int(draw.textlength(label, font=text_font)) + 28
        cursor_y += row_height
    return cursor_y


def render_occupancy_map(
    state: MapState,
    path: Sequence[tuple[int, int]] | None,
    out_path: str | Path,
    title: str,
    subtitle: str,
    crop: tuple[int, int, int, int] | None = None,
    pixels_per_meter: float = 25.0,
    draw_path_cells: bool = False,
    ray_label: str = "所查射线",
    ray_width: int = 2,
    scale_bar_m: float | None = None,
    ray_start_xy: tuple[float, float] | None = None,
    ray_end_xy: tuple[float, float] | None = None,
) -> None:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    crop = _crop_box(state.spec, crop)
    panel, scale_x, scale_y, crop = _panel_image(state, crop, pixels_per_meter)
    margin = 20
    header_h = 78
    legend_h = 112
    width = max(panel.width + 2 * margin, 680)
    height = header_h + panel.height + legend_h + 2 * margin
    canvas = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    title_font = font(23, bold=True)
    subtitle_font = font(13)
    legend_font = font(14)
    draw.text((margin, 16), title, fill=(0, 0, 0), font=title_font)
    draw.text((margin, 50), subtitle, fill=(40, 40, 40), font=subtitle_font)
    x0 = (width - panel.width) // 2
    y0 = header_h
    canvas.paste(panel, (x0, y0))
    draw.rectangle(
        [x0 - 1, y0 - 1, x0 + panel.width, y0 + panel.height],
        outline=(0, 0, 0),
        width=1,
    )

    c0, c1, r0, r1 = crop
    if path:
        if draw_path_cells:
            for row, col in path:
                if not (c0 <= col < c1 and r0 <= row < r1):
                    continue
                px0 = x0 + (col - c0) * scale_x
                px1 = x0 + (col + 1 - c0) * scale_x
                py1 = y0 + (r1 - row) * scale_y
                py0 = y0 + (r1 - row - 1) * scale_y
                draw.rectangle(
                    [px0, py0, px1, py1], outline=(255, 150, 0), width=1
                )
        # draw the actual ray from beam origin to hit point
        if ray_start_xy is None:
            ray_start_xy = state.spec.cell_center(*path[0])
        if ray_end_xy is None:
            ray_end_xy = state.spec.cell_center(*path[-1])
        sx, sy = ray_start_xy
        ex, ey = ray_end_xy
        px0, py0 = _world_to_pixel(state.spec, crop, scale_x, scale_y, sx, sy)
        px1, py1 = _world_to_pixel(state.spec, crop, scale_x, scale_y, ex, ey)
        draw.line(
            [(x0 + px0, y0 + py0), (x0 + px1, y0 + py1)],
            fill=(230, 40, 30),
            width=ray_width,
        )
        # origin and hit markers
        for (px, py), color, radius in [
            ((px0, py0), (0, 90, 220), 4),
            ((px1, py1), (230, 40, 30), 4),
        ]:
            draw.ellipse(
                [x0 + px - radius, y0 + py - radius, x0 + px + radius, y0 + py + radius],
                fill=color,
                outline=(255, 255, 255),
            )
        # label the hit point
        draw.text(
            (x0 + px1 + 7, y0 + py1 - 9),
            ray_label,
            fill=(200, 20, 10),
            font=font(12, bold=True),
        )

    if scale_bar_m is not None:
        bar_px = scale_bar_m * pixels_per_meter
        bx = x0 + 16
        by = y0 + panel.height - 22
        draw.rectangle([bx - 6, by - 18, bx + bar_px + 50, by + 12], fill=(255, 255, 255))
        draw.line([(bx, by), (bx + bar_px, by)], fill=(0, 0, 0), width=3)
        draw.line([(bx, by - 5), (bx, by + 5)], fill=(0, 0, 0), width=2)
        draw.line([(bx + bar_px, by - 5), (bx + bar_px, by + 5)], fill=(0, 0, 0), width=2)
        draw.text((bx, by - 20), f"{scale_bar_m:g} m", fill=(0, 0, 0), font=font(12))

    legend_y = y0 + panel.height + 18
    _draw_legend(
        draw,
        margin,
        legend_y,
        legend_font,
        extra_items=[((230, 40, 30), ray_label)],
        max_width=width - 2 * margin,
    )
    canvas.save(out_path)


def _labels_figure(
    title: str,
    subtitle: str,
    panels: list[tuple[Image.Image, str]],
    out_path: str | Path,
    legend: bool = True,
    margin: int = 20,
) -> None:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    title_font = font(23, bold=True)
    subtitle_font = font(13)
    caption_font = font(14)
    panel_gap = 26
    header_h = 78
    caption_h = 34
    legend_h = 112 if legend else 0
    width = max(
        margin * 2 + sum(p.width for p, _ in panels) + panel_gap * (len(panels) - 1),
        680,
    )
    max_panel_h = max(p.height for p, _ in panels)
    height = header_h + max_panel_h + caption_h + legend_h + 2 * margin
    canvas = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text((margin, 16), title, fill=(0, 0, 0), font=title_font)
    draw.text((margin, 50), subtitle, fill=(40, 40, 40), font=subtitle_font)
    total_w = sum(p.width for p, _ in panels) + panel_gap * (len(panels) - 1)
    x = max(margin, (width - total_w) // 2)
    y = header_h
    for panel, caption in panels:
        canvas.paste(panel, (x, y))
        draw.rectangle(
            [x - 1, y - 1, x + panel.width, y + panel.height],
            outline=(0, 0, 0),
            width=1,
        )
        draw.text((x, y + panel.height + 8), caption, fill=(20, 20, 20), font=caption_font)
        x += panel.width + panel_gap
    if legend:
        _draw_legend(draw, margin, y + max_panel_h + caption_h + 8, font(14), max_width=width - 2 * margin)
    canvas.save(out_path)


def render_resolution_comparison(
    state_a: MapState,
    state_b: MapState,
    caption_a: str,
    caption_b: str,
    out_path: str | Path,
    pixels_per_meter: float = 25.0,
) -> None:
    panel_a, _, _, _ = _panel_image(state_a, (0, state_a.spec.width, 0, state_a.spec.height), pixels_per_meter)
    panel_b, _, _, _ = _panel_image(state_b, (0, state_b.spec.width, 0, state_b.spec.height), pixels_per_meter)
    _labels_figure(
        "分辨率单变量复测：同一射线表从原表重建",
        "左：首轮 0.05 m/格；右：复测 0.10 m/格。颜色定义见下方图例。",
        [(panel_a, caption_a), (panel_b, caption_b)],
        out_path,
    )


# ---------------------------------------------------------------------------
# Simple line/bar charts
# ---------------------------------------------------------------------------
def _nice_ticks(lo: float, hi: float, count: int = 5) -> list[float]:
    if hi <= lo:
        return [lo]
    raw = (hi - lo) / count
    magnitude = 10 ** math.floor(math.log10(raw))
    candidates = [1, 2, 2.5, 5, 10]
    step = min(candidates, key=lambda c: abs(c * magnitude - raw)) * magnitude
    start = math.ceil(lo / step) * step
    ticks = []
    value = start
    while value <= hi + step * 1e-9:
        ticks.append(round(value, 10))
        value += step
    return ticks


def render_probability_trace(
    records: Sequence[dict],
    out_path: str | Path,
    title: str = "算法边界测试：重复命中与相反证据",
    switch_step: int | None = None,
) -> None:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 1040, 560
    left, right, top, bottom = 90, 50, 70, 85
    plot_w = width - left - right
    plot_h = height - top - bottom
    canvas = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    title_font = font(22, bold=True)
    label_font = font(15)
    tick_font = font(12)
    draw.text((left, 18), title, fill=(0, 0, 0), font=title_font)

    steps = [r["step"] for r in records]
    probs = [r["p_after"] for r in records]
    n = max(steps) if steps else 1

    def px(step: float) -> float:
        return left + (step / n) * plot_w

    def py(prob: float) -> float:
        return top + (1.0 - prob) * plot_h

    # grid and axes
    for value in [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]:
        y = py(value)
        draw.line([(left, y), (left + plot_w, y)], fill=(225, 225, 225), width=1)
        draw.text((left - 10, y - 8), f"{value:.1f}", fill=(60, 60, 60), font=tick_font, anchor="ra")
    draw.rectangle([left, top, left + plot_w, top + plot_h], outline=(60, 60, 60), width=1)
    draw.line([(left, py(0.5)), (left + plot_w, py(0.5))], fill=(160, 160, 160), width=1)
    draw.text((left + plot_w - 4, py(0.5) - 18), "p=0.5", fill=(90, 90, 90), font=tick_font, anchor="ra")
    for step in [0, 20, 40, 60, 80, 100]:
        if step <= n:
            x = px(step)
            draw.line([(x, top + plot_h), (x, top + plot_h + 5)], fill=(60, 60, 60), width=1)
            draw.text((x, top + plot_h + 10), str(step), fill=(60, 60, 60), font=tick_font, anchor="ma")

    # phase split
    if switch_step is not None and 0 < switch_step < n:
        x = px(switch_step)
        draw.line([(x, top), (x, top + plot_h)], fill=(220, 120, 60), width=1)
        draw.text((x - 8, top + 8), "← 重复命中", fill=(190, 90, 30), font=tick_font, anchor="ra")
        draw.text((x + 8, top + 8), "加入相反证据 →", fill=(190, 90, 30), font=tick_font)

    # split series at switch
    hit_points = [(r["step"], r["p_after"]) for r in records if r["kind"] == "hit"]
    free_points = [(r["step"], r["p_after"]) for r in records if r["kind"] == "free"]
    for points, color in [(hit_points, (210, 50, 35)), (free_points, (35, 95, 210))]:
        if len(points) >= 2:
            draw.line(
                [(px(s), py(p)) for s, p in points],
                fill=color,
                width=3,
            )
        for s, p in points:
            draw.ellipse([px(s) - 2, py(p) - 2, px(s) + 2, py(p) + 2], fill=color)

    # saturations
    p_max = max(probs)
    p_min = min(probs)
    for value, label, color in [
        (p_max, f"p_max={p_max:.3f}", (190, 40, 30)),
        (p_min, f"p_min={p_min:.3f}", (30, 80, 180)),
    ]:
        y = py(value)
        draw.line([(left, y), (left + plot_w, y)], fill=color, width=1)
        draw.text((left + 8, y - 16 if value > 0.5 else y + 4), label, fill=color, font=tick_font)

    draw.text((left + plot_w // 2, height - 36), "更新步", fill=(0, 0, 0), font=label_font, anchor="ma")
    # y label, rotated text is not easy in Pillow; use a top-left label instead
    draw.text((18, top + plot_h // 2), "占用概率 p", fill=(0, 0, 0), font=label_font, anchor="lm")
    # legend for the two phases
    lx, ly = left + plot_w - 210, top + 20
    draw.rectangle([lx, ly, lx + 200, ly + 58], fill=(255, 255, 255), outline=(200, 200, 200))
    draw.line([(lx + 10, ly + 18), (lx + 38, ly + 18)], fill=(210, 50, 35), width=3)
    draw.text((lx + 46, ly + 8), "重复命中", fill=(0, 0, 0), font=tick_font)
    draw.line([(lx + 10, ly + 42), (lx + 38, ly + 42)], fill=(35, 95, 210), width=3)
    draw.text((lx + 46, ly + 32), "相反（空闲）证据", fill=(0, 0, 0), font=tick_font)
    canvas.save(out_path)


def render_unknown_vs_conflict(
    unknown: dict,
    neutral: dict,
    out_path: str | Path,
) -> None:
    """Small conceptual diagram: same p=0.5, different observed mask."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 900, 420
    canvas = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text((30, 20), "观测标记区分：同为 p=0.5，但状态不同", fill=(0, 0, 0), font=font(23, bold=True))
    draw.text(
        (30, 58),
        "未知格没有证据；证据相抵格已经被观测，两个计数数组与 observed 掩码仍然不同。",
        fill=(40, 40, 40),
        font=font(13),
    )
    panels = [
        (
            "未知格",
            unknown,
            COLORS[0],
            "observed = False",
            "p = 0.500  |  log-odds = 0",
            "n_free = 0  |  n_hit = 0",
        ),
        (
            "已观测但证据相抵",
            neutral,
            COLORS[3],
            "observed = True",
            "p = 0.500  |  log-odds = 0",
            "n_free = 2  |  n_hit = 1",
        ),
    ]
    panel_w = 390
    for i, (name, item, color, line1, line2, line3) in enumerate(panels):
        x = 30 + i * 440
        y = 100
        draw.rectangle([x, y, x + panel_w, y + 280], outline=(80, 80, 80), width=2)
        draw.rectangle([x + 20, y + 20, x + 140, y + 140], fill=color, outline=(40, 40, 40), width=2)
        draw.text((x + 160, y + 24), name, fill=(0, 0, 0), font=font(20, bold=True))
        row = (int(item.get("row", 0)), int(item.get("col", 0)))
        draw.text(
            (x + 160, y + 62),
            f"row={row[0]}, col={row[1]}",
            fill=(60, 60, 60),
            font=font(13),
        )
        draw.text((x + 40, y + 164), line1, fill=(0, 0, 0), font=font(15, bold=True))
        draw.text((x + 40, y + 196), line2, fill=(0, 0, 0), font=font(15))
        draw.text((x + 40, y + 226), line3, fill=(0, 0, 0), font=font(15))
        cx = item.get("cell_center_x_m")
        cy = item.get("cell_center_y_m")
        if cx is not None and cy is not None:
            draw.text(
                (x + 40, y + 254),
                f"cell center = ({cx:.3f}, {cy:.3f}) m",
                fill=(80, 80, 80),
                font=font(12),
            )
    canvas.save(out_path)


def render_score_bars(
    rows: Sequence[dict],
    out_path: str | Path,
    title: str = "单束评分：原位置与偏移位置",
    subtitle: str = "评分 = p(hit) - mean(p(free)); 蓝色为命中格，橙色为沿途空闲格均值",
) -> None:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 1040, 580
    left, right, top, bottom = 80, 40, 90, 90
    plot_w = width - left - right
    plot_h = height - top - bottom
    canvas = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    title_font = font(22, bold=True)
    label_font = font(15)
    tick_font = font(12)
    draw.text((left, 16), title, fill=(0, 0, 0), font=title_font)
    draw.text((left, 48), subtitle, fill=(40, 40, 40), font=font(13))

    values = []
    for r in rows:
        values.extend(
            [
                float(r["hit_probability"]) if math.isfinite(float(r["hit_probability"])) else 0.0,
                float(r["free_mean_probability"]) if math.isfinite(float(r["free_mean_probability"])) else 0.0,
                float(r["score"]) if math.isfinite(float(r["score"])) else 0.0,
            ]
        )
    y_lo = min(-0.05, min(values) - 0.05)
    y_hi = max(1.0, max(values) + 0.05)

    def px(index: float) -> float:
        group_w = plot_w / max(1, len(rows))
        return left + index * group_w

    def py(value: float) -> float:
        return top + (y_hi - value) / (y_hi - y_lo) * plot_h

    for tick in _nice_ticks(y_lo, y_hi, 6):
        y = py(tick)
        draw.line([(left, y), (left + plot_w, y)], fill=(230, 230, 230), width=1)
        draw.text((left - 10, y - 8), f"{tick:.2f}", fill=(60, 60, 60), font=tick_font, anchor="ra")
    draw.line([(left, py(0.0)), (left + plot_w, py(0.0))], fill=(60, 60, 60), width=2)
    draw.rectangle([left, top, left + plot_w, top + plot_h], outline=(60, 60, 60), width=1)

    group_w = plot_w / max(1, len(rows))
    bar_w = min(70, group_w * 0.22)
    colors = {"hit": (40, 105, 190), "free": (235, 145, 50), "score": (60, 150, 110)}
    labels = [("hit", "命中格 p"), ("free", "空闲格均值 p"), ("score", "综合评分")]
    for i, r in enumerate(rows):
        gx = px(i) + group_w * 0.12
        triplet = [
            ("hit", float(r["hit_probability"]) if math.isfinite(float(r["hit_probability"])) else 0.0),
            ("free", float(r["free_mean_probability"]) if math.isfinite(float(r["free_mean_probability"])) else 0.0),
            ("score", float(r["score"]) if math.isfinite(float(r["score"])) else 0.0),
        ]
        for j, (key, value) in enumerate(triplet):
            x0 = gx + j * (bar_w + 10)
            y0 = py(value)
            y1 = py(0.0)
            draw.rectangle(
                [x0, min(y0, y1), x0 + bar_w, max(y0, y1)],
                fill=colors[key],
                outline=(40, 40, 40),
            )
            draw.text(
                (x0 + bar_w / 2, min(y0, y1) - 16),
                f"{value:.3f}",
                fill=(30, 30, 30),
                font=tick_font,
                anchor="ma",
            )
        draw.text(
            (px(i) + group_w / 2, top + plot_h + 18),
            str(r["label"]),
            fill=(0, 0, 0),
            font=label_font,
            anchor="ma",
        )
    # legend
    lx, ly = left + 10, height - 42
    for key, label in labels:
        draw.rectangle([lx, ly, lx + 18, ly + 18], fill=colors[key], outline=(40, 40, 40))
        draw.text((lx + 26, ly - 2), label, fill=(0, 0, 0), font=tick_font)
        lx += 26 + int(draw.textlength(label, font=tick_font)) + 30
    canvas.save(out_path)
