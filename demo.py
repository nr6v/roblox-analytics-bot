"""Shows what the bot makes, with made-up players: no game, no Discord and no .env needed.

    python demo.py

It writes demo.db and the daily and weekly reports in demo_reports/. To try the commands in Discord with the same
players, set DB_PATH=demo.db in .env and start the bot. Delete both when you're done.
"""
import datetime
import os
import random
import time

os.environ.update(DB_PATH="demo.db", SAVE_DIR="demo_reports")  # these win over .env

import bot  # noqa: E402
import saved  # noqa: E402
from game import BLOCKERS  # noqa: E402
from reports import DAY, STEP_IDS  # noqa: E402
from storage import Storage  # noqa: E402

PLAYERS = 400
DAYS = 21


def made_up_player(number, now, rng):
    """One player's events: they play a session or more a day until they get bored."""
    user_id = 9_000_000_000_000 + number  # far above any real Roblox id
    at = first = now - rng.random() * DAYS * DAY
    play, reached, events = 0, 0, []
    while at < now:
        length = rng.uniform(5, 70) * 60
        session = f"{number}-{len(events)}"
        base = {"userId": user_id, "session": session}
        events.append({**base, "type": "join", "name": f"Player{number}", "new": True, "firstSeen": first, "time": at,
                       "playSeconds": play})
        end = min(at + length, now)
        while reached < len(STEP_IDS):
            needs = 240 * (reached + 1) ** 2.1 * rng.uniform(0.7, 1.3)  # each step takes longer than the one before
            if play + (end - at) < needs or rng.random() < 0.12:
                break
            step_at = max(at, at + needs - play)
            events.append({**base, "type": "step", "step": STEP_IDS[reached], "time": step_at,
                           "playSeconds": play + step_at - at})
            reached += 1
        play += end - at
        afk = (end - at) * rng.random() ** 3
        cost = 1000 * 4 ** reached
        events.append({**base, "type": "leave", "time": end, "playSeconds": play, "sessionSeconds": end - at,
                       "activeSeconds": end - at - afk, "afkSeconds": afk, "money": cost * rng.random(),
                       "nextCost": cost, "blockers": [b for b in BLOCKERS if rng.random() < 0.05 * reached]})
        if rng.random() < 0.28:
            break
        at = end + rng.uniform(0.2, 1.4) * DAY
    return events


def main():
    if os.path.exists("demo.db"):
        raise SystemExit("demo.db is already there: delete it first to make a new one")
    rng, now = random.Random(7), time.time()
    storage = Storage("demo.db")
    for number in range(1, PLAYERS + 1):
        storage.add_events("demo", made_up_player(number, now, rng))
    today = datetime.datetime.now(bot.TIMEZONE).date()
    embed, png = bot.make_weekly(storage)
    for kind, report, chart in (("daily", bot.make_daily(storage), None), ("weekly", embed, png)):
        print("saved", saved.save("demo_reports", kind, today, report.to_dict(), png=chart, timezone=bot.TIMEZONE))
    print(f"{storage.count_events()} made-up events in demo.db")
    storage.close()


if __name__ == "__main__":
    main()
