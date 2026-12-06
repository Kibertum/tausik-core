"""Append-only owner budget additions; original contracts and usage never change."""

MIGRATION_V93 = [
    """CREATE TABLE IF NOT EXISTS delivery_amendments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        candidate_id TEXT NOT NULL REFERENCES delivery_packages(candidate_id),
        authorization_id TEXT NOT NULL UNIQUE,
        owner_session INTEGER NOT NULL REFERENCES sessions(id),
        payload_json TEXT NOT NULL,
        created_at TEXT NOT NULL
)""",
    """CREATE TRIGGER IF NOT EXISTS delivery_amendments_no_update
        BEFORE UPDATE ON delivery_amendments BEGIN
        SELECT RAISE(ABORT,'delivery amendments are append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS delivery_amendments_no_delete
        BEFORE DELETE ON delivery_amendments BEGIN
        SELECT RAISE(ABORT,'delivery amendments are append-only'); END""",
]
