from dataclasses import dataclass
import sqlite3


@dataclass(frozen=True)
class DeskDisplayRequest:
    station_id: str
    request_id: str
    receipt_id: int
    caption_id: str
    state: str
    sequence: int | None


def create_desk_request_schema(db: sqlite3.Connection):
    db.execute('''CREATE TABLE IF NOT EXISTS display_requests (
        station_id TEXT NOT NULL,
        request_id TEXT NOT NULL,
        receipt_id INTEGER NOT NULL,
        caption_id TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('pending', 'not_displayed', 'displayed')),
        sequence INTEGER,
        PRIMARY KEY (station_id, request_id)
    )''')


def _decode(row):
    return DeskDisplayRequest(row['station_id'], row['request_id'], row['receipt_id'],
                              row['caption_id'], row['state'], row['sequence'])


def find_desk_request(db: sqlite3.Connection, station_id: str, request_id: str):
    row = db.execute('SELECT * FROM display_requests WHERE station_id = ? AND request_id = ?',
                     (station_id, request_id)).fetchone()
    return None if row is None else _decode(row)


def insert_desk_request(db: sqlite3.Connection, station_id: str, request_id: str,
                        receipt_id: int, caption_id: str) -> DeskDisplayRequest:
    with db:
        db.execute('INSERT INTO display_requests(station_id, request_id, receipt_id, caption_id,'
                   " state, sequence) VALUES (?, ?, ?, ?, 'pending', NULL)",
                   (station_id, request_id, receipt_id, caption_id))
    return DeskDisplayRequest(station_id, request_id, receipt_id, caption_id, 'pending', None)


def update_desk_request(db: sqlite3.Connection, station_id: str, request_id: str,
                        state: str, sequence) -> DeskDisplayRequest:
    with db:
        db.execute('UPDATE display_requests SET state = ?, sequence = ?'
                   ' WHERE station_id = ? AND request_id = ?',
                   (state, sequence, station_id, request_id))
    return find_desk_request(db, station_id, request_id)


def delete_desk_request(db: sqlite3.Connection, station_id: str, request_id: str):
    with db:
        db.execute('DELETE FROM display_requests WHERE station_id = ? AND request_id = ?',
                   (station_id, request_id))
