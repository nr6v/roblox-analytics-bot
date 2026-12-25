# Set it up for your game

What you do, in order:

1. [Tell the bot about your game](#1-tell-the-bot-about-your-game)
2. [Make your Discord bot](#2-make-your-discord-bot)
3. [Start it on your computer](#3-start-it-on-your-computer)
4. [Connect your game](#4-connect-your-game)
5. [Put it on a server](#5-put-it-on-a-server), so it runs all the time

Steps 1 to 4 are enough to try everything in Roblox Studio. Do the install in the [README](README.md#see-it-first-2-minutes) first.

> **Two things must stay secret:** your Discord token and your game key. They only go in the file `.env`, which git ignores. Anyone with the token controls your bot. If it ever leaks, reset it in the Developer Portal.

## 1. Tell the bot about your game

Open `game.py`. `STEPS` is the path your players follow, in order:

```python
GAME_NAME = "Pizza Tycoon"

STEPS = [
    ("Tutorial", "End of the tutorial"),
    ("Oven", "First oven"),
    ("Shop2", "Second shop"),
    ("Shop3", "Third shop"),
]
```

The first word is the id: short, the game sends it. The second is the name people read. `BLOCKERS` is for what can stop a player, like a boss. Use `BLOCKERS = {}` if your game has nothing like that.

The order matters: a player who reached a step counts as having passed all the ones before it.

## 2. Make your Discord bot

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application**.
2. **Installation**: set the **Install Link** to **None** and save. Then **Bot**: turn off **Public Bot**. Now only you can add the bot to a server.
3. **Bot > Reset Token**: copy the token for step 3. Discord shows it once.
4. **OAuth2 > URL Generator**: tick `bot` and `applications.commands`, then the permissions **Embed Links** and **Attach Files**. Open the link at the bottom and add the bot to your server.
5. In Discord, turn on **Settings > Advanced > Developer Mode**. Then right-click your server and choose **Copy Server ID**.

## 3. Start it on your computer

Copy the example settings:

```bash
cp .env.example .env
```

Make a game key, a long random password that proves the events come from your game:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Open `.env` and fill in `DISCORD_TOKEN`, `GUILD_ID` (the server ID) and `GAME_KEY`. Then start the bot:

```bash
python bot.py
```

Type `/hello` in your Discord server: the bot should answer. To stop it, press Ctrl+C.

To see full reports before your game sends anything, run `python demo.py`, put `DB_PATH=demo.db` in `.env` and start the bot again. Put it back to `events.db` afterwards.

## 4. Connect your game

**In Roblox Studio**

1. In **ServerScriptService**, add a **ModuleScript** named `Analytics` and paste [`roblox/Analytics.luau`](roblox/Analytics.luau) in it.
2. Next to it, add a **Script** named `AnalyticsSetup` and paste [`roblox/AnalyticsSetup.server.luau`](roblox/AnalyticsSetup.server.luau).
3. In **File > Experience Settings > Security**, turn on **Allow HTTP Requests**. In **Local Secrets** below it, add a secret: name `AnalyticsKey`, value your `GAME_KEY`, domain `127.0.0.1`. (Publish the place first if you can't open these settings.)

**Try it**

Keep the bot running and press Play. The example gives you leaderstats: switch to the server view, change `Rebirths` to 1, then stop playing. Now `/player` with your username shows you at Rebirth 1.

In Studio the events always go to the bot on your own computer. They count as test data, so the reports leave them out as soon as you have real players.

**Make it yours**

In `AnalyticsSetup`, replace the leaderstats with your own save system:

- Call `Analytics.step(player, "Oven")` wherever a player reaches a step.
- Fill in `getJoinInfo`: is the save new, how long have they played in total.
- Fill in `getLeaveInfo`: their money, the next step's price, and what blocks them. That's what makes `/dropoff` useful.
- Put your team's user ids in `TEAM`, so your own playtime doesn't count.
- To know how much of the time is AFK, call `Analytics.active(player)` when players do something.

If your game sends a step that isn't in `game.py`, the bot says so in its log.

## 5. Put it on a server

Live Roblox servers can't reach your computer, so the bot needs a small server and a domain.

You need:

- a server with **Ubuntu 22.04 or newer** (the cheapest size at DigitalOcean, Hetzner and so on is enough)
- a domain or subdomain with a DNS **A record** to the server's IP, for example `bot.yourdomain.com`

On your computer, copy the bot over, with your `.env` in it:

```bash
rsync -a --exclude .venv --exclude '*.db*' ./ root@YOUR_SERVER_IP:roblox-analytics-bot/
```

On the server:

```bash
cd ~/roblox-analytics-bot
sudo bash deploy/setup.sh bot.yourdomain.com
```

It installs Python and [Caddy](https://caddyserver.com) (for HTTPS), and runs the bot as a service that restarts by itself. Then check it:

```bash
curl https://bot.yourdomain.com/health
```

You should get `{"ok": true}`. The certificate can take a minute the first time.

**Tell your live game**

1. [Creator Dashboard](https://create.roblox.com/dashboard/creations) > your game > **Secrets** > **Create Secret**: name `AnalyticsKey`, the same `GAME_KEY`, domain `bot.yourdomain.com`. Only the owner of the game or group can do this.
2. In `AnalyticsSetup`, set `url` to `https://bot.yourdomain.com/events` and publish the game.

Stop the copy on your computer: two bots with the same token both answer.

| To | Run on the server |
|---|---|
| See the log | `journalctl -u analytics-bot -f` |
| Restart (after changing `/opt/analytics-bot/.env`) | `sudo systemctl restart analytics-bot` |
| Update | copy the new files over, then run `setup.sh` again |
| Back up | copy `/opt/analytics-bot/events.db` |

## Something doesn't work?

| You see | Do this |
|---|---|
| No commands in Discord | Check `GUILD_ID` and the log. You need **Manage Server** to see them. Restart Discord |
| `Discord refused DISCORD_TOKEN` | Reset the token in the Developer Portal and copy it again |
| `there's no secret named "AnalyticsKey"` in Studio | Add it in **Local Secrets** (step 4). The dashboard's secrets only work in live servers |
| `not sent ... HTTP 401` in Roblox | The secret isn't the same as `GAME_KEY` in `.env` |
| `not sent ... ConnectFail` in Studio | The bot isn't running on your computer |
| Reports say "Test data only" | You only have Studio or `TEAM` players so far. That's normal |
| `/funnel` is empty | It counts new players. Try `who: Everyone`, or check `new` in `getJoinInfo` |
| `curl` can't connect | The DNS record isn't active yet, or a firewall blocks ports 80 and 443 |

## The events

If you'd rather write your own sender, POST this to `/events` with the header `X-Game-Key: <your GAME_KEY>`:

```json
{
  "server": "any-server-id",
  "events": [
    {"type": "step", "step": "R1", "userId": 1234, "time": 1767225600, "session": "abc", "playSeconds": 900}
  ]
}
```

Up to 1000 events at once. `server` set to `studio` marks them as test data.

| Type | Its own fields |
|---|---|
| `join` | `name`, `new`, `firstSeen`, `steps` (steps the save already has: `{"R1": [time, playSeconds]}`) |
| `step` | `step` (an id from `STEPS`) |
| `leave` | `sessionSeconds`, `activeSeconds`, `afkSeconds`, `money`, `nextCost`, `blockers` (a list of ids), `checkpoint` (any text) |
| `test` | anything: it's only written in the log |

Every event also has `userId`, `time` (unix seconds), `session` and `playSeconds` (total play time). `staff: true` leaves the player out of the reports, and `robuxSpent` can go on `join` and `leave`.

## Your players' data

The database holds Roblox user ids, usernames and when people played. Keep it private, and don't commit it: `.gitignore` already leaves it out.

If you have to delete one player, for example after a deletion request from Roblox, stop the bot and run this in its folder with their user id:

```bash
.venv/bin/python -c "import sqlite3; db = sqlite3.connect('events.db'); print(db.execute('DELETE FROM events WHERE user_id = ?', (1234,)).rowcount, 'events deleted'); db.commit()"
```
