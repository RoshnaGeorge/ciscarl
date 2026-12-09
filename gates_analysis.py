"""GATES and a reduced-complexity variant on ACTG175.

GATES asks a different question from commitment: does the model *rank* patients
by benefit, even when it cannot certify a subgroup?

Protocol (no leakage):
  1. nuisances and the CART are fitted on discovery only;
  2. validation patients are ranked by the CART prediction (discovery model);
  3. group effects are estimated independently on validation with AIPW.

Also runs a shallower tree (depth 2) with the proportional support floor, to
test whether reducing complexity changes the decision.

Run from the repository root:
    py -3.13 gates_analysis.py
Writes:
    results/gate50_gates.csv
    results/gate50_gates.md
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeRegressor

from ciscarl2.estimators import crossfit_nuisances, phi_on_holdout
from ciscarl2.gate2 import pseudo_outcome
from ciscarl2.gate20 import _capped_G
from ciscarl2.gate32 import _fit_leaves, _select
from ciscarl2.gate4d import TSTAR
from ciscarl2.paths import data_path
from ciscarl2.rules import eval_rule

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results"
SEED = 2024
Z95 = float(norm.ppf(0.95))
COV = ["cd40", "cd80", "age", "wtkg", "karnof", "hemo", "homo",
       "race", "gender", "drugs", "str2", "symptom"]


def load():
    d = pd.read_csv(data_path())
    d = d[d["arms"].isin([0, 1])].reset_index(drop=True)
    X = d[COV].to_numpy(float)
    A = (d["arms"] == 1).to_numpy(int)
    T = d["days"].to_numpy(float)
    E = d["cens"].to_numpy(int)
    idx = np.arange(len(d))
    strat = A * 2 + E
    disc, hold = train_test_split(idx, test_size=0.5, random_state=SEED,
                                  stratify=strat)
    val, asm = train_test_split(hold, test_size=0.5, random_state=SEED + 1,
                                stratify=strat[hold])
    return d, X, A, T, E, disc, val, asm


def rule_text(cond, mu, sd):
    return " & ".join(f"{COV[f]} {op} {thr*sd[f]+mu[f]:.1f}"
                      for f, op, thr in cond) if cond else "(constant)"


def gates_table(score, dphi, k=5, seed=SEED):
    order = np.argsort(score, kind="mergesort")
    bins = np.array_split(order, k)
    rows = []
    for i, b in enumerate(bins, 1):
        eff = float(dphi[b].mean())
        se = float(np.sqrt(((dphi[b] - eff) ** 2).sum()) / len(b))
        rows.append({"quintile": i, "n": len(b),
                     "mean_score": float(score[b].mean()),
                     "effect": eff, "se": se,
                     "lo": eff - 1.96 * se, "hi": eff + 1.96 * se})
    t = pd.DataFrame(rows)

    # top minus bottom, bootstrap over validation patients
    rng = np.random.RandomState(seed)
    top, bot = bins[-1], bins[0]
    diffs = []
    for _ in range(2000):
        bt = rng.choice(top, len(top), replace=True)
        bb = rng.choice(bot, len(bot), replace=True)
        diffs.append(dphi[bt].mean() - dphi[bb].mean())
    lo, hi = np.percentile(diffs, [2.5, 97.5])

    # linear trend across bin means, weighted by inverse variance
    x = t["quintile"].to_numpy(float)
    w = 1.0 / t["se"].to_numpy(float) ** 2
    slope = float(np.sum(w * (x - np.average(x, weights=w)) *
                         (t["effect"] - np.average(t["effect"], weights=w)))
                  / np.sum(w * (x - np.average(x, weights=w)) ** 2))
    return t, float(diffs and np.mean(diffs)), float(lo), float(hi), slope


def main() -> None:
    d, X, A, T, E, disc, val, asm = load()
    mu, sd = X[disc].mean(0), X[disc].std(0)
    Z = (X - mu) / sd
    XD, AD, TD, ED = Z[disc], A[disc], T[disc], E[disc]
    XV, AV, TV, EV = Z[val], A[val], T[val], E[val]

    muD, GD, Gmarg, fid, fcaps, _ = crossfit_nuisances(
        XD, AD, TD, ED, TSTAR, seed=SEED, return_folds=True,
        censor_with_treatment=True)
    G = _capped_G(muD, GD, Gmarg, fid, fcaps, "conditional", TD)
    psi = pseudo_outcome(AD, TD, TSTAR, muD, G)

    p1, p0 = phi_on_holdout(XD, AD, TD, ED, XV, AV, TV, TSTAR, seed=SEED)
    dphi = p1 - p0

    # GATES: rank validation by the discovery CART
    cart = DecisionTreeRegressor(max_depth=3, min_samples_leaf=60,
                                 criterion="squared_error", random_state=0)
    cart.fit(XD, psi)
    score = cart.predict(XV)
    tab, gap, lo, hi, slope = gates_table(score, dphi)

    print("=== GATES (quintiles of predicted benefit) ===")
    print(tab.round(3).to_string(index=False))
    print(f"top - bottom = {gap:+.3f} [{lo:+.3f}, {hi:+.3f}] "
          f"| trend slope {slope:+.3f}")

    # reduced-complexity variant: depth 2, proportional floor
    floor = max(20, int(np.ceil(0.05 * len(disc))))
    leaves = _fit_leaves(psi, XD, 2, 60)
    j, means, sup, fallback = _select(psi, leaves, floor=floor)
    cond = leaves[j]["cond"]
    mv = eval_rule(cond, XV)
    eff = float(dphi[mv].mean()) if mv.sum() else np.nan
    se = (float(np.sqrt(((dphi[mv] - eff) ** 2).sum()) / mv.sum())
          if mv.sum() else np.nan)
    lcb = eff - Z95 * se
    print("\n=== reduced complexity (depth 2, floor "
          f"{floor}) ===")
    print(f"rule {rule_text(cond, mu, sd)} | support {int(sup[j])} | "
          f"val n {int(mv.sum())} | effect {eff:+.3f} (SE {se:.3f}) | "
          f"LCB {lcb:+.3f} | {'TREAT' if lcb > 0 else 'INSUFFICIENT'}")

    tab.to_csv(OUT / "gate50_gates.csv", index=False)
    summary = {
        "gates_gap_top_minus_bottom": gap,
        "gates_gap_ci": [lo, hi],
        "gates_trend_slope": slope,
        "gates_supported": bool(lo > 0),
        "depth2_rule": rule_text(cond, mu, sd),
        "depth2_support": int(sup[j]),
        "depth2_val_n": int(mv.sum()),
        "depth2_effect": eff,
        "depth2_lcb": lcb,
        "depth2_decision": "TREAT" if lcb > 0 else "INSUFFICIENT",
    }
    (OUT / "gate50_gates.json").write_text(json.dumps(summary, indent=2),
                                           encoding="utf-8")
    lines = [
        "# Gate 50 — GATES and reduced complexity",
        "",
        "Ranking uses the discovery CART; effects are estimated on validation",
        "with AIPW from discovery-only nuisances (no leakage).",
        "",
        "## GATES",
        "```",
        tab.round(3).to_string(index=False),
        "```",
        f"- top − bottom: **{gap:+.3f}** [{lo:+.3f}, {hi:+.3f}]",
        f"- trend slope across quintiles: {slope:+.3f}",
        f"- ranking supported: **{bool(lo > 0)}**",
        "",
        "## Reduced complexity (depth 2, 5% floor)",
        f"- rule: `{rule_text(cond, mu, sd)}`",
        f"- support {int(sup[j])}, validation n {int(mv.sum())}",
        f"- effect {eff:+.3f} (SE {se:.3f}), LCB {lcb:+.3f}",
        f"- decision: **{'TREAT' if lcb > 0 else 'INSUFFICIENT'}**",
    ]
    (OUT / "gate50_gates.md").write_text("\n".join(lines) + "\n",
                                         encoding="utf-8")
    print("\nwrote results/gate50_gates.{csv,json,md}")


if __name__ == "__main__":
    main()
