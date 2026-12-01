"""Financial analytics: revenue, refunds, settlement performance, payment success."""
from __future__ import annotations

import plotly.express as px
import streamlit as st
from plotly.subplots import make_subplots

import data_access as da
import theme as t
from views.common import header


def render():
    header("Financial analytics", "Processed value, platform revenue after processing costs, refunds and how fast "
                                  "banks settle. All values are normalised to USD with fixed reference rates.")
    rev = da.q("select * from gold.gold_revenue_analysis")
    ref = da.q("select * from gold.gold_refund_analysis")
    gmv, mdr, net = rev.gmv_usd.sum(), rev.mdr_revenue_usd.sum(), rev.net_revenue_usd.sum()
    t.kpi_strip([
        ("Gross merchandise value", t.money(gmv), "successful payments", t.INK),
        ("MDR revenue", t.money(mdr), "fees charged to merchants", t.TEAL),
        ("Net revenue", t.money(net), "after bank and scheme costs", t.TEAL),
        ("Net take rate", f"{net / gmv * 1e4:.0f} bps", "net revenue ÷ GMV", "#2563EB"),
        ("Refunded value", t.money(ref.refund_value_usd.sum()), f"{ref.refund_value_usd.sum() / gmv:.2%} of GMV", "#C2780A"),
    ])
    tabs = st.tabs(["Revenue", "Refunds", "Settlement performance", "Payment success"])
    with tabs[0]:
        m = rev.groupby("month", as_index=False)[["gmv_usd", "mdr_revenue_usd", "net_revenue_usd"]].sum()
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        fig.add_bar(x=m.month, y=m.gmv_usd, name="GMV", marker_color="#9FB3C8")
        fig.add_scatter(x=m.month, y=m.mdr_revenue_usd, name="MDR revenue", line=dict(color=t.INK, width=2), secondary_y=True)
        fig.add_scatter(x=m.month, y=m.net_revenue_usd, name="Net revenue", line=dict(color=t.TEAL, width=3), secondary_y=True)
        fig.update_layout(height=340, title="Monthly GMV and revenue (USD)")
        fig.update_xaxes(dtick="M1", tickformat="%b %Y")
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        c1, c2 = st.columns(2, gap="medium")
        cat = rev.groupby("merchant_category", as_index=False)[["gmv_usd", "net_revenue_usd"]].sum().sort_values("gmv_usd")
        fig = px.bar(cat, x="gmv_usd", y="merchant_category", orientation="h", title="GMV by merchant category",
                     labels={"gmv_usd": "USD", "merchant_category": ""}, color_discrete_sequence=[t.INK])
        fig.update_layout(height=360)
        c1.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        pm = rev.groupby("payment_method", as_index=False)[["gmv_usd", "net_revenue_usd"]].sum()
        pm["take_rate_bps"] = pm.net_revenue_usd / pm.gmv_usd * 1e4
        fig = px.bar(pm.sort_values("take_rate_bps"), x="payment_method", y="take_rate_bps",
                     title="Net take rate by payment method (bps)", text_auto=".0f",
                     labels={"payment_method": "", "take_rate_bps": "bps"}, color_discrete_sequence=[t.TEAL])
        fig.update_layout(height=360)
        c2.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    with tabs[1]:
        c1, c2 = st.columns(2, gap="medium")
        r = ref.groupby(["month", "reason"], as_index=False).refund_value_usd.sum()
        fig = px.bar(r, x="month", y="refund_value_usd", color="reason", title="Refund value by reason (USD)",
                     labels={"month": "", "refund_value_usd": "USD", "reason": ""})
        fig.for_each_trace(lambda tr: tr.update(name=t.label(tr.name)))
        fig.update_xaxes(dtick="M1", tickformat="%b %Y")
        fig.update_layout(height=360)
        c1.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        rc = ref.groupby("merchant_category", as_index=False).refund_value_usd.sum().merge(
            rev.groupby("merchant_category", as_index=False).gmv_usd.sum(), on="merchant_category")
        rc["share"] = rc.refund_value_usd / rc.gmv_usd
        fig = px.bar(rc.sort_values("share"), x="share", y="merchant_category", orientation="h",
                     title="Refunds as share of category GMV", labels={"share": "", "merchant_category": ""},
                     color_discrete_sequence=["#C2780A"])
        fig.update_xaxes(tickformat=".1%")
        fig.update_layout(height=360)
        c2.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        st.dataframe(ref.groupby(["reason", "refund_status"], as_index=False)[["refunds", "refund_value_usd"]].sum()
                     .sort_values("refund_value_usd", ascending=False), hide_index=True, use_container_width=True,
                     column_config={"refund_value_usd": st.column_config.NumberColumn("Refund value (USD)", format="$%,.2f")})
    with tabs[2]:
        sp = da.q("select * from gold.gold_settlement_performance order by week_start")
        fig = px.line(sp, x="week_start", y="on_time_rate", color="bank_name", markers=True,
                      title=f"Weekly on-time settlement rate (SLA T+{da.CFG['reconciliation']['settlement_sla_days']})",
                      labels={"week_start": "", "on_time_rate": "", "bank_name": ""})
        fig.update_yaxes(tickformat=".0%")
        fig.update_layout(height=340)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        c1, c2 = st.columns(2, gap="medium")
        b = sp.groupby("bank_name", as_index=False).agg(settlements=("settlements", "sum"),
                                                         delayed=("delayed_settlements", "sum"),
                                                         value=("settled_value_usd", "sum"),
                                                         worst=("max_delay_days", "max"))
        b["on_time_rate"] = 1 - b.delayed / b.settlements
        c1.dataframe(b.sort_values("on_time_rate"), hide_index=True, use_container_width=True,
                     column_config={"on_time_rate": st.column_config.ProgressColumn("On-time rate", min_value=0.9, max_value=1, format="%.3f"),
                                    "value": st.column_config.NumberColumn("Settled (USD)", format="$%,.0f"),
                                    "worst": "Worst delay (days)"})
        dd = da.q("select bank_name, settlement_delay_days from recon.reconciliation_results where settlement_delay_days is not null")
        fig = px.histogram(dd, x="settlement_delay_days", color="bank_name", barmode="stack", log_y=True,
                           title="Settlement delay distribution (days, log scale)",
                           labels={"settlement_delay_days": "days from capture to settlement", "bank_name": ""})
        fig.update_layout(height=340)
        c2.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    with tabs[3]:
        ps = da.q("""select week_start, payment_method, sum(attempts) a, sum(successes) s
                     from gold.gold_payment_success_rate group by 1, 2 order by 1""")
        ps["success_rate"] = ps.s / ps.a
        fig = px.line(ps, x="week_start", y="success_rate", color="payment_method", markers=True,
                      title="Weekly success rate by payment method", labels={"week_start": "", "success_rate": "", "payment_method": ""})
        fig.update_yaxes(tickformat=".0%")
        fig.update_layout(height=340)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        ch = da.q("""select channel, payment_method, sum(attempts) attempts, sum(successes)*1.0/sum(attempts) success_rate
                     from gold.gold_payment_success_rate group by 1, 2 order by 1, 2""")
        fig = px.density_heatmap(ch, x="payment_method", y="channel", z="success_rate", histfunc="avg", text_auto=".1%",
                                 color_continuous_scale=[[0, "#F7E3DF"], [1, t.TEAL]], title="Success rate by channel and method")
        fig.update_layout(height=320, coloraxis_showscale=False, xaxis_title=None, yaxis_title=None)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
