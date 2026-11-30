"""Generate synthetic IT operations analytics datasets."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

OUTPUT_DIR = Path("data")
RNG = np.random.default_rng(42)

TEAMS = ["Network", "Server", "Application", "Security", "Desktop"]
PRIORITIES = ["Critical", "High", "Medium", "Low"]
STATUSES = ["Open", "In Progress", "Resolved", "Closed"]
CATEGORIES = [
    "Outage",
    "Performance",
    "Access",
    "Hardware",
    "Software",
    "Change Request",
]
REGIONS = ["APAC", "EMEA", "AMER"]
SERVERS = [f"srv-{env}-{i:02d}" for env in ("prod", "staging", "dev") for i in range(1, 9)]


def _random_timestamps(n: int, start: str, end: str) -> pd.Series:
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)
    span_seconds = int((end_ts - start_ts).total_seconds())
    offsets = RNG.integers(0, span_seconds + 1, size=n)
    return pd.to_datetime(start_ts.value + offsets * 1_000_000_000)


def generate_incidents(n: int = 2_500) -> pd.DataFrame:
    created = _random_timestamps(n, "2025-01-01", "2025-12-01")
    priority = RNG.choice(PRIORITIES, size=n, p=[0.08, 0.22, 0.45, 0.25])
    status = RNG.choice(STATUSES, size=n, p=[0.15, 0.20, 0.35, 0.30])

    resolve_hours = np.where(
        priority == "Critical",
        RNG.uniform(0.5, 8, size=n),
        np.where(
            priority == "High",
            RNG.uniform(2, 24, size=n),
            np.where(
                priority == "Medium",
                RNG.uniform(8, 72, size=n),
                RNG.uniform(24, 168, size=n),
            ),
        ),
    )
    resolved_at = created + pd.to_timedelta(resolve_hours, unit="h")
    resolved_at = resolved_at.where(pd.Series(status).isin(["Resolved", "Closed"]).to_numpy())

    return pd.DataFrame(
        {
            "incident_id": [f"INC{i:05d}" for i in range(1, n + 1)],
            "created_at": created,
            "resolved_at": resolved_at,
            "team": RNG.choice(TEAMS, size=n),
            "priority": priority,
            "status": status,
            "category": RNG.choice(CATEGORIES, size=n),
            "region": RNG.choice(REGIONS, size=n, p=[0.45, 0.30, 0.25]),
            "sla_breached": RNG.choice([True, False], size=n, p=[0.18, 0.82]),
            "customer_impact": RNG.integers(1, 101, size=n),
        }
    ).sort_values("created_at").reset_index(drop=True)


def generate_server_metrics(days: int = 90) -> pd.DataFrame:
    end = pd.Timestamp("2025-12-01")
    dates = pd.date_range(end - pd.Timedelta(days=days - 1), end, freq="h")
    rows: list[dict] = []

    for server in SERVERS:
        env = server.split("-")[1]
        base_cpu = {"prod": 55, "staging": 35, "dev": 20}[env]
        base_mem = {"prod": 65, "staging": 45, "dev": 30}[env]
        base_disk = {"prod": 70, "staging": 50, "dev": 40}[env]

        cpu = np.clip(base_cpu + RNG.normal(0, 12, size=len(dates)), 1, 99)
        mem = np.clip(base_mem + RNG.normal(0, 8, size=len(dates)), 5, 98)
        disk = np.clip(base_disk + np.linspace(0, 8, len(dates)) + RNG.normal(0, 2, size=len(dates)), 10, 97)
        latency = np.clip(RNG.lognormal(mean=2.2 if env == "prod" else 2.8, sigma=0.45, size=len(dates)), 5, 800)

        for i, ts in enumerate(dates):
            rows.append(
                {
                    "timestamp": ts,
                    "server_id": server,
                    "environment": env,
                    "cpu_pct": round(float(cpu[i]), 2),
                    "memory_pct": round(float(mem[i]), 2),
                    "disk_pct": round(float(disk[i]), 2),
                    "latency_ms": round(float(latency[i]), 2),
                    "is_up": bool(RNG.random() > (0.002 if env == "prod" else 0.01)),
                }
            )

    return pd.DataFrame(rows)


def generate_changes(n: int = 400) -> pd.DataFrame:
    scheduled = _random_timestamps(n, "2025-01-01", "2025-12-01")
    success = RNG.choice([True, False], size=n, p=[0.88, 0.12])
    return pd.DataFrame(
        {
            "change_id": [f"CHG{i:04d}" for i in range(1, n + 1)],
            "scheduled_at": scheduled,
            "team": RNG.choice(TEAMS, size=n),
            "risk": RNG.choice(["High", "Medium", "Low"], size=n, p=[0.15, 0.45, 0.40]),
            "success": success,
            "rollback": np.where(success, False, RNG.choice([True, False], size=n, p=[0.7, 0.3])),
            "duration_min": RNG.integers(15, 240, size=n),
        }
    ).sort_values("scheduled_at").reset_index(drop=True)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    incidents = generate_incidents()
    metrics = generate_server_metrics()
    changes = generate_changes()

    incidents.to_csv(OUTPUT_DIR / "incidents.csv", index=False)
    metrics.to_csv(OUTPUT_DIR / "server_metrics.csv", index=False)
    changes.to_csv(OUTPUT_DIR / "changes.csv", index=False)

    print(f"Wrote {len(incidents):,} incidents -> {OUTPUT_DIR / 'incidents.csv'}")
    print(f"Wrote {len(metrics):,} metric rows -> {OUTPUT_DIR / 'server_metrics.csv'}")
    print(f"Wrote {len(changes):,} changes -> {OUTPUT_DIR / 'changes.csv'}")


if __name__ == "__main__":
    main()
