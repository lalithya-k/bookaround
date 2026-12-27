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
                "003_p2p_lifecycle.sql",
                "004_p2p_integrity_guards.sql",
                "005_razorpay_payments.sql",
            "006_exchange_coordination.sql",
            "007_user_location_name.sql",
            "008_persistent_catalogue.sql",
            "009_book_embeddings.sql",
            "010_community_bookshelf.sql",
            "011_reading_companion.sql",
            "012_reading_memories.sql",
            "013_reading_voice_usage.sql",
            "014_community_social.sql",
            "015_comment_duplicate_key.sql",
            "016_reading_retention.sql",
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

            cursor.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = 'borrow_transaction'
                """
            )
            borrow_columns = {row[0] for row in cursor.fetchall()}
            assert {
                "requested_start_date",
                "requested_end_date",
                "payment_status",
            }.issubset(borrow_columns)

            cursor.execute(
                """
                SELECT indexname FROM pg_indexes
                WHERE schemaname = 'public'
                  AND indexname = 'uq_one_reserved_or_active_loan_per_copy'
                """
            )
            assert cursor.fetchone() is not None

            cursor.execute(
                """
                SELECT table_name FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name IN (
                    'payment_transaction', 'razorpay_webhook_event', 'lender_earning'
                )
                """
            )
            assert {row[0] for row in cursor.fetchall()} == {
                "payment_transaction", "razorpay_webhook_event", "lender_earning"
            }
