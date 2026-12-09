# CISCaRL dashboard

Read-only Streamlit dashboard over the canonical CISCaRL evidence in this
repository.

## Run

From the repository root:

```bash
py -3.13 -m streamlit run dashboard/app.py
```

If port 8501 is busy, pick another:

```bash
py -3.13 -m streamlit run dashboard/app.py --server.port 8766
```

Then open http://localhost:8766.

## Tabs

| tab | content |
|---|---|
| **Cohort** | KPI tiles, cohort flow (1,054 → 527 / 263 / 264), age and CD4 densities, baseline table |
| **Survival Analysis** | KM by arm, Greenwood CI band, S(730) by CD4 tertile, key metrics |
| **Decision Support** | INSUFFICIENT banner, rule, validation/LCB arithmetic, assessment, gate evidence, learner comparison |
| **Explainability** | local/global switch: patient SHAP, rule path, LIME — or global SHAP, beeswarm, agreement, group SHAP |

Sidebar: patient selector (264 assessment patients), local/global view, panel
toggles, panels per row, CI arm, and the decision status.

## What it reads

| file | used for |
|---|---|
| `ACTG175.csv` | Kaplan–Meier curves, risk groups, baseline table |
| `results/gate48_shap.csv` | global SHAP table |
| `results/gate48_agreement.csv` | SHAP–LIME agreement |
| `results/gate48_groups.csv` | group-wise SHAP |
| `results/gate48_lime.csv` | per-patient LIME top-5 |
| `results/gate46_summary.csv` | learner comparison |
| `results/CANONICAL_RESULTS.md` | reported numbers (hard-coded, cited in captions) |
| `dashboard/data/local_shap.csv` | exact TreeSHAP per assessment patient |

Nothing is refitted at runtime except the Kaplan–Meier curves and the
unadjusted Cox model used for the survival metrics.

## Regenerate the local SHAP cache

Only needed if `ciscarl2/gate48.py` or the split changes:

```bash
py -3.13 dashboard/build_cache.py
```

It runs `ciscarl2.gate48._prepare()` (~3 s), computes exact TreeSHAP for the
264 assessment patients, and writes `dashboard/data/local_shap.csv`.

## Scope

The dashboard is descriptive. The model abstains on ACTG175 (validation LCB
−0.250), and no tab presents the assessment estimate as confirmatory.
