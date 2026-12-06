"""Per-session actual-state observations for bounded delivery."""

MIGRATION_V92 = [
    "UPDATE delivery_packages SET contract_json=json_set(contract_json,'$.deadline',"
    "strftime('%Y-%m-%dT%H:%M:%SZ',created_at,'+150 minutes')) "
    "WHERE json_extract(contract_json,'$.deadline') IS NULL",
    """CREATE TABLE IF NOT EXISTS delivery_calls (
        candidate_id TEXT NOT NULL REFERENCES delivery_packages(candidate_id),
        invocation_id TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        PRIMARY KEY(candidate_id,invocation_id)
)""",
    """CREATE TABLE IF NOT EXISTS delivery_observations (
        candidate_id TEXT NOT NULL REFERENCES delivery_packages(candidate_id),
        session_id INTEGER NOT NULL REFERENCES sessions(id),
        snapshot TEXT NOT NULL,
        observed_at TEXT NOT NULL,
        PRIMARY KEY(candidate_id,session_id)
)""",
]
