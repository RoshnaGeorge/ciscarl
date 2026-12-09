# IEEE paper — Overleaf package

`main.tex` is a complete IEEEtran conference paper (two-column, ~8 pages) built
from the repository's own results, including Gate 49.

## Upload to Overleaf

1. Zip this folder (or use `CISCaRL_IEEE_Overleaf.zip`, already prepared).
2. Overleaf → **New Project → Upload Project** → select the zip.
3. Set the compiler to **pdfLaTeX** (Menu → Compiler).
4. Root document: `main.tex`. Build.

No extra packages are required beyond a standard TeX Live: `IEEEtran`, `cite`,
`amsmath`, `amssymb`, `graphicx`, `booktabs`, `multirow`, `array`, `url`,
`times`, `fontenc`.

## Files

```
main.tex            the paper
references.bib      BibTeX database
figs/fig_km.pdf     Kaplan–Meier by arm
figs/fig_tradeoff.pdf  capture vs effect per treated patient
figs/fig_stability.pdf split-half stability by leaf
figs/fig_mde.pdf    minimum detectable effect by support (optional)
make_figs.py        regenerates the figures
```

## Regenerating the figures

From the repository root:

```bash
py -3.13 paper/ieee/make_figs.py
```

Requires `pandas`, `matplotlib`, `lifelines`. Writes vector PDFs into `figs/`.

## Where every number comes from

| paper element | source |
|---|---|
| balance, τ, HR, S(730), KM | `results/CANONICAL_RESULTS.md`, `ACTG175.csv` |
| decision table | `results/gate49_real.csv` |
| matched simulation | `results/gate49_sim_summary.csv` |
| MDE table | `results/gate49_power.csv` |
| net benefit | `results/gate49_net_benefit.csv` |
| stability | `results/gate49_stability.csv` |
| SHAP / LIME | `results/gate48_*.csv` |

## Honest framing

The paper reports a negative result at ACTG175 scale: the model abstains, the
abstention is shown to be statistically correct, and the matched simulation
shows no subgroup variant beats the constant baseline on population MAE or
free-treatment policy value. Do not edit those sections into a positive claim;
the value of the paper is the evaluation, not the subgroup.

## Note

No LaTeX compiler was available on the authoring machine, so `main.tex` was
validated structurally (balanced environments, resolved citations, present
figures) but first compiled on Overleaf. If a build error appears, it will be a
package or spacing issue, not missing content.
