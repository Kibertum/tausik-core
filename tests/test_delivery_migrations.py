"""Upgrade preserves reserved attempts and adds a deadline without renewal."""

import json
import re
import sqlite3

import pytest

from backend_migrations_v91 import MIGRATION_V91
from backend_migrations_v92 import MIGRATION_V92
from backend_migrations_v93 import MIGRATION_V93
from test_delivery_budget import delivery as delivery


@pytest.mark.parametrize(
    "table",
    re.findall(
        r"CREATE TABLE IF NOT EXISTS ([a-z_]+)",
        "\n".join(MIGRATION_V91 + MIGRATION_V92 + MIGRATION_V93),
    ),
)
def test_delivery_canonical_fixture_recreates_exactly_its_production_table(table):
    from backend_schema import SCHEMA_SQL
    from conftest import canonical_ddl

    with sqlite3.connect(":memory:") as production, sqlite3.connect(":memory:") as fixture:
        production.executescript(SCHEMA_SQL)
        fixture.executescript(canonical_ddl(table))
        tables = fixture.execute(
            "SELECT name,sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        assert (
            tables
            == production.execute(
                "SELECT name,sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchall()
        )
        assert fixture.execute(f"PRAGMA foreign_key_list({table})").fetchall() == (
            production.execute(f"PRAGMA foreign_key_list({table})").fetchall()
        )


def test_v91_to_v92_preserves_candidate_operations_and_backfills_original_deadline(delivery):
    svc, _ = delivery
    conn = svc.be._conn
    for sql in MIGRATION_V91:
        conn.execute(sql)
    conn.execute(
        "INSERT INTO delivery_packages(candidate_id,contract_json,review_limit,verify_limit,failure_limit,created_at) "
        "VALUES('old',?,2,2,2,'2026-01-01T00:00:00Z')",
        (json.dumps({"scope": "old"}),),
    )
    session = svc.be.session_current()["id"]
    conn.execute(
        "INSERT INTO delivery_operations(operation_id,candidate_id,kind,operation_key,owner_session,state,created_at) "
        "VALUES('running','old','verify','native-worker',?,'running','2026-01-01T00:01:00Z')",
        (session,),
    )
    for sql in MIGRATION_V92:
        conn.execute(sql)
    row = conn.execute(
        "SELECT contract_json FROM delivery_packages WHERE candidate_id='old'"
    ).fetchone()
    assert json.loads(row[0])["deadline"] == "2026-01-01T02:30:00Z"
    assert conn.execute(
        "SELECT operation_key,state FROM delivery_operations WHERE operation_id='running'"
    ).fetchone()[:] == ("native-worker", "running")
    # Reapplying the additive upgrade never renews the deadline.
    for sql in MIGRATION_V92:
        conn.execute(sql)
    assert (
        conn.execute(
            "SELECT contract_json FROM delivery_packages WHERE candidate_id='old'"
        ).fetchone()[0]
        == row[0]
    )


def test_v93_replay_preserves_original_contract_and_reserved_work(delivery):
    from delivery_budget import create, reserve, projection
    from delivery_observation import observe

    svc, _ = delivery
    create(svc, "work", review_limit=2, verify_limit=2)
    observe(svc, "work")
    reserve(svc.be._conn, "work", "verify", "original-worker")
    before = projection(svc.be._conn, "work")
    for sql in MIGRATION_V93:
        svc.be._conn.execute(sql)
    assert projection(svc.be._conn, "work") == before
