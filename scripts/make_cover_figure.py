"""Draw the cover graphic of the project report PDF from the learned F2 layer weights.

Usage:
    python scripts/make_cover_figure.py
    python scripts/make_cover_figure.py --overwrite   # replace an existing figure

Reads ``results/reports/layer_weights_table.csv`` (written by ``judge_and_report.py``) and draws,
for MNLI, SST-2 and IMDB Lfull, one bar per layer vector (embedding + 22 layers) whose height is
the seed-mean F2 weight. Global attention layers are blue and local layers green, the same
Okabe-Ito colours as figure 1. It is a cover illustration only; the report's own figures carry
the numbers. An existing figure is never replaced without ``--overwrite``.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from layer_fusion.layers import GLOBAL_LAYERS, NUM_LAYERS  # noqa: E402

BLUE, GREEN, GRAY = "#0072B2", "#009E73", "#9AA0A6"
NAME = "cover_layer_weights.png"
ROWS = (  # (label, dataset, input_setting)
    ("MNLI", "mnli", ""),
    ("SST-2", "sst2", ""),
    ("IMDB (Lfull)", "imdb", "Lfull"),
)


def load_weights(table: Path) -> dict[tuple[str, str], list[float]]:
    """Seed-mean F2 weights over all 23 layer vectors, keyed by (dataset, input_setting)."""
    rows: dict[tuple[str, str], dict[str, float]] = {}
    with table.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            key = (r["fusion_method"], r["layer_subset"], r["data_amount"], r["backbone_condition"])
            if key != ("F2", "all", "full", "frozen"):
                continue
            rows.setdefault((r["dataset"], r["input_setting"]), {})[r["layer"]] = float(
                r["weight_mean"]
            )
    order = ["embedding"] + [str(i) for i in range(1, NUM_LAYERS + 1)]
    out: dict[tuple[str, str], list[float]] = {}
    for key, by_layer in rows.items():
        if set(by_layer) != set(order):
            raise SystemExit(f"{table}: {key} does not have all 23 layer vectors")
        out[key] = [by_layer[name] for name in order]
    return out


def draw(weights: dict[tuple[str, str], list[float]], path: Path) -> None:
    colours = [GRAY] + [BLUE if i in GLOBAL_LAYERS else GREEN for i in range(1, NUM_LAYERS + 1)]
    top = max(max(weights[(d, s)]) for _, d, s in ROWS)
    fig, axes = plt.subplots(len(ROWS), 1, figsize=(6.6, 3.9), sharex=True)
    for ax, (label, dataset, setting) in zip(axes, ROWS, strict=True):
        w = weights.get((dataset, setting))
        if w is None:
            raise SystemExit(f"no F2 weights for {dataset} {setting or ''}".rstrip())
        ax.bar(range(len(w)), w, width=0.72, color=colours, edgecolor="none")
        ax.set_ylim(0, top * 1.08)
        ax.set_yticks([])
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color("#C9CED6")
        ax.text(-1.4, top * 0.5, label, ha="right", va="center", fontsize=9, color="#1D2128",
                fontweight="bold")
        ax.tick_params(axis="x", length=0)
    axes[-1].set_xticks([0, 1, 4, 7, 10, 13, 16, 19, 22])
    axes[-1].set_xticklabels(["emb", "1", "4", "7", "10", "13", "16", "19", "22"], fontsize=7,
                             color="#5B6270")
    axes[-1].set_xlim(-0.8, len(colours) - 0.2)
    fig.legend(
        handles=[Patch(color=BLUE, label="global attention layer"),
                 Patch(color=GREEN, label="local attention layer"),
                 Patch(color=GRAY, label="embedding")],
        loc="lower center", ncol=3, frameon=False, fontsize=7.5, bbox_to_anchor=(0.55, -0.01),
        handlelength=1.0, columnspacing=1.6, labelcolor="#5B6270",
    )
    fig.text(0.55, 0.985, "Learned F2 layer weights (seed mean)", ha="center", va="top",
             fontsize=8, color="#5B6270")
    fig.subplots_adjust(left=0.17, right=0.98, top=0.93, bottom=0.17, hspace=0.25)
    fig.savefig(path, dpi=300, transparent=False, facecolor="white")
    plt.close(fig)


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--table", type=Path, default=Path("results/reports/layer_weights_table.csv")
    )
    parser.add_argument("--output-dir", type=Path, default=Path("docs/report/figures"))
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace the figure if it already exists (default: refuse and write nothing)",
    )
    args = parser.parse_args(argv)
    path = args.output_dir / NAME
    if path.exists() and not args.overwrite:
        raise SystemExit(f"refusing to overwrite {path}; pass --overwrite to replace it")
    weights = load_weights(args.table)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    draw(weights, path)
    print(f"[figures] wrote {path}")


if __name__ == "__main__":
    main(sys.argv[1:])
