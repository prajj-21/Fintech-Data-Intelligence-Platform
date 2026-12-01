"""Visual system: tokens, CSS, Plotly template and small HTML components."""
from __future__ import annotations

import html

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

INK = "#14213D"        # ledger navy - text, sidebar
MUTED = "#5B6B82"      # secondary text
RULE = "#D9DFE7"       # hairlines
SURFACE = "#FFFFFF"
CANVAS = "#F5F7FA"
TEAL = "#0F766E"       # settled / healthy money
FONT = "IBM Plex Sans, -apple-system, Segoe UI, Roboto, sans-serif"

STATUS_COLORS = {
    "MATCHED": "#0F766E", "DELAYED_SETTLEMENT": "#C2780A", "AMOUNT_MISMATCH": "#2563EB",
    "MISSING_IN_BANK": "#B42318", "MISSING_IN_LEDGER": "#E0533D", "MISSING_IN_GATEWAY": "#F29A8C",
    "DUPLICATE": "#6941C6",
}
SEVERITY_COLORS = {"CRITICAL": "#7A1A12", "HIGH": "#B42318", "MEDIUM": "#C2780A", "LOW": "#2563EB",
                   "INFO": "#5B6B82", "NONE": "#0F766E"}
DQ_COLORS = {"PASS": "#0F766E", "WARN": "#C2780A", "FAIL": "#B42318", "ERROR": "#7A1A12"}
SERIES = ["#14213D", "#0F766E", "#2563EB", "#C2780A", "#6941C6", "#B42318", "#5B6B82", "#0E9384"]


def label(s: str) -> str:
    """MISSING_IN_BANK -> Missing in bank."""
    return str(s).replace("_", " ").capitalize()


def register_plotly_template() -> None:
    t = go.layout.Template()
    t.layout = go.Layout(
        font=dict(family=FONT, color=INK, size=12.5), colorway=SERIES,
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE, margin=dict(l=8, r=8, t=68, b=8),
        title=dict(font=dict(size=14, color=INK), x=0.01, xanchor="left", y=0.985, yanchor="top"),
        xaxis=dict(gridcolor="#EEF1F5", linecolor=RULE, zeroline=False, tickfont=dict(color=MUTED)),
        yaxis=dict(gridcolor="#EEF1F5", linecolor=RULE, zeroline=False, tickfont=dict(color=MUTED)),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, title=None,
                    font=dict(color=MUTED)),
        hoverlabel=dict(font=dict(family=FONT), bgcolor=SURFACE, bordercolor=RULE),
    )
    pio.templates["fdip"] = t
    pio.templates.default = "fdip"


CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@500&display=swap');
html, body, [class*="css"], .stMarkdown, .stDataFrame, button, input, textarea, select {{
  font-family: {FONT} !important; }}
.block-container {{ padding-top: 3.2rem; padding-bottom: 3rem; max-width: 1480px; }}
h1, h2, h3 {{ color: {INK}; letter-spacing: -0.01em; }}
[data-testid="stSidebar"] {{ background: {INK}; }}
[data-testid="stSidebar"] * {{ color: #DCE3EE !important; }}
[data-testid="stSidebar"] .stButton button {{ background: transparent; border: 1px solid rgba(255,255,255,0.25); }}
[data-testid="stSidebar"] .stButton button:hover {{ border-color: #9FE1D9; background: rgba(255,255,255,0.06); }}
[data-testid="stSidebarHeader"] img {{ height: 2.6rem !important; max-width: 100%; }}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {{ color: #8FA0B8 !important; line-height: 1.55; }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: rgba(255,255,255,0.10); border-radius: 6px; }}
[data-testid="stSidebarNav"] a:hover {{ background: rgba(255,255,255,0.06); }}
[data-testid="stSidebarNavSeparator"] {{ border-color: rgba(255,255,255,0.12); }}
[data-testid="stSidebar"] [data-testid="stSidebarNavSectionHeader"] {{ color: #8FA0B8 !important; font-weight: 500; }}
.brand {{ padding: 0.2rem 0 1rem 0; border-bottom: 1px solid rgba(255,255,255,0.12); margin-bottom: 0.6rem; }}
.brand .name {{ font-size: 1.05rem; font-weight: 600; color: #FFFFFF !important; line-height: 1.25; }}
.brand .tag {{ font-size: 0.8rem; color: #8FA0B8 !important; margin-top: 2px; }}
.page-head {{ display: flex; justify-content: space-between; align-items: flex-end; gap: 1rem;
  border-bottom: 1px solid {RULE}; padding-bottom: 0.8rem; margin-bottom: 1.1rem; flex-wrap: wrap; }}
.page-head h1 {{ font-size: 1.65rem; font-weight: 600; margin: 0; padding: 0; }}
.page-head p {{ color: {MUTED}; margin: 0.25rem 0 0 0; font-size: 0.93rem; max-width: 70ch; }}
.page-head .meta {{ color: {MUTED}; font-size: 0.8rem; text-align: right; line-height: 1.5; }}
.kpi-strip {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); background: {SURFACE};
  border: 1px solid {RULE}; border-radius: 10px; margin-bottom: 1.2rem; overflow: hidden; }}
.kpi {{ padding: 0.95rem 1.1rem; border-right: 1px solid {RULE}; position: relative; }}
.kpi:last-child {{ border-right: none; }}
.kpi .k-label {{ color: {MUTED}; font-size: 0.8rem; font-weight: 500; }}
.kpi .k-value {{ font-size: 1.55rem; font-weight: 600; color: {INK}; font-variant-numeric: tabular-nums;
  margin-top: 0.15rem; letter-spacing: -0.01em; }}
.kpi .k-sub {{ font-size: 0.78rem; color: {MUTED}; margin-top: 0.1rem; }}
.kpi::before {{ content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--tone); }}
.section-title {{ font-size: 1.02rem; font-weight: 600; color: {INK}; margin: 0.6rem 0 0.1rem 0; }}
.section-cap {{ color: {MUTED}; font-size: 0.85rem; margin-bottom: 0.4rem; }}
.pill {{ display: inline-flex; align-items: center; gap: 6px; padding: 2px 10px 2px 8px; border-radius: 999px;
  font-size: 0.76rem; font-weight: 600; background: color-mix(in srgb, var(--c) 12%, white); color: var(--c);
  border: 1px solid color-mix(in srgb, var(--c) 30%, white); white-space: nowrap; }}
.pill::before {{ content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--c); }}
.panel {{ background: {SURFACE}; border: 1px solid {RULE}; border-radius: 10px; padding: 1rem 1.1rem; height: 100%; }}
.panel h4 {{ margin: 0 0 0.5rem 0; font-size: 0.95rem; color: {INK}; font-weight: 600; }}
.kv {{ display: grid; grid-template-columns: 9.5rem 1fr; row-gap: 0.3rem; font-size: 0.86rem; }}
.kv .k {{ color: {MUTED}; }} .kv .v {{ color: {INK}; font-variant-numeric: tabular-nums; word-break: break-word; }}
.mono {{ font-family: 'IBM Plex Mono', monospace; font-size: 0.82rem; }}
.callout {{ border-left: 3px solid var(--c, {TEAL}); background: {SURFACE}; padding: 0.75rem 1rem; border-radius: 0 8px 8px 0;
  margin: 0.4rem 0 0.8rem 0; font-size: 0.9rem; color: {INK}; border-top: 1px solid {RULE}; border-right: 1px solid {RULE};
  border-bottom: 1px solid {RULE}; }}
.insight {{ background: {SURFACE}; border: 1px solid {RULE}; border-radius: 10px; padding: 1rem 1.2rem; margin-bottom: 0.8rem; }}
.insight .row1 {{ display: flex; gap: 0.6rem; align-items: center; margin-bottom: 0.35rem; flex-wrap: wrap; }}
.insight .cat {{ color: {MUTED}; font-size: 0.8rem; }}
.insight h3 {{ font-size: 1.05rem; margin: 0 0 0.35rem 0; font-weight: 600; }}
.insight .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1.2rem; margin-top: 0.5rem; font-size: 0.88rem; }}
.insight .grid b {{ display: block; color: {MUTED}; font-weight: 500; font-size: 0.8rem; margin-bottom: 0.15rem; }}
@media (max-width: 900px) {{ .insight .grid {{ grid-template-columns: 1fr; }} .kpi {{ border-right: none; border-bottom: 1px solid {RULE}; }} }}
div[data-testid="stPlotlyChart"] {{ background: {SURFACE}; border: 1px solid {RULE}; border-radius: 10px; padding: 6px 8px; }}
div[data-testid="stDataFrame"] {{ border: 1px solid {RULE}; border-radius: 8px; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 1.2rem; border-bottom: 1px solid {RULE}; }}
.stTabs [data-baseweb="tab"] {{ padding-left: 0; padding-right: 0; }}
footer, #MainMenu {{ visibility: hidden; }}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(x) -> str:
    return html.escape("" if x is None else str(x))


def page_header(title: str, subtitle: str, meta_lines: list[str] | None = None) -> None:
    meta = "<br>".join(esc(m) for m in (meta_lines or []))
    st.markdown(f"<div class='page-head'><div><h1>{esc(title)}</h1><p>{esc(subtitle)}</p></div>"
                f"<div class='meta'>{meta}</div></div>", unsafe_allow_html=True)


def kpi_strip(items: list[tuple]) -> None:
    """items: (label, value, sub, tone_hex)"""
    cells = "".join(
        f"<div class='kpi' style='--tone:{tone or RULE}'><div class='k-label'>{esc(lbl)}</div>"
        f"<div class='k-value'>{esc(val)}</div><div class='k-sub'>{esc(sub or '')}</div></div>"
        for lbl, val, sub, tone in items)
    st.markdown(f"<div class='kpi-strip'>{cells}</div>", unsafe_allow_html=True)


def pill(text: str, color: str) -> str:
    return f"<span class='pill' style='--c:{color}'>{esc(label(text))}</span>"


def status_pill(status: str) -> str:
    color = STATUS_COLORS.get(status) or SEVERITY_COLORS.get(status) or DQ_COLORS.get(status) or MUTED
    return pill(status, color)


def section(title: str, caption: str | None = None) -> None:
    st.markdown(f"<div class='section-title'>{esc(title)}</div>" +
                (f"<div class='section-cap'>{esc(caption)}</div>" if caption else ""), unsafe_allow_html=True)


def callout(text: str, color: str = TEAL) -> None:
    st.markdown(f"<div class='callout' style='--c:{color}'>{text}</div>", unsafe_allow_html=True)


def kv_panel(title: str, rows: list[tuple], tone: str | None = None) -> str:
    body = "".join(f"<div class='k'>{esc(k)}</div><div class='v'>{v if raw else esc(v)}</div>"
                   for k, v, *rest in rows for raw in [bool(rest and rest[0])])
    border = f"border-top:3px solid {tone};" if tone else ""
    return f"<div class='panel' style='{border}'><h4>{esc(title)}</h4><div class='kv'>{body}</div></div>"


def money(v, cur: str = "USD", digits: int = 0) -> str:
    if v is None or v != v:
        return "—"
    v = float(v)
    if abs(v) >= 1e6:
        return f"{cur} {v / 1e6:,.2f}M"
    if abs(v) >= 1e4:
        return f"{cur} {v / 1e3:,.1f}K"
    return f"{cur} {v:,.{digits}f}"


def num(v) -> str:
    return "—" if v is None or v != v else f"{int(v):,}"


def pct(v, d: int = 1) -> str:
    return "—" if v is None or v != v else f"{float(v) * 100:.{d}f}%"
