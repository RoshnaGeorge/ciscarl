"""Regenerate dashboard/data/local_shap.csv.

Runs the same preparation as Gate 48, fits the final depth-3 CART, computes
exact TreeSHAP for the 264 assessment patients, and stores the raw covariates
alongside so the dashboard can render a query instance.

Run from the repository root:
    py -3.13 dashboard/build_cache.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import shap

from ciscarl2 import dgp
from ciscarl2.gate48 import _prepare

HERE = Path(__file__).resolve().parent
OUT = HERE / "data"
OUT.mkdir(parents=True, exist_ok=True)


def main() -> None:
    (tree, XD, XDr, XA, XAr, AA, TA, EA, disc, asm, cond, support,
     fallback, mu, sd) = _prepare()

    explainer = shap.TreeExplainer(tree)
    sv = np.asarray(explainer.shap_values(XA))
    if sv.ndim == 3:
        sv = sv[0]
    base = float(np.ravel(explainer.expected_value)[0])

    out = pd.DataFrame(sv, columns=[f"shap_{c}" for c in dgp.COVARIATES])
    for i, c in enumerate(dgp.COVARIATES):
        out[c] = XAr[:, i]
    out["patient_index"] = asm.astype(int)
    out["pred_psi"] = tree.predict(XA)

    cd40 = dgp.COVARIATES.index("cd40")
    wtkg = dgp.COVARIATES.index("wtkg")
    homo = dgp.COVARIATES.index("homo")
    out["in_rule"] = ((XAr[:, cd40] <= 407.5) & (XAr[:, wtkg] > 71.0)
                      & (XAr[:, homo] <= 0.5))

    out.to_csv(OUT / "local_shap.csv", index=False)
    (OUT / "local_meta.json").write_text(json.dumps({
        "base_value": base,
        "rule": "cd40 <= 407.5 & wtkg > 71.0 & homo <= 0.5",
        "support": int(support),
        "fallback": bool(fallback),
        "n_assessment": int(len(asm)),
        "conditions": [list(map(str, c)) for c in cond],
    }, indent=2), encoding="utf-8")

    print(f"wrote {len(out)} rows to {OUT / 'local_shap.csv'}")
    print(f"base value {base:+.4f} | support {support} | fallback {fallback}")


if __name__ == "__main__":
    main()
