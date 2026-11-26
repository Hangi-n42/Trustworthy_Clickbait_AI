"""Plot the observed populated bins; optional matplotlib dependency."""

import argparse
import json
from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def main():
    p = argparse.ArgumentParser()
    p.add_argument("results", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    table = json.loads(a.results.read_text())["p1_metrics"]
    fig, axs = plt.subplots(1, 2, figsize=(8.5, 3.8), sharey=True, layout="constrained")
    for ax, model in zip(axs, ("ax", "alt")):
        ax.plot([0, 1], [0, 1], color="gray", linewidth=0.7, linestyle="--")
        for name, marker, colour in (
            ("raw", "o", "#235787"),
            ("calibrated", "x", "#ba542d"),
        ):
            row = table[f"{model}/check/{name}"]
            bins = row["bins"]
            ax.scatter(
                [b["p"] for b in bins],
                [b["y"] for b in bins],
                s=[36 + 10 * b["n"] for b in bins],
                color=colour,
                marker=marker,
                label=f"{name}, n={row['n']}",
            )
        ax.set(
            xlim=(-0.05, 1.05),
            ylim=(-0.05, 1.05),
            title={"ax": "A.X", "alt": "Independent NLI"}[model],
            xlabel="Mean model probability",
        )
        ax.legend(loc="upper left", fontsize=8)
    axs[0].set_ylabel("Observed fraction of changed titles")
    fig.suptitle(
        "Development check only · occupied bins · not a sealed evaluation", fontsize=12
    )
    fig.savefig(a.output, dpi=160)


if __name__ == "__main__":
    main()
