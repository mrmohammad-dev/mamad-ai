"""SQLite persistence. Every resource query is scoped to a workspace."""

import hashlib
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import HTTPException


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password: str, salt: str) -> str:
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=2, maxmem=64 * 1024 * 1024
    ).hex()


def ident():
    return secrets.token_hex(16)


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.db() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS users(
                id TEXT PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE,
                password TEXT, salt TEXT, created INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions(
                hash TEXT PRIMARY KEY, owner TEXT REFERENCES users(id) ON DELETE CASCADE,
                expires INTEGER);
            CREATE TABLE IF NOT EXISTS keys(
                id TEXT PRIMARY KEY, owner TEXT REFERENCES users(id) ON DELETE CASCADE,
                label TEXT, hash TEXT UNIQUE, prefix TEXT, created INTEGER);
            CREATE TABLE IF NOT EXISTS chats(
                id TEXT PRIMARY KEY, owner TEXT REFERENCES users(id) ON DELETE CASCADE,
                title TEXT, model TEXT, updated INTEGER);
            CREATE INDEX IF NOT EXISTS conversations ON chats(owner,updated DESC);
            CREATE TABLE IF NOT EXISTS messages(
                seq INTEGER PRIMARY KEY, chat TEXT REFERENCES chats(id) ON DELETE CASCADE,
                role TEXT, content TEXT, sources TEXT, model TEXT);
            CREATE INDEX IF NOT EXISTS thread ON messages(chat,seq);
            CREATE TABLE IF NOT EXISTS files(
                id TEXT PRIMARY KEY, owner TEXT REFERENCES users(id) ON DELETE CASCADE,
                name TEXT, size INTEGER, created INTEGER);
            CREATE TABLE IF NOT EXISTS chunks(
                file_id TEXT REFERENCES files(id) ON DELETE CASCADE, pos INTEGER,
                page INTEGER, content TEXT, PRIMARY KEY(file_id,pos));
            CREATE TABLE IF NOT EXISTS usage(
                id TEXT PRIMARY KEY, owner TEXT REFERENCES users(id) ON DELETE CASCADE,
                model TEXT, created INTEGER, source TEXT,
                status TEXT, prompt INTEGER DEFAULT 0, generated INTEGER DEFAULT 0,
                estimated INTEGER DEFAULT 0, elapsed INTEGER DEFAULT 0);
            CREATE INDEX IF NOT EXISTS activity ON usage(owner,created);
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            with conn:
                yield conn

    def rows(self, sql, *params):
        with self.db() as c:
            return [dict(row) for row in c.execute(sql, params)]

    def one(self, sql, *params):
        with self.db() as c:
            row = c.execute(sql, params).fetchone()
            return dict(row) if row else None

    def run(self, sql, *params):
        with self.db() as c:
            return c.execute(sql, params).rowcount

    def session(self, token):
        return (
            self.one(
                """SELECT users.id,users.name FROM sessions
            JOIN users ON sessions.owner=users.id WHERE hash=? AND expires>?""",
                digest(token),
                int(time.time()),
            )
            if token
            else None
        )

    def new_session(self, uid=None, old=None):
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with self.db() as c:
            if not uid:
                uid = ident()
                c.execute("INSERT INTO users (id,created) VALUES (?,?)", (uid, now))
            c.execute("DELETE FROM sessions WHERE hash=? OR expires<=?", (digest(old or ""), now))
            c.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(token), uid, now + 30 * 86400))
        return token

    def reserve(self, uid, model, source, limit):
        now = int(time.time())
        event = ident()
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute(
                """UPDATE usage SET status='failed' WHERE owner=? AND status='running'
                      AND created<?""",
                (uid, now - 900),
            )
            count = c.execute(
                """SELECT count(*) FROM usage WHERE owner=? AND created>=?
                AND status IN ('ok','running','stopped')""",
                (uid, now - now % 86400),
            ).fetchone()[0]
            if limit and count >= limit:
                raise HTTPException(429, "سقف درخواست روزانه پر شده است.")
            c.execute(
                """INSERT INTO usage (id,owner,model,created,source,status)
                      VALUES (?,?,?,?,?,'running')""",
                (event, uid, model, now, source),
            )
        return event

    def stats(self, uid, limit):
        now = datetime.now(UTC)
        start = int(
            (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        )
        result = self.rows(
            """SELECT date(created,'unixepoch') as day, count(*) as requests,
            sum(prompt) as input,sum(generated) as output,max(estimated) as estimated
            FROM usage WHERE owner=? AND created>=? AND status IN ('ok','stopped')
            GROUP BY day""",
            uid,
            start,
        )
        daily = {row["day"]: row for row in result}
        days = [(now - timedelta(days=i)).date().isoformat() for i in reversed(range(7))]
        return {
            "limit": limit,
            "days": [
                daily.get(day, {"day": day, "requests": 0, "input": 0, "output": 0, "estimated": 0})
                for day in days
            ],
            "recent": self.rows(
                """SELECT model,source,status,prompt,generated,estimated,elapsed,created
                   FROM usage WHERE owner=? ORDER BY created DESC,rowid DESC LIMIT 25""",
                uid,
            ),
        }
