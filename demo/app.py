"""CISCaRL clinical trial console — Vireo-style layout.

Design direction: Vireo clinical-trial operations (Mondaysys) — light mint
canvas, white cards, green accent, KPI strip, wide trend chart, distribution
panel and a study table. Content is ACTG 175 and the frozen C200-commit model.

Run from the repository root:
    py -3.13 -m streamlit run demo/app.py --server.port 8790
"""
from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from lifelines import CoxPHFitter, KaplanMeierFitter
from lifelines.statistics import logrank_test, multivariate_logrank_test

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "ACTG175.csv"
RES = ROOT / "results"
BUNDLE = ROOT / "models" / "c200_commit_bundle.pkl"

# Vireo palette
GREEN, GREEN_D = "#0F7A5A", "#0B5F46"
MINT, BG, INK = "#E7F3EE", "#F6F9F8", "#132A22"
MUTED, BORDER = "#657A72", "#DFE9E4"
AMBER, RED, TEAL, GREY = "#B7791F", "#B23A48", "#2C7A7B", "#8A9A93"

HORIZON = 730.0
ARM_LABEL = {0: "ZDV", 1: "ZDV+ddI", 2: "ZDV+ddC", 3: "ddI"}
ARM_COLOR = {0: AMBER, 1: GREEN, 2: GREY, 3: TEAL}
ARM_FILL = {0: "rgba(183,121,31,0.10)", 1: "rgba(15,122,90,0.12)",
            2: "rgba(138,154,147,0.08)", 3: "rgba(44,122,123,0.10)"}

TABLE1_ROWS = [
    ("Age, years", "age", "c"),
    ("Weight, kg", "wtkg", "c"),
    ("Karnofsky score", "karnof", "c"),
    ("Baseline CD4, cells/mm3", "cd40", "c"),
    ("Baseline CD8, cells/mm3", "cd80", "c"),
    ("Prior ART, days", "preanti", "c"),
    ("Haemophilia, n (%)", "hemo", "b"),
    ("Homosexual contact, n (%)", "homo", "b"),
    ("IV drug use, n (%)", "drugs", "b"),
    ("Non-white, n (%)", "race", "b"),
    ("Male, n (%)", "gender", "b"),
    ("Symptomatic HIV, n (%)", "symptom", "b"),
    ("Prior ZDV, n (%)", "z30", "b"),
]

FLAGS = [
    ("Haemophilia", "hemo"),
    ("Homosexual contact", "homo"),
    ("IV drug use", "drugs"),
    ("Symptomatic HIV", "symptom"),
    ("Prior ZDV", "z30"),
    ("Stratum 2", "str2"),
]

NAV = ["Overview", "Cohort", "Patient", "Risk calculator", "Decision", "Simulation"]
PAGE_META = {
    "Overview": ("Trial overview",
                 "ACTG 175 · Phase III · 2,139 randomised · 730-day endpoint"),
    "Cohort": ("Cohort and baseline",
               "CONSORT profile, Table 1 and Kaplan–Meier with risk table"),
    "Patient": ("Patient record",
                "Baseline, week-20 and week-96 labs with model-predicted survival"),
    "Risk calculator": ("Risk calculator",
                        "Live inference from the saved C200-commit bundle"),
    "Decision": ("Commitment evidence",
                 "Validation LCB, minimum detectable effect and GATES"),
    "Simulation": ("Planted-effect simulation",
                   "Synthetic outcomes on the real ACTG 175 covariates"),
}

st.set_page_config(page_title="CISCaRL · Clinical Trial Console", page_icon="◈",
                   layout="wide", initial_sidebar_state="expanded")

st.markdown(
    """
    <style>
      .stApp { background:#F6F9F8; }
      .block-container { padding-top:1.6rem; padding-bottom:2rem; max-width:1600px; }
      header[data-testid="stHeader"] { background:transparent; }
      section[data-testid="stSidebar"] { background:#FFFFFF;
        border-right:1px solid #DFE9E4; }
      section[data-testid="stSidebar"] > div { padding-top:1.0rem; }

      .mark { width:38px; height:38px; border-radius:9px; background:#0F7A5A;
        color:#fff; display:flex; align-items:center; justify-content:center;
        font-weight:700; font-size:18px; }
      .brand { display:flex; align-items:center; gap:11px; }
      .t1 { font-size:0.96rem; font-weight:700; color:#132A22; line-height:1.1; }
      .t2 { font-size:0.58rem; color:#7A8F86; text-transform:uppercase;
        letter-spacing:0.13em; }
      .study { background:#F4F8F6; border:1px solid #E1EAE6; border-radius:8px;
        padding:10px 12px; margin:10px 0 6px; }
      .study-label { font-size:0.55rem; font-weight:700; color:#7A8F86;
        text-transform:uppercase; letter-spacing:0.12em; }
      .study-name { font-size:0.84rem; font-weight:700; color:#132A22; }
      .study-sub { font-size:0.62rem; color:#657A72; }

      .topbar { display:flex; align-items:flex-end; justify-content:space-between;
        margin:0 0 16px 0; }
      .crumb { font-size:0.58rem; font-weight:700; color:#7A8F86;
        text-transform:uppercase; letter-spacing:0.13em; margin-bottom:3px; }
      .page-title { font-size:1.42rem; font-weight:700; color:#132A22;
        line-height:1.15; }
      .page-sub { font-size:0.74rem; color:#657A72; margin-top:2px; }
      .chip { display:inline-flex; align-items:center; gap:6px;
        padding:6px 10px; border-radius:6px; font-size:0.60rem; font-weight:700;
        letter-spacing:0.06em; text-transform:uppercase; }
      .chip.ok { background:#E7F3EE; color:#0B5F46; border:1px solid #C9E3D8; }
      .chip.no { background:#FBEAEC; color:#8E2633; border:1px solid #F0C9CE; }
      .chip.neu { background:#F1F5F3; color:#41524B; border:1px solid #DFE9E4; }
      .dot { width:6px; height:6px; border-radius:50%; background:currentColor; }

      .kpis { display:grid; grid-template-columns:repeat(4,1fr); gap:12px;
        margin-bottom:14px; }
      .kpi { background:#FFFFFF; border:1px solid #DFE9E4; border-radius:10px;
        padding:13px 16px 14px; }
      .kpi-label { font-size:0.62rem; font-weight:700; color:#657A72;
        text-transform:uppercase; letter-spacing:0.07em; }
      .kpi-value { font-size:1.55rem; font-weight:700; color:#132A22;
        margin-top:5px; line-height:1.1; }
      .kpi.red .kpi-value { font-size:1.02rem; color:#8E2633; }
      .kpi-sub { font-size:0.64rem; color:#7A8F86; margin-top:4px; }
      .progress { height:4px; background:#EDF3F0; border-radius:2px;
        margin-top:10px; overflow:hidden; }
      .progress span { display:block; height:100%; background:#0F7A5A; }
      .kpi.red .progress span { background:#B23A48; }
      .legend { display:flex; flex-wrap:wrap; gap:10px 14px;
        margin:0 0 4px 9px; }
      .legend span { font-size:0.64rem; color:#657A72;
        display:inline-flex; align-items:center; gap:5px; }
      .legend i { width:8px; height:8px; border-radius:2px;
        display:inline-block; }
      @media (max-width: 1300px) {
        .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      }
      @media (max-width: 1200px) {
        div[data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
        div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
          flex: 1 1 46% !important; min-width: 46% !important; }
        div[data-testid="stHorizontalBlock"]:has(> div[data-testid="stColumn"]:nth-child(2):last-child) > div[data-testid="stColumn"] {
          flex: 1 1 100% !important; min-width: 100% !important; }
      }

      .sec-title { font-size:0.70rem; font-weight:700; color:#132A22;
        text-transform:uppercase; letter-spacing:0.08em;
        border-left:3px solid #0F7A5A; padding-left:8px; margin:0 0 8px; }
      .sec-sub { font-size:0.66rem; color:#657A72; padding-left:11px;
        margin:-4px 0 10px; }
      div[data-testid="stVerticalBlockBorderWrapper"] {
        background:#FFFFFF; border:1px solid #DFE9E4 !important;
        border-radius:10px; }
      div[data-testid="stMetric"] { background:#FFFFFF; border:1px solid #DFE9E4;
        border-radius:9px; padding:11px 13px; }
      div[data-testid="stMetricLabel"] p { color:#657A72; font-size:0.62rem;
        font-weight:600; text-transform:uppercase; letter-spacing:0.07em; }
      div[data-testid="stMetricValue"] { font-size:1.16rem; color:#132A22;
        font-weight:700; }

      section[data-testid="stSidebar"] div[role="radiogroup"] { gap:2px; }
      section[data-testid="stSidebar"] div[role="radiogroup"] label {
        padding:8px 10px; border-radius:7px; width:100%; }
      section[data-testid="stSidebar"] div[role="radiogroup"] label:hover {
        background:#F4F8F6; }
      section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) {
        background:#E7F3EE; }
      section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) p {
        color:#0B5F46; font-weight:700; }
      section[data-testid="stSidebar"] div[role="radiogroup"] p {
        font-size:0.80rem; font-weight:600; color:#41524B; }
      section[data-testid="stSidebar"] label[data-testid="stRadioOption"] {
        border-left:3px solid transparent; }
      section[data-testid="stSidebar"] label[data-testid="stRadioOption"]:has(input:checked) {
        border-left-color:#0F7A5A; }
      section[data-testid="stSidebar"] label[data-testid="stRadioOption"] > div > div:first-child {
        display:none; }

      .consort { display:flex; flex-direction:column; gap:3px; align-items:center; }
      .crow { display:flex; gap:8px; width:100%; }
      .cbox { flex:1; background:#F8FBFA; border:1px solid #DFE9E4;
        border-radius:8px; padding:8px 10px; text-align:center;
        font-size:0.64rem; color:#657A72; line-height:1.35; }
      .cbox b { font-size:0.98rem; color:#132A22; }
      .cbox.hi { background:#E7F3EE; border-color:#C9E3D8; }
      .arrow { color:#B9C9C2; font-size:0.92rem; line-height:1; }
      .pname { font-size:1.05rem; font-weight:700; color:#132A22; }
      .psub { font-size:0.70rem; color:#657A72; }
      .note { color:#657A72; font-size:0.72rem; }
      code { color:#0B5F46 !important; background:#F0F6F3 !important;
        padding:1px 5px; border-radius:4px; }
      button[data-baseweb="tab"] { font-weight:600; }
      [data-testid="stMain"] { overflow-x:hidden; }
    </style>
    """, unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# data
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False)
def full_cohort() -> pd.DataFrame:
    d = pd.read_csv(DATA)
    d["arm_label"] = d["arms"].map(ARM_LABEL)
    d["arm_full"] = d["arms"].map(lambda a: f"Arm {a} · {ARM_LABEL[a]}")
    return d


@st.cache_data(show_spinner=False)
def analysis_cohort() -> pd.DataFrame:
    d = full_cohort()
    return d[d["arms"].isin([0, 1])].reset_index(drop=True)


@st.cache_data(show_spinner=False)
def table1_df() -> pd.DataFrame:
    d = analysis_cohort()
    a, b = d[d.arms == 0], d[d.arms == 1]
    rows = []
    for label, col, kind in TABLE1_ROWS:
        if kind == "c":
            m0, s0 = a[col].mean(), a[col].std()
            m1, s1 = b[col].mean(), b[col].std()
            smd = (m1 - m0) / np.sqrt((s0 ** 2 + s1 ** 2) / 2)
            rows.append({
                "Characteristic": label,
                "Arm 0 · ZDV": f"{m0:,.1f} ± {s0:,.1f}",
                "Arm 1 · ZDV+ddI": f"{m1:,.1f} ± {s1:,.1f}",
                "SMD": f"{smd:+.2f}",
                "Balance": "Balanced" if abs(smd) < 0.1 else "Check",
            })
        else:
            p0, p1 = (a[col] == 1).mean(), (b[col] == 1).mean()
            den = np.sqrt((p0 * (1 - p0) + p1 * (1 - p1)) / 2)
            smd = (p1 - p0) / den if den > 0 else 0.0
            rows.append({
                "Characteristic": label,
                "Arm 0 · ZDV": f"{int((a[col] == 1).sum())} ({p0*100:.1f}%)",
                "Arm 1 · ZDV+ddI": f"{int((b[col] == 1).sum())} ({p1*100:.1f}%)",
                "SMD": f"{smd:+.2f}",
                "Balance": "Balanced" if abs(smd) < 0.1 else "Check",
            })
    return pd.DataFrame(rows)


@st.cache_data(show_spinner=False)
def km_all():
    d = full_cohort()
    out = {}
    for arm in (0, 1, 2, 3):
        s = d[d.arms == arm]
        f = KaplanMeierFitter().fit(s["days"], s["cens"])
        out[arm] = {
            "t": f.survival_function_.index.to_numpy(float),
            "s": f.survival_function_.iloc[:, 0].to_numpy(float),
            "lo": f.confidence_interval_.iloc[:, 0].to_numpy(float),
            "hi": f.confidence_interval_.iloc[:, 1].to_numpy(float),
        }
    return out


@st.cache_data(show_spinner=False)
def risk_counts() -> pd.DataFrame:
    d = full_cohort()
    times = [0, 180, 365, 547, 730]
    rows = []
    for arm in (0, 1, 2, 3):
        s = d[d.arms == arm]
        row = {"Arm": f"{arm} · {ARM_LABEL[arm]}"}
        row.update({f"Day {t}": int((s["days"] >= t).sum()) for t in times})
        rows.append(row)
    return pd.DataFrame(rows)


@st.cache_data(show_spinner=False)
def km_stats():
    d = analysis_cohort()
    full = full_cohort()
    a, b = d[d.arms == 0], d[d.arms == 1]
    lr = logrank_test(a["days"], b["days"],
                      event_observed_A=a["cens"], event_observed_B=b["cens"])
    p4 = multivariate_logrank_test(full["days"], full["arms"],
                                   full["cens"]).p_value
    cph = CoxPHFitter().fit(d[["days", "cens", "arms"]], "days", "cens")
    ci = cph.confidence_intervals_.loc["arms"]
    km = km_all()

    def at(arm, t):
        idx = np.searchsorted(km[arm]["t"], t, side="right") - 1
        return float(km[arm]["s"][idx])

    return {
        "hr": float(np.exp(cph.params_["arms"])),
        "lo": float(np.exp(ci.iloc[0])), "hi": float(np.exp(ci.iloc[1])),
        "p": float(lr.p_value), "p4": float(p4),
        "s0": at(0, HORIZON), "s1": at(1, HORIZON),
        "n": len(d), "events": int(d["cens"].sum()),
        "events0": int(a["cens"].sum()), "events1": int(b["cens"].sum()),
    }


@st.cache_data(show_spinner=False)
def scan() -> pd.DataFrame:
    p = RES / "demo_synthetic_c200_scan.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def gates() -> pd.DataFrame:
    p = RES / "gate50_gates.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def power() -> pd.DataFrame:
    p = RES / "gate49_power.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


@st.cache_resource(show_spinner=False)
def bundle():
    return joblib.load(BUNDLE)


# --------------------------------------------------------------------------- #
# model-derived helpers
# --------------------------------------------------------------------------- #
b = bundle()
COV = list(b["features"])
MU = np.asarray(b["standardisation"]["mu"], float)
SD = np.asarray(b["standardisation"]["sd"], float)
COND = [(COV[int(f)], op, float(t * SD[int(f)] + MU[int(f)]))
        for f, op, t in b["rule"]["conditions"]]
RULE_TEXT = "  &  ".join(f"{f} {op} {t:.1f}" for f, op, t in COND)
VAL = b["validation"]


def rule_mask(df: pd.DataFrame) -> pd.Series:
    m = pd.Series(True, index=df.index)
    for f, op, t in COND:
        m &= (df[f] <= t) if op == "<=" else (df[f] > t)
    return m


def passes(p: pd.Series) -> bool:
    return bool(rule_mask(p.to_frame().T).iloc[0])


def predict_patient(p: pd.Series, times):
    vec = p[COV].to_numpy(float)
    z = (vec - MU) / SD
    psi = float(b["cart"].predict(z.reshape(1, -1))[0])
    dfz = pd.DataFrame(z.reshape(1, -1), columns=COV)
    s0 = b["cox_arm0"].predict_survival_function(dfz, times=times).iloc[:, 0].to_numpy(float)
    s1 = b["cox_arm1"].predict_survival_function(dfz, times=times).iloc[:, 0].to_numpy(float)
    return psi, s0, s1, z


def sec(title: str, sub: str = "") -> None:
    st.markdown(f'<div class="sec-title">{title}</div>', unsafe_allow_html=True)
    if sub:
        st.markdown(f'<div class="sec-sub">{sub}</div>', unsafe_allow_html=True)


def kpi(label: str, value: str, sub: str = "", bar: float | None = None,
        tone: str = "") -> str:
    bar_html = (f'<div class="progress"><span style="width:{bar:.1f}%"></span></div>'
                if bar is not None else "")
    return (f'<div class="kpi {tone}"><div class="kpi-label">{label}</div>'
            f'<div class="kpi-value">{value}</div>'
            f'<div class="kpi-sub">{sub}</div>{bar_html}</div>')


def arm_legend() -> None:
    items = "".join(
        f'<span><i style="background:{ARM_COLOR[a]}"></i>'
        f'Arm {a} · {ARM_LABEL[a]}</span>' for a in (0, 1, 2, 3))
    st.markdown(f'<div class="legend">{items}</div>', unsafe_allow_html=True)


def base_layout(fig, height=330):
    fig.update_layout(
        template="plotly_white", height=height,
        margin=dict(l=55, r=18, t=52, b=42),
        font=dict(family="Segoe UI, sans-serif", size=11, color=INK),
        hoverlabel=dict(font_size=11),
        legend=dict(orientation="h", y=1.12, x=0, bgcolor="rgba(0,0,0,0)"),
        plot_bgcolor="white",
    )
    fig.update_xaxes(gridcolor="#EDF3F0", zeroline=False)
    fig.update_yaxes(gridcolor="#EDF3F0", zeroline=False)
    return fig


# --------------------------------------------------------------------------- #
# figures
# --------------------------------------------------------------------------- #
def fig_km_all(show_ci: bool):
    km = km_all()
    fig = go.Figure()
    for arm in (0, 1, 2, 3):
        c = km[arm]
        if show_ci:
            x = list(c["t"]) + list(c["t"])[::-1]
            y = list(c["hi"]) + list(c["lo"])[::-1]
            fig.add_trace(go.Scatter(x=x, y=y, fill="toself",
                                     fillcolor=ARM_FILL[arm],
                                     line=dict(width=0), showlegend=False,
                                     hoverinfo="skip"))
        fig.add_trace(go.Scatter(
            x=c["t"], y=c["s"], mode="lines", showlegend=False,
            name=f"Arm {arm} · {ARM_LABEL[arm]}",
            line=dict(color=ARM_COLOR[arm], width=2, shape="hv"),
            hovertemplate="%{x:.0f} d · S=%{y:.3f}<extra></extra>"))
    fig.add_vline(x=HORIZON, line_dash="dash", line_color=GREY)
    fig.add_annotation(x=HORIZON + 10, y=0.03, text="730 d", showarrow=False,
                       xanchor="left", yanchor="bottom",
                       font=dict(size=10, color=GREY))
    fig.update_xaxes(title="Days since randomisation", range=[0, 1050])
    fig.update_yaxes(title="Survival", range=[0, 1.02])
    fig = base_layout(fig, 348)
    fig.update_layout(margin=dict(t=18))
    return fig


def fig_disposition():
    rows = []
    for arm in (0, 1, 2, 3):
        s = full[full.arms == arm]
        ev = int(s["cens"].sum())
        rows.append({"arm": f"{arm} · {ARM_LABEL[arm]}", "event": ev,
                     "censored": len(s) - ev})
    t = pd.DataFrame(rows)
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=t["arm"], x=t["event"], orientation="h", name="Event",
        marker_color=RED, hovertemplate="%{y}<br>events %{x}<extra></extra>"))
    fig.add_trace(go.Bar(
        y=t["arm"], x=t["censored"], orientation="h", name="Censored",
        marker_color="#CFE3DA",
        hovertemplate="%{y}<br>censored %{x}<extra></extra>"))
    fig.update_layout(barmode="stack", showlegend=False)
    fig.update_xaxes(title="Patients", range=[0, 620])
    fig.update_yaxes(autorange="reversed")
    fig = base_layout(fig, 300)
    fig.update_layout(margin=dict(l=78, r=8, t=8, b=32))
    return fig


def disposition_legend() -> None:
    st.markdown(
        '<div class="legend">'
        f'<span><i style="background:{RED}"></i>Event</span>'
        '<span><i style="background:#CFE3DA"></i>Censored</span>'
        '</div>', unsafe_allow_html=True)


def fig_cd4(p: pd.Series):
    x = ["Baseline", "Week 20", "Week 96"]
    y = [p["cd40"], p["cd420"], None if pd.isna(p["cd496"]) else p["cd496"]]
    fig = go.Figure(go.Scatter(
        x=x, y=y, mode="lines+markers", connectgaps=False,
        line=dict(color=GREEN, width=2), marker=dict(size=9, color=GREEN),
        hovertemplate="%{x} · CD4 %{y:.0f}<extra></extra>"))
    fig.update_yaxes(title="CD4, cells/mm³", rangemode="tozero")
    return base_layout(fig, 240)


def fig_cd8(p: pd.Series):
    x = ["Baseline", "Week 20"]
    y = [p["cd80"], p["cd820"]]
    fig = go.Figure(go.Scatter(
        x=x, y=y, mode="lines+markers",
        line=dict(color=AMBER, width=2), marker=dict(size=9, color=AMBER),
        hovertemplate="%{x} · CD8 %{y:.0f}<extra></extra>"))
    fig.update_yaxes(title="CD8, cells/mm³", rangemode="tozero")
    return base_layout(fig, 240)


def fig_patient_survival(s0, s1, times):
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=times, y=s0, mode="lines",
                             name="Arm 0 · ZDV",
                             line=dict(color=AMBER, width=2),
                             hovertemplate="%{x:.0f} d · S=%{y:.3f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=times, y=s1, mode="lines",
                             name="Arm 1 · ZDV+ddI",
                             line=dict(color=GREEN, width=2),
                             hovertemplate="%{x:.0f} d · S=%{y:.3f}<extra></extra>"))
    fig.add_vline(x=HORIZON, line_dash="dash", line_color=GREY)
    fig.add_annotation(x=HORIZON + 10, y=0.03, text="730 d", showarrow=False,
                       xanchor="left", yanchor="bottom",
                       font=dict(size=10, color=GREY))
    fig.update_xaxes(title="Days since randomisation", range=[0, 1000])
    fig.update_yaxes(title="Predicted survival", range=[0, 1.02])
    return base_layout(fig, 290)


def fig_lcb(eff: float, se: float):
    lo, hi = eff - 1.645 * se, eff + 1.645 * se
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[lo, hi], y=[0, 0], mode="lines",
                             line=dict(color=RED, width=6), showlegend=False,
                             hovertemplate="%{x:.3f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=[eff], y=[0], mode="markers",
                             marker=dict(color=RED, size=12),
                             name="validation effect",
                             hovertemplate="τ=%{x:.3f}<extra></extra>"))
    fig.add_vline(x=0, line_dash="dash", line_color=INK)
    fig.update_xaxes(title="Validation effect on 730-day survival",
                     range=[-0.5, 0.5])
    fig.update_yaxes(visible=False, range=[-1, 1])
    return base_layout(fig, 190)


def fig_mde():
    t = power()
    fig = go.Figure()
    if len(t):
        fig.add_trace(go.Scatter(x=t["discovery_support"],
                                 y=t["min_detectable_effect"], mode="lines+markers",
                                 line=dict(color=GREEN, width=2),
                                 marker=dict(size=7), name="MDE",
                                 hovertemplate="support %{x}<br>MDE %{y:.3f}<extra></extra>"))
        fig.add_hline(y=VAL["effect"], line_dash="dash", line_color=RED,
                      annotation_text=f"observed {VAL['effect']:.3f}",
                      annotation_position="right")
    fig.update_xaxes(title="Discovery support of the rule")
    fig.update_yaxes(title="MDE (80% power)", range=[0, 1.0])
    return base_layout(fig, 310)


def fig_gates():
    t = gates()
    fig = go.Figure()
    if len(t):
        fig.add_trace(go.Bar(
            x=t["quintile"], y=t["effect"],
            error_y=dict(type="data", array=1.96 * t["se"], visible=True),
            marker_color=[RED if i == 5 else GREEN for i in t["quintile"]],
            hovertemplate="Q%{x}<br>effect %{y:.3f}<extra></extra>"))
        fig.add_hline(y=0, line_color=GREY, line_width=1)
    fig.update_xaxes(title="Predicted-benefit quintile (1 = lowest)",
                     tickmode="array", tickvals=[1, 2, 3, 4, 5] if len(t) else None)
    fig.update_yaxes(title="Validation effect")
    return base_layout(fig, 310)


def fig_synth():
    t = scan()
    fig = go.Figure()
    if len(t):
        fig.add_trace(go.Scatter(
            x=t["strength"], y=t["lcb"], mode="lines+markers",
            line=dict(color=GREEN, width=2),
            marker=dict(size=10,
                        color=[GREEN if d == "TREAT" else RED for d in t["decision"]]),
            text=[f"{d} · LCB {l:+.3f}" for d, l in zip(t["decision"], t["lcb"])],
            hovertemplate="strength %{x}<br>%{text}<extra></extra>"))
        fig.add_hline(y=0, line_color=RED, line_dash="dash")
    fig.update_xaxes(title="Planted effect strength (log-HR)")
    fig.update_yaxes(title="One-sided 95% LCB")
    return base_layout(fig, 320)


def fig_surv_pair(s0, s1):
    fig = go.Figure(go.Bar(
        x=["Arm 0 · ZDV", "Arm 1 · ZDV+ddI"], y=[s0, s1],
        marker_color=[AMBER, GREEN], text=[f"{s0:.3f}", f"{s1:.3f}"],
        textposition="outside",
        hovertemplate="%{x}<br>S(730)=%{y:.3f}<extra></extra>"))
    fig.update_yaxes(title="Predicted S(730)", range=[0, 1.05])
    return base_layout(fig, 270)


# --------------------------------------------------------------------------- #
# state
# --------------------------------------------------------------------------- #
d = analysis_cohort().copy()
d["in_rule"] = rule_mask(d)
full = full_cohort()
kms = km_stats()
syn = scan()
g50 = gates()

DEFAULTS = {"cd40": 350.0, "cd80": 900.0, "age": 35.0, "wtkg": 75.0,
            "karnof": 95.0}
BINARY = ("hemo", "homo", "race", "gender", "drugs", "str2", "symptom")
st.session_state.setdefault("pat_sel", 0)


def state_slider(k: str, label: str, lo: float, hi: float, step: float,
                 default: float) -> float:
    key = f"wi_{k}"
    if key in st.session_state:
        return st.slider(label, lo, hi, key=key, step=step)
    return st.slider(label, lo, hi, value=default, key=key, step=step)


def state_toggle(k: str, label: str) -> bool:
    key = f"wi_{k}"
    if key in st.session_state:
        return st.toggle(label, key=key)
    return st.toggle(label, value=False, key=key)

with st.sidebar:
    st.markdown(
        '<div class="brand"><div class="mark">C</div><div>'
        '<div class="t1">CISCaRL</div>'
        '<div class="t2">Clinical trials</div></div></div>',
        unsafe_allow_html=True)
    st.markdown(
        '<div class="study"><div class="study-label">Study</div>'
        '<div class="study-name">ACTG 175</div>'
        '<div class="study-sub">Phase III · HIV/AIDS · 4 arms</div></div>',
        unsafe_allow_html=True)
    page = st.radio("Navigation", NAV, index=0,
                    label_visibility="collapsed", key="nav")
    st.divider()
    show_ci = st.toggle("Show 95% CI bands", value=True)
    st.divider()
    st.markdown('<div class="chip no"><span class="dot"></span>'
                'real cohort: insufficient</div>', unsafe_allow_html=True)
    st.markdown('<div class="chip ok" style="margin-top:6px;">'
                '<span class="dot"></span>model bundle loaded</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="note" style="margin-top:8px;">'
                '<code>models/c200_commit_bundle.pkl</code><br>'
                'Cox · AIPW · depth-3 CART · LCB gate</div>',
                unsafe_allow_html=True)
    st.divider()
    st.markdown('<div class="note"><b>Research prototype.</b> Not medical '
                'advice. Predictions are model-based; the trial did not '
                'certify the subgroup.</div>', unsafe_allow_html=True)

title, subtitle = PAGE_META[page]
st.markdown(
    f'<div class="topbar"><div>'
    f'<div class="crumb">Study / {page}</div>'
    f'<div class="page-title">{title}</div>'
    f'<div class="page-sub">{subtitle}</div>'
    f'</div><div>'
    f'<span class="chip ok"><span class="dot"></span>model loaded</span> '
    f'<span class="chip neu"><span class="dot"></span>ACTG 175 · Phase III</span>'
    f'</div></div>', unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# pages
# --------------------------------------------------------------------------- #
def page_overview():
    st.markdown('<div class="kpis">' + "".join([
        kpi("Randomised", f"{len(full):,}", "4 arms · Phase III", 100),
        kpi("Primary comparison", f"{kms['n']:,}",
            "arms 0/1 · 49.3% of trial", 49.3),
        kpi("Events", f"{kms['events']}",
            f"arm 0: {kms['events0']} · arm 1: {kms['events1']}", 26.9),
        kpi("Real-data decision", "INSUFFICIENT",
            f"validation LCB {VAL['lcb']:+.3f}", tone="red"),
    ]) + "</div>", unsafe_allow_html=True)

    c1, c2 = st.columns([0.63, 0.37])
    with c1:
        with st.container(border=True):
            sec("Kaplan–Meier by randomised arm",
                "ACTG 175 · all four arms · hover for values · drag to zoom")
            arm_legend()
            st.plotly_chart(fig_km_all(show_ci), width="stretch",
                            config={"displaylogo": False})
    with c2:
        with st.container(border=True):
            sec("Arm disposition", "events vs censored · all four arms")
            disposition_legend()
            st.plotly_chart(fig_disposition(), width="stretch",
                            config={"displaylogo": False})

    with st.container(border=True):
        sec("Decision summary", "frozen C200-commit · real ACTG 175")
        c1, c2 = st.columns([0.45, 0.55])
        with c1:
            st.markdown(
                f"**Selected rule**<br><code>{RULE_TEXT}</code>"
                f"<br><span class='note'>support {int(b['rule']['support'])} "
                f"· fallback {b['rule']['fallback']}</span>",
                unsafe_allow_html=True)
            st.markdown(
                f"<div style='margin-top:10px;' class='chip no'>"
                f"<span class='dot'></span>{VAL['decision']} · LCB "
                f"{VAL['lcb']:+.3f}</div>", unsafe_allow_html=True)
        with c2:
            st.dataframe(pd.DataFrame({
                "Parameter": ["Randomised", "Primary comparison", "Events",
                              "Validation effect", "Standard error",
                              "95% LCB", "Decision"],
                "Value": [f"{len(full):,}", f"{kms['n']:,}", f"{kms['events']}",
                          f"{VAL['effect']:+.3f}", f"{VAL['se']:.3f}",
                          f"{VAL['lcb']:+.3f}", VAL["decision"]],
            }), hide_index=True, width="stretch")
    st.caption("The real trial does not certify a subgroup. The same pipeline "
               "commits when a benefit is planted in the Simulation tab.")


def page_cohort():
    with st.container(border=True):
        sec("Trial profile (CONSORT)",
            "randomisation, arms and analysis partitions")
        st.markdown(
            '<div class="consort">'
            '<div class="cbox" style="max-width:340px;"><b>2,139</b><br>randomised</div>'
            '<div class="arrow">▼</div>'
            '<div class="crow">'
            '<div class="cbox"><b>532</b><br>Arm 0 · ZDV</div>'
            '<div class="cbox hi"><b>522</b><br>Arm 1 · ZDV+ddI</div>'
            '<div class="cbox"><b>524</b><br>Arm 2 · ZDV+ddC</div>'
            '<div class="cbox"><b>561</b><br>Arm 3 · ddI</div>'
            '</div>'
            '<div class="arrow">▼</div>'
            '<div class="cbox hi" style="max-width:460px;"><b>1,054</b><br>'
            'primary comparison · arms 0/1 (49.3% of trial)</div>'
            '<div class="arrow">▼</div>'
            '<div class="crow">'
            '<div class="cbox"><b>527</b><br>discovery · fit + select</div>'
            '<div class="cbox"><b>263</b><br>validation · commit / abstain</div>'
            '<div class="cbox"><b>264</b><br>assessment · held out</div>'
            '</div></div>', unsafe_allow_html=True)
        st.caption("Arms 2 and 3 (n = 1,085) are other regimens and are not "
                   "part of the two-arm comparison used by the model.")

    with st.container(border=True):
        sec("Table 1 · baseline characteristics",
            "analysis cohort, by randomised arm; SMD < 0.10 indicates balance")
        st.dataframe(table1_df(), hide_index=True, width="stretch", height=520)
        st.caption("Mean ± SD for continuous variables; n (%) for binary "
                   "variables. No SMD exceeds 0.10 in absolute value.")

    with st.container(border=True):
        sec("Kaplan–Meier by arm", "hover for values · drag to zoom")
        arm_legend()
        st.plotly_chart(fig_km_all(show_ci), width="stretch",
                        config={"displaylogo": False})
        st.markdown('<div class="note"><b>Number at risk</b> '
                    '(patients still under follow-up)</div>',
                    unsafe_allow_html=True)
        st.dataframe(risk_counts(), hide_index=True, width="stretch")

    c = st.columns(4)
    c[0].metric("HR (arm 1 vs 0)", f"{kms['hr']:.2f}",
                help=f"95% CI {kms['lo']:.2f}–{kms['hi']:.2f}")
    c[1].metric("S(730) arm 0 / 1", f"{kms['s0']:.3f} / {kms['s1']:.3f}")
    c[2].metric("Log-rank p (0 vs 1)", "< 0.001", help=f"p = {kms['p']:.2e}")
    c[3].metric("4-arm log-rank p", "< 0.001" if kms["p4"] < 0.001
                else f"{kms['p4']:.3f}")
    st.caption("Data: ACTG 175 (AIDS Clinical Trials Group 175), Hammer SM "
               "et al., New England Journal of Medicine 1996;334:1085–1090. "
               "Public individual-patient data distributed with the "
               "speff2trial R package; 2,139 randomised, four arms.")


def page_patient():
    options = list(range(len(d)))
    sel = st.selectbox(
        "Patient record", options, key="pat_sel",
        format_func=lambda i: f"#{int(d.loc[i, 'pidnum'])} · "
                              f"{d.loc[i, 'arm_full']} · "
                              f"CD4 {int(d.loc[i, 'cd40'])}",
        help="Patients in the two-arm comparison (arms 0/1)")
    p = d.iloc[sel]
    sex = "Male" if p["gender"] == 1 else "Female"
    race = "Non-white" if p["race"] == 1 else "White"
    status = "Event" if p["cens"] == 1 else "Censored"
    in_rule = passes(p)

    with st.container(border=True):
        left, right = st.columns([0.62, 0.38])
        with left:
            st.markdown(
                f'<div class="pname">Patient #{int(p["pidnum"])}</div>'
                f'<div class="psub">{p["arm_full"]} · {sex} · {race} · '
                f'age {int(p["age"])}</div>',
                unsafe_allow_html=True)
        with right:
            chip = "ok" if in_rule else "neu"
            label = "inside selected rule" if in_rule else "outside selected rule"
            st.markdown(
                f'<div style="text-align:right;">'
                f'<span class="chip {chip}"><span class="dot"></span>'
                f'{label}</span></div>', unsafe_allow_html=True)

    q = st.columns(6)
    q[0].metric("Age", f"{int(p['age'])} y")
    q[1].metric("Weight", f"{p['wtkg']:.1f} kg")
    q[2].metric("Karnofsky", f"{int(p['karnof'])}")
    q[3].metric("Baseline CD4", f"{int(p['cd40'])}")
    q[4].metric("Baseline CD8", f"{int(p['cd80'])}")
    q[5].metric("Follow-up", f"{int(p['days'])} d",
                help=f"Observed status: {status}")

    c1, c2 = st.columns([0.55, 0.45])
    with c1:
        with st.container(border=True):
            sec("CD4 trajectory", "baseline · week 20 · week 96")
            st.plotly_chart(fig_cd4(p), width="stretch",
                            config={"displaylogo": False})
            if pd.isna(p["cd496"]):
                st.caption("Week-96 CD4 is not available for this patient.")
    with c2:
        with st.container(border=True):
            sec("CD8 trajectory", "baseline · week 20")
            st.plotly_chart(fig_cd8(p), width="stretch",
                            config={"displaylogo": False})
            st.caption("CD8 was measured at baseline and week 20 only.")

    times = np.arange(0, 1001, 10.0)
    psi, s0, s1, _ = predict_patient(p, times)
    t730 = int(np.argmin(np.abs(times - HORIZON)))

    c1, c2 = st.columns([0.55, 0.45])
    with c1:
        with st.container(border=True):
            sec("Predicted survival for this record",
                "saved per-arm Cox models · not the observed outcome")
            st.plotly_chart(fig_patient_survival(s0, s1, times),
                            width="stretch", config={"displaylogo": False})
    with c2:
        with st.container(border=True):
            sec("Model output", "same standardisation as training")
            st.metric("Predicted τ(730 | x)", f"{psi:+.3f}",
                      help="CART prediction of the 730-day benefit")
            st.metric("Predicted S(730)",
                      f"{s0[t730]:.3f} → {s1[t730]:.3f}",
                      delta=f"{s1[t730] - s0[t730]:+.3f}",
                      help="Arm 0 → arm 1 from the saved Cox models")
            st.markdown(
                f'<div class="note">Observed follow-up {int(p["days"])} days · '
                f'<b>{status}</b></div>', unsafe_allow_html=True)
            rows = []
            for f, op, t in COND:
                ok = (p[f] <= t) if op == "<=" else (p[f] > t)
                rows.append({"condition": f"{f} {op} {t:.1f}",
                             "value": f"{p[f]:.1f}",
                             "pass": "✓" if ok else "✗"})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    with st.container(border=True):
        sec("History and baseline flags", "yes / no")
        st.dataframe(pd.DataFrame({
            "History": [n for n, _ in FLAGS],
            "Value": ["yes" if p[c] == 1 else "no" for _, c in FLAGS],
        }), hide_index=True, width="stretch")


def page_calculator():
    st.markdown('<div class="note">Live inference from the saved bundle. '
                'Move a covariate and the prediction updates. The subgroup '
                'decision itself remains INSUFFICIENT on the real trial.</div>',
                unsafe_allow_html=True)
    left, mid, right = st.columns([0.34, 0.33, 0.33])
    with left:
        with st.container(border=True):
            sec("Inputs", "all 12 model covariates")
            seed = st.selectbox(
                "Seed from patient", list(range(len(d))),
                format_func=lambda i: f"#{int(d.loc[i, 'pidnum'])} · "
                                      f"{d.loc[i, 'arm_label']}")
            if st.button("Load patient", width="stretch"):
                for k in DEFAULTS:
                    st.session_state[f"wi_{k}"] = float(d.loc[seed, k])
                for k in BINARY:
                    st.session_state[f"wi_{k}"] = bool(d.loc[seed, k])
                st.rerun()
            state_slider("cd40", "cd40 · baseline CD4", 0.0, 1200.0, 5.0, 350.0)
            state_slider("cd80", "cd80 · baseline CD8", 0.0, 5100.0, 10.0, 900.0)
            state_slider("age", "age · years", 10.0, 70.0, 1.0, 35.0)
            state_slider("wtkg", "wtkg · kg", 30.0, 165.0, 0.5, 75.0)
            state_slider("karnof", "karnof · score", 60.0, 100.0, 5.0, 95.0)
            state_toggle("homo", "homo · homosexual contact")
            state_toggle("hemo", "hemo · haemophilia")
            state_toggle("drugs", "drugs · IV drug use")
            state_toggle("race", "race · non-white")
            state_toggle("gender", "gender · male")
            state_toggle("symptom", "symptom · symptomatic")
            state_toggle("str2", "str2 · stratum 2")

    vec = np.array([float(st.session_state[f"wi_{c}"]) for c in COV], float)
    z = (vec - MU) / SD
    psi = float(b["cart"].predict(z.reshape(1, -1))[0])
    dfz = pd.DataFrame(z.reshape(1, -1), columns=COV)
    s0 = float(b["cox_arm0"].predict_survival_function(dfz, times=[HORIZON]).iloc[0, 0])
    s1 = float(b["cox_arm1"].predict_survival_function(dfz, times=[HORIZON]).iloc[0, 0])
    inside = all((z[int(f)] <= t) if op == "<=" else (z[int(f)] > t)
                 for f, op, t in b["rule"]["conditions"])

    with mid:
        with st.container(border=True):
            sec("Model output", "standardised exactly as in training")
            st.metric("Predicted τ(730 | x)", f"{psi:+.3f}")
            st.metric("Rule membership", "inside" if inside else "outside")
            st.metric("Predicted S(730)", f"{s0:.3f} → {s1:.3f}",
                      delta=f"{s1 - s0:+.3f}")
            st.caption("ψ is the CART prediction; S(730) comes from the saved "
                       "per-arm Cox models.")
    with right:
        with st.container(border=True):
            sec("Predicted survival at 730")
            st.plotly_chart(fig_surv_pair(s0, s1), width="stretch",
                            config={"displaylogo": False})

    with st.container(border=True):
        sec("Rule path", "all conditions must pass")
        rows = []
        for f, op, t in COND:
            raw = float(st.session_state[f"wi_{f}"])
            ok = (raw <= t) if op == "<=" else (raw > t)
            rows.append({"condition": f"{f} {op} {t:.1f}",
                         "value": f"{raw:.1f}",
                         "pass": "✓" if ok else "✗"})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def page_decision():
    with st.container(border=True):
        st.markdown('<span class="chip no"><span class="dot"></span>'
                    'real ACTG175 · decision: insufficient</span>',
                    unsafe_allow_html=True)
        st.markdown(
            f"<div style='margin-top:10px'><b>Selected rule</b><br>"
            f"<code>{RULE_TEXT}</code> · support <b>{int(b['rule']['support'])}</b> · "
            f"fallback <b>{b['rule']['fallback']}</b></div>",
            unsafe_allow_html=True)
        st.caption("The 200-patient floor cannot be met (largest leaf 173); the "
                   "fallback is a 61-patient rule. Commitment needs LCB > 0.")

    k = st.columns(4)
    k[0].metric("Effect (validation)", f"{VAL['effect']:+.3f}",
                help="Validation effect on the saved split, n = 31")
    k[1].metric("SE", f"{VAL['se']:.3f}",
                help="Standard error of the validation effect")
    k[2].metric("95% LCB", f"{VAL['lcb']:+.3f}",
                help="One-sided 95% lower confidence bound")
    k[3].metric("Effect (assessment)", "+0.394",
                help="Descriptive only; n = 38")

    with st.container(border=True):
        sec("Validation interval", "one-sided 95%")
        st.plotly_chart(fig_lcb(VAL["effect"], VAL["se"]), width="stretch",
                        config={"displaylogo": False})
        st.caption("The canonical report uses G(t|X) and reports +0.116 "
                   "(LCB −0.250); the saved bundle uses G(t|X,A) and gives "
                   f"{VAL['effect']:+.3f} (LCB {VAL['lcb']:+.3f}). Same rule, "
                   "same decision.")

    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            sec("Why abstention is correct", "minimum detectable effect")
            st.plotly_chart(fig_mde(), width="stretch",
                            config={"displaylogo": False})
            st.caption("A 61-patient rule needs an effect of about 0.64 at 80% "
                       "power; the observed effect is about 0.11.")
    with c2:
        with st.container(border=True):
            sec("Benefit separability (GATES)",
                "does the model rank patients?")
            st.plotly_chart(fig_gates(), width="stretch",
                            config={"displaylogo": False})
            st.caption("Top − bottom +0.189 [−0.219, +0.583]: the quintiles are "
                       "not monotone, so the ranking is not supported.")

    with st.container(border=True):
        sec("Decision arithmetic", "frozen C200-commit on the real trial")
        st.dataframe(pd.DataFrame({
            "Parameter": ["Discovery support", "Validation patients",
                          "Validation effect", "Standard error",
                          "One-sided 95% LCB", "Decision"],
            "Value": [f"{int(b['rule']['support'])}", "31",
                      f"{VAL['effect']:+.3f}", f"{VAL['se']:.3f}",
                      f"{VAL['lcb']:+.3f}", VAL["decision"]],
        }), hide_index=True, width="stretch")


def page_simulation():
    st.markdown(
        '<div style="background:#FDF1DC;border:1px solid #F0DCB4;border-radius:8px;'
        'padding:10px 14px;margin-bottom:12px;color:#8A5A10;font-size:0.80rem;">'
        '<b>SIMULATION.</b> Outcomes are generated on the real ACTG175 '
        'covariates. These are not trial data and not evidence about ZDV+ddI.'
        '</div>', unsafe_allow_html=True)
    if syn.empty:
        st.info("Run `py -3.13 demo_synthetic_c200.py` first.")
        return
    s = st.select_slider(
        "Planted effect strength (log-HR inside the subgroup)",
        options=syn["strength"].tolist(),
        value=0.6 if 0.6 in syn["strength"].tolist() else syn["strength"].max())
    row = syn.loc[syn["strength"] == s].iloc[0]
    treat = row["decision"] == "TREAT"
    st.markdown(
        f'<div style="display:flex;gap:10px;align-items:center;margin:6px 0 12px;">'
        f'<span class="chip {"ok" if treat else "no"}" style="font-size:0.80rem;">'
        f'<span class="dot"></span>{row["decision"]}</span>'
        f'<span class="chip neu">HR ≈ {np.exp(-s):.2f}</span></div>',
        unsafe_allow_html=True)
    k = st.columns(4)
    k[0].metric("Effect (validation)", f"{row['validation_effect']:+.3f}")
    k[1].metric("SE", f"{row['validation_se']:.3f}")
    k[2].metric("95% LCB", f"{row['lcb']:+.3f}")
    k[3].metric("Support", f"{int(row['support'])}")
    c1, c2 = st.columns([0.52, 0.48])
    with c1:
        with st.container(border=True):
            sec("Decision across planted strengths")
            st.plotly_chart(fig_synth(), width="stretch",
                            config={"displaylogo": False})
    with c2:
        with st.container(border=True):
            sec("Discovered rule", "raw units")
            st.markdown(f"<code>{row['rule']}</code>", unsafe_allow_html=True)
            st.markdown(
                f"- purity **{row['purity']:.2f}** · recall "
                f"**{row['recall']:.2f}**\n"
                f"- true effect, validation "
                f"**{row['true_validation_effect']:+.3f}**\n"
                f"- true effect, assessment "
                f"**{row['true_assessment_effect']:+.3f}**")
            st.caption("Split-first design: no patient copy crosses a split.")
    st.dataframe(
        syn[["strength", "validation_effect", "validation_se", "lcb",
             "decision", "support", "purity", "recall"]].round(3),
        hide_index=True, width="stretch")


if page == "Overview":
    page_overview()
elif page == "Cohort":
    page_cohort()
elif page == "Patient":
    page_patient()
elif page == "Risk calculator":
    page_calculator()
elif page == "Decision":
    page_decision()
else:
    page_simulation()

st.markdown('<div class="note" style="margin-top:18px;text-align:center;">'
            'CISCaRL · C200-commit · live inference from '
            '<code>models/c200_commit_bundle.pkl</code> · ACTG 175</div>',
            unsafe_allow_html=True)
