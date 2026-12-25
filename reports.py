"""Turns the stored events into players and the numbers the Discord commands show (views.py draws them).

Everything here is plain Python (no Discord), so it can be tested on its own. Events from Roblox Studio (server
"studio") and from your own team's accounts (staff) are test data: the reports leave them out, unless there's nothing
else yet. SETUP.md lists every event and its fields.
"""
import datetime
import statistics
import time
from collections import Counter
from zoneinfo import ZoneInfo

from game import BLOCKERS, START, STEPS

DAY = 86400
QUIET_DAYS = 7  # a player not seen for this long counts as gone
TIMEZONE = ZoneInfo("UTC")  # whose days the reports use (bot.py sets it from .env)

STEP_IDS = [step for step, _ in STEPS]
STEP_NAMES = dict(STEPS)
STEP_INDEX = {step: index for index, step in enumerate(STEP_IDS)}
if len(STEP_NAMES) != len(STEPS):
    raise SystemExit("game.py: two steps in STEPS have the same id")


def local_day(unix):
    return datetime.datetime.fromtimestamp(unix, TIMEZONE).date()


class Player:
    def __init__(self, user_id):
        self.user_id = user_id
        self.name = str(user_id)
        self.new = False  # their save started while the bot was tracking (so their days and times are complete)
        self.test = False  # a team account or a Studio playtest
        self.first_seen = None  # unix
        self.last_seen = None
        self.sessions = set()
        self.steps = {}  # step id -> (unix, play seconds) when they first reached it
        self.furthest = -1  # the furthest step reached, as an index in STEPS (-1: none yet)
        self.play_seconds = 0
        self.active = 0
        self.afk = 0
        self.sessions_ended = []  # (unix, seconds) of each session's end
        self.days = set()  # the days (TIMEZONE) they played
        self.last_leave = None
        self.robux = None  # stays None when the game doesn't send it

    def mark(self, step, at, play):
        if isinstance(step, str) and step in STEP_INDEX and step not in self.steps:
            self.steps[step] = (at, play)
            self.furthest = max(self.furthest, STEP_INDEX[step])

    @property
    def afk_share(self):
        total = self.active + self.afk
        return self.afk / total if total else None


def level_name(index):
    """The name of a Player.furthest index."""
    return START if index < 0 else STEPS[index][1]


def build_players(events):
    """user id -> Player, from every event (test players included, marked .test)."""
    players = {}
    for event in events:
        user_id = event.get("userId")
        at = unix_time(event.get("time"))
        if not isinstance(user_id, int) or not at:
            continue
        player = players.setdefault(user_id, Player(user_id))
        play = number(event.get("playSeconds"))
        kind = event.get("type")
        if event.get("staff") or event.get("server") == "studio":
            player.test = True
        player.first_seen = min(player.first_seen or at, at)
        player.last_seen = max(player.last_seen or at, at)
        player.play_seconds = max(player.play_seconds, play)
        player.days.add(local_day(at))
        if event.get("session"):
            player.sessions.add(str(event["session"]))
        if "robuxSpent" in event:
            player.robux = max(player.robux or 0, number(event["robuxSpent"]))
        if kind == "join":
            if isinstance(event.get("name"), str):
                player.name = event["name"][:50]
            if event.get("new"):
                player.new = True
            if unix_time(event.get("firstSeen")):
                player.first_seen = min(player.first_seen, event["firstSeen"])
            if isinstance(event.get("steps"), dict):  # steps the save had already
                for step, value in event["steps"].items():
                    if isinstance(value, list) and len(value) == 2:
                        player.mark(step, number(value[0]), number(value[1]))
        elif kind == "step":
            player.mark(event.get("step"), at, play)
        elif kind == "leave":
            player.active += number(event.get("activeSeconds"))
            player.afk += number(event.get("afkSeconds"))
            player.sessions_ended.append((at, number(event.get("sessionSeconds"))))
            player.last_leave = event
    return players


def real_or_test(players):
    """The players the reports count: real players only, or the test ones when there are no real ones yet.
    Returns (players, using_test_data)."""
    real = {uid: p for uid, p in players.items() if not p.test}
    if real:
        return real, False
    return players, bool(players)


def number(value):
    """The value when it's a real number, otherwise 0 (one bad event must not break every report)."""
    return value if isinstance(value, (int, float)) and abs(value) < 1e300 else 0


def unix_time(value):
    """The value when it's a possible date (up to the year 2100), otherwise 0."""
    return value if 0 < number(value) < 4102444800 else 0


def median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def share(part, whole):
    return part / whole if whole else None


def blockers_of(leave):
    """The blockers (game.py) a leave event lists."""
    listed = leave.get("blockers")
    return [b for b in listed if isinstance(b, str) and b in BLOCKERS] if isinstance(listed, list) else []


# --- the reports (each returns plain data) -----------------------------------------------------------------------------

def funnel(players, days=None, everyone=False, now=None, since=None):
    """[(step, players who reached it)] for the group; new players only unless everyone. days: first seen in the last
    N days; since: first seen after this time (unix)."""
    if days:
        since = (now or time.time()) - days * DAY
    group = [p for p in players.values() if (everyone or p.new) and p.first_seen >= (since or 0)]
    stopped = Counter(p.furthest for p in group)
    steps, reached = [("Joined", len(group))], len(group)
    for index, step in enumerate(STEP_IDS):
        reached -= stopped[index - 1]  # those who got no further than the step before
        steps.append((step, reached))
        if reached == 0:
            break
    return {"count": len(group), "steps": steps if group else []}


def biggest_loss(steps):
    """The step that lost the biggest share of the players who reached the step before: (from, to, share lost)."""
    worst = None
    for (before, had), (step, reached) in zip(steps, steps[1:]):
        if had >= 3 and 0 < reached < had:  # tiny groups say nothing; a step nobody reached may just be too early
            lost = (had - reached) / had
            if not worst or lost > worst[2]:
                worst = (before, step, lost)
    return worst


def times(players):
    """[{step, players, median, low, high, days}]: play time to reach each step (low/high: the middle half), and days
    since the first join (new players only)."""
    rows = []
    for step in STEP_IDS:
        reached = [p for p in players.values() if step in p.steps]
        if not reached:
            continue
        plays = sorted(p.steps[step][1] for p in reached)
        days = [(p.steps[step][0] - p.first_seen) / DAY for p in reached if p.new]
        rows.append({
            "step": step, "players": len(reached), "median": median(plays),
            "low": plays[len(plays) // 4] if len(plays) >= 4 else None,
            "high": plays[(3 * len(plays)) // 4] if len(plays) >= 4 else None,
            "days": median(days),
        })
    return rows


def gone(players, quiet_days=QUIET_DAYS, now=None):
    now = now or time.time()
    return [p for p in players.values() if p.last_seen < now - quiet_days * DAY]


def dropoff(players, quiet_days=QUIET_DAYS, now=None):
    """Players away quiet_days+, grouped by the furthest step they reached, first step first."""
    groups = {}
    for player in gone(players, quiet_days, now):
        groups.setdefault(player.furthest, []).append(player)
    rows = []
    for index in sorted(groups):
        group = groups[index]
        leaves = [p.last_leave for p in group if p.last_leave]
        saved_up = [min(1, number(e.get("money")) / e["nextCost"]) for e in leaves if number(e.get("nextCost")) > 0]
        blocked = Counter(b for e in leaves for b in set(blockers_of(e)))
        checkpoints = Counter(str(e["checkpoint"])[:50] for e in leaves if e.get("checkpoint"))
        row = {
            "step": STEP_IDS[index] if index >= 0 else None, "level": level_name(index), "players": len(group),
            "played": median([p.play_seconds for p in group]),
            "afk": share(sum(1 for p in group if (p.afk_share or 0) > 0.5), len(group)),
            "money": median(saved_up),
            "blockers": [(b, count / len(leaves)) for b, count in blocked.most_common()],
            "checkpoint": checkpoints.most_common(1)[0][0] if checkpoints else None,
        }
        row["reason"] = likely_reason(row)
        rows.append(row)
    return rows


def likely_reason(row):
    """The most likely thing that stopped a group: a key of BLOCKERS, "start", "afk", "money" (views.py words it), or
    None when nothing stands out."""
    if row["step"] is None:
        return "start"
    if row["blockers"] and row["blockers"][0][1] >= 0.5:
        return row["blockers"][0][0]
    if (row["afk"] or 0) >= 0.5:
        return "afk"
    if row["money"] is not None and row["money"] < 0.5:
        return "money"
    return None


def find_player(players, query):
    query = str(query).strip().lower()
    for player in players.values():
        if str(player.user_id) == query or player.name.lower() == query:
            return player
    matches = [p for p in players.values() if query in p.name.lower()]
    return matches[0] if len(matches) == 1 else None


def daily(players, now=None):
    """The last 24 hours."""
    now = now or time.time()
    since = now - DAY
    new = [p for p in players.values() if p.new and p.first_seen >= since]
    seen = [p for p in players.values() if p.last_seen >= since]
    yesterday = [p for p in players.values() if p.new and since - DAY <= p.first_seen < since]
    reached = Counter(step for p in players.values() for step, (at, _) in p.steps.items() if at >= since)
    newly_gone = Counter(p.furthest for p in gone(players, now=now) if p.last_seen >= since - QUIET_DAYS * DAY)
    return {
        "players": len(seen), "new": len(new),
        "new_reached": [(name, share(sum(p.furthest >= i for p in new), len(new)))
                        for i, (_, name) in enumerate(STEPS[:2])],
        "yesterday": len(yesterday), "came_back": sum(1 for p in yesterday if p.last_seen >= since),
        "session": median([length for p in seen for at, length in p.sessions_ended if at >= since]),
        "afk": median([p.afk_share for p in seen]),
        "reached": [(step, reached[step]) for step in STEP_IDS if reached[step]],
        "gone": [(level_name(index), newly_gone[index]) for index in sorted(newly_gone)],
    }


def week(players, now=None):
    """The last 7 days (TIMEZONE), with the 7 before them to compare."""
    now = now or time.time()
    today = local_day(now)
    days = [today - datetime.timedelta(days=n) for n in range(6, -1, -1)]
    this_week = set(days)
    before = {day - datetime.timedelta(days=7) for day in days}
    played = [p for p in players.values() if p.days & this_week]
    new = [p for p in players.values() if p.new and local_day(p.first_seen) in this_week]
    # came back the day after their first day (today's new players haven't had a next day yet)
    tried = [p for p in new if local_day(p.first_seen) < today]
    came_back = [p for p in tried if local_day(p.first_seen) + datetime.timedelta(days=1) in p.days]
    start = datetime.datetime.combine(days[0], datetime.time(), TIMEZONE).timestamp()
    drop_rows = dropoff(players, now=now)
    reasons = Counter()
    for row in drop_rows:
        if row["reason"]:
            reasons[row["reason"]] += row["players"]
    reached = Counter(step for p in players.values() for step, (at, _) in p.steps.items() if at >= start)
    funnel_data = funnel(players, since=start)
    return {
        "days": [(day, sum(1 for p in played if day in p.days),
                  sum(1 for p in new if local_day(p.first_seen) == day)) for day in days],
        "players": len(played),
        "players_before": sum(1 for p in players.values() if p.days & before),
        "new": len(new),
        "came_back": share(len(came_back), len(tried)), "came_back_of": len(tried),
        "session": median([length for p in played for at, length in p.sessions_ended if at >= start]),
        "afk": median([p.afk_share for p in played]),
        "funnel": funnel_data, "biggest_loss": biggest_loss(funnel_data["steps"]),
        "times": times(players), "dropoff": drop_rows,
        "top_reason": reasons.most_common(1)[0] if reasons else None,
        "reached": [(step, reached[step]) for step in STEP_IDS if reached[step]],
    }
