"""IT Operations Analytics dashboard (Streamlit)."""

from __future__ import annotations

from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from analytics.data_loader import load_all
from analytics.kpis import (
    availability_by_server,
    change_outcomes_by_risk,
    changes_by_week,
    compute_kpis,
    filter_changes,
    filter_incidents,
    filter_metrics,
    incidents_by_week,
    metrics_daily_trend,
    mttr_by_category,
    sla_breach_by_team,
    weekly_incidents_vs_changes,
)


# This reporting period is intentional: it is not derived from the system clock
# or the latest row in the source files.  Keeping it explicit makes the initial
# dashboard view reproducible and lets users select dates across both years.
REPORTING_PERIOD_START = date(2026, 1, 1)
REPORTING_PERIOD_END = date(2027, 12, 31)

st.set_page_config(
    page_title="IT Operations Analytics",
    page_icon=":bar_chart:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# A consistent, accessible light treatment for Streamlit controls and chart
# containers. Vega-Lite's own light configuration is applied in light_chart().
st.markdown(
    """
    <style>
      .stApp { background: #f4f7fb; color: #172b4d; }
      .block-container { padding: 1.5rem 1.4rem 2.5rem; max-width: 1440px; }
      [data-testid="stSidebar"] { background: #fff; border-right: 1px solid #e2e8f0; }
      [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] { color: #1e293b; }
      div[data-testid="stMetric"] { background:#fff; border:1px solid #dce4ee; border-radius:12px;
        padding:16px 18px; box-shadow:0 1px 2px rgba(15,23,42,.04); }
      div[data-testid="stMetric"] label { color:#52627a !important; font-weight:600; }
      [data-testid="stMetricValue"] { color:#102a43; }
      h1,h2,h3 { color:#102a43; letter-spacing:-.025em; }
      .section-note { color:#52627a; font-size:.94rem; margin-top:-.35rem; }
      div[data-testid="stVegaLiteChart"] { background:#fff; border:1px solid #dce4ee;
        border-radius:10px; padding:8px; }
      div[data-baseweb="select"] > div, div[data-baseweb="input"] > div {
        background:#fff !important; border-color:#b8c7d9 !important; color:#172b4d !important;
      }
      div[data-baseweb="select"] input, div[data-baseweb="input"] input { color:#172b4d !important; }
      div[data-baseweb="tag"] { background:#e6f0fb !important; color:#174a7c !important;
        border:1px solid #b8d4ee !important; }
      div[data-baseweb="tag"] span { color:#174a7c !important; }
      div[data-baseweb="popover"] { background:#fff !important; color:#172b4d !important; }
      div[role="option"][aria-selected="true"] { background:#e6f0fb !important; color:#174a7c !important; }
      div[role="option"]:hover { background:#f1f5f9 !important; }
      button[kind="secondary"] { border-color:#9abbdc !important; color:#174a7c !important;
        background:#fff !important; }
      .stButton button,.stDownloadButton button { border-radius:8px; }
      .stButton button:focus-visible,.stDownloadButton button:focus-visible {
        outline:3px solid #60a5fa; outline-offset:2px;
      }
      @media(max-width:700px) { .block-container { padding:1rem .75rem 2rem; } }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(show_spinner=False)
def get_data():
    return load_all()


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.1f}%"


def _fmt_num(value: float | None, digits: int = 1, suffix: str = "") -> str:
    if value is None:
        return "—"
    return f"{value:,.{digits}f}{suffix}"


def light_chart(chart):
    """Apply the dashboard's shared light Vega-Lite theme to every chart."""
    return (
        chart.configure(background="#ffffff")
        .configure_view(fill="#ffffff", stroke=None)
        .configure_axis(
            domainColor="#cbd5e1",
            gridColor="#e2e8f0",
            labelColor="#334155",
            titleColor="#1e293b",
            labelFontSize=12,
            titleFontSize=13,
        )
        .configure_title(color="#102a43", fontSize=15, fontWeight="bold", anchor="start")
        .configure_legend(labelColor="#334155", titleColor="#1e293b")
    )


def render_filters(bundle) -> dict:
    st.sidebar.header("Filters")
    if st.sidebar.button("Reset filters", use_container_width=True):
        for key in ("filter_date_range", "filter_date_range_fixed", "filter_teams",
                    "filter_priorities", "filter_regions", "filter_categories",
                    "filter_environments"):
            st.session_state.pop(key, None)
        st.rerun()
    st.sidebar.info(
        "**Historical/synthetic data notice**  \n"
        "This dashboard uses the supplied source dataset; it does not generate future records. "
        f"The source is available through {bundle.data_as_of.strftime('%d %b %Y')}."
    )

    date_range = st.sidebar.date_input(
        "Reporting range (2026–2027)",
        value=(REPORTING_PERIOD_START, REPORTING_PERIOD_END),
        # A new key prevents a prior rolling 2025 selection from overriding the
        # intentional fixed default in existing browser sessions.
        key="filter_date_range_fixed",
        min_value=REPORTING_PERIOD_START,
        max_value=REPORTING_PERIOD_END,
        help=(
            "Fixed selector for 1 Jan 2026–31 Dec 2027. Applied to incidents "
            "(created_at), changes (scheduled_at), and metrics (timestamp)."
        ),
    )
    if isinstance(date_range, tuple) and len(date_range) == 2:
        start_date, end_date = date_range
    else:
        start_date, end_date = REPORTING_PERIOD_START, REPORTING_PERIOD_END

    teams = sorted(bundle.incidents["team"].dropna().unique().tolist())
    priorities = ["Critical", "High", "Medium", "Low"]
    regions = sorted(bundle.incidents["region"].dropna().unique().tolist())
    categories = sorted(bundle.incidents["category"].dropna().unique().tolist())
    environments = ["prod", "staging", "dev"]

    selected_teams = st.sidebar.multiselect(
        "Team",
        key="filter_teams",
        options=teams,
        default=teams,
        help="Applies to incidents and changes.",
    )
    selected_priorities = st.sidebar.multiselect(
        "Priority",
        key="filter_priorities",
        options=priorities,
        default=priorities,
        help="Incidents only.",
    )
    selected_regions = st.sidebar.multiselect(
        "Region",
        key="filter_regions",
        options=regions,
        default=regions,
        help="Incidents only.",
    )
    selected_categories = st.sidebar.multiselect(
        "Category",
        key="filter_categories",
        options=categories,
        default=categories,
        help="Optional advanced filter for incidents.",
    )
    selected_envs = st.sidebar.multiselect(
        "Environment",
        key="filter_environments",
        options=environments,
        default=["prod"],
        help="Metrics only. Default is production.",
    )

    start_ts = pd.Timestamp(start_date)
    end_ts = pd.Timestamp(end_date) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)

    return {
        "start": start_ts,
        "end": end_ts,
        "teams": selected_teams,
        "priorities": selected_priorities,
        "regions": selected_regions,
        "categories": selected_categories,
        "environments": selected_envs,
    }


def main() -> None:
    bundle = get_data()
    filters = render_filters(bundle)

    incidents = filter_incidents(
        bundle.incidents,
        start=filters["start"],
        end=filters["end"],
        teams=filters["teams"] or None,
        priorities=filters["priorities"] or None,
        regions=filters["regions"] or None,
        categories=filters["categories"] or None,
    )
    changes = filter_changes(
        bundle.changes,
        start=filters["start"],
        end=filters["end"],
        teams=filters["teams"] or None,
    )
    metrics = filter_metrics(
        bundle.server_metrics,
        start=filters["start"],
        end=filters["end"],
        environments=filters["environments"] or None,
    )

    kpis = compute_kpis(incidents, changes, metrics)

    st.title("IT Operations Analytics")
    st.markdown(
        '<p class="section-note">Service quality, change risk, and infrastructure health — '
        "built for operational monitoring and decision support.</p>",
        unsafe_allow_html=True,
    )
    summary, freshness = st.columns([3, 1])
    with summary:
        st.caption(
            f"Filtered snapshot · {kpis.incident_count:,} incidents · "
            f"{kpis.change_count:,} changes · {kpis.metric_sample_count:,} metric samples"
        )
    with freshness:
        st.caption(f"Data as of **{bundle.data_as_of.strftime('%d %b %Y')}**")
    if filters["start"].date() > bundle.data_as_of.normalize().date():
        st.warning(
            "The selected 2026–2027 reporting period is beyond the supplied "
            "historical/synthetic data coverage. No future records have been "
            "created; extend the source dataset to populate these dates."
        )

    # --- B. KPI strip ---
    st.subheader("Key performance indicators")
    row1 = st.columns(4)
    row1[0].metric("Open incident backlog", f"{kpis.open_incident_backlog:,}")
    row1[1].metric("SLA breach rate", _fmt_pct(kpis.sla_breach_rate))
    row1[2].metric("MTTR (hours)", _fmt_num(kpis.mttr_hours, 1, " h"))
    row1[3].metric(
        "Customer impact index",
        f"{kpis.customer_impact_index:,.0f}",
        help=f"Average impact per incident: {_fmt_num(kpis.customer_impact_avg, 1)}",
    )

    row2 = st.columns(4)
    row2[0].metric("Change success rate", _fmt_pct(kpis.change_success_rate))
    row2[1].metric("Change rollback rate", _fmt_pct(kpis.change_rollback_rate))
    row2[2].metric(
        "Infrastructure availability",
        _fmt_pct(kpis.infrastructure_availability),
    )
    latency_label = (
        "Prod latency (avg)"
        if filters["environments"] == ["prod"]
        else "Latency (avg)"
    )
    row2[3].metric(latency_label, _fmt_num(kpis.prod_latency_avg, 2, " ms"))

    st.caption(
        f"Filtered rows — incidents: {kpis.incident_count:,} · "
        f"changes: {kpis.change_count:,} · metric samples: {kpis.metric_sample_count:,}"
    )

    # --- C. Service quality ---
    st.divider()
    st.subheader("Service quality")
    st.markdown(
        '<p class="section-note">Incident volume, composition, SLA accountability, and resolution speed.</p>',
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns([1.4, 1])
    with c1:
        weekly = incidents_by_week(incidents)
        if weekly.empty:
            st.info("No incidents in the selected filters.")
        else:
            chart = (
                alt.Chart(weekly)
                .mark_area(opacity=0.35, line=True, color="#1f4e79")
                .encode(
                    x=alt.X("week:T", title="Week"),
                    y=alt.Y("incidents:Q", title="Incidents"),
                    tooltip=["week:T", "incidents:Q"],
                )
                .properties(height=280, title="Incident volume by week")
            )
            st.altair_chart(light_chart(chart), width="stretch")

    with c2:
        if incidents.empty:
            st.info("No priority/status mix to display.")
        else:
            mix = (
                incidents.groupby(["priority", "status"], observed=True)
                .size()
                .reset_index(name="count")
            )
            chart = (
                alt.Chart(mix)
                .mark_bar()
                .encode(
                    x=alt.X("priority:N", title="Priority", sort=priorities_order()),
                    y=alt.Y("count:Q", title="Incidents", stack="zero"),
                    color=alt.Color(
                        "status:N",
                        title="Status",
                        scale=alt.Scale(
                            domain=["Open", "In Progress", "Resolved", "Closed"],
                            range=["#b45309", "#2563eb", "#0f766e", "#6b7280"],
                        ),
                    ),
                    tooltip=["priority:N", "status:N", "count:Q"],
                )
                .properties(height=280, title="Priority × status mix")
            )
            st.altair_chart(light_chart(chart), width="stretch")

    c3, c4 = st.columns(2)
    with c3:
        sla = sla_breach_by_team(incidents)
        if sla.empty:
            st.info("No SLA data for selected filters.")
        else:
            chart = (
                alt.Chart(sla)
                .mark_bar(color="#9a3412")
                .encode(
                    x=alt.X("breach_rate:Q", title="SLA breach rate", axis=alt.Axis(format="%")),
                    y=alt.Y("team:N", sort="-x", title="Team"),
                    tooltip=[
                        "team:N",
                        alt.Tooltip("breach_rate:Q", format=".1%"),
                        "incidents:Q",
                    ],
                )
                .properties(height=260, title="SLA breach rate by team")
            )
            st.altair_chart(light_chart(chart), width="stretch")

    with c4:
        mttr = mttr_by_category(incidents)
        if mttr.empty:
            st.info("No resolved incidents available for MTTR.")
        else:
            chart = (
                alt.Chart(mttr)
                .mark_bar(color="#1f4e79")
                .encode(
                    x=alt.X("mttr_hours:Q", title="MTTR (hours)"),
                    y=alt.Y("category:N", sort="-x", title="Category"),
                    tooltip=[
                        "category:N",
                        alt.Tooltip("mttr_hours:Q", format=".1f"),
                        "resolved_count:Q",
                    ],
                )
                .properties(height=260, title="MTTR by category")
            )
            st.altair_chart(light_chart(chart), width="stretch")

    # --- D. Change risk ---
    st.divider()
    st.subheader("Change risk")
    st.markdown(
        '<p class="section-note">Release outcomes by risk tier and delivery volume by team.</p>',
        unsafe_allow_html=True,
    )

    d1, d2 = st.columns(2)
    with d1:
        outcomes = change_outcomes_by_risk(changes)
        if outcomes.empty:
            st.info("No changes in the selected filters.")
        else:
            long = outcomes.melt(
                id_vars=["risk", "changes"],
                value_vars=["success_rate", "rollback_rate"],
                var_name="metric",
                value_name="rate",
            )
            long["metric"] = long["metric"].map(
                {"success_rate": "Success rate", "rollback_rate": "Rollback rate"}
            )
            chart = (
                alt.Chart(long)
                .mark_bar()
                .encode(
                    x=alt.X("risk:N", title="Risk", sort=["High", "Medium", "Low"]),
                    y=alt.Y("rate:Q", title="Rate", axis=alt.Axis(format="%")),
                    color=alt.Color(
                        "metric:N",
                        title="Outcome",
                        scale=alt.Scale(
                            domain=["Success rate", "Rollback rate"],
                            range=["#0f766e", "#9a3412"],
                        ),
                    ),
                    xOffset="metric:N",
                    tooltip=[
                        "risk:N",
                        "metric:N",
                        alt.Tooltip("rate:Q", format=".1%"),
                        "changes:Q",
                    ],
                )
                .properties(height=280, title="Change success vs rollback by risk")
            )
            st.altair_chart(light_chart(chart), width="stretch")

    with d2:
        if changes.empty:
            st.info("No change volume to display.")
        else:
            by_team = (
                changes.groupby("team", as_index=False)
                .size()
                .rename(columns={"size": "changes"})
                .sort_values("changes", ascending=False)
            )
            chart = (
                alt.Chart(by_team)
                .mark_bar(color="#334155")
                .encode(
                    x=alt.X("changes:Q", title="Changes"),
                    y=alt.Y("team:N", sort="-x", title="Team"),
                    tooltip=["team:N", "changes:Q"],
                )
                .properties(height=280, title="Change volume by team")
            )
            st.altair_chart(light_chart(chart), width="stretch")

    if not changes.empty:
        st.caption(
            f"Change duration — mean {_fmt_num(float(changes['duration_min'].mean()), 1)} min · "
            f"median {_fmt_num(float(changes['duration_min'].median()), 1)} min · "
            f"range {int(changes['duration_min'].min())}–{int(changes['duration_min'].max())} min"
        )

    # --- E. Infrastructure ---
    st.divider()
    st.subheader("Infrastructure health")
    env_label = ", ".join(filters["environments"]) if filters["environments"] else "all"
    st.markdown(
        f'<p class="section-note">Performance and availability for environment filter: <b>{env_label}</b>.</p>',
        unsafe_allow_html=True,
    )

    e1, e2 = st.columns([1.5, 1])
    with e1:
        daily = metrics_daily_trend(metrics)
        if daily.empty:
            st.info(
                "No metric samples for the selected date/environment filters. "
                "The fixed selector does not generate future data; extend the source "
                "dataset to populate dates outside its coverage."
            )
        else:
            long = daily.melt(
                id_vars=["date"],
                value_vars=["cpu_pct", "memory_pct", "latency_ms"],
                var_name="metric",
                value_name="value",
            )
            long["metric"] = long["metric"].map(
                {
                    "cpu_pct": "CPU %",
                    "memory_pct": "Memory %",
                    "latency_ms": "Latency (ms)",
                }
            )
            chart = (
                alt.Chart(long)
                .mark_line()
                .encode(
                    x=alt.X("date:T", title="Date"),
                    y=alt.Y("value:Q", title="Value"),
                    color=alt.Color(
                        "metric:N",
                        title="Metric",
                        scale=alt.Scale(
                            domain=["CPU %", "Memory %", "Latency (ms)"],
                            range=["#1f4e79", "#0f766e", "#b45309"],
                        ),
                    ),
                    tooltip=["date:T", "metric:N", alt.Tooltip("value:Q", format=".2f")],
                )
                .properties(height=300, title="Daily CPU, memory, and latency")
            )
            st.altair_chart(light_chart(chart), width="stretch")

    with e2:
        avail = availability_by_server(metrics)
        if avail.empty:
            st.info("No server availability data for selected filters.")
        else:
            chart = (
                alt.Chart(avail)
                .mark_bar(color="#1f4e79")
                .encode(
                    x=alt.X(
                        "availability:Q",
                        title="Availability",
                        axis=alt.Axis(format="%"),
                        scale=alt.Scale(zero=False),
                    ),
                    y=alt.Y("server_id:N", sort="x", title="Server"),
                    tooltip=[
                        "server_id:N",
                        alt.Tooltip("availability:Q", format=".2%"),
                        "samples:Q",
                    ],
                )
                .properties(height=300, title="Availability by server")
            )
            st.altair_chart(light_chart(chart), width="stretch")

    # --- Incident detail and exports ---
    st.divider()
    st.subheader("Incident details")
    st.markdown(
        '<p class="section-note">Filtered incident records for operational follow-up.</p>',
        unsafe_allow_html=True,
    )
    if incidents.empty:
        st.info("No incident records match the current filters.")
    else:
        with st.expander(f"View filtered incidents ({len(incidents):,})"):
            st.dataframe(incidents, use_container_width=True, hide_index=True)
            st.download_button(
                "Export filtered incidents (CSV)",
                data=incidents.to_csv(index=False).encode("utf-8"),
                file_name="filtered_incidents.csv",
                mime="text/csv",
            )
    if not changes.empty:
        st.download_button(
            "Export filtered changes (CSV)",
            data=changes.to_csv(index=False).encode("utf-8"),
            file_name="filtered_changes.csv",
            mime="text/csv",
        )

    # --- F. Decision panel ---
    st.divider()
    st.subheader("Decision panel — incidents vs changes")
    st.markdown(
        '<p class="section-note">Weekly comparison by team. Correlation is directional only — '
        "there is no shared incident↔change ID in the source data.</p>",
        unsafe_allow_html=True,
    )

    comparison = weekly_incidents_vs_changes(incidents, changes)
    if comparison.empty:
        st.info("Insufficient incident/change data for the decision panel.")
    else:
        long = comparison.melt(
            id_vars=["week", "team"],
            value_vars=["incidents", "changes"],
            var_name="series",
            value_name="count",
        )
        long["series"] = long["series"].map(
            {"incidents": "Incidents", "changes": "Changes"}
        )
        chart = (
            alt.Chart(long)
            .mark_line(point=True)
            .encode(
                x=alt.X("week:T", title="Week"),
                y=alt.Y("count:Q", title="Count"),
                color=alt.Color(
                    "series:N",
                    title="Series",
                    scale=alt.Scale(
                        domain=["Incidents", "Changes"],
                        range=["#1f4e79", "#b45309"],
                    ),
                ),
                facet=alt.Facet("team:N", columns=3, title="Team"),
                tooltip=["week:T", "team:N", "series:N", "count:Q"],
            )
            .properties(height=160, width=200)
            .resolve_scale(y="independent")
        )
        st.altair_chart(light_chart(chart), width="stretch")

        # Lightweight insight for decision-making demonstration
        team_totals = (
            comparison.groupby("team", as_index=False)[["incidents", "changes"]]
            .sum()
            .sort_values("incidents", ascending=False)
        )
        if not team_totals.empty:
            top = team_totals.iloc[0]
            high_change = team_totals.sort_values("changes", ascending=False).iloc[0]
            st.info(
                f"**Insight:** {top['team']} leads incident volume "
                f"({int(top['incidents']):,} in range). "
                f"{high_change['team']} leads change volume "
                f"({int(high_change['changes']):,}). "
                "Use team-level reviews when high change weeks coincide with incident spikes — "
                "then validate with change records and post-incident reviews, not automated causation."
            )


def priorities_order() -> list[str]:
    return ["Critical", "High", "Medium", "Low"]


if __name__ == "__main__":
    main()
