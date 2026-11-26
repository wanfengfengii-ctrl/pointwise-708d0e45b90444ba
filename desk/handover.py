from dataclasses import asdict, dataclass
import json
import sqlite3

from desk.collect import collect_session_displays
from desk.reconcile import ReconciledDisplay, reconcile_displays
from desk.sessions import get_session, mark_session_signed


@dataclass(frozen=True)
class HandoverRecord:
    handover_id: int
    session_id: int
    station_id: str
    lower_bound: int
    upper_bound: int
    entries: tuple[ReconciledDisplay, ...]


class EmptyHandoverError(ValueError):
    pass


def create_handover_schema(db: sqlite3.Connection):
    db.execute('''CREATE TABLE IF NOT EXISTS handovers (
        handover_id INTEGER PRIMARY KEY,
        session_id INTEGER NOT NULL UNIQUE REFERENCES sessions(session_id),
        upper_bound INTEGER NOT NULL,
        entries_json TEXT NOT NULL
    )''')


def _saved_record(row):
    entries = tuple(ReconciledDisplay(**{**item, 'lines': tuple(item['lines'])})
                    for item in json.loads(row['entries_json']))
    return HandoverRecord(row['handover_id'], row['session_id'], row['station_id'],
                          row['lower_bound'], row['upper_bound'], entries)


def _lookup(db, *, handover_id=None, session_id=None):
    if handover_id is not None:
        field, value = 'h.handover_id', handover_id
    else:
        field, value = 'h.session_id', session_id
    return db.execute(f'''SELECT h.*, s.station_id, s.lower_bound
        FROM handovers h JOIN sessions s ON s.session_id = h.session_id WHERE {field} = ?''',
                      (value,)).fetchone()


def sign_handover(db: sqlite3.Connection, station_url: str, archive_url: str, session_id: int):
    session = get_session(db, session_id)
    if session.state == 'signed':
        return read_session_handover(db, session_id)
    snapshot = collect_session_displays(station_url, session)
    if not snapshot.displays:
        raise EmptyHandoverError('本展次还没有已确认实显')
    entries = reconcile_displays(archive_url, snapshot.displays)
    document = json.dumps([asdict(entry) for entry in entries])
    with db:
        db.execute('BEGIN IMMEDIATE')
        if get_session(db, session_id).state == 'signed':
            return read_session_handover(db, session_id)
        cursor = db.execute('INSERT INTO handovers(session_id, upper_bound, entries_json) VALUES (?, ?, ?)',
                            (session_id, snapshot.upper_bound, document))
        mark_session_signed(db, session_id)
    return HandoverRecord(cursor.lastrowid, session_id, session.station_id, session.lower_bound,
                          snapshot.upper_bound, entries)


def read_handover(db: sqlite3.Connection, handover_id: int):
    row = _lookup(db, handover_id=handover_id)
    if row is None:
        raise KeyError(f'未知交班号 {handover_id}')
    return _saved_record(row)


def read_session_handover(db: sqlite3.Connection, session_id: int):
    row = _lookup(db, session_id=session_id)
    if row is None:
        raise KeyError(f'展次 {session_id} 尚无交班')
    return _saved_record(row)
