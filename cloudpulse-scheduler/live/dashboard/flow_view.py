# "Live flow" tab: an animated queue -> scheduler -> workers -> done diagram, a decision log
# that says WHY each task went where it went, and a per-worker timeline (Gantt chart).
# Data comes from the coordinator's /scheduler/decisions and the gateway's /gateway/decisions
# (see live/dashboard/api.py for the pure payload builders). Shared by both dashboard pages.

from __future__ import annotations

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ASSETS = Path(__file__).resolve().parent / "flow_assets"

# Registered once per process (module import is cached); re-mounting only sends new data, so
# the diagram and its moving dots survive each refresh instead of being rebuilt.
_flow = st.components.v2.component(
    "cloudpulse_live_flow",
    css=(ASSETS / "flow.css").read_text(),
    js=(ASSETS / "flow.js").read_text(),
)

OUTCOME_COLORS = {"completed": "#22a06b", "running": "#3b82f6", "interrupted": "#e5484d", "error": "#e5484d"}


def render_flow(data: dict, key: str) -> None:
    _flow(data=data, key=key)


def render_timeline(rows: list[dict], unit_label: str, now: float | None = None, height_per_worker: int = 56) -> None:
    if not rows:
        st.info("The timeline fills in as soon as work runs.")
        return
    df = pd.DataFrame(rows)
    color_by = st.radio("Colour bars by", ["task type", "outcome"], horizontal=True, key=f"tl-{unit_label}")
    field, scale = ("type", alt.Scale(scheme="tableau10")) if color_by == "task type" else (
        "outcome", alt.Scale(domain=list(OUTCOME_COLORS), range=list(OUTCOME_COLORS.values())))
    base = alt.Chart(df).mark_bar(cornerRadius=2, stroke="white", strokeWidth=0.4).encode(
        x=alt.X("start:Q", title=f"time since the scheduler started ({unit_label})", scale=alt.Scale(zero=False)),
        x2="end:Q",
        y=alt.Y("worker:N", title=None, sort="ascending"),
        color=alt.Color(f"{field}:N", scale=scale, legend=alt.Legend(orient="bottom", title=None)),
        tooltip=["task", "worker", "type", "outcome", "attempt",
                 alt.Tooltip("start:Q", format=".2f"), alt.Tooltip("end:Q", format=".2f")],
    )
    layers = [base]
    if now is not None:
        layers.append(alt.Chart(pd.DataFrame({"now": [now]})).mark_rule(strokeDash=[4, 4], color="#e5484d")
                      .encode(x="now:Q"))
    height = max(140, df["worker"].nunique() * height_per_worker + 60)
    chart = alt.layer(*layers).properties(height=height - 60)
    st.altair_chart(chart, width="stretch", height=height)
