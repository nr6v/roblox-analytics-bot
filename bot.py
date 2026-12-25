"""A Discord bot that shows how far the players of a Roblox game get, how long it takes them and where they stop.

One program, three parts:
  * a small web endpoint (POST /events) the game's servers send batches of events to, with the GAME_KEY
  * the database (storage.py), where every event is kept
  * the Discord bot: commands for the staff (only the person who asks sees the answer)

The daily and weekly reports are saved as files (saved.py), never posted. Read them with /saved.

Run it with:  python bot.py
Without DISCORD_TOKEN in .env only the endpoint runs (handy to test the game side first); reports are still saved.
"""
import asyncio
import datetime
import hmac
import io
import json
import logging
import os
from zoneinfo import ZoneInfo

import discord
from aiohttp import web
from discord import app_commands
from dotenv import load_dotenv

import charts
import reports
import saved
import views
from game import GAME_NAME
from storage import Storage

load_dotenv()
TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
GAME_KEY = os.environ.get("GAME_KEY", "").strip()
GUILD_ID = int(os.environ.get("GUILD_ID") or 0)
HOST = os.environ.get("HOST") or "127.0.0.1"
PORT = int(os.environ.get("PORT") or 8080)
DB_PATH = os.environ.get("DB_PATH") or "events.db"
SAVE_DIR = os.environ.get("SAVE_DIR") or "saved_reports"
TIMEZONE = ZoneInfo(os.environ.get("TIMEZONE") or "UTC")  # whose days and times the reports use
REPORT_TIME = datetime.time.fromisoformat(os.environ.get("REPORT_TIME") or "21:00")
WEEKLY_DAY = (os.environ.get("WEEKLY_DAY") or "sunday").strip().lower()
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
if WEEKLY_DAY not in DAYS:
    raise SystemExit(f"WEEKLY_DAY in .env must be a day in English, like sunday (it's {WEEKLY_DAY!r})")
reports.TIMEZONE = TIMEZONE

MAX_BODY = 1024 * 1024  # bytes: one batch from one game server
MAX_EVENTS = 1000  # events in one batch

log = logging.getLogger("bot")


# --- the web side ------------------------------------------------------------------------------------------------------

class Endpoint:
    """The game posts {"server": JobId, "events": [...]} with the header X-Game-Key."""

    def __init__(self, storage):
        self.storage = storage
        self.app = web.Application(client_max_size=MAX_BODY)
        self.app.add_routes([web.post("/events", self.events), web.get("/health", self.health)])
        self.runner = None
        self.unknown = set()  # step ids the game sent that game.py doesn't have (each is logged once)

    async def start(self):
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        await web.TCPSite(self.runner, HOST, PORT).start()
        log.info("waiting for the game's events on http://%s:%d/events", HOST, PORT)

    async def stop(self):
        if self.runner:
            await self.runner.cleanup()

    async def health(self, _request):
        return web.json_response({"ok": True})

    async def events(self, request):
        key = request.headers.get("X-Game-Key", "")
        if not GAME_KEY or not hmac.compare_digest(key.encode("utf-8", "replace"), GAME_KEY.encode()):
            return web.json_response({"ok": False, "error": "key"}, status=401)
        try:
            payload = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return web.json_response({"ok": False, "error": "json"}, status=400)
        events = payload.get("events") if isinstance(payload, dict) else None
        if not isinstance(events, list) or len(events) > MAX_EVENTS:
            return web.json_response({"ok": False, "error": "events"}, status=400)
        stored = self.storage.add_events(payload.get("server"), events)
        for event in events:
            if isinstance(event, dict):
                self.check(event)
        return web.json_response({"ok": True, "stored": stored})

    def check(self, event):
        """Logs what helps while setting up the game: test events, and steps that aren't in game.py."""
        if event.get("type") == "test":
            log.info("test event from the game: %s", json.dumps(event)[:500])
        step = str(event.get("step"))[:50]
        if event.get("type") == "step" and step not in reports.STEP_NAMES and step not in self.unknown:
            if len(self.unknown) < 100:
                self.unknown.add(step)
                log.warning("the game sent the step %r, which isn't in STEPS in game.py: the reports skip it", step)


# --- the reports -------------------------------------------------------------------------------------------------------
# These read the whole database, so they run in another thread (asyncio.to_thread) and the bot keeps answering.

def load_players(storage):
    """(players, using_test_data): real players only, or the test ones (your team's accounts, Studio playtests) while
    there are no real ones yet."""
    return reports.real_or_test(reports.build_players(storage.load_events()))


def make_funnel(storage, days, who):
    players, test = load_players(storage)
    everyone, fell_back = who == "everyone", False
    data = reports.funnel(players, days=days, everyone=everyone)
    if not data["count"] and who is None:  # e.g. only players whose saves are older than the tracking
        data, everyone, fell_back = reports.funnel(players, days=days, everyone=True), True, True
    return views.funnel_embed(data, days, everyone, test, fell_back)


def make_times(storage):
    players, test = load_players(storage)
    return views.times_embed(reports.times(players), test)


def make_dropoff(storage, days_away):
    players, test = load_players(storage)
    return views.dropoff_embed(reports.dropoff(players, quiet_days=days_away), days_away, test)


def make_player(storage, name):
    """Finds anyone, test players included."""
    found = reports.find_player(reports.build_players(storage.load_events()), name)
    return views.player_embed(found) if found else None


def make_daily(storage):
    players, test = load_players(storage)
    return views.daily_embed(reports.daily(players), test)


def make_weekly(storage):
    """The weekly embed and its chart (PNG bytes)."""
    players, test = load_players(storage)
    week = reports.week(players)
    first, last = week["days"][0][0], week["days"][-1][0]
    png = charts.weekly_png(week, f"{GAME_NAME} · {first:%d %b} to {last:%d %b}")
    return views.weekly_embed(week, test), png


def save_reports(storage, now=None):
    """Saves today's daily report, and on WEEKLY_DAY the weekly one with its chart. Returns the files written."""
    now = now or datetime.datetime.now(TIMEZONE)
    written = [saved.save(SAVE_DIR, "daily", now.date(), make_daily(storage).to_dict(), timezone=TIMEZONE)]
    if DAYS[now.weekday()] == WEEKLY_DAY:
        embed, png = make_weekly(storage)
        written.append(saved.save(SAVE_DIR, "weekly", now.date(), embed.to_dict(), png=png, timezone=TIMEZONE))
    return written


def seconds_to_next_save(now=None):
    now = now or datetime.datetime.now(TIMEZONE)
    at = datetime.datetime.combine(now.date(), REPORT_TIME, TIMEZONE)
    if at <= now:
        at = datetime.datetime.combine(now.date() + datetime.timedelta(days=1), REPORT_TIME, TIMEZONE)
    return at.timestamp() - now.timestamp()  # timestamps, so it's right on the days the clocks change


async def save_loop(storage):
    """Every day at REPORT_TIME (TIMEZONE): saves the reports. Runs with or without Discord."""
    while True:
        await asyncio.sleep(seconds_to_next_save())
        try:
            for path in await asyncio.to_thread(save_reports, storage):
                log.info("report saved: %s", path)
        except Exception:
            log.exception("saving the reports failed")
        await asyncio.sleep(61)  # past REPORT_TIME, so the next wait is a full day


# --- the Discord side --------------------------------------------------------------------------------------------------

class AnalyticsBot(discord.Client):
    def __init__(self, storage):
        super().__init__(intents=discord.Intents.default())
        self.storage = storage
        self.tree = app_commands.CommandTree(self)
        self.endpoint = Endpoint(storage)
        self.saver = None

    async def setup_hook(self):
        await self.endpoint.start()
        self.saver = asyncio.create_task(save_loop(self.storage))
        if not GUILD_ID:  # the commands only ever go to your own server, so nobody else can read your numbers
            log.error("GUILD_ID is empty in .env: the commands won't show up in Discord until it's set")
            return
        guild = discord.Object(id=GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        try:
            await self.tree.sync(guild=guild)
        except discord.HTTPException as error:
            log.error("Discord refused the commands (%s). Check GUILD_ID in .env, and that you invited the bot with "
                      "the applications.commands scope", error)

    async def on_ready(self):
        log.info("logged in as %s", self.user)

    async def close(self):
        if self.saver:
            self.saver.cancel()
        await self.endpoint.stop()
        await super().close()


def chart_file(png):
    """The weekly chart as a Discord attachment (the weekly embed shows attachment://weekly.png)."""
    return discord.File(io.BytesIO(png), filename="weekly.png")


def add_commands(bot):
    # The commands are hidden from members without Manage Server (Server Settings > Integrations can change who sees
    # them). Every answer is ephemeral: only the person who asked sees it, so nothing piles up in the channel.
    staff_only = app_commands.default_permissions(manage_guild=True)

    async def answer(interaction, make, *args):
        """Makes a report in another thread, then sends it. Discord shows "thinking..." meanwhile."""
        await interaction.response.defer(ephemeral=True, thinking=True)
        embed = await asyncio.to_thread(make, bot.storage, *args)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @bot.tree.command(name="hello", description="Check that the bot and its database are alive")
    @staff_only
    async def hello(interaction: discord.Interaction):
        await interaction.response.send_message(
            f"Hi! I'm up. Events stored so far: {bot.storage.count_events():,}", ephemeral=True)

    @bot.tree.command(name="funnel", description="What share of players reached each step")
    @app_commands.describe(days="Only players who first joined in the last N days (leave empty for all)",
                           who="New players (the default) or everyone, older saves included")
    @app_commands.choices(who=[app_commands.Choice(name="New players", value="new"),
                               app_commands.Choice(name="Everyone", value="everyone")])
    @staff_only
    async def funnel(interaction: discord.Interaction, days: app_commands.Range[int, 1, 365] | None = None,
                     who: app_commands.Choice[str] | None = None):
        await answer(interaction, make_funnel, days, who.value if who else None)

    @bot.tree.command(name="times", description="How much play time players take to reach each step")
    @staff_only
    async def times(interaction: discord.Interaction):
        await answer(interaction, make_times)

    @bot.tree.command(name="dropoff", description="Where players who stopped playing stopped, and what blocked them")
    @app_commands.describe(days_away="Days without playing before a player counts as gone (default 7)")
    @staff_only
    async def dropoff(interaction: discord.Interaction,
                      days_away: app_commands.Range[int, 1, 90] = reports.QUIET_DAYS):
        await answer(interaction, make_dropoff, days_away)

    @bot.tree.command(name="player", description="One player's progress")
    @app_commands.describe(name="Their Roblox username or user id")
    @staff_only
    async def player(interaction: discord.Interaction, name: str):
        await interaction.response.defer(ephemeral=True, thinking=True)
        embed = await asyncio.to_thread(make_player, bot.storage, name)
        if embed:
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.followup.send(f"No tracked player matches `{name[:50]}`.", ephemeral=True)

    @bot.tree.command(name="report", description="The daily report, now (last 24 hours)")
    @staff_only
    async def report(interaction: discord.Interaction):
        await answer(interaction, make_daily)

    @bot.tree.command(name="weekly", description="The weekly report and chart, now (last 7 days)")
    @staff_only
    async def weekly(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        embed, png = await asyncio.to_thread(make_weekly, bot.storage)
        await interaction.followup.send(embed=embed, file=chart_file(png), ephemeral=True)

    @bot.tree.command(name="saved", description="Open a saved daily or weekly report")
    @app_commands.describe(kind="Daily (the default) or weekly", day="Which day (leave empty for the newest)")
    @app_commands.choices(kind=[app_commands.Choice(name="Daily", value="daily"),
                                app_commands.Choice(name="Weekly", value="weekly")])
    @staff_only
    async def saved_command(interaction: discord.Interaction, kind: app_commands.Choice[str] | None = None,
                            day: str | None = None):
        which = kind.value if kind else "daily"
        found = saved.load(SAVE_DIR, which, day)
        if not found:
            what = f"for {day[:20]}" if day else "yet"
            await interaction.response.send_message(f"No saved {which} report {what}.", ephemeral=True)
            return
        day, embed, png_path = found
        extra = {}
        if png_path:
            with open(png_path, "rb") as f:
                extra["file"] = chart_file(f.read())
        await interaction.response.send_message(f"Saved {which} report, {day}", embed=discord.Embed.from_dict(embed),
                                                ephemeral=True, **extra)

    @saved_command.autocomplete("day")
    async def saved_days(interaction: discord.Interaction, current: str):
        kind = getattr(interaction.namespace, "kind", None) or "daily"
        return [app_commands.Choice(name=d, value=d) for d in saved.days(SAVE_DIR, kind) if d.startswith(current)][:25]


async def endpoint_only(storage):
    await Endpoint(storage).start()
    log.info("no DISCORD_TOKEN in .env: only collecting events and saving reports (Ctrl+C to stop)")
    await save_loop(storage)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not GAME_KEY:
        log.warning("GAME_KEY is empty in .env: every event will be refused until it's set")
    storage = Storage(DB_PATH)
    try:
        if TOKEN:
            bot = AnalyticsBot(storage)
            add_commands(bot)
            bot.run(TOKEN, log_handler=None)
        else:
            asyncio.run(endpoint_only(storage))
    except discord.LoginFailure:
        raise SystemExit("Discord refused DISCORD_TOKEN: copy it again from the Developer Portal (Bot > Reset Token)")
    except KeyboardInterrupt:
        pass
    finally:
        storage.close()


if __name__ == "__main__":
    main()
