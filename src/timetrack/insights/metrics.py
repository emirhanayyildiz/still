"""Core aggregate metrics over a sessions DataFrame (see data.load)."""

from __future__ import annotations

import pandas as pd


def fmt_dur(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m"
    return f"{s}s"


def productivity_score(df: pd.DataFrame) -> float:
    """RescueTime-style 0–100: duration-weighted mean of (score + 2) / 4."""
    total = df["dur"].sum()
    if not total:
        return 0.0
    return float((df["dur"] * (df["score"] + 2)).sum() / (4 * total) * 100)


def totals(df: pd.DataFrame) -> dict[str, float]:
    return {
        "total": float(df["dur"].sum()),
        "laptop": float(df.loc[df["device"] == "laptop", "dur"].sum()),
        "phone": float(df.loc[df["device"] == "phone", "dur"].sum()),
        "productive": float(df.loc[df["score"] > 0, "dur"].sum()),
        "neutral": float(df.loc[df["score"] == 0, "dur"].sum()),
        "distracting": float(df.loc[df["score"] < 0, "dur"].sum()),
        "score": productivity_score(df),
    }


def top(df: pd.DataFrame, by: str = "label", prev: pd.DataFrame | None = None,
        n: int | None = 15) -> pd.DataFrame:
    """Ranked time per group with share and change vs `prev` (a period of equal length)."""
    if df.empty:
        return pd.DataFrame(columns=[by, "dur", "share", "category", "score", "prev", "change"])
    agg = {"dur": ("dur", "sum")}
    if by != "category":
        agg |= {"category": ("category", lambda s: s.mode().iat[0]),
                "score": ("score", lambda s: int(round(s.mean())))}
    else:
        agg |= {"score": ("score", "first")}
    g = df.groupby(by).agg(**agg).sort_values("dur", ascending=False).reset_index()
    if by == "category":
        g["category"] = g[by]
    g["share"] = g["dur"] / g["dur"].sum()
    if prev is not None and not prev.empty:
        p = prev.groupby(by)["dur"].sum()
        g["prev"] = g[by].map(p).fillna(0.0)
    else:
        g["prev"] = 0.0
    g["change"] = [(d - p) / p if p > 60 else None for d, p in zip(g["dur"], g["prev"])]
    return g.head(n) if n else g


def daily(df: pd.DataFrame) -> pd.DataFrame:
    """One row per logical day: totals in hours plus productivity score."""
    if df.empty:
        return pd.DataFrame(columns=["day", "total_h", "laptop_h", "phone_h", "productive_h",
                                     "distracting_h", "score"])
    rows = []
    for day, g in df.groupby("day"):
        t = totals(g)
        rows.append({"day": day, "total_h": t["total"] / 3600, "laptop_h": t["laptop"] / 3600,
                     "phone_h": t["phone"] / 3600, "productive_h": t["productive"] / 3600,
                     "distracting_h": t["distracting"] / 3600, "score": t["score"]})
    out = pd.DataFrame(rows)
    out["day"] = pd.to_datetime(out["day"])
    return out.sort_values("day").reset_index(drop=True)
