"""Figures for the IEEE paper. Writes vector PDFs into paper/ieee/figs/."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from lifelines import KaplanMeierFitter

ROOT = Path(__file__).resolve().parent.parent.parent
HERE = Path(__file__).resolve().parent
OUT = HERE / "figs"
OUT.mkdir(parents=True, exist_ok=True)

NAVY, TEAL, AMBER, RED, GREY = "#12324B", "#2C7A7B", "#B7791F", "#B23A48", "#5C6B7A"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 8,
    "axes.labelsize": 8,
    "xtick.labelsize": 7,
    "ytick.labelsize": 7,
    "legend.fontsize": 7,
    "pdf.fonttype": 42,
})


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#C9D2DC")
    ax.tick_params(colors=GREY, width=0.6)
    ax.grid(axis="y", color="#E6EBF1", lw=0.6)
    ax.set_axisbelow(True)


def fig_km():
    d = pd.read_csv(ROOT / "ACTG175.csv")
    d = d[d["arms"].isin([0, 1])]
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    for arm, col, lab in ((0, AMBER, "Arm 0 (ZDV)"), (1, NAVY, "Arm 1 (ZDV+ddI)")):
        s = d[d["arms"] == arm]
        k = KaplanMeierFitter().fit(s["days"], s["cens"])
        f = k.survival_function_
        ax.step(f.index, f.iloc[:, 0], where="post", lw=1.5, color=col, label=lab)
    ax.axvline(730, color=GREY, ls="--", lw=0.8)
    ax.text(738, 0.08, "730 d", fontsize=6, color=GREY)
    ax.set_xlim(0, 1050)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("Days since randomisation")
    ax.set_ylabel("Survival probability")
    ax.legend(frameon=False, loc="lower left")
    style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "fig_km.pdf")
    plt.close(fig)


def fig_tradeoff():
    t = pd.read_csv(ROOT / "results" / "gate49_sim_summary.csv")
    keep = {"frozen": ("Frozen C200", NAVY),
            "adaptive": ("Adaptive", AMBER),
            "stable": ("Stable C200-A", TEAL),
            "constant": ("Constant / treat-all", RED)}
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    for key, (label, col) in keep.items():
        r = t[t["method"] == key].iloc[0]
        ax.scatter(r["capture"], r["per_treated"], s=46, color=col, zorder=3,
                   label=label)
    ax.annotate("treat-all", (1.0, 0.0684), textcoords="offset points",
                xytext=(-6, 8), fontsize=6, color=RED, ha="right")
    ax.set_xlabel("Capture (fraction of true benefit covered)")
    ax.set_ylabel("Effect per treated patient")
    ax.set_xlim(0, 1.08)
    ax.set_ylim(0.04, 0.14)
    ax.legend(frameon=False, loc="upper right")
    style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "fig_tradeoff.pdf")
    plt.close(fig)


def fig_stability():
    t = pd.read_csv(ROOT / "results" / "gate49_stability.csv")
    fig, ax = plt.subplots(figsize=(3.4, 2.2))
    colors = [TEAL if e else GREY for e in t["eligible"]]
    bars = ax.bar(np.arange(len(t)), t["n_match"], color=colors, width=0.62)
    ax.axhline(20, color=RED, ls="--", lw=0.8)
    ax.text(len(t) - 0.4, 21.5, "20% eligibility", fontsize=6, color=RED,
            ha="right")
    for i, (b, n, s) in enumerate(zip(bars, t["n_match"], t["support"])):
        ax.text(b.get_x() + b.get_width() / 2, n + 1.2, f"s={s}", fontsize=5.5,
                ha="center", color=GREY)
    ax.set_xticks(np.arange(len(t)))
    ax.set_xticklabels([f"L{i+1}" for i in range(len(t))])
    ax.set_ylabel("Split-half matches / 100")
    ax.set_xlabel("Leaf (ordered by discovery mean)")
    ax.set_ylim(0, 46)
    style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "fig_stability.pdf")
    plt.close(fig)


def fig_mde():
    t = pd.read_csv(ROOT / "results" / "gate49_power.csv")
    fig, ax = plt.subplots(figsize=(3.4, 2.1))
    ax.plot(t["discovery_support"], t["min_detectable_effect"], "o-",
            color=NAVY, lw=1.4, ms=4)
    ax.axhline(0.109, color=RED, ls="--", lw=0.9)
    ax.text(t["discovery_support"].max(), 0.125, "observed +0.109",
            fontsize=6, color=RED, ha="right")
    ax.set_xlabel("Discovery support of the rule")
    ax.set_ylabel("MDE (80% power)")
    ax.set_ylim(0, 1.0)
    ax.set_xticks(t["discovery_support"])
    style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "fig_mde.pdf")
    plt.close(fig)


if __name__ == "__main__":
    fig_km()
    fig_tradeoff()
    fig_stability()
    fig_mde()
    print("wrote", sorted(p.name for p in OUT.glob("*.pdf")))
