import sqlite3

from station.device import DeviceSimulator
from station.history import ConfirmedDisplay, record_confirmed_display
from station.intake import resolve_received_caption
from station.requests import reconcile_pending_requests


def display_caption(db: sqlite3.Connection, device: DeviceSimulator, station_id, receipt_id, caption_id):
    with db:
        db.execute('BEGIN IMMEDIATE')
        reconcile_pending_requests(db, device, station_id)
        receipt, caption = resolve_received_caption(db, receipt_id, caption_id)
        actual = device.write_frame(caption.lines)
        display = ConfirmedDisplay(actual.sequence, receipt.receipt_id, receipt.package.release_id,
                                   caption.caption_id, caption.revision_id, caption.paragraph_id,
                                   caption.source, actual.lines)
        record_confirmed_display(db, station_id, display)
    return display


def read_current_frame(device: DeviceSimulator):
    return device.read_frame()
