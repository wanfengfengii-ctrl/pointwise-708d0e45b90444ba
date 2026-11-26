import sqlite3

from proof.approval import get_approved_proof
from release.archive import allocate_release_number, store_release
from release.package import build_package


def publish_release(db: sqlite3.Connection, proof_id: int):
    with db:
        db.execute('BEGIN IMMEDIATE')
        proof = get_approved_proof(db, proof_id)
        number = allocate_release_number(db)
        package = build_package(f'R{number}', proof.layout)
        store_release(db, number, package)
    return package
