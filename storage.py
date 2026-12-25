"""The database: one SQLite file (DB_PATH) where every event the game sends is kept as it came."""
import json
import sqlite3
import time
from contextlib import closing

MAX_EVENT = 8000  # characters: one event as JSON
MAX_ID = 2 ** 63  # the biggest number SQLite can hold

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    received REAL NOT NULL,      -- when the bot got it (unix seconds)
    server TEXT,                 -- the Roblox server (JobId) that sent it
    type TEXT NOT NULL,          -- what happened: join, step, leave, test
    user_id INTEGER,             -- the Roblox player, when there is one
    at REAL,                     -- when it happened in the game (unix seconds)
    body TEXT NOT NULL           -- the whole event as JSON
);
CREATE INDEX IF NOT EXISTS events_user ON events (user_id, at);
CREATE INDEX IF NOT EXISTS events_type ON events (type, at);
"""


class Storage:
    def __init__(self, path):
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def add_events(self, server, events):
        """Stores a batch and returns how many were kept. An event needs a text "type"; the rest is optional."""
        now = time.time()
        rows = []
        for event in events:
            if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                continue
            body = json.dumps(event)
            if len(body) > MAX_EVENT:
                continue
            user_id = event.get("userId")
            at = event.get("time")
            rows.append((
                now,
                str(server)[:64] if server else None,
                event["type"][:32],
                user_id if isinstance(user_id, int) and abs(user_id) < MAX_ID else None,
                float(at) if isinstance(at, (int, float)) and abs(at) < MAX_ID else None,
                body,
            ))
        self.db.executemany(
            "INSERT INTO events (received, server, type, user_id, at, body) VALUES (?, ?, ?, ?, ?, ?)", rows)
        self.db.commit()
        return len(rows)

    def load_events(self):
        """Every stored event as a dict, oldest first, with "server" added (the reports work from these).
        It opens its own connection, because the reports are made in another thread and SQLite connections can't be
        shared between threads."""
        events = []
        with closing(sqlite3.connect(self.path)) as db:
            for server, body in db.execute("SELECT server, body FROM events ORDER BY id"):
                event = json.loads(body)
                event["server"] = server
                events.append(event)
        return events

    def count_events(self):
        return self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]

    def close(self):
        self.db.close()
