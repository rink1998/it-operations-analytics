"""KPI calculations and filtered aggregates for the dashboard."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

OPEN_STATUSES = {"Open", "In Progress"}


@dataclass(frozen=True)
class KPIResult:
    open_incident_backlog: int
    sla_breach_rate: float | None
    mttr_hours: float | None
    customer_impact_index: float
    customer_impact_avg: float | None
    change_success_rate: float | None
    change_rollback_rate: float | None
    infrastructure_availability: float | None
    prod_latency_avg: float | None
    incident_count: int
    change_count: int
    metric_sample_count: int


def filter_incidents(
    df: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    teams: list[str] | None = None,
    priorities: list[str] | None = None,
    regions: list[str] | None = None,
    categories: list[str] | None = None,
) -> pd.DataFrame:
    mask = (df["created_at"] >= start) & (df["created_at"] <= end)
    out = df.loc[mask]
    if teams:
        out = out.loc[out["team"].isin(teams)]
    if priorities:
        out = out.loc[out["priority"].isin(priorities)]
    if regions:
        out = out.loc[out["region"].isin(regions)]
    if categories:
        out = out.loc[out["category"].isin(categories)]
    return out.copy()


def filter_changes(
    df: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    teams: list[str] | None = None,
) -> pd.DataFrame:
    mask = (df["scheduled_at"] >= start) & (df["scheduled_at"] <= end)
    out = df.loc[mask]
    if teams:
        out = out.loc[out["team"].isin(teams)]
    return out.copy()


def filter_metrics(
    df: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    environments: list[str] | None = None,
) -> pd.DataFrame:
    mask = (df["timestamp"] >= start) & (df["timestamp"] <= end)
    out = df.loc[mask]
    if environments:
        out = out.loc[out["environment"].isin(environments)]
    return out.copy()


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return numerator / denominator


def compute_kpis(
    incidents: pd.DataFrame,
    changes: pd.DataFrame,
    metrics: pd.DataFrame,
) -> KPIResult:
    """Compute the eight approved KPIs on already-filtered frames."""
    open_backlog = int(incidents["status"].isin(OPEN_STATUSES).sum())

    incident_n = len(incidents)
    sla_rate = _rate(int(incidents["sla_breached"].fillna(False).sum()), incident_n)

    resolved = incidents.dropna(subset=["resolved_at"]).copy()
    if resolved.empty:
        mttr = None
    else:
        duration_hours = (
            resolved["resolved_at"] - resolved["created_at"]
        ).dt.total_seconds() / 3600.0
        mttr = float(duration_hours.mean())

    impact_sum = float(incidents["customer_impact"].fillna(0).sum())
    impact_avg = (
        float(incidents["customer_impact"].mean()) if incident_n else None
    )

    change_n = len(changes)
    success_rate = _rate(int(changes["success"].fillna(False).sum()), change_n)
    rollback_rate = _rate(int(changes["rollback"].fillna(False).sum()), change_n)

    metric_n = len(metrics)
    availability = _rate(int(metrics["is_up"].fillna(False).sum()), metric_n)
    latency_avg = float(metrics["latency_ms"].mean()) if metric_n else None

    return KPIResult(
        open_incident_backlog=open_backlog,
        sla_breach_rate=sla_rate,
        mttr_hours=mttr,
        customer_impact_index=impact_sum,
        customer_impact_avg=impact_avg,
        change_success_rate=success_rate,
        change_rollback_rate=rollback_rate,
        infrastructure_availability=availability,
        prod_latency_avg=latency_avg,
        incident_count=incident_n,
        change_count=change_n,
        metric_sample_count=metric_n,
    )


def incidents_by_week(incidents: pd.DataFrame) -> pd.DataFrame:
    if incidents.empty:
        return pd.DataFrame(columns=["week", "incidents"])
    weekly = (
        incidents.set_index("created_at")
        .resample("W-MON")
        .size()
        .rename("incidents")
        .reset_index()
        .rename(columns={"created_at": "week"})
    )
    return weekly


def changes_by_week(changes: pd.DataFrame) -> pd.DataFrame:
    if changes.empty:
        return pd.DataFrame(columns=["week", "changes"])
    weekly = (
        changes.set_index("scheduled_at")
        .resample("W-MON")
        .size()
        .rename("changes")
        .reset_index()
        .rename(columns={"scheduled_at": "week"})
    )
    return weekly


def weekly_incidents_vs_changes(
    incidents: pd.DataFrame,
    changes: pd.DataFrame,
) -> pd.DataFrame:
    """Team × week comparison for the decision panel."""
    if incidents.empty and changes.empty:
        return pd.DataFrame(columns=["week", "team", "incidents", "changes"])

    inc = incidents.copy()
    chg = changes.copy()

    if not inc.empty:
        inc["week"] = inc["created_at"].dt.to_period("W-MON").dt.start_time
        inc_agg = (
            inc.groupby(["week", "team"], as_index=False)
            .size()
            .rename(columns={"size": "incidents"})
        )
    else:
        inc_agg = pd.DataFrame(columns=["week", "team", "incidents"])

    if not chg.empty:
        chg["week"] = chg["scheduled_at"].dt.to_period("W-MON").dt.start_time
        chg_agg = (
            chg.groupby(["week", "team"], as_index=False)
            .size()
            .rename(columns={"size": "changes"})
        )
    else:
        chg_agg = pd.DataFrame(columns=["week", "team", "changes"])

    merged = pd.merge(inc_agg, chg_agg, on=["week", "team"], how="outer")
    merged["incidents"] = merged["incidents"].fillna(0).astype(int)
    merged["changes"] = merged["changes"].fillna(0).astype(int)
    return merged.sort_values(["week", "team"]).reset_index(drop=True)


def sla_breach_by_team(incidents: pd.DataFrame) -> pd.DataFrame:
    if incidents.empty:
        return pd.DataFrame(columns=["team", "breach_rate", "incidents"])
    grouped = incidents.groupby("team", as_index=False).agg(
        incidents=("incident_id", "count"),
        breaches=("sla_breached", "sum"),
    )
    grouped["breach_rate"] = grouped["breaches"] / grouped["incidents"]
    return grouped.sort_values("breach_rate", ascending=False)


def mttr_by_category(incidents: pd.DataFrame) -> pd.DataFrame:
    resolved = incidents.dropna(subset=["resolved_at"]).copy()
    if resolved.empty:
        return pd.DataFrame(columns=["category", "mttr_hours", "resolved_count"])
    resolved["ttr_hours"] = (
        resolved["resolved_at"] - resolved["created_at"]
    ).dt.total_seconds() / 3600.0
    grouped = resolved.groupby("category", as_index=False).agg(
        mttr_hours=("ttr_hours", "mean"),
        resolved_count=("incident_id", "count"),
    )
    return grouped.sort_values("mttr_hours", ascending=False)


def change_outcomes_by_risk(changes: pd.DataFrame) -> pd.DataFrame:
    if changes.empty:
        return pd.DataFrame(
            columns=["risk", "success_rate", "rollback_rate", "changes"]
        )
    grouped = changes.groupby("risk", observed=True, as_index=False).agg(
        changes=("change_id", "count"),
        success_count=("success", "sum"),
        rollback_count=("rollback", "sum"),
    )
    grouped["success_rate"] = grouped["success_count"] / grouped["changes"]
    grouped["rollback_rate"] = grouped["rollback_count"] / grouped["changes"]
    return grouped


def availability_by_server(metrics: pd.DataFrame) -> pd.DataFrame:
    if metrics.empty:
        return pd.DataFrame(columns=["server_id", "availability", "samples"])
    grouped = metrics.groupby("server_id", as_index=False).agg(
        samples=("is_up", "count"),
        up_count=("is_up", "sum"),
    )
    grouped["availability"] = grouped["up_count"] / grouped["samples"]
    return grouped.sort_values("availability")


def metrics_daily_trend(metrics: pd.DataFrame) -> pd.DataFrame:
    if metrics.empty:
        return pd.DataFrame(
            columns=["date", "cpu_pct", "memory_pct", "latency_ms", "availability"]
        )
    daily = (
        metrics.set_index("timestamp")
        .resample("D")
        .agg(
            cpu_pct=("cpu_pct", "mean"),
            memory_pct=("memory_pct", "mean"),
            latency_ms=("latency_ms", "mean"),
            availability=("is_up", "mean"),
        )
        .dropna(how="all")
        .reset_index()
        .rename(columns={"timestamp": "date"})
    )
    return daily
