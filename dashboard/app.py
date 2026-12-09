"""CISCaRL — ACTG175 survival & explainability dashboard.

Read-only Streamlit app over the repository's canonical evidence:
  ACTG175.csv                  raw trial data (arms 0/1)
  results/CANONICAL_RESULTS.md single source of truth for reported numbers
  results/gate48_*.csv         SHAP / LIME audit outputs
  dashboard/data/local_shap.csv precomputed exact TreeSHAP for 264 assessment patients

Run from the repository root:
    py -3.13 -m streamlit run dashboard/app.py
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["figure.autolayout"] = True
import numpy as np
import pandas as pd
import streamlit as st
from lifelines import CoxPHFitter, KaplanMeierFitter
from lifelines.statistics import logrank_test

# --------------------------------------------------------------------------- #
# paths / constants
# --------------------------------------------------------------------------- #
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "ACTG175.csv"
RES = ROOT / "results"
CACHE = HERE / "data"
FIGS = ROOT / "paper" / "figs"

HORIZON = 730
RULE_TEXT = "cd40 ≤ 407.5  &  wtkg > 71.0  &  homo ≤ 0.5"

BLUE, ORANGE, RED = "#1F4E79", "#B7791F", "#B23A48"
TEAL, INK, MUTED, GRID = "#2C7A7B", "#16232F", "#5C6B7A", "#E3E8EE"

st.set_page_config(page_title="CISCaRL · ACTG175", page_icon="◈",
                   layout="wide", initial_sidebar_state="expanded")

st.markdown(
    """
    <style>
      .stApp { background:#F4F7F9; }
      .block-container { padding-top:0.8rem; padding-bottom:2.2rem; max-width:1560px; }
      h1,h2,h3,h4 { color:#16232F; }

      .study-bar { display:grid; grid-template-columns:1fr auto;
        align-items:center; gap:10px 18px; background:#FFFFFF;
        border:1px solid #DDE4EB; border-radius:10px;
        padding:14px 20px; margin-bottom:16px; }
      .brand { grid-column:1; grid-row:1; display:flex; align-items:center;
        gap:12px; min-width:0; }
      .mark { width:38px; height:38px; border-radius:8px; background:#12324B;
        color:#FFFFFF; display:flex; align-items:center; justify-content:center;
        font-weight:700; font-size:18px; flex:0 0 auto; }
      .brand-title { font-size:0.95rem; font-weight:700; color:#12324B;
        letter-spacing:-0.01em; white-space:nowrap; }
      .brand-sub { font-size:0.60rem; color:#5C6B7A; text-transform:uppercase;
        letter-spacing:0.12em; margin-top:1px; white-space:nowrap; }
      .study-meta { grid-column:1 / -1; grid-row:2; display:flex; gap:28px;
        border-top:1px solid #EEF1F5; padding-top:10px; }
      .study-meta div { font-size:0.80rem; color:#16232F; font-weight:600; }
      .study-meta span { display:block; font-size:0.56rem; color:#5C6B7A;
        font-weight:600; text-transform:uppercase; letter-spacing:0.10em;
        margin-bottom:1px; }
      .status { grid-column:2; grid-row:1; justify-self:end;
        display:flex; align-items:center; gap:7px;
        background:#FBEAEC; color:#8E2633; border:1px solid #F0C9CE;
        padding:7px 12px; border-radius:6px; font-size:0.66rem; font-weight:700;
        letter-spacing:0.06em; text-transform:uppercase; white-space:nowrap; }
      .status .dot { width:7px; height:7px; border-radius:50%; background:#B23A48; }

      .sec { margin:2px 0 10px; }
      .sec-title { display:block; font-size:0.72rem; font-weight:700; color:#12324B;
        text-transform:uppercase; letter-spacing:0.08em;
        border-left:3px solid #2C7A7B; padding-left:8px; line-height:1.35; }
      .sec-sub { display:block; font-size:0.68rem; color:#5C6B7A;
        margin-top:2px; padding-left:11px; }

      div[data-testid="stMetric"] { background:#FFFFFF; border:1px solid #DDE4EB;
        border-radius:8px; padding:12px 14px; }
      div[data-testid="stMetricLabel"] p { color:#5C6B7A; font-size:0.64rem;
        font-weight:600; text-transform:uppercase; letter-spacing:0.08em; }
      div[data-testid="stMetricValue"] { font-size:1.18rem; color:#12324B;
        font-weight:700; }

      button[data-baseweb="tab"] { font-weight:600; font-size:0.85rem; color:#5C6B7A; }
      button[aria-selected="true"][data-baseweb="tab"] { color:#12324B; }

      .flow { display:flex; align-items:stretch; }
      .flow-step { flex:1; background:#F8FAFC; border:1px solid #DDE4EB;
        border-radius:8px; padding:10px 14px; }
      .flow-step .n { font-size:1.15rem; font-weight:700; color:#12324B; }
      .flow-step .l { font-size:0.64rem; font-weight:700; text-transform:uppercase;
        letter-spacing:0.08em; color:#2B5F7E; }
      .flow-step .r { font-size:0.68rem; color:#5C6B7A; }
      .flow-arrow { display:flex; align-items:center; padding:0 8px;
        color:#9AA8B6; font-size:0.9rem; }

      .chip { display:inline-block; background:#EEF3F7; color:#16232F;
        border:1px solid #DDE4EB; border-radius:6px; padding:3px 8px;
        margin:2px 4px 2px 0; font-size:0.74rem;
        font-family:ui-monospace,Consolas,monospace; }
      .path-ok { color:#2C7A7B; font-weight:700; }
      .path-no { color:#B23A48; font-weight:700; }
      .note { color:#5C6B7A; font-size:0.74rem; }
      code { color:#12324B !important; background:#EEF3F7 !important;
        padding:1px 5px; border-radius:4px; }
      [data-testid="stMain"] { overflow-x:hidden; }
    </style>
    """,
    unsafe_allow_html=True,
)


# --------------------------------------------------------------------------- #
# data
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False)
def load_cohort() -> pd.DataFrame:
    d = pd.read_csv(DATA)
    d = d[d["arms"].isin([0, 1])].reset_index(drop=True)
    d["in_rule"] = ((d["cd40"] <= 407.5) & (d["wtkg"] > 71.0)
                    & (d["homo"] <= 0.5))
    d["risk_group"] = pd.qcut(d["cd40"], 3,
                              labels=["High risk", "Medium risk", "Low risk"])
    return d


@st.cache_data(show_spinner=False)
def load_cache() -> pd.DataFrame:
    return pd.read_csv(CACHE / "local_shap.csv")


@st.cache_data(show_spinner=False)
def load_meta() -> dict:
    return json.loads((CACHE / "local_meta.json").read_text())


@st.cache_data(show_spinner=False)
def load_gate48() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    shap = pd.read_csv(RES / "gate48_shap.csv")
    agree = pd.read_csv(RES / "gate48_agreement.csv")
    groups = pd.read_csv(RES / "gate48_groups.csv")
    return shap, agree, groups


@st.cache_data(show_spinner=False)
def load_lime() -> pd.DataFrame:
    p = RES / "gate48_lime.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def survival_fits() -> dict:
    d = load_cohort()
    out: dict = {}
    for arm in (0, 1):
        s = d[d["arms"] == arm]
        kmf = KaplanMeierFitter(label=f"Treatment {arm}")
        kmf.fit(s["days"], s["cens"])
        out[arm] = kmf
    return out


@st.cache_data(show_spinner=False)
def key_metrics() -> dict:
    d = load_cohort()
    km = survival_fits()
    cph = CoxPHFitter().fit(d[["days", "cens", "arms"]], "days", "cens")
    lr = logrank_test(d.loc[d.arms == 0, "days"], d.loc[d.arms == 1, "days"],
                      event_observed_A=d.loc[d.arms == 0, "cens"],
                      event_observed_B=d.loc[d.arms == 1, "cens"])
    return {
        "median0": float(km[0].median_survival_time_),
        "median1": float(km[1].median_survival_time_),
        "s730_0": km_at(km[0], HORIZON),
        "s730_1": km_at(km[1], HORIZON),
        "hr": float(np.exp(cph.params_["arms"])),
        "hr_lo": float(np.exp(cph.confidence_intervals_.loc["arms"].iloc[0])),
        "hr_hi": float(np.exp(cph.confidence_intervals_.loc["arms"].iloc[1])),
        "p": float(lr.p_value),
        "events": int(d["cens"].sum()),
        "n": int(len(d)),
    }


def km_at(kmf: KaplanMeierFitter, t: float) -> float:
    return float(kmf.predict(t))


def median_label(kmf: KaplanMeierFitter) -> str:
    m = kmf.median_survival_time_
    return "not reached" if (m is None or not np.isfinite(m)) else f"{m:,.0f} d"


# --------------------------------------------------------------------------- #
# figures
# --------------------------------------------------------------------------- #
def style_axes(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#d5dbe4")
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)


def fig_km(d: pd.DataFrame, show_ci_arm: int | None = None,
           show_marginal=True) -> plt.Figure:
    km = survival_fits()
    fig, ax = plt.subplots(figsize=(3.7, 2.7))
    colors = {0: ORANGE, 1: BLUE}
    for arm in (0, 1):
        f = km[arm].survival_function_
        ax.step(f.index, f.iloc[:, 0], where="post", lw=2.0,
                color=colors[arm], label=f"Treatment {arm}")
        if show_ci_arm is not None and arm == show_ci_arm:
            ci = km[arm].confidence_interval_
            ax.fill_between(ci.index, ci.iloc[:, 0], ci.iloc[:, 1],
                            step="post", color=colors[arm], alpha=0.18,
                            linewidth=0)
    if show_marginal:
        ax.axvline(HORIZON, color=MUTED, ls="--", lw=1)
        ax.annotate(f"{HORIZON} d", (HORIZON, 0.04), xytext=(4, 0),
                    textcoords="offset points", fontsize=7.5, color=MUTED)
    ax.set_xlim(0, 1050)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("Time (days)", fontsize=9, color=MUTED)
    ax.set_ylabel("Survival probability", fontsize=9, color=MUTED)
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    style_axes(ax)
    fig.tight_layout()
    return fig


def fig_ci(arm: int) -> plt.Figure:
    km = survival_fits()[arm]
    f, ci = km.survival_function_, km.confidence_interval_
    color = BLUE if arm == 1 else ORANGE
    fig, ax = plt.subplots(figsize=(3.7, 2.7))
    ax.fill_between(ci.index, ci.iloc[:, 0], ci.iloc[:, 1], step="post",
                    color=color, alpha=0.20, linewidth=0, label="95% CI")
    ax.step(f.index, f.iloc[:, 0], where="post", lw=2.0, color=color,
            label=f"Treatment {arm}")
    ax.axvline(HORIZON, color=MUTED, ls="--", lw=1)
    ax.set_xlim(0, 1050)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("Time (days)", fontsize=9, color=MUTED)
    ax.set_ylabel("Survival probability", fontsize=9, color=MUTED)
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    style_axes(ax)
    fig.tight_layout()
    return fig


def fig_risk() -> tuple[plt.Figure, pd.DataFrame]:
    d = load_cohort()
    rows = []
    for g in ["Low risk", "Medium risk", "High risk"]:
        s = d[d["risk_group"] == g]
        kmf = KaplanMeierFitter().fit(s["days"], s["cens"])
        rows.append({"group": g, "n": len(s),
                     "median": kmf.median_survival_time_,
                     "s730": km_at(kmf, HORIZON)})
    t = pd.DataFrame(rows)
    overall = km_at(KaplanMeierFitter().fit(d["days"], d["cens"]), HORIZON)

    fig, ax = plt.subplots(figsize=(3.7, 2.7))
    bars = ax.bar(t["group"], t["s730"], color=[BLUE, ORANGE, RED],
                  width=0.55)
    for b, v, n in zip(bars, t["s730"], t["n"]):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.018,
                f"{v:.3f}", ha="center", fontsize=10, color=INK)
        ax.text(b.get_x() + b.get_width() / 2, 0.04,
                f"n = {n}", ha="center", fontsize=8, color="white")
    ax.axhline(overall, color=MUTED, ls=":", lw=1)
    ax.annotate(f"overall S(730) = {overall:.3f}", (2.42, overall),
                xytext=(0, 4), textcoords="offset points",
                ha="right", fontsize=8, color=MUTED)
    ax.set_ylim(0, 1.02)
    ax.set_ylabel("730-day survival probability", fontsize=9, color=MUTED)
    ax.set_xlabel("Baseline CD4 tertile", fontsize=9, color=MUTED)
    style_axes(ax)
    fig.tight_layout()
    return fig, t


def fig_shap_local(row: pd.Series, base: float) -> plt.Figure:
    cols = [c for c in row.index if c.startswith("shap_")]
    names = [c.replace("shap_", "") for c in cols]
    vals = np.array([row[c] for c in cols], float)
    order = np.argsort(np.abs(vals))
    names = [names[i] for i in order]
    vals = vals[order]
    colors = [TEAL if v > 0 else RED for v in vals]
    fig, ax = plt.subplots(figsize=(3.8, 2.9))
    ax.barh(names, vals, color=colors)
    ax.axvline(0, color="#33322f", lw=0.9)
    ax.set_xlabel("SHAP value (impact on ψ, 730-day risk difference)",
                  fontsize=9, color=MUTED)
    style_axes(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, lw=0.8)
    pred = float(row["pred_psi"])
    ax.set_title(f"base {base:+.3f}  +  Σ SHAP  =  ψ {pred:+.3f}",
                 fontsize=9, color=MUTED, loc="left")
    return fig


def fig_pred_bar(row: pd.Series) -> plt.Figure:
    pred = float(row["pred_psi"])
    fig, ax = plt.subplots(figsize=(3.8, 1.7))
    color = TEAL if pred > 0 else RED
    ax.barh(["ψ"], [pred], color=color, height=0.42)
    ax.axvline(0, color="#33322f", lw=1)
    lo = min(-0.6, pred - 0.15)
    hi = max(0.6, pred + 0.15)
    ax.set_xlim(lo, hi)
    ax.text(pred, 0, f" {pred:+.3f}", va="center",
            ha="left" if pred > 0 else "right", fontsize=10, color=INK)
    ax.set_xlabel("Predicted τ(730 | x) = S₁ − S₀", fontsize=9, color=MUTED)
    ax.set_yticks([])
    style_axes(ax)
    ax.grid(axis="y", visible=False)
    return fig


def fig_shap_global(cache: pd.DataFrame) -> plt.Figure:
    cols = [c for c in cache.columns if c.startswith("shap_")]
    vals = cache[cols].abs().mean(0)
    vals = vals[vals > 0].sort_values(ascending=True)
    vals.index = [c.replace("shap_", "") for c in vals.index]
    fig, ax = plt.subplots(figsize=(3.7, 2.4))
    ax.barh(vals.index, vals.values, color=BLUE)
    ax.set_xlabel("mean |SHAP|", fontsize=9, color=MUTED)
    style_axes(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, lw=0.8)
    return fig


def fig_beeswarm(cache: pd.DataFrame, top: int = 9) -> plt.Figure:
    cols = [c for c in cache.columns if c.startswith("shap_")]
    imp = cache[cols].abs().mean(0).sort_values(ascending=False)
    feats = [c.replace("shap_", "") for c in imp.index
             if float(imp[c]) > 0][:top]
    rng = np.random.RandomState(0)
    fig, ax = plt.subplots(figsize=(3.8, 2.8))
    for i, f in enumerate(reversed(feats)):
        v = cache[f"shap_{f}"].to_numpy(float)
        raw = cache[f].to_numpy(float)
        norm = (raw - raw.min()) / (raw.max() - raw.min() + 1e-12)
        ax.scatter(v, i + rng.uniform(-0.20, 0.20, len(v)), c=norm,
                   cmap="coolwarm", s=9, alpha=0.65, vmin=0, vmax=1)
    ax.set_yticks(range(len(feats)))
    ax.set_yticklabels(list(reversed(feats)), fontsize=8.5)
    ax.axvline(0, color="#33322f", lw=0.9)
    ax.set_xlabel("SHAP value", fontsize=9, color=MUTED)
    style_axes(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, lw=0.8)
    sm = plt.cm.ScalarMappable(cmap="coolwarm", norm=plt.Normalize(0, 1))
    cb = fig.colorbar(sm, ax=ax, fraction=0.03, pad=0.02)
    cb.ax.tick_params(labelsize=7)
    return fig


def fig_group_shap(groups: pd.DataFrame) -> plt.Figure:
    g = groups.copy()
    g["label"] = g["group"] + "=" + g["value"].astype(str)
    feats = ["cd40", "homo", "cd80", "wtkg"]
    fig, ax = plt.subplots(figsize=(3.8, 2.6))
    x = np.arange(len(g))
    w = 0.8 / len(feats)
    for k, f in enumerate(feats):
        ax.bar(x + k * w, g[f], width=w, label=f)
    ax.set_xticks(x + w * (len(feats) - 1) / 2)
    ax.set_xticklabels(g["label"], fontsize=8.5)
    ax.set_ylabel("mean |SHAP|", fontsize=9, color=MUTED)
    ax.legend(frameon=False, fontsize=7.5, ncol=4)
    style_axes(ax)
    fig.tight_layout()
    return fig


# --------------------------------------------------------------------------- #
# runtime state
# --------------------------------------------------------------------------- #
d = load_cohort()
cache = load_cache()
meta = load_meta()
shap_global, agree, groups = load_gate48()
lime = load_lime()
kmets = key_metrics()


def fig_hist(df: pd.DataFrame, col: str, xlabel: str, bins: int = 24):
    fig, ax = plt.subplots(figsize=(3.7, 2.5))
    for arm in (0, 1):
        ax.hist(df.loc[df["arms"] == arm, col], bins=bins, alpha=0.55,
                color=BLUE if arm == 1 else ORANGE, density=True,
                label=f"Arm {arm}")
    ax.set_xlabel(xlabel, fontsize=8.5, color=MUTED)
    ax.set_yticks([])
    ax.legend(frameon=False, fontsize=7.5)
    style_axes(ax)
    fig.tight_layout()
    return fig


def section(title: str, sub: str = "") -> None:
    st.markdown(
        f'<div class="sec"><div class="sec-title">{title}</div>'
        f'<div class="sec-sub">{sub}</div></div>',
        unsafe_allow_html=True)


def cohort_flow() -> str:
    steps = [("1,054", "Randomised", "arms 0 / 1"),
             ("527", "Discovery", "fit + select"),
             ("263", "Validation", "commit / abstain"),
             ("264", "Assessment", "held-out description")]
    out = []
    for i, (n, lab, role) in enumerate(steps):
        out.append(f'<div class="flow-step"><div class="n">{n}</div>'
                   f'<div class="l">{lab}</div>'
                   f'<div class="r">{role}</div></div>')
        if i < len(steps) - 1:
            out.append('<div class="flow-arrow">→</div>')
    return '<div class="flow">' + "".join(out) + "</div>"


# --------------------------------------------------------------------------- #
# sidebar
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.markdown(
        '<div style="display:flex;align-items:center;gap:10px;margin-bottom:2px;">'
        '<div class="mark" style="width:32px;height:32px;font-size:15px;">C</div>'
        '<div><div style="font-weight:700;color:#12324B;font-size:0.92rem;">CISCaRL</div>'
        '<div style="font-size:0.56rem;letter-spacing:0.12em;text-transform:uppercase;'
        'color:#5C6B7A;">Evidence console</div></div></div>',
        unsafe_allow_html=True)
    st.divider()

    options = cache["patient_index"].astype(int).tolist()
    default_i = 0
    if len(lime):
        in_lime = [i for i in options
                   if i in set(lime["assessment_index"].astype(int))]
        if in_lime:
            default_i = options.index(in_lime[0])

    def label(i: int) -> str:
        r = cache.loc[cache["patient_index"] == i].iloc[0]
        tag = "inside rule" if bool(r["in_rule"]) else "outside rule"
        return f"Patient {i} · {tag}"

    st.markdown('<div class="sec-title" style="border:none;padding-left:0;">'
                'Patient</div>', unsafe_allow_html=True)
    patient = st.selectbox("Patient", options, index=default_i,
                           format_func=label, label_visibility="collapsed")
    view = st.radio("Explanation view", ["Local", "Global"], horizontal=True)
    plots = st.multiselect("Local panels", ["predict", "path", "shap", "lime"],
                           default=["predict", "path", "shap", "lime"])
    per_row = st.radio("Panels per row", [1, 2], index=1, horizontal=True)
    ci_arm = st.radio("CI arm", [0, 1], index=1, horizontal=True,
                      format_func=lambda a: f"Arm {a}")

    st.divider()
    st.markdown(
        '<div style="border:1px solid #F0C9CE;background:#FBEAEC;border-radius:8px;'
        'padding:12px;">'
        '<div style="font-size:0.58rem;letter-spacing:0.10em;text-transform:uppercase;'
        'color:#8E2633;font-weight:700;">Decision</div>'
        '<div style="font-size:1.02rem;font-weight:700;color:#8E2633;margin-top:2px;">'
        'INSUFFICIENT</div>'
        '<div style="font-size:0.70rem;color:#8E2633;margin-top:4px;line-height:1.35;">'
        'Validation LCB −0.250 &lt; 0 → the model abstains.</div></div>',
        unsafe_allow_html=True)
    st.write("")
    st.markdown('<div class="note">Source of record<br>'
                '<code>results/CANONICAL_RESULTS.md</code></div>',
                unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# study header
# --------------------------------------------------------------------------- #
st.markdown(
    '<div class="study-bar">'
    '  <div class="brand">'
    '    <div class="mark">C</div>'
    '    <div>'
    '      <div class="brand-title">CISCaRL · Evidence Dashboard</div>'
    '      <div class="brand-sub">Clinical decision support · ACTG 175</div>'
    '    </div>'
    '  </div>'
    '  <div class="study-meta">'
    '    <div><span>Study</span>ACTG 175</div>'
    '    <div><span>Model</span>C200-I</div>'
    '    <div><span>Horizon</span>730 d</div>'
    '    <div><span>Cohort</span>1,054</div>'
    '  </div>'
    '  <div class="status"><span class="dot"></span>Insufficient</div>'
    '</div>',
    unsafe_allow_html=True)

tab_cohort, tab_surv, tab_decision, tab_expl = st.tabs(
    ["Cohort", "Survival Analysis", "Decision Support", "Explainability"])


# --------------------------------------------------------------------------- #
# 1. Cohort
# --------------------------------------------------------------------------- #
with tab_cohort:
    m = st.columns(4)
    m[0].metric("Patients", "1,054", help="Arms 0 and 1")
    m[1].metric("Arms", "532/522", help="Arm 0 / Arm 1 · 1:1 randomisation")
    m[2].metric("Events", "284", help="Composite endpoint")
    m[3].metric("In rule", "130", help="12.3% of the cohort")

    st.write("")
    with st.container(border=True):
        section("Cohort flow", "disjoint partitions · split seeds 2024 / 2025")
        st.markdown(cohort_flow(), unsafe_allow_html=True)
        st.caption("The rule was fitted and selected on Discovery, committed "
                   "on Validation, and described once on Assessment.")

    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            section("Age at baseline", "density by arm")
            st.pyplot(fig_hist(d, "age", "Age (years)"), width="stretch")
    with c2:
        with st.container(border=True):
            section("Baseline CD4", "density by arm")
            st.pyplot(fig_hist(d, "cd40", "CD4 (cells/mm³)"),
                      width="stretch")

    with st.container(border=True):
        section("Baseline characteristics", "continuous: mean ± sd · binary: proportion")
        rows = []
        for c in ["cd40", "cd80", "age", "wtkg", "karnof", "preanti"]:
            a = d.loc[d.arms == 0, c]
            b = d.loc[d.arms == 1, c]
            rows.append({"covariate": c,
                         "arm 0 (n=532)": f"{a.mean():.1f} ± {a.std():.1f}",
                         "arm 1 (n=522)": f"{b.mean():.1f} ± {b.std():.1f}"})
        for c in ["homo", "gender", "race", "drugs", "symptom", "hemo",
                  "oprior", "z30", "str2"]:
            a = d.loc[d.arms == 0, c].mean()
            b = d.loc[d.arms == 1, c].mean()
            rows.append({"covariate": c, "arm 0 (n=532)": f"{a:.1%}",
                         "arm 1 (n=522)": f"{b:.1%}"})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("No missing values in these columns. Max |SMD| = 0.089; "
                   "none reaches 0.1 and none survives BH correction.")


# --------------------------------------------------------------------------- #
# 2. Survival
# --------------------------------------------------------------------------- #
with tab_surv:
    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            section("Kaplan–Meier by treatment arm", "censoring = repo convention")
            st.pyplot(fig_km(d), width="stretch")
    with c2:
        with st.container(border=True):
            section(f"95% CI · arm {ci_arm}", "Greenwood band")
            st.pyplot(fig_ci(ci_arm), width="stretch")

    c3, c4 = st.columns(2)
    with c3:
        with st.container(border=True):
            section("730-day survival by risk group", "baseline CD4 tertile")
            fig_r, risk_tab = fig_risk()
            st.pyplot(fig_r, width="stretch")
            st.caption("Low risk = highest CD4 tertile.")
    with c4:
        with st.container(border=True):
            section("Key survival metrics", "unadjusted")
            metrics = pd.DataFrame({
                "Metric": ["S(730) · arm 0", "S(730) · arm 1", "HR (1 vs 0)",
                           "Log-rank p", "Events"],
                "Value": [f"{kmets['s730_0']:.3f}",
                          f"{kmets['s730_1']:.3f}",
                          f"{kmets['hr']:.2f}",
                          "< 0.001" if kmets["p"] < 0.001 else f"{kmets['p']:.3f}",
                          f"{kmets['events']}"],
            })
            st.dataframe(metrics, hide_index=True, width="stretch")
            st.caption(f"HR 95% CI [{kmets['hr_lo']:.2f}, {kmets['hr_hi']:.2f}]. "
                       "Cox model and log-rank test; censoring = `cens`.")


# --------------------------------------------------------------------------- #
# 3. Decision support
# --------------------------------------------------------------------------- #
with tab_decision:
    with st.container(border=True):
        st.markdown(
            '<div style="display:flex;align-items:center;gap:12px;">'
            '<span class="status" style="font-size:0.70rem;">'
            '<span class="dot"></span>Decision · insufficient</span>'
            '<span style="font-size:0.86rem;color:#5C6B7A;">The model abstains '
            'rather than reporting a 61-patient subgroup.</span></div>',
            unsafe_allow_html=True)
        st.markdown(
            f'<div style="margin-top:12px;font-size:0.92rem;color:#16232F;">'
            f'<b>Selected rule</b><br><code>{RULE_TEXT}</code></div>',
            unsafe_allow_html=True)
        st.caption("Support floor 200 cannot be met (largest leaf 173), so the "
                   "procedure falls back to a 61-patient subgroup. Commitment "
                   "requires the validation one-sided 95% LCB to exceed zero.")

    st.write("")
    k = st.columns(4)
    k[0].metric("Effect", "+0.116", help="Validation effect · n = 31")
    k[1].metric("SE", "0.222", help="Standard error of the validation effect")
    k[2].metric("95% LCB", "−0.250", help="Below 0 means the model abstains")
    k[3].metric("τ(730)", "+0.124", help="95% CI −0.002 to +0.250")

    c1, c2 = st.columns([0.52, 0.48])
    with c1:
        with st.container(border=True):
            section("Commitment arithmetic")
            st.markdown("```text\n"
                        "effect  = +0.116\n"
                        "SE      =  0.222\n"
                        "LCB     = effect − 1.645 × SE\n"
                        "        = 0.116 − 0.365\n"
                        "        = −0.249   →   < 0\n"
                        "decision = INSUFFICIENT\n"
                        "```")
    with c2:
        with st.container(border=True):
            section("Held-out assessment", "descriptive only")
            st.markdown("| quantity | value |\n|---|---|\n"
                        "| Effect | **+0.401** |\n"
                        "| 95% CI | [+0.033, +0.770] |\n"
                        "| n | 38 |\n"
                        "| role | descriptive |\n")
            st.caption("Not used for selection or commitment; not confirmatory.")

    with st.container(border=True):
        section("Evidence base", "gates behind the frozen model")
        gp = ROOT / "powerbi" / "data" / "gate_evidence.csv"
        if gp.exists():
            ge = pd.read_csv(gp)
            st.dataframe(ge, hide_index=True, width="stretch", height=320)
        else:
            st.info("Run `py -3.13 powerbi/export_powerbi.py` to populate the "
                    "gate evidence table.")

    with st.container(border=True):
        section("Learner comparison", "Gate 46 · 20 paired replications")
        try:
            g46 = pd.read_csv(RES / "gate46_summary.csv")
            g46 = g46[g46["kind"] == "single"][
                ["learner", "purity", "capture", "mae_assessment", "seconds"]]
            g46 = g46.rename(columns={"mae_assessment": "MAE",
                                      "seconds": "runtime (s)"})
            st.dataframe(g46.round(3), hide_index=True, width="stretch")
            st.caption("No ensemble produced a capture gain whose 95% interval "
                       "excluded zero. CART was retained.")
        except FileNotFoundError:
            st.info("results/gate46_summary.csv not found.")


# --------------------------------------------------------------------------- #
# 4. Explainability
# --------------------------------------------------------------------------- #
with tab_expl:
    if view == "Local":
        row = cache.loc[cache["patient_index"] == patient].iloc[0]
        base = float(meta["base_value"])
        pred = float(row["pred_psi"])
        inside = bool(row["in_rule"])

        st.markdown(
            f'<div style="display:flex;gap:10px;align-items:center;margin-bottom:10px;">'
            f'<span class="chip">Patient {patient}</span>'
            f'<span class="chip" style="color:{"#2C7A7B" if inside else "#B7791F"};">'
            f'{"inside rule" if inside else "outside rule"}</span>'
            f'<span class="chip">τ(730) = {pred:+.3f}</span></div>',
            unsafe_allow_html=True)

        with st.container(border=True):
            section("Query instance", "pre-randomisation covariates")
            feats = ["cd40", "cd80", "age", "wtkg", "karnof", "homo", "gender",
                     "race", "drugs", "symptom", "hemo", "str2"]
            continuous = {"cd40", "cd80", "age", "wtkg", "karnof"}
            strip = pd.DataFrame(
                [[f"{row[f]:.1f}" if f in continuous else str(int(row[f]))
                  for f in feats]], columns=feats)
            st.dataframe(strip, hide_index=True, width="stretch")

        st.write("")
        blocks: list[tuple[str, plt.Figure]] = []
        if "predict" in plots:
            blocks.append(("Predicted treatment effect", fig_pred_bar(row)))
        if "shap" in plots:
            blocks.append(("SHAP · exact TreeSHAP",
                           fig_shap_local(row, base)))
        if "path" in plots:
            blocks.append(("Rule path", None))
        if "lime" in plots:
            blocks.append(("LIME · local surrogate", None))

        per = 2 if per_row == 2 else 1
        for i in range(0, len(blocks), per):
            cols = st.columns(per)
            for c, (title, fig) in zip(cols, blocks[i:i + per]):
                with c:
                    with st.container(border=True):
                        section(title)
                        if fig is not None:
                            st.pyplot(fig, width="stretch")
                            if "SHAP" in title:
                                st.caption(f"base {base:+.3f}; contributions sum "
                                           "to the prediction (max error 5e-5).")
                        elif "Rule path" in title:
                            checks = [
                                ("cd40", row["cd40"] <= 407.5,
                                 f"{row['cd40']:.0f} ≤ 407.5"),
                                ("wtkg", row["wtkg"] > 71.0,
                                 f"{row['wtkg']:.1f} > 71.0"),
                                ("homo", row["homo"] <= 0.5,
                                 f"{int(row['homo'])} ≤ 0.5"),
                            ]
                            for name, ok, text in checks:
                                cls = "path-ok" if ok else "path-no"
                                mark = "✓" if ok else "✗"
                                st.markdown(
                                    f"<div style='padding:7px 0;border-bottom:1px "
                                    f"solid #EEF1F5;'><span class='{cls}'>{mark}</span>"
                                    f" &nbsp;<b>{name}</b> &nbsp;"
                                    f"<code>{text}</code></div>",
                                    unsafe_allow_html=True)
                            st.caption("All three must pass for the patient to be "
                                       "inside the selected rule.")
                        else:
                            if len(lime):
                                hit = lime[lime["assessment_index"] == patient]
                                if len(hit):
                                    r = hit.iloc[0]
                                    chips = "".join(
                                        f"<span class='chip'>{f}</span>"
                                        for f in str(r["lime_top5"]).split(";"))
                                    st.markdown(f"<div>{chips}</div>",
                                                unsafe_allow_html=True)
                                    st.markdown(
                                        f"SHAP–LIME top-5 Jaccard "
                                        f"**{r['jaccard_shap_lime']:.2f}** · "
                                        f"seed stability "
                                        f"**{r['lime_stability']:.2f}**")
                                else:
                                    st.info("This patient is outside the "
                                            "40-patient LIME sample. Gate 48 "
                                            "stores top-5 names only.")
                            st.caption("LIME is secondary to the rule.")

        with st.container(border=True):
            section("Interpretation")
            st.markdown(
                "τ(730|x) is the estimated **730-day survival difference** "
                "between arm 1 and arm 0 at this patient's covariates. "
                "Positive means arm 1 is predicted to do better. It is a model "
                "output, not an observed individual benefit — only one arm was "
                "received.")
    else:
        g1, g2 = st.columns(2)
        with g1:
            with st.container(border=True):
                section("Global SHAP", "mean |SHAP| · 264 assessment patients")
                st.pyplot(fig_shap_global(cache), width="stretch")
        with g2:
            with st.container(border=True):
                section("SHAP distribution", "colour = feature value")
                st.pyplot(fig_beeswarm(cache), width="stretch")

        g3, g4 = st.columns([0.48, 0.52])
        with g3:
            with st.container(border=True):
                section("SHAP–LIME agreement", "Gate 48")
                t = agree.copy()
                t["group"] = t["in_rule"].map({True: "inside", False: "outside"})
                t = t[["group", "jaccard_shap_lime", "lime_stability"]].rename(
                    columns={"group": "group", "jaccard_shap_lime": "Jaccard",
                             "lime_stability": "stability"})
                st.dataframe(t.round(3), hide_index=True, width="stretch")
                st.caption("40 patients × 5 LIME seeds. Moderate agreement; "
                           "the rule remains the primary explanation.")
        with g4:
            with st.container(border=True):
                section("Group-wise mean |SHAP|", "descriptive only")
                st.pyplot(fig_group_shap(groups), width="stretch")
                st.caption("Every race/gender group has fewer than 30 rule "
                           "patients; no fairness claim is made.")

        with st.container(border=True):
            section("Global SHAP table", "canonical")
            t = shap_global.rename(columns={"feature": "feature",
                                            "mean_abs_shap": "mean |SHAP|",
                                            "rank": "rank"})
            st.dataframe(t.round(4), hide_index=True, width="stretch")

        with st.expander("Official Gate 48 figures (paper/figs)"):
            f1, f2 = st.columns(2)
            for c, name in ((f1, "fig_gate48_shap_global.png"),
                            (f2, "fig_gate48_shap_beeswarm.png")):
                p = FIGS / name
                if p.exists():
                    c.image(str(p), caption=name)
            f3, f4 = st.columns(2)
            for c, name in ((f3, "fig_gate48_lime_example.png"),
                            (f4, "fig_gate48_agreement.png")):
                p = FIGS / name
                if p.exists():
                    c.image(str(p), caption=name)

st.markdown(
    '<div class="note" style="margin-top:20px;text-align:center;">'
    'CISCaRL · C200-I · read-only evidence console · all numbers traced to '
    '<code>results/CANONICAL_RESULTS.md</code></div>',
    unsafe_allow_html=True)
