import csv
import hashlib
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import LogFormatterMathtext, LogLocator, NullFormatter, ScalarFormatter
import numpy as np
from PIL import Image


def read_rows(path):
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def save_figure(fig, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for ax in fig.axes:
        area = ax.get_window_extent(renderer)
        if not np.isclose(area.width, area.height, rtol=1e-8):
            raise ValueError("Expected square plotting areas")
        for text in [ax.xaxis.label, ax.yaxis.label, ax.title, *ax.texts]:
            box = text.get_window_extent(renderer)
            if box.width and box.height and not fig.bbox.contains(*box.get_points()[0]):
                raise ValueError("Figure text lies outside the canvas")
            if box.width and box.height and not fig.bbox.contains(*box.get_points()[1]):
                raise ValueError("Figure text lies outside the canvas")
    for suffix in ("pdf", "svg", "png"):
        fig.savefig(destination.with_suffix("." + suffix), dpi=300, facecolor="white")
    image_path = destination.with_suffix(".png")
    with Image.open(image_path) as image:
        if image.mode == "RGBA" and image.getchannel("A").getextrema() != (255, 255):
            raise ValueError("Unexpected non-opaque image")
        rgb = image.convert("RGB")
        pixels = hashlib.sha256(rgb.tobytes()).hexdigest()
        rgb.save(image_path, optimize=True)
    plt.close(fig)
    return pixels


def style_axis(ax, xlabel, ylabel):
    ax.set_box_aspect(1)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.xaxis.set_major_formatter(LogFormatterMathtext())
    ax.yaxis.set_major_formatter(LogFormatterMathtext())
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.yaxis.set_minor_formatter(NullFormatter())
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(which="major", color="0.85", linewidth=0.4)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(which="minor", length=2, width=0.4)
    ax.tick_params(which="major", length=3)


def highlight(ax, label, points, performance=False):
    color, marker = {"Tokio": ("#D62728", "^"), "Diesel": ("#222222", "D")}[label]
    if not points:
        raise ValueError("Expected findings for each reference package")
    points = np.asarray(points)
    ax.scatter(points[:, 0], points[:, 1], s=24 if performance else 18,
               color=color, marker=marker, edgecolors="white", linewidths=0.4,
               zorder=5 if label == "Tokio" else 4)
    chosen = max(points.tolist(), key=lambda point: (point[0], point[1]))
    if performance:
        offset = (6, -20) if label == "Tokio" else (-6, 20)
    else:
        offset = (-6, 24) if label == "Tokio" else (6, 8)
    ax.annotate(label, xy=chosen, xytext=offset, textcoords="offset points",
                ha="left" if offset[0] > 0 else "right", va="center",
                fontsize=8 if performance else 7.5, color=color, zorder=6,
                arrowprops={"arrowstyle": "-", "color": color, "linewidth": 0.5},
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.85, "pad": 0.15})
    return {"label": label, "points": len(points), "labeled_point": chosen}


source, destination = map(Path, sys.argv[1:])
data = source.parent
rows = read_rows(source)
references = read_rows(data / "suite-reference-performance.csv")
if not rows or any(int(row["n"]) != 3 for row in rows + references):
    raise ValueError("Expected three successful trials per package")
if len(references) != 2 or {row["label"] for row in references} != {"Tokio", "Diesel"}:
    raise ValueError("Expected both reference packages")
reference_ids = {row["id"] for row in references}
background = [row for row in rows if row["id"] not in reference_ids]
findings = read_rows(data / "suite-findings.csv")
parsed = [row for row in findings if row["unparsed"] == "false"]
if len({(r["package"], r["kind"], r["hash"]) for r in parsed}) != len(parsed):
    raise ValueError("Repeated finding identity")
if any(int(r["tokens"]) <= 0 or int(r["occurrences"]) < 2 for r in parsed):
    raise ValueError("Expected positive canonical size and repeated occurrences")

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9,
    "axes.labelsize": 9, "axes.titlesize": 9,
    "figure.titlesize": 11, "xtick.labelsize": 8, "ytick.labelsize": 8,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "pdf.fonttype": 42, "svg.fonttype": "path",
})
fig, axes = plt.subplots(1, 2, figsize=(180 / 25.4, 100 / 25.4), sharex=True,
                         layout="constrained")
fig.suptitle("Crate-suite scan performance")
performance_stats = []
for ax, field, divisor, title, ylabel, color in zip(
    axes, ("mean_seconds", "mean_rss_kib"), (1, 1024),
    ("(a) Scan time", "(b) Peak memory"),
    ("Mean scan time (s)", "Mean peak RSS (MiB)"), ("#0072B2", "#009E73"),
):
    x = [float(row["rust_loc"]) for row in background]
    y = [float(row[field]) / divisor for row in background]
    ax.scatter(x, y, s=5, color=color, alpha=0.6, linewidths=0, rasterized=False)
    style_axis(ax, "Packaged Rust source lines (LOC)", ylabel)
    ax.set_xlim(0.75, 3e6)
    ax.set_xticks([1, 100, 10000, 1000000])
    ax.set_title(title, loc="left", pad=5)
    ref_stats = [highlight(ax, row["label"], [(float(row["rust_loc"]), float(row[field]) / divisor)], True)
                 for row in references]
    performance_stats.append({"background_points": len(background), "color": color, "references": ref_stats})
axes[0].set_ylim(0.01, 65)
axes[0].set_yticks([0.01, 0.1, 1, 10])
axes[1].set_ylim(10, 12000)
axes[1].set_yticks([10, 100, 1000, 10000])
performance_pixels = save_figure(fig, destination)

fig, axes = plt.subplots(1, 3, figsize=(180 / 25.4, 70 / 25.4), sharex=True,
                         layout="constrained")
fig.suptitle("Duplicate findings by check")
finding_stats = []
for ax, kind, title, color in zip(
    axes, ("doctest", "function", "context"),
    ("(a) Doctests", "(b) Functions", "(c) Lexical contexts"),
    ("#7B3294", "#E69F00", "#56B4E9"),
):
    groups = [row for row in parsed if row["kind"] == kind]
    ordinary = [row for row in groups if row["package"] not in reference_ids]
    ax.scatter([int(row["tokens"]) for row in ordinary],
               [int(row["occurrences"]) for row in ordinary],
               s=5, color=color, alpha=0.55, linewidths=0, rasterized=False)
    style_axis(ax, "Weighted tokens per copy", "Occurrences per group")
    ax.set_title(title, loc="left", pad=5)
    ax.set_xlim(1.5, 10000)
    ax.set_xticks([10, 100, 1000, 10000])
    ax.set_ylim(1.5, max(int(row["occurrences"]) for row in groups) * 1.35)
    ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5)))
    formatter = ScalarFormatter()
    formatter.set_scientific(False)
    formatter.set_useOffset(False)
    ax.yaxis.set_major_formatter(formatter)
    ref_stats = []
    for reference in references:
        points = [(int(row["tokens"]), int(row["occurrences"])) for row in groups
                  if row["package"] == reference["id"]]
        ref_stats.append(highlight(ax, reference["label"], points))
    finding_stats.append({"kind": kind, "groups": len(groups), "background_points": len(ordinary),
                          "color": color, "references": ref_stats})
finding_pixels = save_figure(fig, destination.with_name("suite-findings"))
print(json.dumps({"matplotlib": matplotlib.__version__, "performance": performance_stats,
                  "findings": finding_stats, "fallback_groups_excluded": len(findings) - len(parsed),
                  "rgb_sha256": {"suite-performance": performance_pixels, "suite-findings": finding_pixels}}, indent=2))
