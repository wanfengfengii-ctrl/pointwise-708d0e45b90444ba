from dataclasses import dataclass
import sqlite3

from station.device import DeviceNoReply, DeviceRefused, DeviceSimulator
from station.history import ConfirmedDisplay, read_confirmed_snapshot, record_confirmed_display
from station.intake import resolve_received_caption
from web import Problem


@dataclass(frozen=True)
class DisplayRequest:
    station_id: str
    request_id: str
    receipt_id: int
    caption_id: str
    state: str
    sequence: int | None


def create_request_schema(db: sqlite3.Connection):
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
    return DisplayRequest(row['station_id'], row['request_id'], row['receipt_id'],
                          row['caption_id'], row['state'], row['sequence'])


def find_display_request(db: sqlite3.Connection, station_id: str, request_id: str):
    row = db.execute('SELECT * FROM display_requests WHERE station_id = ? AND request_id = ?',
                     (station_id, request_id)).fetchone()
    return None if row is None else _decode(row)


def _finalize(db: sqlite3.Connection, station_id: str, request_id: str, state: str, sequence):
    db.execute('UPDATE display_requests SET state = ?, sequence = ?'
               ' WHERE station_id = ? AND request_id = ?',
               (state, sequence, station_id, request_id))


def reconcile_pending_requests(db: sqlite3.Connection, device: DeviceSimulator, station_id: str):
    """按现有事实核定待核申请：对照设备现画与已确认实显，只读设备，绝不换句。

    调用方须已持有 BEGIN IMMEDIATE 事务。设备序号与确认上界一致说明该次写入
    未生效；设备序号越过上界且现画行文与申请字幕一致，说明该次写入已生效，
    按实显序号与封存出处补记确认，每次实际写入只计一次。
    """
    pending = [_decode(row) for row in db.execute(
        "SELECT * FROM display_requests WHERE station_id = ? AND state = 'pending'"
        ' ORDER BY rowid', (station_id,))]
    if not pending:
        return
    frame = device.read_frame()
    upper_bound = read_confirmed_snapshot(db, station_id).upper_bound
    for request in pending:
        if frame.sequence == upper_bound:
            _finalize(db, station_id, request.request_id, 'not_displayed', None)
        elif frame.sequence > upper_bound:
            try:
                receipt, caption = resolve_received_caption(db, request.receipt_id, request.caption_id)
            except KeyError:
                continue
            if tuple(frame.lines) != caption.lines:
                continue
            display = ConfirmedDisplay(frame.sequence, receipt.receipt_id, receipt.package.release_id,
                                       caption.caption_id, caption.revision_id, caption.paragraph_id,
                                       caption.source, tuple(frame.lines))
            record_confirmed_display(db, station_id, display)
            _finalize(db, station_id, request.request_id, 'displayed', frame.sequence)
            upper_bound = frame.sequence


def place_display_request(db: sqlite3.Connection, device: DeviceSimulator, station_id: str,
                          request_id: str, receipt_id: int, caption_id: str) -> DisplayRequest:
    """登记并办理馆务换句申请。同号同参只领取原办理状态或结果，同号异参 409。"""
    with db:
        db.execute('BEGIN IMMEDIATE')
        existing = find_display_request(db, station_id, request_id)
        if existing is not None:
            if (existing.receipt_id, existing.caption_id) != (receipt_id, caption_id):
                raise Problem(409, f'申请 {request_id} 已登记，实收号或字幕号与原件不符')
            if existing.state == 'pending':
                reconcile_pending_requests(db, device, station_id)
                existing = find_display_request(db, station_id, request_id)
            return existing
        reconcile_pending_requests(db, device, station_id)
        receipt, caption = resolve_received_caption(db, receipt_id, caption_id)
        db.execute('INSERT INTO display_requests(station_id, request_id, receipt_id, caption_id,'
                   " state, sequence) VALUES (?, ?, ?, ?, 'pending', NULL)",
                   (station_id, request_id, receipt_id, caption_id))
        try:
            actual = device.write_frame(caption.lines)
        except (DeviceNoReply, DeviceRefused):
            pass
        else:
            display = ConfirmedDisplay(actual.sequence, receipt.receipt_id, receipt.package.release_id,
                                       caption.caption_id, caption.revision_id, caption.paragraph_id,
                                       caption.source, actual.lines)
            record_confirmed_display(db, station_id, display)
            _finalize(db, station_id, request_id, 'displayed', actual.sequence)
        return find_display_request(db, station_id, request_id)


def read_display_request(db: sqlite3.Connection, device: DeviceSimulator, station_id: str,
                         request_id: str) -> DisplayRequest:
    """按原申请号交付展台核定的结果。查单只核定已有事实，不引发新的设备写入。"""
    with db:
        db.execute('BEGIN IMMEDIATE')
        record = find_display_request(db, station_id, request_id)
        if record is None:
            raise KeyError(f'展台 {station_id} 未查到申请 {request_id}')
        if record.state == 'pending':
            reconcile_pending_requests(db, device, station_id)
            record = find_display_request(db, station_id, request_id)
        return record
