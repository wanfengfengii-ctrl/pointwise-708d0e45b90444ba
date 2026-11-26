from dataclasses import asdict, dataclass
import json
import sqlite3

from proof.layout import CaptionLayout, ProofLayout, build_layout
from proof.screen import ScreenSpec, fits_screen, make_screen_spec
from source.revisions import get_revision


@dataclass(frozen=True)
class ProofRecord:
    proof_id: int
    layout: ProofLayout
    approved: bool


class ProofStateError(ValueError):
    pass


def create_proof_schema(db: sqlite3.Connection):
    db.execute('''CREATE TABLE IF NOT EXISTS proofs (
        proof_id INTEGER PRIMARY KEY,
        revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
        layout_json TEXT NOT NULL,
        approved INTEGER NOT NULL DEFAULT 0 CHECK (approved IN (0, 1))
    )''')


def create_proof(db: sqlite3.Connection, revision_id, screen: ScreenSpec):
    if screen != make_screen_spec(screen.columns, screen.max_lines):
        raise ValueError('展屏规格名称与尺寸不符')
    layout = build_layout(get_revision(db, revision_id), screen)
    with db:
        cursor = db.execute('INSERT INTO proofs(revision_id, layout_json) VALUES (?, ?)',
                            (revision_id, json.dumps(asdict(layout))))
    return ProofRecord(cursor.lastrowid, layout, False)


def get_proof(db: sqlite3.Connection, proof_id):
    row = db.execute('SELECT * FROM proofs WHERE proof_id = ?', (proof_id,)).fetchone()
    if row is None:
        raise KeyError(f'未知校样号 {proof_id}')
    saved = json.loads(row['layout_json'])
    captions = tuple(CaptionLayout(item['paragraph_id'], item['source'], tuple(item['lines']))
                     for item in saved['captions'])
    layout = ProofLayout(row['revision_id'], ScreenSpec(**saved['screen']), captions, tuple(saved['diagnostics']))
    return ProofRecord(row['proof_id'], layout, bool(row['approved']))


def approve_proof(db: sqlite3.Connection, proof_id):
    proof = get_proof(db, proof_id)
    layout = proof.layout
    if not layout.captions or any(not fits_screen(item.lines, layout.screen) for item in layout.captions):
        raise ProofStateError('校样不能批准：' + '。'.join(layout.diagnostics))
    with db:
        db.execute('UPDATE proofs SET approved = 1 WHERE proof_id = ?', (proof_id,))
    return ProofRecord(proof.proof_id, proof.layout, True)


def get_approved_proof(db: sqlite3.Connection, proof_id):
    proof = get_proof(db, proof_id)
    if not proof.approved:
        raise ProofStateError('校样尚未批准')
    return proof
