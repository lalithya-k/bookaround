import os
import uuid

import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from app.database import get_connection
from app.migrations import run_migrations


TEST_DATABASE_PREFIX = "bookaround_test_"
os.environ["JWT_SECRET_KEY"] = "bookaround-test-secret-key-not-for-production"
os.environ["JWT_ACCESS_TOKEN_MINUTES"] = "15"


@pytest.fixture(scope="session", autouse=True)
def isolated_test_database():
    original_database = os.environ.get("DB_NAME")
    if not original_database:
        raise RuntimeError("DB_NAME must be configured before running tests")

    test_database = f"{TEST_DATABASE_PREFIX}{uuid.uuid4().hex[:12]}"

    with get_connection(dbname=original_database, autocommit=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                sql.SQL("CREATE DATABASE {}").format(sql.Identifier(test_database))
            )

    os.environ["DB_NAME"] = test_database

    try:
        run_migrations()
        yield test_database
    finally:
        os.environ["DB_NAME"] = original_database
        with get_connection(dbname=original_database, autocommit=True) as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = %s AND pid <> pg_backend_pid()
                    """,
                    (test_database,),
                )
                cursor.execute(
                    sql.SQL("DROP DATABASE {}").format(sql.Identifier(test_database))
                )


@pytest.fixture(autouse=True)
def clean_test_data(isolated_test_database):
    from app.services.auth_limits import _attempts
    _attempts.clear()
    if not os.environ["DB_NAME"].startswith(TEST_DATABASE_PREFIX):
        raise RuntimeError("Refusing to clean a non-test database")

    yield

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                TRUNCATE TABLE
                    borrow_message,
                    borrow_conversation,
                    razorpay_webhook_event,
                    lender_earning,
                    payment_transaction,
                    borrow_transaction,
                    copy_image,
                    physical_copy,
                    user_book,
                    books,
                    users
                RESTART IDENTITY CASCADE
                """
            )


@pytest.fixture
def client(isolated_test_database):
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def mock_background_memory_provider(monkeypatch):
    # Automated tests never spend live provider quota through post-response tasks.
    from app.discovery.llm import StructuredCompletion
    from app.schemas.memory import MemoryExtraction
    class EmptyMemoryChat:
        def complete_structured(self, **kwargs):
            return StructuredCompletion(MemoryExtraction(memories=[]),0,0,0,0)
    monkeypatch.setattr('app.services.reading_memories.SarvamChatService', lambda **kw: EmptyMemoryChat())


@pytest.fixture(autouse=True)
def mock_reading_text_services(monkeypatch):
    # No newly added identification/translation calls may escape automated tests.
    from app.services.reading_voice import ReadingTextService
    async def identify(self,text):
        return 'en-IN'
    async def translate(self,text,source,target):
        return 'Translated '+text
    monkeypatch.setattr(ReadingTextService,'identify',identify)
    monkeypatch.setattr(ReadingTextService,'translate',translate)
