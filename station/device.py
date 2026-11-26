from contextlib import closing
from dataclasses import dataclass
import json
import sqlite3
from threading import Lock


@dataclass(frozen=True)
class DeviceReading:
    sequence: int
    lines: tuple[str, ...]
    note: str | None


class DeviceRefused(Exception):
    pass


class DeviceNoReply(Exception):
    pass


def _reading(row):
    sequence, lines, note = row
    return DeviceReading(sequence, tuple(json.loads(lines)), note)


class DeviceSimulator:
    def __init__(self, path, initial=None):
        self.path = path
        self._lock = Lock()
        self._next_failure = None
        initial = initial if initial is not None else DeviceReading(0, (), None)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS frame (
                singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                sequence INTEGER NOT NULL CHECK (sequence >= 0),
                lines_json TEXT NOT NULL,
                note TEXT
            )''')
            db.execute('INSERT OR IGNORE INTO frame VALUES (1, ?, ?, ?)',
                       (initial.sequence, json.dumps(initial.lines), initial.note))

    def fail_next(self, mode):
        if mode not in ('refuse', 'before', 'after'):
            raise ValueError('未知设备夹具模式')
        with self._lock:
            self._next_failure = mode

    def write_frame(self, lines: tuple[str, ...], note: str | None = None) -> DeviceReading:
        with self._lock:
            failure = self._next_failure
            self._next_failure = None
            if failure == 'refuse':
                raise DeviceRefused('设备拒绝换句')
            if failure == 'before':
                raise DeviceNoReply('设备换句未返回结果')
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute('UPDATE frame SET sequence = sequence + 1, lines_json = ?, note = ? WHERE singleton = 1',
                           (json.dumps(lines), note))
                result = self._read(db)
            if failure == 'after':
                raise DeviceNoReply('设备换句未返回结果')
            return result

    def read_frame(self) -> DeviceReading:
        with closing(sqlite3.connect(self.path)) as db:
            return self._read(db)

    @staticmethod
    def _read(db):
        return _reading(db.execute('SELECT sequence, lines_json, note FROM frame WHERE singleton = 1').fetchone())
