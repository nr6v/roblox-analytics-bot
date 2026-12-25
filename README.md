# Roblox analytics bot for Discord

A Discord bot that shows how far the players of your Roblox game get, how long it takes them, and where they quit.

![The weekly chart, made with made-up players](docs/weekly.png)

It works with any game that has steps: levels, rebirths, worlds, quests. You run your own copy, with your own Discord bot and your own data.

**To set it up for your game, follow [SETUP.md](SETUP.md).**

## See it first (2 minutes)

You need Python 3.10 or newer. No game and no Discord bot needed: this makes up 400 players and saves the reports they give in `demo_reports/`.

```bash
git clone https://github.com/nr6v/roblox-analytics-bot.git
cd roblox-analytics-bot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python demo.py
```

On Windows, use `py -m venv .venv` and `.venv\Scripts\activate` for the third and fourth lines.

## Commands

| Command | Shows |
|---|---|
| `/funnel [days] [who]` | The share of new players who reached each step, and how many were lost on the way |
| `/times` | How much play time players need to reach each step |
| `/dropoff [days_away]` | Players who stopped playing, by where they stopped: how long they played, how much money they were missing, what blocked them |
| `/player <name>` | One player: sessions, AFK time, when they reached each step, what they still needed when they left |
| `/report` | The last 24 hours |
| `/weekly` | The last 7 days, with the chart above |
| `/saved [kind] [day]` | An older report: they're saved every day and every week |
| `/hello` | The bot is alive, and how many events it has |

Only members with **Manage Server** see the commands, and only the person who types one sees the answer. The bot never posts by itself.

## How it works

```
Your Roblox game --(every 60 seconds)--> bot.py --> events.db --> Discord commands and saved reports
```

| File | What it is |
|---|---|
| `game.py` | **Your game's steps. The only Python file you need to change** |
| `roblox/` | The two scripts that go in your game |
| `bot.py` | The program: receives the events, runs the Discord bot |
| `storage.py` | The database (SQLite, one file) |
| `reports.py` | Turns the events into numbers |
| `views.py`, `charts.py` | Draw the numbers for Discord |
| `saved.py` | Saves the daily and weekly reports as files |
| `demo.py` | Made-up players, to try it |
| `deploy/` | Puts it on a server, with HTTPS |

## Good to know

- Every report reads all the events again. That keeps the code simple and is fine for a small or medium game. With millions of events you'd want to keep totals instead.
- Roblox has its own funnels in the Creator Dashboard ([AnalyticsService](https://create.roblox.com/docs/production/analytics/funnel-events)). This bot adds what blocked the players who left, a page per player, and reports in Discord.

## License

[MIT](LICENSE): use it, change it, put it in your own game.
