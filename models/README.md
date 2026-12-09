# Saved models and consolidated metrics

Two requirements from the review are satisfied here.

## 1. Trained models are serialized

| file | contents |
|---|---|
| `c200_commit_bundle.pkl` | frozen C200-commit: standardisation, per-arm Cox, censoring Cox `G(t|X,A)`, depth-3 CART, rule, validation summary |
| `c200_stable_bundle.pkl` | stable C200-A rule (the one that commits on the canonical split) |
| `model_metadata.json` | feature list, split sizes, rule text, decisions |

Load with:

```python
import joblib, numpy as np
b = joblib.load("models/c200_commit_bundle.pkl")
z = (X - b["standardisation"]["mu"]) / b["standardisation"]["sd"]
psi = b["cart"].predict(z)
surv0 = b["cox_arm0"].predict_survival_function(...)
```

Regenerate:

```bash
py -3.13 models/build_artifacts.py
```

The script also reloads the bundle at the end and scores one patient, so a broken
pickle fails loudly.

## 2. Consolidated metrics with train / validation / test

`results/model_metrics.csv` has one row per method and three column blocks:

| block | partition | meaning |
|---|---|---|
| `discovery_*` | discovery (train) | support, mean AIPW effect, SE |
| `validation_*` | validation | effect, SE, one-sided LCB, decision |
| `assessment_*` | assessment (test) | effect, size, decision |

| model | discovery n | validation effect (LCB) | assessment effect | decision |
|---|---:|---|---:|---|
| frozen C200 | 61 | +0.109 (−0.256) | +0.394 | INSUFFICIENT |
| adaptive | 28 | +0.532 (−0.140) | +0.173 | INSUFFICIENT |
| stable C200-A | 278 | +0.164 (+0.020) | +0.234 | TREAT |
| constant / treat-all | 527 | +0.184 (+0.084) | +0.116 | TREAT |
| treat-none | 0 | 0.000 | 0.000 | NO TREATMENT |

The discovery effect is computed on the same cross-fitted pseudo-outcome used for
rule selection, so train and held-out numbers are on the same scale.

## Notes

- Nuisances are fitted on the discovery partition only; the pickle is a
  deployable snapshot, not a re-estimation of the frozen results.
- The stable bundle is illustrative (single canonical split); the confirmatory
  evidence remains the matched 40-replication simulation in `gate49_sim_summary.csv`.
- The `treat_none` row is a reference baseline, not a learned model.
