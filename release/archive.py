import sqlite3

from release.codec import encode_package
from release.package import CaptionPackage


def create_release_schema(db: sqlite3.Connection):
    db.execute('''CREATE TABLE IF NOT EXISTS releases (
        number INTEGER PRIMARY KEY,
        release_id TEXT NOT NULL UNIQUE,
        wire BLOB NOT NULL
    )''')


def allocate_release_number(db: sqlite3.Connection) -> int:
    return db.execute('SELECT COALESCE(MAX(number), 0) + 1 FROM releases').fetchone()[0]


def store_release(db: sqlite3.Connection, number: int, package: CaptionPackage):
    db.execute('INSERT INTO releases(number, release_id, wire) VALUES (?, ?, ?)',
               (number, package.release_id, encode_package(package)))


def read_release(db: sqlite3.Connection, release_id: str) -> bytes:
    row = db.execute('SELECT wire FROM releases WHERE release_id = ?', (release_id,)).fetchone()
    if row is None:
        raise KeyError(f'未知发行号 {release_id}')
    return row[0]


def list_release_ids(db: sqlite3.Connection):
    return [row[0] for row in db.execute('SELECT release_id FROM releases ORDER BY number')]
