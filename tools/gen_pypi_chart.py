#!/usr/bin/env python3
"""Generate a Star-History-style PyPI download history SVG for Kymora.

Fetches daily download counts from pypistats.org (stdlib-only) and renders
a sketchy/hand-drawn dark-mode cumulative download chart to
`docs/img/pypi_downloads.svg`.

Usage:
    python tools/gen_pypi_chart.py
    python tools/gen_pypi_chart.py --package kymora --out docs/img/pypi_downloads.svg
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import random
import urllib.request
from pathlib import Path

DEFAULT_PACKAGE = "kymora"
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "docs" / "img" / "pypi_downloads.svg"
API_TEMPLATE = "https://pypistats.org/api/packages/{package}/overall"

FONT_FAMILY = (
    "'xkcd Script', 'Comic Sans MS', 'Segoe Print', "
    "'Chalkboard SE', 'Marker Felt', cursive, sans-serif"
)


def fetch_downloads(package: str, category: str = "with_mirrors") -> list[tuple[dt.date, int]]:
    """Fetch daily download counts from pypistats.org and return sorted (date, count)."""
    url = API_TEMPLATE.format(package=package)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"{package}-pypi-chart-generator/1.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    rows: list[tuple[dt.date, int]] = []
    for entry in payload.get("data", []):
        if entry.get("category") != category:
            continue
        day = dt.date.fromisoformat(entry["date"])
        rows.append((day, int(entry["downloads"])))

    rows.sort(key=lambda r: r[0])
    if not rows:
        raise RuntimeError(f"No '{category}' download data returned for {package!r}")
    return rows


def nice_step(max_val: float, target_ticks: int = 4) -> int:
    """Compute a human-friendly y-axis tick step."""
    if max_val <= 0:
        return 100
    raw = max_val / target_ticks
    mag = 10 ** math.floor(math.log10(raw))
    norm = raw / mag
    if norm <= 1.0:
        step = 1 * mag
    elif norm <= 2.0:
        step = 2 * mag
    elif norm <= 2.5:
        step = 2.5 * mag
    elif norm <= 5.0:
        step = 5 * mag
    else:
        step = 10 * mag
    return max(1, int(round(step)))


def format_count(n: int) -> str:
    """Format tick numbers like 2K, 4.5K, 1.2M."""
    if n >= 1_000_000:
        val = n / 1_000_000
        return f"{val:.1f}M".rstrip("0").rstrip(".") if val % 1 else f"{int(val)}M"
    if n >= 1_000:
        val = n / 1_000
        return f"{val:.1f}K".rstrip("0").rstrip(".") if val % 1 else f"{int(val)}K"
    return str(n)


def jitter_polyline(
    pts: list[tuple[float, float]],
    rng: random.Random,
    amp: float = 0.9,
    segment_len: float = 16.0,
) -> str:
    """Subdivide a polyline and add subtle deterministic hand-drawn wobble."""
    out: list[tuple[float, float]] = []
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist / segment_len))
        for s in range(steps):
            t = s / steps
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t
            if i > 0 or s > 0:
                x += rng.uniform(-amp, amp)
                y += rng.uniform(-amp, amp)
            out.append((x, y))
    out.append(pts[-1])
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in out)


def build_svg(package: str, daily: list[tuple[dt.date, int]]) -> str:
    """Render the Star-History-style SVG string."""
    rng = random.Random(42)

    # Cumulative series
    dates: list[dt.date] = []
    cum: list[int] = []
    running = 0
    for day, count in daily:
        running += count
        dates.append(day)
        cum.append(running)

    width, height = 820, 480
    pad_left, pad_right, pad_top, pad_bottom = 96, 44, 72, 74
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom
    x0, y0 = float(pad_left), float(pad_top)
    x1, y1 = float(pad_left + plot_w), float(pad_top + plot_h)

    min_date, max_date = dates[0], dates[-1]
    span_days = max(1, (max_date - min_date).days)

    max_val = cum[-1]
    step = nice_step(max_val, target_ticks=4)
    y_max = max(step, math.ceil(max_val * 1.08 / step) * step)

    def map_x(d: dt.date) -> float:
        return x0 + ((d - min_date).days / span_days) * plot_w

    def map_y(v: float) -> float:
        return y1 - (v / y_max) * plot_h

    # Sketchy axes
    y_axis_pts = jitter_polyline([(x0, y0), (x0, y1)], rng, amp=1.0, segment_len=14.0)
    x_axis_pts = jitter_polyline([(x0, y1), (x1, y1)], rng, amp=1.0, segment_len=14.0)

    # Data curve (subtle wobble for hand-drawn feel)
    raw_curve = [(map_x(d), map_y(v)) for d, v in zip(dates, cum)]
    curve_pts = jitter_polyline(raw_curve, rng, amp=0.55, segment_len=18.0)

    # Y-axis ticks (skip 0 to match Star History's clean corner)
    y_ticks_svg: list[str] = []
    tick_val = step
    while tick_val <= y_max * 0.99:
        ty = map_y(tick_val)
        label = format_count(tick_val)
        y_ticks_svg.append(
            f'<text x="{x0 - 12:.1f}" y="{ty + 4:.1f}" text-anchor="end" '
            f'fill="#e6edf3" font-family="{FONT_FAMILY}" font-size="13">{label}</text>'
        )
        tick_val += step

    # X-axis month ticks: place at the 1st of each month inside [min_date, max_date]
    x_ticks_svg: list[str] = []
    cur = dt.date(min_date.year, min_date.month, 1)
    if cur < min_date:
        # Advance to next month if min_date is past the 1st, unless it's near the start
        if (min_date - cur).days > 10:
            next_m = cur.month + 1
            cur = dt.date(cur.year + (next_m - 1) // 12, ((next_m - 1) % 12) + 1, 1)
        else:
            cur = min_date
    while cur <= max_date:
        tx = map_x(cur)
        if x0 + 20 <= tx <= x1 - 20:
            month_name = cur.strftime("%B")
            x_ticks_svg.append(
                f'<text x="{tx:.1f}" y="{y1 + 22:.1f}" text-anchor="middle" '
                f'fill="#e6edf3" font-family="{FONT_FAMILY}" font-size="13">{month_name}</text>'
            )
        next_m = cur.month + 1
        cur = dt.date(cur.year + (next_m - 1) // 12, ((next_m - 1) % 12) + 1, 1)

    # Legend box (top-left inside plot)
    lx, ly = x0 + 14, y0 + 10
    legend_text = package
    lw = max(110, 42 + len(legend_text) * 9)
    lh = 30
    legend_pts = jitter_polyline(
        [(lx, ly), (lx + lw, ly), (lx + lw, ly + lh), (lx, ly + lh), (lx, ly)],
        rng,
        amp=0.7,
        segment_len=16.0,
    )

    total_str = f"{cum[-1]:,}"
    aria = f"{package} cumulative PyPI downloads: {total_str} total from {min_date} to {max_date}"

    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{aria}">',
            f'  <rect width="{width}" height="{height}" rx="12" fill="#0d1117"/>',
            f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="11.5" fill="none" stroke="#21262d"/>',
            # Header emblem + title
            f'  <g transform="translate({width / 2 - 115:.1f}, 24)">',
            '    <circle cx="12" cy="12" r="11" fill="#fef08a"/>',
            '    <path d="M7 15 L11 10 L14 13 L18 8" fill="none" stroke="#0d1117" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
            f'    <text x="30" y="18" fill="#f0f6fc" font-family="{FONT_FAMILY}" font-size="18" font-weight="700">PyPI Download History</text>',
            "  </g>",
            # Y-axis label
            f'  <text x="26" y="{(y0 + y1) / 2:.1f}" transform="rotate(-90 26 {(y0 + y1) / 2:.1f})" text-anchor="middle" fill="#e6edf3" font-family="{FONT_FAMILY}" font-size="14" font-weight="600">PyPI Downloads</text>',
            # X-axis label
            f'  <text x="{(x0 + x1) / 2:.1f}" y="{height - 22}" text-anchor="middle" fill="#e6edf3" font-family="{FONT_FAMILY}" font-size="14" font-weight="600">Date</text>',
            # Ticks
            *[f"  {t}" for t in y_ticks_svg],
            *[f"  {t}" for t in x_ticks_svg],
            # Axes
            f'  <polyline points="{y_axis_pts}" fill="none" stroke="#e6edf3" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
            f'  <polyline points="{x_axis_pts}" fill="none" stroke="#e6edf3" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
            # Data curve
            f'  <polyline points="{curve_pts}" fill="none" stroke="#ef6461" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>',
            # Legend box
            f'  <polygon points="{legend_pts}" fill="#0d1117" fill-opacity="0.88" stroke="#e6edf3" stroke-width="1.3" stroke-linejoin="round"/>',
            f'  <rect x="{lx + 10:.1f}" y="{ly + 10:.1f}" width="10" height="10" rx="2" fill="#ef6461"/>',
            f'  <text x="{lx + 27:.1f}" y="{ly + 20:.1f}" fill="#f0f6fc" font-family="{FONT_FAMILY}" font-size="14">{legend_text}</text>',
            # Subtle bottom-right source watermark
            f'  <g transform="translate({width - 148}, {height - 28})">',
            '    <polygon points="8,1 10,6 15,6 11,9 12,14 8,11 4,14 5,9 1,6 6,6" fill="none" stroke="#22c55e" stroke-width="1.4" stroke-linejoin="round"/>',
            f'    <text x="21" y="12" fill="#6e7681" font-family="{FONT_FAMILY}" font-size="12">pypistats.org</text>',
            "  </g>",
            "</svg>",
            "",
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", default=DEFAULT_PACKAGE, help="PyPI package name")
    parser.add_argument(
        "--category",
        default="with_mirrors",
        choices=("with_mirrors", "without_mirrors"),
        help="pypistats download category",
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output SVG path")
    args = parser.parse_args()

    daily = fetch_downloads(args.package, category=args.category)
    svg = build_svg(args.package, daily)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(svg, encoding="utf-8")
    print(f"Wrote {args.out} ({len(daily)} days, {sum(c for _, c in daily):,} total downloads)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
