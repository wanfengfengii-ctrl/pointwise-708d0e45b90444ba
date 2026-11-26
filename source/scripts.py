from dataclasses import asdict, dataclass
import json
import sqlite3

from source.paragraphs import Paragraph, validate_ordered_paragraphs


@dataclass(frozen=True)
class ScriptDraft:
    script_id: str
    paragraphs: tuple[Paragraph, ...]


def create_draft_schema(db: sqlite3.Connection):
    db.execute('''CREATE TABLE IF NOT EXISTS drafts (
        script_id TEXT PRIMARY KEY,
        paragraphs_json TEXT NOT NULL
    )''')


def _draft_values(script_id, paragraphs):
    if not isinstance(script_id, str) or not script_id.strip() or script_id != script_id.strip():
        raise ValueError('稿号必填且首尾不得有空白')
    ordered = validate_ordered_paragraphs(paragraphs)
    return ScriptDraft(script_id, ordered), json.dumps([asdict(item) for item in ordered])


def save_draft(db: sqlite3.Connection, script_id, paragraphs):
    draft, serialized = _draft_values(script_id, paragraphs)
    with db:
        db.execute('''INSERT INTO drafts(script_id, paragraphs_json) VALUES (?, ?)
            ON CONFLICT(script_id) DO UPDATE SET paragraphs_json = excluded.paragraphs_json''',
                   (script_id, serialized))
    return draft


def insert_sample_draft_if_missing(db: sqlite3.Connection, script_id, paragraphs):
    _, serialized = _draft_values(script_id, paragraphs)
    with db:
        db.execute('''INSERT INTO drafts(script_id, paragraphs_json) VALUES (?, ?)
            ON CONFLICT(script_id) DO NOTHING''', (script_id, serialized))
    return get_draft(db, script_id)


def get_draft(db: sqlite3.Connection, script_id):
    row = db.execute('SELECT paragraphs_json FROM drafts WHERE script_id = ?', (script_id,)).fetchone()
    if row is None:
        raise KeyError(f'未知稿号 {script_id}')
    return ScriptDraft(script_id, tuple(Paragraph(**item) for item in json.loads(row[0])))


def list_script_ids(db: sqlite3.Connection):
    return [row[0] for row in db.execute('SELECT script_id FROM drafts ORDER BY script_id')]
