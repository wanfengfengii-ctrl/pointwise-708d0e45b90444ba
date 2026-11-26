from dataclasses import asdict, dataclass
import json
import sqlite3

from source.paragraphs import Paragraph, validate_ordered_paragraphs
from source.scripts import get_draft


@dataclass(frozen=True)
class FrozenRevision:
    revision_id: int
    script_id: str
    paragraphs: tuple[Paragraph, ...]


def create_revision_schema(db: sqlite3.Connection):
    db.execute('''CREATE TABLE IF NOT EXISTS revisions (
        revision_id INTEGER PRIMARY KEY,
        script_id TEXT NOT NULL REFERENCES drafts(script_id),
        paragraphs_json TEXT NOT NULL
    )''')


def freeze_revision(db: sqlite3.Connection, script_id, paragraphs):
    ordered = validate_ordered_paragraphs(paragraphs)
    document = json.dumps([asdict(item) for item in ordered])
    with db:
        get_draft(db, script_id)
        row = db.execute('INSERT INTO revisions(script_id, paragraphs_json) VALUES (?, ?)',
                         (script_id, document))
        revision_id = row.lastrowid
    return FrozenRevision(revision_id, script_id, ordered)


def get_revision(db: sqlite3.Connection, revision_id):
    row = db.execute('SELECT * FROM revisions WHERE revision_id = ?', (revision_id,)).fetchone()
    if row is None:
        raise KeyError(f'未知修订号 {revision_id}')
    paragraphs = tuple(Paragraph(**item) for item in json.loads(row['paragraphs_json']))
    return FrozenRevision(row['revision_id'], row['script_id'], paragraphs)


def list_revision_ids(db: sqlite3.Connection, script_id):
    return [row[0] for row in db.execute(
        'SELECT revision_id FROM revisions WHERE script_id = ? ORDER BY revision_id', (script_id,))]
