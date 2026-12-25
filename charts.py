"""The weekly chart: one PNG with four panels, drawn for Discord's dark theme.

  Players each day         players who played each of the last 7 days, and how many were new
  How far new players got  this week's new players: the share that reached each step
  Time to reach each step  median play time when players got there
  Where players stopped    players away 7+ days, by the step they stopped at
"""
import io
import math

import matplotlib

matplotlib.use("Agg")  # no screen on a server
import matplotlib.pyplot as plt  # noqa: E402

SURFACE = "#191919"
TEXT = "#efefef"
TEXT_2 = "#9c9c9c"
GRID = "#2e2e2e"
BLUE = "#338ced"
ORANGE = "#e76624"
MAX_LABELS = 25  # a game with more steps than this gets a label on every second (third...) one


def time_text(seconds):
    """In hours, like the axis (minutes under an hour)."""
    seconds = int(seconds or 0)
    if seconds < 3600:
        return f"{seconds // 60}m"
    return f"{seconds / 3600:.0f}h" if seconds >= 36000 else f"{seconds / 3600:.1f}h"


def style(ax, title):
    ax.set_facecolor(SURFACE)
    ax.set_title(title, color=TEXT, fontsize=13, fontweight="bold", loc="left", pad=12)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=TEXT_2, labelsize=9, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def empty(ax, text):
    ax.set_xticks([])
    ax.set_yticks([])
    ax.spines["bottom"].set_visible(False)
    ax.text(0.5, 0.5, text, color=TEXT_2, fontsize=11, ha="center", va="center", transform=ax.transAxes)


def spread(count):
    """The positions to label when there are count steps: all of them, or MAX_LABELS evenly spread ones."""
    return range(0, count, max(1, math.ceil(count / MAX_LABELS)))


def bars(ax, names, values, color):
    """Bars in the order of the steps; the names lean when there are too many to fit side by side."""
    ax.bar(range(len(names)), values, color=color, width=0.7, edgecolor=SURFACE, linewidth=min(1, 20 / len(names)))
    x = spread(len(names))
    names = [names[i] for i in x]
    crowded = sum(len(name) + 1 for name in names) > 75
    ax.set_xticks(x, names, rotation=45 if crowded else 0, ha="right" if crowded else "center")
    ax.tick_params(axis="x", labelsize=7.5)


def players_per_day(ax, days):
    style(ax, "Players each day")
    if not any(count for _, count, _ in days):
        return empty(ax, "Nobody played this week")
    x = list(range(len(days)))
    for values, color, name in (([c for _, c, _ in days], BLUE, "Players"), ([n for _, _, n in days], ORANGE, "New")):
        ax.plot(x, values, color=color, linewidth=2, marker="o", markersize=7, markeredgecolor=SURFACE,
                markeredgewidth=2, zorder=3)
        ax.annotate(f"{name} {values[-1]}", (x[-1], values[-1]), xytext=(10, 0), textcoords="offset points",
                    color=TEXT, fontsize=10, va="center")
    ax.set_xticks(x, [day.strftime("%a %d") for day, _, _ in days])
    ax.set_xlim(-0.3, len(x) - 1 + 1.1)  # room for the end labels
    ax.set_ylim(bottom=0)
    ax.yaxis.get_major_locator().set_params(integer=True)


def new_player_funnel(ax, funnel):
    style(ax, "How far this week's new players got")
    ax.grid(False)
    if not funnel["count"]:
        return empty(ax, "No new players this week")
    steps = [step for step in funnel["steps"] if step[1] > 0]  # the step nobody reached is left off
    steps = [steps[i] for i in spread(len(steps))][::-1]
    shares = [reached / funnel["count"] for _, reached in steps]
    ax.barh(range(len(steps)), shares, color=BLUE, height=0.7, edgecolor=SURFACE, linewidth=1)
    for y, (value, (_, count)) in enumerate(zip(shares, steps)):
        ax.text(value + 0.015, y, f"{100 * value:.0f}%  ({count})", color=TEXT, fontsize=8, va="center")
    ax.set_yticks(range(len(steps)), [name for name, _ in steps])
    ax.set_xlim(0, 1.25)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", labelsize=8)


def time_to_reach(ax, rows):
    style(ax, "Play time to reach each step (median)")
    if not rows:
        return empty(ax, "Nobody has reached a step yet")
    values = [row["median"] / 3600 for row in rows]
    bars(ax, [row["step"] for row in rows], values, BLUE)
    ax.set_ylabel("hours played", color=TEXT_2, fontsize=9)
    every = max(1, len(rows) // 6)
    for x, row in enumerate(rows):  # a few labels are enough: the axis gives the rest
        if x % every == 0 and x + every <= len(rows) or x == len(rows) - 1:
            ax.text(x, values[x], time_text(row["median"]), color=TEXT, fontsize=8, ha="center", va="bottom")


def where_stopped(ax, rows):
    style(ax, "Where players stopped (away 7+ days)")
    if not rows:
        return empty(ax, "Nobody has been away 7+ days yet")
    values = [row["players"] for row in rows]
    bars(ax, [row["step"] or "Start" for row in rows], values, ORANGE)
    for x in sorted(range(len(values)), key=lambda i: -values[i])[:3]:  # label the three biggest only
        ax.text(x, values[x], str(values[x]), color=TEXT, fontsize=9, ha="center", va="bottom")
    ax.set_ylabel("players", color=TEXT_2, fontsize=9)
    ax.yaxis.get_major_locator().set_params(integer=True)


def weekly_png(week, title):
    """The weekly chart as PNG bytes."""
    fig, axes = plt.subplots(2, 2, figsize=(13, 8.5), dpi=110, facecolor=SURFACE)
    fig.suptitle(title, color=TEXT, fontsize=16, fontweight="bold", x=0.02, ha="left")
    players_per_day(axes[0][0], week["days"])
    new_player_funnel(axes[0][1], week["funnel"])
    time_to_reach(axes[1][0], week["times"])
    where_stopped(axes[1][1], week["dropoff"])
    fig.tight_layout(rect=(0, 0, 1, 0.95), h_pad=3, w_pad=3)
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", facecolor=SURFACE)
    plt.close(fig)
    return buffer.getvalue()
