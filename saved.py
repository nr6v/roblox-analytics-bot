"""Saved reports: the daily and weekly reports are written to files instead of being posted, so they don't flood a
channel.

    saved_reports/daily/2026-01-31.md     readable in any text editor
    saved_reports/daily/2026-01-31.json   the same report as a Discord embed, for /saved
    saved_reports/weekly/2026-02-01.md    + .json + .png (the chart)

Nothing here talks to Discord, so it also works without a Discord token.
"""
import datetime
import json
import os
import re

STAMP = re.compile(r"<t:(\d+)(?::[a-zA-Z])?>")  # Discord timestamps, written as plain dates in the .md files
BLANK = "\u200b"  # an invisible character: Discord needs some text in the blank fields that line up an embed


def save(base, kind, day, embed, png=None, timezone=None):
    """Writes one report and returns the .md path. Saving the same day again replaces it."""
    os.makedirs(os.path.join(base, kind), exist_ok=True)
    path = os.path.join(base, kind, day.isoformat())
    with open(path + ".json", "w", encoding="utf-8") as f:
        json.dump(embed, f, ensure_ascii=False, indent=1)
    with open(path + ".md", "w", encoding="utf-8") as f:
        f.write(markdown(embed, timezone, chart=os.path.basename(path) + ".png" if png else None))
    if png:
        with open(path + ".png", "wb") as f:
            f.write(png)
    return path + ".md"


def markdown(embed, timezone=None, chart=None):
    """A Discord embed (as a dict) written as a readable text file."""
    def text(value):
        return STAMP.sub(lambda m: datetime.datetime.fromtimestamp(int(m.group(1)), timezone).strftime("%d %b %H:%M"),
                         str(value or ""))

    lines = ["# " + text(embed.get("title", "Report")), ""]
    if embed.get("description"):
        lines += [text(embed["description"]), ""]
    for field in embed.get("fields", []):
        if field.get("name") != BLANK:
            lines += ["## " + text(field.get("name")), text(field.get("value")), ""]
    if chart:
        lines += [f"![The weekly chart]({chart})", ""]
    footer = (embed.get("footer") or {}).get("text")
    if footer:
        lines += ["_" + text(footer) + "_", ""]
    return "\n".join(lines)


def days(base, kind):
    """The saved days of one kind, newest first, as 'YYYY-MM-DD' strings."""
    path = os.path.join(base, kind)
    if not os.path.isdir(path):
        return []
    return sorted((name[:-5] for name in os.listdir(path) if name.endswith(".json")), reverse=True)


def load(base, kind, day=None):
    """(day, embed dict, png path or None) for one saved report (the newest when day is None), or None."""
    saved = days(base, kind)
    if not saved:
        return None
    day = day or saved[0]
    if day not in saved:  # also guards the path: only names that exist in the folder are opened
        return None
    path = os.path.join(base, kind, day)
    with open(path + ".json", encoding="utf-8") as f:
        embed = json.load(f)
    png = path + ".png"
    return day, embed, png if os.path.exists(png) else None
