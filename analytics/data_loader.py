"""Read-only loaders for IT operations CSV datasets."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _parse_bool_series(series: pd.Series) -> pd.Series:
    """Normalize True/False/1/0-style strings to nullable boolean."""
    normalized = (
        series.astype(str)
        .str.strip()
        .str.lower()
        .replace(
            {
                "true": True,
                "false": False,
                "1": True,
                "0": False,
                "yes": True,
                "no": False,
                "nan": pd.NA,
                "none": pd.NA,
                "": pd.NA,
            }
        )
    )
    return normalized.astype("boolean")


@dataclass(frozen=True)
class DataBundle:
    incidents: pd.DataFrame
    server_metrics: pd.DataFrame
    changes: pd.DataFrame

    @property
    def data_as_of(self) -> pd.Timestamp:
        """Latest timestamp present across all datasets."""
        return max(
            self.incidents["created_at"].max(),
            self.changes["scheduled_at"].max(),
            self.server_metrics["timestamp"].max(),
        )

    @property
    def data_start(self) -> pd.Timestamp:
        return min(
            self.incidents["created_at"].min(),
            self.changes["scheduled_at"].min(),
            self.server_metrics["timestamp"].min(),
        )


def load_incidents(path: Path | None = None) -> pd.DataFrame:
    csv_path = path or DATA_DIR / "incidents.csv"
    df = pd.read_csv(csv_path)
    df["created_at"] = pd.to_datetime(df["created_at"], errors="coerce")
    df["resolved_at"] = pd.to_datetime(df["resolved_at"], errors="coerce")
    df["sla_breached"] = _parse_bool_series(df["sla_breached"])
    df["customer_impact"] = pd.to_numeric(df["customer_impact"], errors="coerce")
    df["priority"] = pd.Categorical(
        df["priority"],
        categories=["Critical", "High", "Medium", "Low"],
        ordered=True,
    )
    return df


def load_server_metrics(path: Path | None = None) -> pd.DataFrame:
    csv_path = path or DATA_DIR / "server_metrics.csv"
    df = pd.read_csv(csv_path)
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    for col in ("cpu_pct", "memory_pct", "disk_pct", "latency_ms"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["is_up"] = _parse_bool_series(df["is_up"])
    return df


def load_changes(path: Path | None = None) -> pd.DataFrame:
    csv_path = path or DATA_DIR / "changes.csv"
    df = pd.read_csv(csv_path)
    df["scheduled_at"] = pd.to_datetime(df["scheduled_at"], errors="coerce")
    df["success"] = _parse_bool_series(df["success"])
    df["rollback"] = _parse_bool_series(df["rollback"])
    df["duration_min"] = pd.to_numeric(df["duration_min"], errors="coerce")
    df["risk"] = pd.Categorical(
        df["risk"],
        categories=["High", "Medium", "Low"],
        ordered=True,
    )
    return df


def load_all(data_dir: Path | None = None) -> DataBundle:
    base = data_dir or DATA_DIR
    return DataBundle(
        incidents=load_incidents(base / "incidents.csv"),
        server_metrics=load_server_metrics(base / "server_metrics.csv"),
        changes=load_changes(base / "changes.csv"),
    )
