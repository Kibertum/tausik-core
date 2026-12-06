"""Durable bounded-delivery identity, bindings and reserved operations."""

MIGRATION_V91 = [
    """CREATE TABLE IF NOT EXISTS delivery_packages (
        candidate_id TEXT PRIMARY KEY,
        contract_json TEXT NOT NULL,
        review_limit INTEGER NOT NULL CHECK(review_limit>0),
        verify_limit INTEGER NOT NULL CHECK(verify_limit>0),
        failure_limit INTEGER NOT NULL CHECK(failure_limit>0),
        created_at TEXT NOT NULL
)""",
    """CREATE TABLE IF NOT EXISTS delivery_members (
        task_id INTEGER PRIMARY KEY REFERENCES tasks(id) ON DELETE RESTRICT,
        candidate_id TEXT NOT NULL REFERENCES delivery_packages(candidate_id)
)""",
    """CREATE TABLE IF NOT EXISTS delivery_operations (
        operation_id TEXT PRIMARY KEY,
        candidate_id TEXT NOT NULL REFERENCES delivery_packages(candidate_id),
        kind TEXT NOT NULL CHECK(kind IN ('review','verify')),
        operation_key TEXT NOT NULL,
        owner_session INTEGER NOT NULL REFERENCES sessions(id),
        state TEXT NOT NULL CHECK(state IN ('running','passed','failed')),
        result_json TEXT,
        created_at TEXT NOT NULL,
        UNIQUE(candidate_id,kind,operation_key)
)""",
    "CREATE UNIQUE INDEX IF NOT EXISTS delivery_one_running ON delivery_operations(candidate_id,kind) "
    "WHERE state='running'",
]
