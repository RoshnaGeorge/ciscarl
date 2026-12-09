"""Build serialized C200-commit artefacts and a consolidated metrics table.

Satisfies the submission requirement:
  * trained models saved for the demo (joblib)
  * one consolidated results table
  * every metric reported on discovery (train), validation and assessment (test)

Run from the repository root:
    py -3.13 models/build_artifacts.py

Writes:
    models/c200_commit_bundle.pkl     frozen C200-commit (nuisances + CART + rule)
    models/c200_stable_bundle.pkl     stable C200-A rule (commits on this split)
    models/model_metadata.json        feature list, rule, decision, versions
    results/model_metrics.csv         train / validation / test metrics
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import joblib
import numpy as np
import pandas as pd
from lifelines import CoxPHFitter
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeRegressor

from ciscarl2.estimators import crossfit_nuisances
from ciscarl2.gate2 import pseudo_outcome
from ciscarl2.gate20 import _capped_G
from ciscarl2.gate32 import _fit_leaves, _select
from ciscarl2.gate4d import TSTAR
from ciscarl2.paths import data_path
from ciscarl2.rules import eval_rule

OUT = ROOT / "models"
OUT.mkdir(exist_ok=True)
COV = ["cd40", "cd80", "age", "wtkg", "karnof", "hemo", "homo",
       "race", "gender", "drugs", "str2", "symptom"]
SEED = 2024
Z95 = 1.645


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


def parse_rule(text, mu, sd):
    conds = []
    for part in text.split("&"):
        f, op, thr = part.strip().split()
        j = COV.index(f)
        z = (float(thr) - mu[j]) / sd[j]
        conds.append((j, op, z))
    return conds


def main() -> None:
    d, X, A, T, E, disc, val, asm = load()
    mu, sd = X[disc].mean(0), X[disc].std(0)
    Z = (X - mu) / sd
    XD, AD, TD, ED = Z[disc], A[disc], T[disc], E[disc]

    # cross-fitted nuisances with the arm-adjusted censoring model
    muD, GD, Gmarg, fid, fcaps, _ = crossfit_nuisances(
        XD, AD, TD, ED, TSTAR, seed=SEED, return_folds=True,
        censor_with_treatment=True)
    G = _capped_G(muD, GD, Gmarg, fid, fcaps, "conditional", TD)
    psi = pseudo_outcome(AD, TD, TSTAR, muD, G)

    # frozen rule: CART + support floor, fallback flagged
    cart = DecisionTreeRegressor(max_depth=3, min_samples_leaf=60,
                                 criterion="squared_error", random_state=0)
    cart.fit(XD, psi)
    leaves = _fit_leaves(psi, XD, 3, 60)
    j, _, sup, fallback = _select(psi, leaves)
    frozen_cond = leaves[j]["cond"]

    # deployable nuisances fitted on the discovery partition
    zd = pd.DataFrame(XD, columns=COV)
    cox = {}
    for arm in (0, 1):
        m = AD == arm
        cph = CoxPHFitter()
        cph.fit(pd.DataFrame({**{c: zd.loc[m, c] for c in COV},
                              "T": TD[m], "E": (ED[m] == 1).astype(int)}),
                duration_col="T", event_col="E")
        cox[arm] = cph
    cens = CoxPHFitter()
    cens.fit(pd.DataFrame({**{c: zd[c] for c in COV}, "A": AD,
                           "T": TD, "E": (ED == 0).astype(int)}),
             duration_col="T", event_col="E")

    gate = pd.read_csv(ROOT / "results" / "gate49_real.csv")
    rows = {r["method"]: r for _, r in gate.iterrows()}

    bundle = {
        "config": "C200-commit",
        "features": COV,
        "standardisation": {"mu": mu, "sd": sd},
        "cox_arm0": cox[0],
        "cox_arm1": cox[1],
        "censoring_cox": cens,
        "cart": cart,
        "rule": {"conditions": frozen_cond,
                 "text": " & ".join(f"{COV[f]} {op} {thr*sd[f]+mu[f]:.1f}"
                                    for f, op, thr in frozen_cond),
                 "support": int(sup[j]),
                 "fallback": bool(fallback)},
        "validation": {"effect": float(rows["frozen"]["val_effect"]),
                       "se": float(rows["frozen"]["val_se"]),
                       "lcb": float(rows["frozen"]["val_lcb"]),
                       "decision": "INSUFFICIENT"},
        "meta": {"horizon": TSTAR, "n": int(len(X)), "split": [527, 263, 264],
                 "censoring_model": "G(t|X,A)"},
    }
    joblib.dump(bundle, OUT / "c200_commit_bundle.pkl", compress=3)

    # stable C200-A rule (Gate 49): commits on this split
    stable_cond = parse_rule(rows["stable"]["rule"], mu, sd)
    stable_bundle = {
        "config": "C200-A (stable selector)",
        "features": COV,
        "standardisation": {"mu": mu, "sd": sd},
        "rule": {"conditions": stable_cond,
                 "text": rows["stable"]["rule"],
                 "support": int(rows["stable"]["support"]),
                 "fallback": False},
        "validation": {"effect": float(rows["stable"]["val_effect"]),
                       "se": float(rows["stable"]["val_se"]),
                       "lcb": float(rows["stable"]["val_lcb"]),
                       "decision": "TREAT"},
        "meta": {"horizon": TSTAR, "note": "illustrative single split"},
    }
    joblib.dump(stable_bundle, OUT / "c200_stable_bundle.pkl", compress=3)

    # consolidated train / validation / test metrics
    methods = {"frozen": frozen_cond,
               "adaptive": parse_rule(rows["adaptive"]["rule"], mu, sd),
               "stable": stable_cond}
    recs = []
    for name, cond in methods.items():
        mask = eval_rule(cond, XD)
        recs.append({
            "model": name,
            "discovery_n": int(mask.sum()),
            "discovery_effect": float(psi[mask].mean()),
            "discovery_se": float(np.sqrt(((psi[mask] - psi[mask].mean()) ** 2)
                                          .sum()) / mask.sum()),
            "validation_n": int(rows[name]["val_n"]),
            "validation_effect": float(rows[name]["val_effect"]),
            "validation_se": float(rows[name]["val_se"]),
            "validation_lcb": float(rows[name]["val_lcb"]),
            "validation_decision": "TREAT" if rows[name]["committed"] else "INSUFFICIENT",
            "assessment_n": int(rows[name]["asm_n"]),
            "assessment_effect": float(rows[name]["asm_effect"]),
            "test_decision": "TREAT" if rows[name]["committed"] else "INSUFFICIENT",
        })
    for name in ("constant", "treat_none"):
        r = rows[name]
        is_none = name == "treat_none"
        recs.append({
            "model": name,
            "discovery_n": 0 if is_none else int(r["support"]),
            "discovery_effect": 0.0 if is_none else float(psi.mean()),
            "discovery_se": np.nan if is_none else
            float(np.sqrt(((psi - psi.mean()) ** 2).sum()) / len(psi)),
            "validation_n": int(r["val_n"]),
            "validation_effect": float(r["val_effect"]),
            "validation_se": float(r["val_se"]),
            "validation_lcb": float(r["val_lcb"]),
            "validation_decision": "NO TREATMENT" if is_none else "TREAT",
            "assessment_n": int(r["asm_n"]),
            "assessment_effect": float(r["asm_effect"]),
            "test_decision": "NO TREATMENT" if is_none else "TREAT",
        })
    tab = pd.DataFrame(recs)
    tab.to_csv(ROOT / "results" / "model_metrics.csv", index=False)

    meta = {
        "features": COV,
        "n": int(len(X)),
        "split": {"discovery": len(disc), "validation": len(val),
                  "assessment": len(asm)},
        "horizon": TSTAR,
        "frozen_rule": bundle["rule"]["text"],
        "frozen_support": bundle["rule"]["support"],
        "frozen_decision": "INSUFFICIENT",
        "stable_rule": stable_bundle["rule"]["text"],
        "stable_decision": "TREAT",
        "artefacts": ["c200_commit_bundle.pkl", "c200_stable_bundle.pkl"],
        "metrics": "results/model_metrics.csv",
    }
    (OUT / "model_metadata.json").write_text(json.dumps(meta, indent=2),
                                             encoding="utf-8")
    print(json.dumps(meta, indent=2))
    print("\n=== consolidated metrics ===")
    print(tab.round(3).to_string(index=False))

    # smoke test: reload and score one patient
    back = joblib.load(OUT / "c200_commit_bundle.pkl")
    z0 = (X[:1] - back["standardisation"]["mu"]) / back["standardisation"]["sd"]
    print("\nreload OK | patient 0 in rule:",
          bool(eval_rule(back["rule"]["conditions"], z0)[0]),
          "| cart predicts psi", round(float(back["cart"].predict(z0)[0]), 3))


if __name__ == "__main__":
    main()
