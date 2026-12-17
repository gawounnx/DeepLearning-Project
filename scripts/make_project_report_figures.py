"""Draw the two extra figures of the final project report from main-track result records.

Usage:
    python scripts/make_project_report_figures.py --runs-dir results/runs \
        --output-dir docs/report/figures
    python scripts/make_project_report_figures.py ... --overwrite   # replace existing figures

Same rules and style as ``make_report_figures.py`` (T-09b figures 1-5): main-track records only,
English axis labels, and existing figures are never replaced without ``--overwrite``.

- fig6_ablation_weights.png: IMDB F2 layer weights with global layers only / local layers only.
- fig7_mnli_small_weights.png: MNLI F2 layer weights, full data vs small data (H2, qualitative).
- fig8_f4_sentence_heatmap.png: MNLI F4 per-sentence layer weights (sentence x layer heatmap).
- fig9_f4_top_layer.png: share of documents whose largest F4 weight falls on each layer.

The F4 figures use the per-document ``layer_weights`` stored in each prediction record. The
layer-band table of the report (embedding / lower 1-7 / middle 8-15 / upper 16-22, GLOSSARY.md)
is printed to stdout as ``[bands]`` lines so the report numbers can be reproduced.
"""

from __future__ import annotations

import argparse
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")  # headless backend; must be set before pyplot is imported

import matplotlib.pyplot as plt  # noqa: E402

from layer_fusion.contracts import (  # noqa: E402
    BackboneCondition,
    DataAmount,
    DatasetName,
    FusionMethod,
    InputSetting,
    LayerSubset,
    ResultRecord,
)
from layer_fusion.judgment import select_main_records  # noqa: E402
from layer_fusion.layers import GLOBAL_LAYERS, LAYER_RANGES, slots_for_subset  # noqa: E402
from layer_fusion.records import load_result_records  # noqa: E402
from make_report_figures import (  # noqa: E402
    BLUE,
    GRAY,
    GREEN,
    VERMILION,
    cell,
    mean_std,
    seed_label,
)


def slot_label(slot: int) -> str:
    return "emb" if slot == 0 else str(slot)


def weight_stats(c: dict[int, ResultRecord], n: int, title: str) -> tuple[list[float], list[float]]:
    weights = [r.layer_weights for r in c.values()]
    if any(w is None or len(w) != n for w in weights):
        raise SystemExit(f"{title}: expected {n} layer weights per record")
    means, stds = zip(*(mean_std([w[i] for w in weights]) for i in range(n)), strict=True)
    return list(means), list(stds)


def draw_bars(
    ax, slots: tuple[int, ...], c: dict[int, ResultRecord], color: str, title: str
) -> None:
    means, stds = weight_stats(c, len(slots), title)
    xs = range(len(slots))
    ax.bar(xs, means, 0.7, color=color, alpha=0.85, yerr=stds, capsize=1.5,
           error_kw={"lw": 0.7}, zorder=2)
    ax.set_xticks(xs, [slot_label(s) for s in slots], fontsize=6.5)
    ax.set_ylabel("weight")
    ax.set_title(title, loc="left", fontsize=8)


def fig_ablation_weights(records: list[ResultRecord], path: Path) -> None:
    """IMDB F2 weights when only global or only local layers are offered (L512, Lfull)."""
    fig, axes = plt.subplots(2, 2, figsize=(5.4, 3.6), gridspec_kw={"width_ratios": [8, 14]})
    for row, setting in enumerate((InputSetting.L512, InputSetting.LFULL)):
        for col, (subset, name, color) in enumerate(
            ((LayerSubset.GLOBAL_ONLY, "global layers only", BLUE),
             (LayerSubset.LOCAL_ONLY, "local layers only", GREEN))
        ):
            c = cell(records, DatasetName.IMDB, FusionMethod.F2, setting=setting, subset=subset)
            title = f"{setting.value}, {name} ({seed_label(c)})"
            draw_bars(axes[row][col], slots_for_subset(subset), c, color, title)
    for ax in axes[-1]:
        ax.set_xlabel("layer")
    fig.suptitle("IMDB, F2 trained on one layer type", fontsize=9)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_mnli_small_weights(records: list[ResultRecord], path: Path) -> None:
    """MNLI F2 weights over all 23 vectors: full data vs small data (1,000 per class)."""
    slots = slots_for_subset(LayerSubset.ALL)
    fig, axes = plt.subplots(2, 1, figsize=(5.4, 3.2), sharex=True)
    for ax, (amount, name, color) in zip(
        axes,
        ((DataAmount.FULL, "full data", BLUE), (DataAmount.SMALL, "small data", VERMILION)),
        strict=True,
    ):
        c = cell(records, DatasetName.MNLI, FusionMethod.F2, amount=amount)
        draw_bars(ax, slots, c, color, f"MNLI, {name} ({seed_label(c)})")
    axes[0].tick_params(labelbottom=False)
    axes[-1].set_xlabel("layer (emb = embedding vector)")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


HEATMAP_SENTENCES = 200  # documents drawn at random for the heatmap rows
HEATMAP_SEED = 0
NUM_SLOTS = 23
BAND_NAMES = ("embedding", "lower 1-7", "middle 8-15", "upper 16-22")
BAND_SLOTS = (
    (0,),
    LAYER_RANGES["lower"],
    LAYER_RANGES["middle"],
    LAYER_RANGES["upper"],
)


def doc_weight_matrix(record: ResultRecord) -> list[list[float]]:
    """Per-document F4 layer weights of one run, one row of 23 weights per document."""
    rows = []
    for pred in record.predictions:
        if pred.layer_weights is None or len(pred.layer_weights) != NUM_SLOTS:
            raise SystemExit(
                f"{record.run_id}: doc {pred.doc_id!r} lacks {NUM_SLOTS} layer weights"
            )
        rows.append(pred.layer_weights)
    return rows


def band_shares(weights: list[float]) -> list[float]:
    return [sum(weights[i] for i in slots) for slots in BAND_SLOTS]


def mean_band_shares(weight_sets: list[list[float]]) -> list[float]:
    """Mean weight mass per layer band over a list of weight vectors (rows sum to 1)."""
    columns = zip(*(band_shares(w) for w in weight_sets), strict=True)
    return [statistics.fmean(col) for col in columns]


def print_band_table(records: list[ResultRecord]) -> None:
    """Print the layer-band shares of the report table (mean over seeds)."""
    rows = []
    for dataset, setting in (
        (DatasetName.MNLI, None),
        (DatasetName.SST2, None),
        (DatasetName.IMDB, InputSetting.LFULL),
    ):
        c = cell(records, dataset, FusionMethod.F2, setting=setting)
        shares = mean_band_shares([r.layer_weights for r in c.values()])
        rows.append((f"F2 {dataset.value}", len(c), shares))
    for label, dataset, setting, backbone in (
        ("F4 MNLI frozen", DatasetName.MNLI, None, BackboneCondition.FROZEN),
        ("F4 MNLI finetune", DatasetName.MNLI, None, BackboneCondition.FINETUNE),
        ("F4 IMDB Lfull", DatasetName.IMDB, InputSetting.LFULL, BackboneCondition.FROZEN),
    ):
        c = cell(records, dataset, FusionMethod.F4, setting=setting, backbone=backbone)
        per_seed = [mean_band_shares(doc_weight_matrix(r)) for r in c.values()]
        rows.append((label, len(c), [statistics.fmean(col) for col in zip(*per_seed, strict=True)]))
    uniform = [len(slots) / NUM_SLOTS for slots in BAND_SLOTS]
    rows.append(("F1 uniform", 0, uniform))
    print("[bands] " + " | ".join(("method", "seeds", *BAND_NAMES)))
    for label, n, shares in rows:
        print(f"[bands] {label} | {n} | " + " | ".join(f"{x:.2f}" for x in shares))


def f4_cell(records: list[ResultRecord], dataset: DatasetName, setting, backbone) -> dict:
    return cell(records, dataset, FusionMethod.F4, setting=setting, backbone=backbone)


def fig_f4_sentence_heatmap(records: list[ResultRecord], path: Path) -> None:
    """MNLI F4 (frozen, seed 0): sentence x layer heatmap plus the mean weight per layer."""
    import numpy as np

    record = f4_cell(records, DatasetName.MNLI, None, BackboneCondition.FROZEN)[0]
    w = np.array(doc_weight_matrix(record))
    rng = random.Random(HEATMAP_SEED)
    rows = sorted(rng.sample(range(len(w)), HEATMAP_SENTENCES))
    sample = w[rows]
    order = np.lexsort((-sample.max(axis=1), sample.argmax(axis=1)))  # by top layer, then peak
    sample = sample[order]

    fig, (ax_heat, ax_mean) = plt.subplots(
        2, 1, figsize=(5.4, 5.0), sharex=True, gridspec_kw={"height_ratios": [3.2, 1.3]}
    )
    image = ax_heat.imshow(sample, aspect="auto", cmap="Blues", vmin=0.0, vmax=1.0,
                           interpolation="nearest")
    ax_heat.grid(False)
    ax_heat.set_ylabel(f"{HEATMAP_SENTENCES} random sentences\n(sorted by top layer)")
    ax_heat.set_yticks([])
    ax_heat.set_title(f"MNLI, F4 per-sentence layer weights (seed {record.config.seed})",
                      loc="left", fontsize=8)
    fig.colorbar(image, ax=[ax_heat, ax_mean], fraction=0.035, pad=0.02, label="weight")

    xs = np.arange(NUM_SLOTS)
    for layer in GLOBAL_LAYERS:
        ax_mean.axvspan(layer - 0.5, layer + 0.5, color=BLUE, alpha=0.10, lw=0)
    ax_mean.axvspan(7.5, 15.5, ymin=0.0, ymax=0.04, color=GREEN, alpha=0.8, lw=0)
    ax_mean.plot(xs, w.mean(axis=0), color=VERMILION, lw=1.4, marker="o", ms=2.5, label="mean")
    ax_mean.fill_between(xs, np.quantile(w, 0.1, axis=0), np.quantile(w, 0.9, axis=0),
                         color=VERMILION, alpha=0.2, lw=0, label="10-90% of sentences")
    ax_mean.set_xticks(xs, [slot_label(s) for s in xs], fontsize=6.5)
    ax_mean.set_xlabel("layer (emb = embedding vector; blue band = global layer; "
                       "green bar = middle layers 8-15)")
    ax_mean.set_ylabel("weight")
    ax_mean.legend(fontsize=6.5, frameon=False, loc="upper left")
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def fig_f4_top_layer(records: list[ResultRecord], path: Path) -> None:
    """Share of documents whose largest F4 weight sits on each layer (mean over seeds)."""
    import numpy as np

    panels = (
        ("MNLI, frozen", DatasetName.MNLI, None, BackboneCondition.FROZEN),
        ("MNLI, fine-tuned", DatasetName.MNLI, None, BackboneCondition.FINETUNE),
        ("IMDB, Lfull, frozen", DatasetName.IMDB, InputSetting.LFULL, BackboneCondition.FROZEN),
    )
    fig, axes = plt.subplots(3, 1, figsize=(5.4, 5.2), sharex=True)
    xs = np.arange(NUM_SLOTS)
    colors = [GRAY if s == 0 else (BLUE if s in GLOBAL_LAYERS else GREEN) for s in xs]
    for ax, (name, dataset, setting, backbone) in zip(axes, panels, strict=True):
        c = f4_cell(records, dataset, setting, backbone)
        shares = np.array([
            np.bincount(np.array(doc_weight_matrix(r)).argmax(axis=1), minlength=NUM_SLOTS)
            / len(r.predictions)
            for r in c.values()
        ])
        mean, std = shares.mean(axis=0) * 100, shares.std(axis=0) * 100
        ax.bar(xs, mean, 0.7, color=colors, yerr=np.stack([np.minimum(std, mean), std]),
               capsize=1.5, error_kw={"lw": 0.7}, zorder=2)  # lower bar stops at 0%
        ax.set_ylabel("% of documents")
        ax.set_title(f"{name} ({seed_label(c)})", loc="left", fontsize=8)
    axes[-1].set_xticks(xs, [slot_label(s) for s in xs], fontsize=6.5)
    axes[-1].set_xlabel("layer with the largest F4 weight (blue = global, green = local, "
                        "gray = embedding)")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs-dir", type=Path, default=Path("results/runs"))
    parser.add_argument("--output-dir", type=Path, default=Path("docs/report/figures"))
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace figures that already exist (default: refuse and write nothing)",
    )
    args = parser.parse_args(argv)

    jobs = {
        "fig6_ablation_weights.png": fig_ablation_weights,
        "fig7_mnli_small_weights.png": fig_mnli_small_weights,
        "fig8_f4_sentence_heatmap.png": fig_f4_sentence_heatmap,
        "fig9_f4_top_layer.png": fig_f4_top_layer,
    }
    existing = [name for name in jobs if (args.output_dir / name).exists()]
    if existing and not args.overwrite:
        raise SystemExit(
            f"refusing to overwrite existing figures in {args.output_dir}: {', '.join(existing)}; "
            "pass --overwrite to replace them"
        )

    records = select_main_records(load_result_records(args.runs_dir))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, draw in jobs.items():
        draw(records, args.output_dir / name)
        print(f"[figures] wrote {args.output_dir / name}")
    print_band_table(records)


if __name__ == "__main__":
    main(sys.argv[1:])
