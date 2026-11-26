from dataclasses import dataclass
import sqlite3


@dataclass(frozen=True)
class ExhibitSession:
    session_id: int
    station_id: str
    label: str
    lower_bound: int
    state: str


def create_session_schema(db: sqlite3.Connection):
    db.execute('''CREATE TABLE IF NOT EXISTS sessions (
        session_id INTEGER PRIMARY KEY,
        station_id TEXT NOT NULL,
        label TEXT NOT NULL,
        lower_bound INTEGER NOT NULL CHECK (lower_bound >= 0),
        state TEXT NOT NULL CHECK (state IN ('pending', 'signed'))
    )''')


def open_session(db: sqlite3.Connection, station_id: str, label: str, lower_bound: int):
    if not station_id.strip() or not label.strip() or type(lower_bound) is not int or lower_bound < 0:
        raise ValueError('展台号、展次名称或开场游标无效')
    with db:
        cursor = db.execute('''INSERT INTO sessions(station_id, label, lower_bound, state)
            VALUES (?, ?, ?, 'pending')''', (station_id, label, lower_bound))
    return ExhibitSession(cursor.lastrowid, station_id, label, lower_bound, 'pending')


def get_session(db: sqlite3.Connection, session_id: int):
    row = db.execute('SELECT * FROM sessions WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        raise KeyError(f'未知展次 {session_id}')
    return ExhibitSession(**dict(row))


def mark_session_signed(db: sqlite3.Connection, session_id: int):
    updated = db.execute("UPDATE sessions SET state = 'signed' WHERE session_id = ? AND state = 'pending'",
                         (session_id,))
    if updated.rowcount != 1:
        raise RuntimeError('展次签存状态未能更新')


def list_sessions(db: sqlite3.Connection):
    return [ExhibitSession(**dict(row)) for row in db.execute('SELECT * FROM sessions ORDER BY session_id DESC')]
