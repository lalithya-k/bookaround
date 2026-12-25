from app.database import get_connection
from app.migrations import run_migrations


def test_migrations_are_complete_and_idempotent(isolated_test_database):
    assert run_migrations() == []

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT version FROM schema_migrations ORDER BY version")
            assert [row[0] for row in cursor.fetchall()] == [
                "001_baseline.sql",
                "002_user_auth.sql",
            ]

            cursor.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'users'
                """
            )
            columns = {row[0] for row in cursor.fetchall()}
            assert {"email", "password_hash"}.issubset(columns)
