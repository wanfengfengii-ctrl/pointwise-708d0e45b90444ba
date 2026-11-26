from dataclasses import dataclass
import sqlite3

from release.codec import canonical_payload, decode_package, encode_package
from release.package import CaptionPackage, find_caption


@dataclass(frozen=True)
class Receipt:
    receipt_id: int
    package: CaptionPackage


class ReceiptConflictError(ValueError):
    pass


def create_receipt_schema(db: sqlite3.Connection):
    db.execute('''CREATE TABLE IF NOT EXISTS receipts (
        receipt_id INTEGER PRIMARY KEY,
        release_id TEXT NOT NULL UNIQUE,
        wire BLOB NOT NULL
    )''')


def receive_package(db: sqlite3.Connection, wire: bytes) -> Receipt:
    package = decode_package(wire)
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT receipt_id, wire FROM receipts WHERE release_id = ?',
                         (package.release_id,)).fetchone()
        if row is not None:
            previous = decode_package(row['wire'])
            if canonical_payload(previous) != canonical_payload(package):
                raise ReceiptConflictError(f'发行 {package.release_id} 已实收，上传件与原件不同')
            return Receipt(row['receipt_id'], previous)
        cursor = db.execute('INSERT INTO receipts(release_id, wire) VALUES (?, ?)',
                            (package.release_id, encode_package(package)))
        return Receipt(cursor.lastrowid, package)


def get_receipt(db: sqlite3.Connection, receipt_id: int) -> Receipt:
    row = db.execute('SELECT wire FROM receipts WHERE receipt_id = ?', (receipt_id,)).fetchone()
    if row is None:
        raise KeyError(f'未知实收号 {receipt_id}')
    return Receipt(receipt_id, decode_package(row[0]))


def list_receipts(db: sqlite3.Connection):
    rows = db.execute('SELECT receipt_id, wire FROM receipts ORDER BY receipt_id')
    return [Receipt(row['receipt_id'], decode_package(row['wire'])) for row in rows]


def resolve_received_caption(db: sqlite3.Connection, receipt_id: int, caption_id: str):
    receipt = get_receipt(db, receipt_id)
    return receipt, find_caption(receipt.package, caption_id)
