from dataclasses import asdict, dataclass
import json
import sqlite3


@dataclass(frozen=True)
class ConfirmedDisplay:
    sequence: int
    receipt_id: int
    release_id: str
    caption_id: str
    revision_id: int
    paragraph_id: str
    source: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class ConfirmedSnapshot:
    station_id: str
    upper_bound: int
    displays: tuple[ConfirmedDisplay, ...]


def create_history_schema(db: sqlite3.Connection):
    db.execute('''CREATE TABLE IF NOT EXISTS confirmed_displays (
        station_id TEXT NOT NULL,
        sequence INTEGER NOT NULL CHECK (sequence > 0),
        item_json TEXT NOT NULL,
        PRIMARY KEY (station_id, sequence)
    )''')


def record_confirmed_display(db: sqlite3.Connection, station_id: str, display: ConfirmedDisplay):
    db.execute('INSERT INTO confirmed_displays(station_id, sequence, item_json) VALUES (?, ?, ?)',
               (station_id, display.sequence, json.dumps(asdict(display))))


def _decode_display(wire):
    raw = json.loads(wire)
    return ConfirmedDisplay(**{**raw, 'lines': tuple(raw['lines'])})


def read_confirmed_snapshot(db: sqlite3.Connection, station_id: str) -> ConfirmedSnapshot:
    rows = db.execute('''SELECT item_json FROM confirmed_displays
        WHERE station_id = ? ORDER BY sequence''', (station_id,))
    displays = tuple(_decode_display(row[0]) for row in rows)
    return ConfirmedSnapshot(station_id, displays[-1].sequence if displays else 0, displays)
