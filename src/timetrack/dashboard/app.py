"""Streamlit dashboard. Launch with `timetrack dashboard` (add --demo for demo data)."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from timetrack import config as cfgmod
from timetrack import db
from timetrack.categories import (
    Categorizer,
    add_rule,
    recategorize,
    uncategorized_items,
)
from timetrack.dashboard import bits
from timetrack.dashboard import later as later_tab
from timetrack.insights import data
from timetrack.insights.engine import WEEKDAYS, analyze, short_form, worst_window
from timetrack.insights.metrics import fmt_dur
from timetrack.theme import DARK as T
from timetrack.theme import SCORE_NAMES, plotly_layout, score_color

DEMO = "--demo" in sys.argv
HERE = Path(__file__).parent
st.set_page_config(page_title="still", page_icon=str(HERE / "static" / "still.png"), layout="wide")
st.markdown(f"<style>{(HERE / 'style.css').read_text()}</style>", unsafe_allow_html=True)


def conn():
    return db.connect(cfgmod.db_path(DEMO))


def chart(fig: go.Figure, height: int = 320, **layout) -> None:
    fig.update_layout(**plotly_layout(T, height=height, **layout))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


@st.cache_data(ttl=60, show_spinner="Crunching…")
def run_analysis(first: date, last: date, demo: bool, history: int):
    return analyze(conn(), first, last, history_days=history)


# ------------------------------------------------------------------ filters (one row, above everything)
today = data.today()
c1, c2, c3 = st.columns([2, 4, 3])
with c1:
    st.markdown("<div class='tt-head'>&#10095; <b>still</b>" + ("<span class='demo'>demo</span>" if DEMO else "")
                + "</div>", unsafe_allow_html=True)
with c2:
    preset = st.segmented_control("Range", ["Today", "Yesterday", "7 days", "30 days", "90 days", "Custom"],
                                  default="7 days", label_visibility="collapsed")
with c3:
    custom = st.date_input("Custom range", (today - timedelta(days=6), today), label_visibility="collapsed",
                           disabled=preset != "Custom")
spans = {"Today": (today, today), "Yesterday": (today - timedelta(days=1),) * 2,
         "7 days": (today - timedelta(days=6), today), "30 days": (today - timedelta(days=29), today),
         "90 days": (today - timedelta(days=89), today)}
if preset == "Custom" and isinstance(custom, tuple) and len(custom) == 2:
    first, last = custom
else:
    first, last = spans.get(preset or "7 days", spans["7 days"])
n_days = (last - first).days + 1
a = run_analysis(first, last, DEMO, max(60, n_days))
df = a.df

if df.empty:
    st.info("No data in this range yet. Is the collector running? (`timetrack status`). "
            "For a tour, run `timetrack demo` and open `timetrack dashboard --demo`.")
    st.markdown("#### Later")
    later_tab.render(st, conn())
    st.stop()

tabs = st.tabs(["Overview", "Timeline", "Trends", "Heatmap", "Focus", "Insights", "Goals", "Fix categories",
                "Later"])

# ------------------------------------------------------------------ overview
with tabs[0]:
    c = a.compare
    dw = a.blocks_daily["hours"].mean() * 3600 if not a.blocks_daily.empty else 0
    pk = a.pickups["pickups"].mean() if not a.pickups.empty else 0
    cols = st.columns(7)

    def delta(key, inverse=False):
        ch = c[key]["change"]
        return None if ch is None else f"{ch:+.0%}"

    cols[0].metric("Screen time / day", fmt_dur(c["total"]["cur"]), delta("total"), delta_color="inverse")
    cols[1].metric("Productive / day", fmt_dur(c["productive"]["cur"]), delta("productive"))
    cols[2].metric("Distracting / day", fmt_dur(c["distracting"]["cur"]), delta("distracting"), delta_color="inverse")
    cols[3].metric("Productivity score", f"{c['score']['cur']:.0f}",
                   f"{c['score']['cur'] - c['score']['prev']:+.0f}" if c["score"]["prev"] else None)
    cols[4].metric("Deep work / day", fmt_dur(dw))
    cols[5].metric("Phone pickups / day", f"{pk:.0f}", delta_color="inverse")
    sf_now = short_form(df)["dur"].sum() / n_days
    sf_prev = short_form(a.prev)["dur"].sum() / n_days
    cols[6].metric("Shorts & Reels / day", fmt_dur(sf_now),
                   f"{(sf_now - sf_prev) / sf_prev:+.0%}" if sf_prev > 60 else None, delta_color="inverse")
    st.caption(f"{first:%a %d %b} – {last:%a %d %b} · deltas vs the previous {n_days} day(s)")

    left, right = st.columns([3, 2])
    with left:
        st.markdown("#### Top time sinks")
        top = a.top.head(15)
        st.markdown("<div class='tt-rows'>" + bits.rows([
            bits.Row(label=r.label, tag=r.category, value=fmt_dur(r.dur), frac=r.dur / top["dur"].max(),
                     color=score_color(r.score, r.category),
                     hint="new" if r.change is None or r.change != r.change else f"{r.change:+.0%} vs prev")
            for r in top.itertuples()]) + "</div>", unsafe_allow_html=True)
    with right:
        st.markdown("#### By category")
        cats = a.top_categories
        st.markdown("<div class='tt-rows'>" + bits.rows([
            bits.Row(label=r.category, value=fmt_dur(r.dur), frac=r.dur / cats["dur"].max(),
                     color=score_color(r.score, r.category)) for r in cats.itertuples()]) + "</div>",
                    unsafe_allow_html=True)
        legend = " ".join(f"<span style='color:{T['score'][k]}'>■</span> {v}" for k, v in SCORE_NAMES.items())
        st.markdown(f"<div class='tt-legend'>{legend}</div>", unsafe_allow_html=True)

    tr = a.trend[a.trend["day"].dt.date >= first]
    fig = go.Figure()
    fig.add_bar(x=tr["day"], y=tr["laptop_h"], name="Laptop", marker=dict(color=T["laptop"]),
                hovertemplate="Laptop %{y:.1f} h<extra></extra>")
    fig.add_bar(x=tr["day"], y=tr["phone_h"], name="Phone", marker=dict(color=T["phone"]),
                hovertemplate="Phone %{y:.1f} h<extra></extra>")
    chart(fig, 280, barmode="stack", title="Laptop vs phone", yaxis_title="hours", hovermode="x unified")

    sf = short_form(df)
    if not sf.empty:
        days = pd.date_range(first, last, freq="D")
        per = sf.assign(day=pd.to_datetime(sf["day"])).groupby(["day", "device"])["dur"].sum().unstack(fill_value=0)
        per = per.reindex(days, fill_value=0)
        fig = go.Figure()
        for dev, color in (("laptop", T["laptop"]), ("phone", T["phone"])):
            if dev in per:
                fig.add_bar(x=per.index, y=per[dev] / 60, name=dev.capitalize(),
                            marker=dict(color=color),
                            hovertemplate=f"{dev}: %{{y:.0f}} min<extra></extra>")
        sf_goal = next((g["target"] for g in a.goals if "short_form" in str(g.get("name", "")).lower()
                        or "short-form" in g["name"].lower()), None)
        if sf_goal:
            fig.add_hline(y=sf_goal, line=dict(color=T["muted"], width=1),
                          annotation_text=f"limit {sf_goal:g} min", annotation_font_color=T["muted"])
        chart(fig, 260, barmode="stack", title="Shorts & Reels per day (goal: stop)", yaxis_title="minutes",
              hovermode="x unified")

# ------------------------------------------------------------------ timeline
with tabs[1]:
    day = st.date_input("Day", last, min_value=first, max_value=last, key="tl_day")
    tl = data.load(conn(), *data.day_bounds(day), include_afk=True)
    ev = data.load_phone_events(conn(), *data.day_bounds(day), kind="unlock")
    if tl.empty:
        st.info("Nothing recorded that day.")
    else:
        fig = go.Figure()
        groups = [("AFK / locked", tl[tl["afk"]], T["axis"])] + [
            (SCORE_NAMES[s], tl[(~tl["afk"]) & (tl["score"] == s) & (tl["category"] != "Uncategorized")],
             T["score"][s]) for s in (2, 1, 0, -1, -2)] + [
            ("Uncategorized", tl[(~tl["afk"]) & (tl["category"] == "Uncategorized")], T["uncat"])]
        for name, g, color in groups:
            if g.empty:
                continue
            fig.add_bar(
                base=g["start"], x=(g["end"] - g["start"]).dt.total_seconds() * 1000,
                y=g["device"].str.capitalize(), orientation="h", name=name, marker=dict(color=color, line_width=0),
                customdata=list(zip(g["label"], g["page"].str.slice(0, 80), [fmt_dur(d) for d in g["dur"]],
                                    g["category"], g["start"].dt.strftime("%H:%M"))),
                hovertemplate="<b>%{customdata[0]}</b> · %{customdata[3]}<br>%{customdata[1]}<br>"
                              "%{customdata[4]} for %{customdata[2]}<extra></extra>")
        if not ev.empty:
            fig.add_scatter(x=ev["time"], y=["Unlocks"] * len(ev), mode="markers", name="Phone unlock",
                            marker=dict(symbol="line-ns-open", size=14, color=T["phone"], line_width=2),
                            hovertemplate="unlock %{x|%H:%M}<extra></extra>")
        s, e = data.day_bounds(day)
        chart(fig, 300, barmode="overlay", title=f"{day:%A %d %b}  (day runs {s:%H:%M}–{e:%H:%M})",
              xaxis=dict(type="date", range=[s, e], gridcolor=T["grid"], tickformat="%H:%M",
                         tickfont=dict(color=T["muted"])),
              yaxis=dict(categoryorder="array", categoryarray=["Unlocks", "Phone", "Laptop"],
                         tickfont=dict(color=T["ink2"])))
        st.caption("Zoom by dragging across the chart; double-click to reset.")
        show = tl[~tl["afk"]].assign(
            time=tl["start"].dt.strftime("%H:%M:%S"), duration=tl["dur"].map(fmt_dur))
        st.dataframe(show[["time", "duration", "device", "label", "page", "category", "detail"]],
                     width="stretch", hide_index=True, height=320)

# ------------------------------------------------------------------ trends
with tabs[2]:
    gran = st.segmented_control("Granularity", ["Daily", "Weekly", "Monthly"], default="Daily", key="gran")
    tr = a.trend.copy()
    st.caption(f"Showing {tr['day'].min():%d %b} – {tr['day'].max():%d %b}. Lines are 7-day rolling averages; "
               "faint marks are single days.")
    if gran in ("Weekly", "Monthly"):
        rule = "W-MON" if gran == "Weekly" else "MS"
        tr = tr.set_index("day").resample(rule, label="left", closed="left").mean().reset_index()

    def trend_fig(cols_colors, title, ytitle):
        fig = go.Figure()
        for col, name, color in cols_colors:
            if gran == "Daily":
                fig.add_scatter(x=tr["day"], y=tr[col], mode="markers", name=f"{name} (day)", showlegend=False,
                                marker=dict(color=color, size=8, opacity=0.35),
                                hovertemplate=f"{name}: %{{y:.1f}}<extra></extra>")
                fig.add_scatter(x=tr["day"], y=tr[f"{col}_7d"], mode="lines", name=name,
                                line=dict(color=color, width=2), hovertemplate=f"{name} 7d avg: %{{y:.1f}}<extra></extra>")
            else:
                fig.add_scatter(x=tr["day"], y=tr[col], mode="lines+markers", name=name,
                                line=dict(color=color, width=2), marker=dict(size=8),
                                hovertemplate=f"{name}: %{{y:.1f}} /day<extra></extra>")
        chart(fig, 300, title=title, yaxis_title=ytitle, hovermode="x unified")

    trend_fig([("total_h", "Total", T["ink2"])], "Total screen time", "hours / day")
    trend_fig([("productive_h", "Productive", T["score"][2]), ("distracting_h", "Distracting", T["score"][-2])],
              "Productive vs distracting", "hours / day")
    trend_fig([("score", "Score", T["score"][2])], "Productivity score (0–100)", "score")

    st.markdown("#### This period vs the previous one (per day)")
    rows = []
    for k, label in [("total", "Screen time"), ("laptop", "Laptop"), ("phone", "Phone"),
                     ("productive", "Productive"), ("distracting", "Distracting")]:
        v = a.compare[k]
        rows.append({"metric": label, "now": fmt_dur(v["cur"]), "before": fmt_dur(v["prev"]),
                     "change": "–" if v["change"] is None else f"{v['change']:+.0%}"})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="content")

# ------------------------------------------------------------------ heatmap
with tabs[3]:
    which = st.segmented_control("Show", ["Distracting", "Productive", "All"], default="Distracting", key="hm")
    from timetrack.insights.engine import heatmap
    grid = a.heat if which == "Distracting" else heatmap(df, (which or "Distracting").lower())
    scale = T["heat"] if which == "Distracting" else T["heat_mono"]
    hours = [f"{(h % 12) or 12}{'a' if h < 12 else 'p'}" for h in range(24)]
    fig = go.Figure(go.Heatmap(
        z=grid.values, x=hours, y=WEEKDAYS, colorscale=scale, xgap=2, ygap=2,
        colorbar=dict(title=dict(text="min/day", font=dict(color=T["ink2"])), tickfont=dict(color=T["muted"])),
        hovertemplate="%{y} %{x}: %{z:.0f} min/day<extra></extra>"))
    chart(fig, 340, title=f"{which} minutes by hour and weekday (average per day)",
          yaxis=dict(autorange="reversed", tickfont=dict(color=T["ink2"])))
    if which == "Distracting":
        h, per_day, wdays = worst_window(grid)
        if per_day > 0:
            st.markdown(f"**Slip window:** {hours[h]}–{hours[(h + 2) % 24]}, "
                        f"{', '.join(wdays) or 'most days'} · {per_day:.0f} min/day")
    with st.expander("Table view"):
        st.dataframe(grid.round(0).astype(int).set_axis(hours, axis=1), width="stretch")

# ------------------------------------------------------------------ focus
with tabs[4]:
    bd = a.blocks_daily
    cols = st.columns(4)
    cols[0].metric("Deep-work blocks", int(bd["blocks"].sum()))
    cols[1].metric("Deep work / day", fmt_dur(bd["hours"].mean() * 3600))
    cols[2].metric("Longest block", fmt_dur(a.blocks["minutes"].max() * 60) if not a.blocks.empty else "–")
    sw = a.switching
    cols[3].metric("Switches / active hour",
                   f"{sw['switches'].sum() / sw['active_h'].sum():.0f}" if not sw.empty and sw["active_h"].sum() else "–")
    fig = go.Figure(go.Bar(x=pd.to_datetime(bd["day"]), y=bd["hours"], marker=dict(color=T["score"][2]),
                           customdata=bd["blocks"], hovertemplate="%{x|%a %d}: %{y:.1f} h in %{customdata} blocks<extra></extra>"))
    goal_h = next((g["target"] / 60 for g in a.goals if g["metric"] == "deep_work"), None)
    if goal_h:
        fig.add_hline(y=goal_h, line=dict(color=T["muted"], width=1),
                      annotation_text=f"goal {goal_h:g} h", annotation_font_color=T["muted"])
    chart(fig, 280, title="Deep work per day (≥25 min uninterrupted productive)", yaxis_title="hours")
    if not sw.empty:
        fig = go.Figure(go.Scatter(x=pd.to_datetime(sw["day"]), y=sw["per_hour"], mode="lines+markers",
                                   line=dict(color=T["laptop"], width=2), marker=dict(size=8),
                                   hovertemplate="%{x|%a %d}: %{y:.0f} switches/h<extra></extra>"))
        chart(fig, 240, title="Context switches per active hour (laptop)", yaxis_title="switches / h")
    if not a.projects.empty:
        pj = a.projects.head(10)
        st.markdown("#### Projects (from editor & terminal titles)")
        st.markdown("<div class='tt-rows'>" + bits.rows([
            bits.Row(label=r.project, value=fmt_dur(r.dur), frac=r.dur / pj["dur"].max(), color=T["score"][2])
            for r in pj.itertuples()]) + "</div>", unsafe_allow_html=True)
    if not a.blocks.empty:
        b = a.blocks.sort_values("start", ascending=False).assign(
            when=lambda x: x["start"].dt.strftime("%a %d %b %H:%M"), length=lambda x: x["minutes"].map(lambda m: fmt_dur(m * 60)))
        st.dataframe(b[["when", "length", "main"]].rename(columns={"main": "mostly in"}),
                     hide_index=True, width="stretch", height=260)

# ------------------------------------------------------------------ insights
with tabs[5]:
    icon = {"win": "✔ Win", "warn": "▲ Watch", "info": "● Note"}
    color = {"win": T["good"], "warn": T["bad"], "info": T["laptop"]}
    left, right = st.columns([3, 2])
    with left:
        for card in a.cards:
            st.markdown(f"<div class='tt-card'><div class='tt-tag' style='color:{color[card.kind]}'>"
                        f"{icon[card.kind]}</div><b>{card.title}</b><br><span>{card.text}</span></div>",
                        unsafe_allow_html=True)
    with right:
        st.markdown("#### Try this")
        for i, s in enumerate(a.suggestions, 1):
            st.markdown(f"{i}. {s}")
        if cfgmod.config().get("ollama", {}).get("enabled") or st.toggle("Local LLM summary (Ollama)"):
            if st.button("Write my weekly review"):
                from timetrack.insights.llm import summarize
                with st.spinner("Asking the local model…"):
                    st.markdown(summarize(a))
        if not a.doom.empty:
            st.markdown("#### Doomscroll sessions")
            d = a.doom.sort_values("minutes", ascending=False).assign(
                when=lambda x: x["start"].dt.strftime("%a %H:%M"), length=lambda x: x["minutes"].map(lambda m: fmt_dur(m * 60)))
            st.dataframe(d[["when", "length", "main", "device"]], hide_index=True, width="stretch")
        if not a.triggers.empty:
            st.markdown("#### What comes right before distraction")
            t = a.triggers.head(6).assign(share=lambda x: x["share"].map("{:.0%}".format))
            st.dataframe(t, hide_index=True, width="stretch")
        if len(a.first_apps):
            st.markdown("#### First app after unlock")
            fa = a.first_apps.head(8)
            st.markdown("<div class='tt-rows'>" + bits.rows([
                bits.Row(label=str(name), value=f"{n} unlocks", frac=n / fa.max(), color=T["phone"])
                for name, n in fa.items()]) + "</div>", unsafe_allow_html=True)
        if not a.notifs.empty:
            st.markdown("#### Most interrupting apps (phone notifications)")
            nt = a.notifs.head(8).assign(per_day=lambda x: x["per_day"].round(0).astype(int))
            st.dataframe(nt.rename(columns={"per_day": "per day"}), hide_index=True, width="stretch")
        if not a.night.empty:
            st.markdown("#### Late nights")
            n = a.night.assign(distracting=a.night["distracting_min"].map(lambda m: fmt_dur(m * 60)),
                               total=a.night["minutes"].map(lambda m: fmt_dur(m * 60)))
            st.dataframe(n[["day", "total", "distracting", "top"]], hide_index=True, width="stretch")

# ------------------------------------------------------------------ goals
with tabs[6]:
    st.caption(f"Edit goals in {cfgmod.CONFIG_DIR}/config.yaml (`timetrack config init` creates it).")
    for g in a.goals:
        unit_fmt = (lambda v: f"{v:.0f}") if g["unit"] == "count" else (lambda v: fmt_dur(v * 60))
        with st.container(border=True):
            c1, c2 = st.columns([2, 3])
            with c1:
                ok = g["met"][-1] if g["met"] else False
                st.markdown(f"**{g['name']}**  \n{'✔ on track today' if ok else '▲ off track today'} · "
                            f"today {unit_fmt(g['today'])} / {unit_fmt(g['target'])}")
                frac = min(1.0, g["today"] / g["target"]) if g["target"] else 0
                st.progress(frac)
                st.markdown(f"Streak **{g['streak']}** days · best {g['best']} · "
                            f"met {sum(g['met'])}/{len(g['met'])} days ({g['hit_rate']:.0%})")
            with c2:
                fig = go.Figure(go.Bar(
                    x=pd.to_datetime(g["days"]), y=g["values"],
                    marker=dict(color=[T["score"][2] if m else T["score"][-2] for m in g["met"]]),
                    customdata=["met" if m else "missed" for m in g["met"]],
                    hovertemplate="%{x|%a %d}: %{y:.0f} (%{customdata})<extra></extra>"))
                fig.add_hline(y=g["target"], line=dict(color=T["muted"], width=1))
                chart(fig, 170, margin=dict(l=10, r=10, t=10, b=10),
                      yaxis_title="count" if g["unit"] == "count" else "min")

# ------------------------------------------------------------------ fix categories
with tabs[7]:
    st.markdown("Biggest **uncategorized** items in this range. Pick a category and add the rule; it's appended "
                f"to `{cfgmod.CONFIG_DIR}/categories.yaml` and applied to all past data.")
    items = uncategorized_items(df[df["category"] == "Uncategorized"], 20)
    names = [c.name for c in Categorizer().categories]
    if not items:
        st.success("Nothing uncategorized in this range. 🎉")
    for i, it in enumerate(items):
        with st.container(border=True):
            c1, c2, c3, c4 = st.columns([3, 2, 3, 1])
            c1.markdown(f"**{it['label']}** · {it['device']} · {fmt_dur(it['dur'])}  \n"
                        f"<small>{it['example'][:90]}</small>", unsafe_allow_html=True)
            cat = c2.selectbox("Category", names, key=f"cat{i}", label_visibility="collapsed",
                               index=None, placeholder="Category…")
            regex = c3.text_input("Rule", it["regex"], key=f"rx{i}", label_visibility="collapsed",
                                  help=f"regex on `{it['field']}`")
            if c4.button("Add", key=f"add{i}", disabled=cat is None):
                add_rule(cat, it["field"], regex)
                changed = recategorize(conn(), Categorizer())
                st.cache_data.clear()
                st.toast(f"Added to {cat}; {sum(changed.values())} sessions recategorized")
                st.rerun()

# ------------------------------------------------------------------ later
with tabs[8]:
    later_tab.render(st, conn())
