"""C200-commit demo on ACTG175 covariates with synthetic outcomes.

Design (fixes the resample-before-split leakage):
  1. split the 1,054 real patients into discovery / validation / assessment
  2. resample WITHIN each split and draw fresh outcomes per row
  3. light jitter on continuous covariates so copies are not exact duplicates

Then the production C200-commit pipeline runs unchanged:
  Cox nuisances -> AIPW psi -> depth-3 CART -> support >= 200
  -> validation effect/SE -> one-sided 95% LCB -> TREAT / INSUFFICIENT

Run from the repository root:
    py -3.13 demo_synthetic_c200.py
Writes:
    results/demo_synthetic_c200_scan.csv
    results/demo_synthetic_c200.json
    results/demo_synthetic_c200.md
    results/demo_synthetic_c200_data.csv   (one committed run, for the UI)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.model_selection import train_test_split

import ciscarl2.dgp as dgp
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
STRENGTHS = (0.0, 0.2, 0.4, 0.6, 0.8)
N_DISC, N_VAL, N_ASM = 10000, 5000, 5000
CONT = ("cd40", "cd80", "age", "wtkg", "karnof")
JITTER = 0.02


def cohort():
    d = pd.read_csv(data_path())
    d = d[d["arms"].isin([0, 1])].reset_index(drop=True)
    X = d[dgp.COVARIATES].to_numpy(float)
    i_cd40 = dgp.COVARIATES.index("cd40")
    cut = float(np.median(X[:, i_cd40]))
    return X, X.mean(0), X.std(0), cut, i_cd40


def window(Xsrc, n, strength, lam0, lam_c0, rng, mu, sd, cut_z, i_cd40):
    idx = rng.choice(len(Xsrc), n, replace=True)
    Z = (Xsrc[idx] - mu) / sd
    cont = [dgp.COVARIATES.index(c) for c in CONT]
    Z[:, cont] += rng.normal(0.0, JITTER, (n, len(cont)))
    subgroup = Z[:, i_cd40] <= cut_z
    effect_vec = np.where(subgroup, float(strength), 0.0)
    sim = dgp.generate(Z, "independent", lam_c0, lam0, rng,
                       effect_vec=effect_vec)
    return Z, sim, subgroup


def rule_text(cond, mu, sd):
    parts = [f"{dgp.COVARIATES[f]} {op} {thr * sd[f] + mu[f]:.1f}"
             for f, op, thr in cond]
    return " & ".join(parts) if parts else "(constant)"


def run(strength, X, mu, sd, cut, i_cd40, lam0, lam_c0, seed=SEED):
    rng = np.random.RandomState(seed)
    idx = np.arange(len(X))
    disc_i, hold = train_test_split(idx, test_size=0.5, random_state=seed)
    val_i, asm_i = train_test_split(hold, test_size=0.5,
                                    random_state=seed + 1)
    cut_z = (cut - mu[i_cd40]) / sd[i_cd40]

    Zd, simd, subd = window(X[disc_i], N_DISC, strength, lam0, lam_c0, rng,
                            mu, sd, cut_z, i_cd40)
    Zv, simv, subv = window(X[val_i], N_VAL, strength, lam0, lam_c0, rng,
                            mu, sd, cut_z, i_cd40)
    Za, sima, suba = window(X[asm_i], N_ASM, strength, lam0, lam_c0, rng,
                            mu, sd, cut_z, i_cd40)

    Ad, Td, Ed = simd["A"], simd["Tobs"], simd["E"]
    Av, Tv, Ev = simv["A"], simv["Tobs"], simv["E"]
    Aa, Ta, Ea = sima["A"], sima["Tobs"], sima["E"]

    muD, GD, Gmarg, fid, fcaps, _ = crossfit_nuisances(
        Zd, Ad, Td, Ed, TSTAR, seed=seed, return_folds=True)
    G = _capped_G(muD, GD, Gmarg, fid, fcaps, "conditional", Td)
    psi = pseudo_outcome(Ad, Td, TSTAR, muD, G)

    leaves = _fit_leaves(psi, Zd, 3, 60)
    j, _, sup, fallback = _select(psi, leaves)
    cond = leaves[j]["cond"]
    support = int(sup[j])

    p1v, p0v = phi_on_holdout(Zd, Ad, Td, Ed, Zv, Av, Tv, TSTAR, seed=seed)
    dphi_v = p1v - p0v
    mv = eval_rule(cond, Zv)
    kv = int(mv.sum())
    eff = float(dphi_v[mv].mean()) if kv else np.nan
    se = (float(np.sqrt(((dphi_v[mv] - eff) ** 2).sum()) / kv)
          if kv else np.nan)
    lcb = eff - Z95 * se if np.isfinite(se) else np.nan
    decided = bool(np.isfinite(lcb) and lcb > 0)

    p1a, p0a = phi_on_holdout(Zd, Ad, Td, Ed, Za, Aa, Ta, TSTAR, seed=seed)
    dphi_a = p1a - p0a
    ma = eval_rule(cond, Za)
    assess = float(dphi_a[ma].mean()) if ma.sum() else np.nan
    tau_v = simv["S1"] - simv["S0"]
    tau_a = sima["S1"] - sima["S0"]
    true_v = float(tau_v[mv].mean()) if kv else np.nan
    true_a = float(tau_a[ma].mean()) if ma.sum() else np.nan
    purity = (float((ma & suba).sum() / ma.sum()) if ma.sum() else np.nan)
    recall = (float((ma & suba).sum() / suba.sum()) if suba.sum() else np.nan)

    return dict(
        strength=strength, rule=rule_text(cond, mu, sd),
        conditions=len(cond), fallback=bool(fallback), support=support,
        validation_n=kv, validation_effect=eff, validation_se=se, lcb=lcb,
        decision="TREAT" if decided else "INSUFFICIENT",
        assessment_effect=assess, true_validation_effect=true_v,
        true_assessment_effect=true_a, purity=purity, recall=recall,
        true_overall_effect=float(tau_a.mean()),
        Zd=Zd, Ad=Ad, Td=Td, Ed=Ed, Zv=Zv, Av=Av, Tv=Tv, Ev=Ev,
        Za=Za, Aa=Aa, Ta=Ta, Ea=Ea, mv=mv, subd=subd, subv=subv,
        suba=suba,
    )


def main() -> None:
    X, mu, sd, cut, i_cd40 = cohort()
    lam0 = dgp.lambda0_for_target_survival((X - mu) / sd, target=0.735)
    lam_c0 = dgp.calibrate_lam_c("independent", 0.12, (X - mu) / sd, lam0)
    print(f"cohort {X.shape} | cut {cut:.1f} "
          f"({(X[:, i_cd40] <= cut).mean():.1%}) | lam0 {lam0:.6f}")

    runs = [run(s, X, mu, sd, cut, i_cd40, lam0, lam_c0) for s in STRENGTHS]
    cols = ("strength", "rule", "conditions", "fallback", "support",
            "validation_n", "validation_effect", "validation_se", "lcb",
            "decision", "assessment_effect", "true_validation_effect",
            "true_assessment_effect", "purity", "recall",
            "true_overall_effect")
    scan = pd.DataFrame([{k: r[k] for k in cols} for r in runs])
    scan.to_csv(OUT / "demo_synthetic_c200_scan.csv", index=False)

    committed = [r for r in runs if r["decision"] == "TREAT"]
    treat = max(committed, key=lambda r: r["purity"]) if committed else None

    if treat is not None:
        d = pd.DataFrame({
            "split": (["discovery"] * len(treat["Zd"])
                      + ["validation"] * len(treat["Zv"])
                      + ["assessment"] * len(treat["Za"])),
            "arm": np.concatenate([treat["Ad"], treat["Av"], treat["Aa"]]),
            "days": np.concatenate([treat["Td"], treat["Tv"], treat["Ta"]]),
            "event": np.concatenate([treat["Ed"], treat["Ev"], treat["Ea"]]),
            "true_subgroup": np.concatenate(
                [treat["subd"], treat["subv"], treat["suba"]]).astype(int),
        })
        # covariates per split
        parts = []
        for z in (treat["Zd"], treat["Zv"], treat["Za"]):
            parts.append(pd.DataFrame(z * sd + mu, columns=dgp.COVARIATES))
        d = pd.concat([pd.concat(parts, ignore_index=True), d], axis=1)
        d.to_csv(OUT / "demo_synthetic_c200_data.csv", index=False)

    lines = [
        "# C200-commit on ACTG175 covariates with synthetic outcomes",
        "",
        "Split-first design: the 1,054 real patients are split into discovery /",
        "validation / assessment, then rows are resampled within each split with",
        "fresh outcomes. No patient copy crosses a split.",
        "",
        "**Scale note.** This is a large-sample UI demonstration (10,000 / 5,000",
        "/ 5,000 rows), not the ACTG175 operating point. At the real split",
        "(527 / 263 / 264) the same pipeline usually abstains; see Gate 49",
        "(`results/gate49_verdict.md`).",
        "",
        f"Benefit exists only where `cd40 <= {cut:.1f}` (cohort median).",
        "",
        "```",
        scan[["strength", "validation_effect", "validation_se", "lcb",
              "decision", "support", "purity", "recall"]]
        .round(3).to_string(index=False),
        "```",
        "",
    ]
    if treat is not None:
        lines += [
            "## Committed run",
            f"- strength {treat['strength']} · rule `{treat['rule']}`",
            f"- support {treat['support']} · validation n {treat['validation_n']}",
            f"- effect {treat['validation_effect']:+.3f} "
            f"(SE {treat['validation_se']:.3f}) · LCB **{treat['lcb']:+.3f}**",
            f"- **decision {treat['decision']}** · purity {treat['purity']:.2f} "
            f"· recall {treat['recall']:.2f}",
            f"- true effect on validation {treat['true_validation_effect']:+.3f}",
        ]
    else:
        lines += ["No commit at these strengths."]
    (OUT / "demo_synthetic_c200.md").write_text("\n".join(lines) + "\n",
                                                encoding="utf-8")
    (OUT / "demo_synthetic_c200.json").write_text(
        json.dumps({k: v for k, v in (treat or runs[0]).items()
                    if not isinstance(v, np.ndarray)}, indent=2),
        encoding="utf-8")

    print("\n=== scan ===")
    print(scan[["strength", "validation_effect", "validation_se", "lcb",
                "decision", "support", "purity", "recall"]]
          .round(3).to_string(index=False))
    print("\nwrote results/demo_synthetic_c200.*")


if __name__ == "__main__":
    main()
