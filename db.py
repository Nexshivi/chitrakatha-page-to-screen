import os
import sqlite3
from pathlib import Path

from flask import g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, google_sub TEXT UNIQUE,
  name TEXT NOT NULL, email TEXT NOT NULL, password_hash TEXT,
  verified INTEGER NOT NULL DEFAULT 0, session_version INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS reviews (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  type TEXT NOT NULL, tmdb_id INTEGER NOT NULL, title TEXT NOT NULL, poster TEXT,
  rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5), body TEXT NOT NULL,
  spoiler INTEGER NOT NULL DEFAULT 0, hidden INTEGER NOT NULL DEFAULT 0,
  created TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE (user_id, type, tmdb_id));
CREATE TABLE IF NOT EXISTS reports (review_id INTEGER NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id), reason TEXT NOT NULL,
  PRIMARY KEY (review_id, user_id));
CREATE TABLE IF NOT EXISTS suggestions (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  book TEXT NOT NULL, type TEXT NOT NULL, tmdb_id INTEGER NOT NULL, title TEXT NOT NULL, year TEXT,
  note TEXT, status TEXT NOT NULL DEFAULT 'pending', UNIQUE (book, type, tmdb_id));
CREATE TABLE IF NOT EXISTS library (user_id INTEGER NOT NULL REFERENCES users(id), type TEXT NOT NULL,
  tmdb_id INTEGER NOT NULL, title TEXT NOT NULL, language TEXT, poster TEXT, year TEXT,
  status TEXT NOT NULL CHECK (status IN ('want','watched')),
  updated TEXT NOT NULL DEFAULT (datetime('now')), PRIMARY KEY (user_id, type, tmdb_id));
"""


# Version 2 only had Google accounts. Keep them (and their reviews) while adding passwords.
UPGRADE_USERS = """
BEGIN;
CREATE TABLE users_new (id INTEGER PRIMARY KEY, google_sub TEXT UNIQUE,
  name TEXT NOT NULL, email TEXT NOT NULL, password_hash TEXT,
  verified INTEGER NOT NULL DEFAULT 0, session_version INTEGER NOT NULL DEFAULT 0);
INSERT INTO users_new (id, google_sub, name, email, verified)
  SELECT id, google_sub, name, email, 1 FROM users;
DROP TABLE users;
ALTER TABLE users_new RENAME TO users;
COMMIT;
"""


def path():
    return Path(os.getenv("DB_FILE") or Path(__file__).parent / "instance" / "app.db")


def init():
    path().parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path())
    try:
        columns = [r[1] for r in con.execute("PRAGMA table_info(users)")]
        if columns and "password_hash" not in columns:
            con.executescript(UPGRADE_USERS)
        con.executescript(SCHEMA)
        try:
            con.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users (lower(email))")
        except sqlite3.IntegrityError:
            print("Warning: two accounts share an email address. Please check the users table.")
        con.commit()
    finally:
        con.close()


def connection():
    if "db" not in g:
        g.db = sqlite3.connect(path(), timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def rows(sql, *args):
    return [dict(r) for r in connection().execute(sql, args)]


def run(sql, *args):
    with connection() as con:
        return con.execute(sql, args).rowcount


def close(_=None):
    con = g.pop("db", None)
    if con:
        con.close()


REVIEW = """SELECT r.id, u.name, r.type, r.tmdb_id AS tmdbId, r.title, r.poster, r.rating, r.body,
  r.spoiler, r.hidden, r.created, r.user_id = ? AS mine,
  EXISTS (SELECT 1 FROM reports p WHERE p.review_id = r.id AND p.user_id = ?) AS reported
  FROM reviews r JOIN users u ON u.id = r.user_id """


def reviews(user_id, where, *args, limit=100):
    return rows(f"{REVIEW} WHERE {where} ORDER BY r.created DESC, r.id DESC LIMIT {int(limit)}",
                user_id, user_id, *args)
