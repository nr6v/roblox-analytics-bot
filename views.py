"""Draws the reports (reports.py) as Discord embeds."""
import datetime

import discord

import reports
from game import BLOCKERS, MONEY
from reports import STEP_NAMES
from saved import BLANK

YELLOW = 0xF5C518
GREEN = 0x57F287
RED = 0xED4245
BLUE = 0x5865F2
TEST_NOTE = "🧪 Test data only: your team's accounts and Studio playtests. Real players replace it once you have some."
ID_WIDTH = min(14, max(len(name) for name in ["Joined", *reports.STEP_IDS]))  # the tables' first column

REASONS = {
    "start": "left before the first step",
    "afk": "mostly idling, not really playing",
    "money": f"saving up {MONEY} for the next step took too long",
    **{blocker: words for blocker, (_, words) in BLOCKERS.items()},
}


# --- formatting --------------------------------------------------------------------------------------------------------

def duration(seconds):
    if seconds is None:
        return "-"
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    if hours < 48:
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h" if hours else f"{days}d"


def big(value):
    value = float(value or 0)
    for size, suffix in ((1e15, "Qa"), (1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if value >= size:
            return f"{value / size:.4g}{suffix}"
    return f"{value:.0f}"


def pct(fraction):
    return "-" if fraction is None else f"{100 * fraction:.0f}%"


def bar(fraction, width=10):
    full = round((fraction or 0) * width)
    return "█" * full + "░" * (width - full)


def ago(unix):
    return f"<t:{int(unix)}:R>" if unix else "-"  # Discord shows it as "9 minutes ago"


def plural(count, word):
    return f"{count} {word}" + ("" if count == 1 else "s")


def clip(text, limit=1024):
    """Discord refuses a field over 1024 characters."""
    return text if len(text) <= limit else text[:limit - 1] + "…"


def table(lines, limit=3500):
    """Lines in a code block, cut to fit in an embed when a game has a lot of steps."""
    kept, size = [], 0
    for line in lines:
        size += len(line) + 1
        if size > limit:
            kept.append(f"… and {len(lines) - len(kept)} more")
            break
        kept.append(line)
    return "```\n" + "\n".join(kept) + "\n```"


def step_id(step):
    return f"{step[:ID_WIDTH]:<{ID_WIDTH}}"


def step_name(step):
    return "the game" if step == "Joined" else STEP_NAMES[step]


def counts(pairs):
    return clip(" · ".join(f"{name} ×{count}" for name, count in pairs))


def finish(embed, test, note=None):
    text = " · ".join(part for part in (note, TEST_NOTE if test else None) if part)
    if text:
        embed.set_footer(text=text)
    embed.timestamp = datetime.datetime.now(datetime.timezone.utc)
    return embed


# --- one embed per command ---------------------------------------------------------------------------------------------

def funnel_embed(data, days, everyone, test, fell_back=False):
    who = "player" if everyone else "new player"
    when = f" who joined in the last {plural(days, 'day')}" if days else ""
    embed = discord.Embed(title="📉 Player funnel", color=YELLOW)
    if not data["count"]:
        embed.description = f"No {who}s{when} yet." + ("" if everyone else "\nTry `/funnel who:Everyone`.")
        return finish(embed, test)
    lines = []
    steps = data["steps"]
    for index, (step, reached) in enumerate(steps):
        before = steps[index - 1][1] if index else None
        lost = f"-{100 * (before - reached) / before:.0f}%" if before and reached < before else ""
        part = reached / data["count"]
        lines.append(f"{step_id(step)} {bar(part)} {pct(part):>4} {reached:>4} {lost:>5}".rstrip())
    embed.description = (("No new players yet, so this counts everyone (older saves too).\n" if fell_back else "")
                         + f"**{plural(data['count'], who)}**{when}: how far they got.\n" + table(lines))
    worst = reports.biggest_loss(steps)
    if worst:
        before, step, lost = worst
        embed.add_field(name="🚨 Biggest drop", inline=False,
                        value=f"**{pct(lost)}** of the players who reached **{step_name(before)}** never got to "
                              f"**{step_name(step)}**.")
    return finish(embed, test, "Last column: lost since the step before")


def times_embed(rows, test):
    embed = discord.Embed(title="⏱️ Time to reach each step", color=BLUE)
    if not rows:
        embed.description = "Nobody has reached a step yet."
        return finish(embed, test)
    lines = [f"{step_id('Step')} {'Median':>7}  {'Usual':<15} Days"]
    for row in rows:
        usual = f"{duration(row['low'])}–{duration(row['high'])}" if row["low"] is not None else ""
        days = f"{row['days']:.1f}" if row["days"] is not None else ""
        lines.append(f"{step_id(row['step'])} {duration(row['median']):>7}  {usual:<15} {days:>4}".rstrip())
    embed.description = "How much **play time** players had when they got there.\n" + table(lines)
    return finish(embed, test, "Usual = the middle half of players. Days = days after their first join (new players)")


def dropoff_embed(rows, quiet_days, test):
    embed = discord.Embed(title="🚪 Where players stopped", color=RED)
    if not rows:
        embed.description = f"Nobody has been away for {plural(quiet_days, 'day')} yet."
        return finish(embed, test)
    total = sum(row["players"] for row in rows)
    embed.description = (f"**{plural(total, 'player')}** away for **{quiet_days}+ days**. "
                         "Here's where they stopped, and what they still needed when they last left.")
    for index, row in enumerate(rows):
        lines = [f"⏱️ Played **{duration(row['played'])}**"
                 + (f" · 💤 {pct(row['afk'])} mostly AFK" if row["afk"] else "")]
        if row["checkpoint"]:
            lines.append(f"📘 Most left at **{row['checkpoint']}**")
        if row["money"] is not None:
            lines.append(f"💰 Had **{pct(row['money'])}** of the {MONEY} for the next step")
        for blocker, part in row["blockers"]:
            emoji, words = BLOCKERS[blocker]
            lines.append(f"{emoji} {pct(part)}: {words}")
        if row["reason"]:
            lines.append(f"➡️ Likely: **{REASONS[row['reason']]}**")
        name, value = f"{row['level']} · {plural(row['players'], 'player')}", clip("\n".join(lines))
        if index == 24 or len(embed) + len(name) + len(value) > 5500:  # Discord's limits: 25 fields, 6000 characters
            embed.add_field(name=f"… and {len(rows) - index} more steps", value="They didn't fit here.", inline=False)
            break
        embed.add_field(name=name, value=value, inline=False)
    return finish(embed, test)


def player_embed(player):
    embed = discord.Embed(title=f"🎮 {player.name}", url=f"https://www.roblox.com/users/{player.user_id}/profile",
                          color=GREEN if player.furthest >= 0 else BLUE)
    tags = (["🆕 New player"] if player.new else []) + (["🧪 Team account / Studio test"] if player.test else [])
    embed.description = " · ".join(tags) or None
    afk = player.afk_share
    usual = reports.median([length for _, length in player.sessions_ended])
    embed.add_field(name="📍 Now at", value=f"**{reports.level_name(player.furthest)}**")
    embed.add_field(name="⏱️ Play time", value=duration(player.play_seconds)
                    + (f"\n{pct(1 - afk)} active" if afk is not None else ""))
    embed.add_field(name="🔁 Sessions", value=str(len(player.sessions))
                    + (f"\nusually {duration(usual)}" if usual is not None else ""))
    embed.add_field(name="📅 First seen", value=ago(player.first_seen))
    embed.add_field(name="👀 Last seen", value=ago(player.last_seen))
    embed.add_field(name="💎 Robux spent", value="-" if player.robux is None else f"{int(player.robux):,}")
    lines = []
    for step in reports.STEP_IDS:
        if step in player.steps:
            at, play = player.steps[step]
            day = f"  day {int((at - player.first_seen) // reports.DAY) + 1}" if player.new else ""
            lines.append(f"{step_id(step)} {duration(play):>7} played{day}")
    if lines:
        embed.add_field(name="🏁 Progress", value=table(lines[-20:], 900), inline=False)
    leave = player.last_leave
    if leave:
        parts = []
        if leave.get("checkpoint"):
            parts.append(f"📘 At {str(leave['checkpoint'])[:50]}")
        cost = reports.number(leave.get("nextCost"))
        if cost > 0:
            have = reports.number(leave.get("money"))
            parts.append(f"💰 {big(have)} / {big(cost)} {MONEY} for the next step ({pct(min(1, have / cost))})")
        for blocker in reports.blockers_of(leave):
            emoji, words = BLOCKERS[blocker]
            parts.append(f"{emoji} Stopped by {words}")
        embed.add_field(name="🚪 When they last left", value=clip("\n".join(parts)) or "Nothing was blocking them",
                        inline=False)
    return finish(embed, False)


def daily_embed(data, test):
    embed = discord.Embed(title="📊 Daily report", description="The last 24 hours.", color=YELLOW)
    embed.add_field(name="👥 Players", value=str(data["players"]))
    embed.add_field(name="🆕 New", value=str(data["new"]))
    embed.add_field(name="🔁 Came back next day",
                    value=f"{data['came_back']}/{data['yesterday']} ({pct(data['came_back'] / data['yesterday'])})"
                    if data["yesterday"] else "-")
    embed.add_field(name="⏱️ Typical session", value=duration(data["session"]))
    embed.add_field(name="💤 Time AFK", value=pct(data["afk"]))
    embed.add_field(name=BLANK, value=BLANK)
    if data["new"]:
        embed.add_field(name="📘 New players", inline=False,
                        value=" · ".join(f"{pct(part)} reached {name}" for name, part in data["new_reached"]))
    if data["reached"]:
        embed.add_field(name="🏁 Reached today", value=counts(data["reached"]), inline=False)
    if data["gone"]:
        embed.add_field(name=f"🚪 Went quiet ({reports.QUIET_DAYS} days away)", value=counts(data["gone"]), inline=False)
    return finish(embed, test)


def change(now, before):
    if not before:
        return ""
    diff = (now - before) / before
    return f" ({'▲' if diff >= 0 else '▼'} {abs(100 * diff):.0f}% vs last week)"


def weekly_embed(week, test):
    """The weekly report; the chart is attached as weekly.png."""
    first, last = week["days"][0][0], week["days"][-1][0]
    embed = discord.Embed(title="📅 Weekly report", description=f"{first:%a %d %b} to {last:%a %d %b}", color=YELLOW)
    embed.add_field(name="👥 Players", value=f"**{week['players']}**{change(week['players'], week['players_before'])}")
    embed.add_field(name="🆕 New", value=str(week["new"]))
    embed.add_field(name="🔁 Came back next day",
                    value=f"{pct(week['came_back'])} of {week['came_back_of']}" if week["came_back_of"] else "-")
    embed.add_field(name="⏱️ Typical session", value=duration(week["session"]))
    embed.add_field(name="💤 Time AFK", value=pct(week["afk"]))
    embed.add_field(name=BLANK, value=BLANK)
    if week["biggest_loss"]:
        before, step, lost = week["biggest_loss"]
        embed.add_field(name="🚨 Biggest drop (new players)", inline=False,
                        value=f"**{pct(lost)}** of those who reached **{step_name(before)}** never got to "
                              f"**{step_name(step)}**")
    if week["top_reason"]:
        reason, count = week["top_reason"]
        embed.add_field(name="➡️ Most common reason players stopped", inline=False,
                        value=f"**{REASONS[reason]}** ({plural(count, 'player')}, see `/dropoff`)")
    if week["reached"]:
        embed.add_field(name="🏁 Reached this week", value=counts(week["reached"]), inline=False)
    embed.set_image(url="attachment://weekly.png")
    return finish(embed, test)
