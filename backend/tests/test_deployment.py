import copy

import pytest

from app import database
from app.catalogue.transfer import content_digest, export_bundle, import_bundle, validate_bundle
from app.database import get_connection
from app.deployment import validate_production
from app.discovery.embeddings import DIMENSIONS, INPUT_VERSION, MODEL_ID, MODEL_VERSION
from app.discovery.pipeline import build_book_input, hash_input


def seed_catalogue():
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("INSERT INTO books(title,authors,subjects,metadata_source,is_manual) VALUES ('A catalogue book',ARRAY['Author'],ARRAY['Science'],'OPEN_LIBRARY',false) RETURNING book_id,metadata_updated_at")
        book_id, updated = cursor.fetchone()
        cursor.execute("INSERT INTO books(title) VALUES ('Excluded test book')")
        digest = hash_input(build_book_input('A catalogue book', ['Author'], ['Science'], None))
        cursor.execute("""INSERT INTO book_embedding(book_id,model_id,model_version,input_version,input_hash,dimensions,embedding,source_metadata_updated_at)
                       VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
                       (book_id, MODEL_ID, MODEL_VERSION, INPUT_VERSION, digest, DIMENSIONS, [1.0] + [0.0] * 767, updated))
    return book_id


def test_catalogue_transfer_roundtrip_and_privacy():
    book_id = seed_catalogue()
    with get_connection() as conn:
        bundle = export_bundle(conn)
    assert len(bundle['payload']['books']) == 1
    assert bundle['payload']['books'][0]['book_id'] == book_id
    assert set(bundle['payload']) == {'books', 'embeddings'}
    with get_connection() as conn:
        with pytest.raises(ValueError, match='freshly migrated'):
            import_bundle(conn, bundle, dry_run=False)
    # Only the disposable test database is cleared, never application data.
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute('DELETE FROM book_embedding')
        cursor.execute('DELETE FROM books')
    with get_connection() as conn:
        assert import_bundle(conn, bundle)['dry_run']
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute('SELECT count(*) FROM books')
        assert cursor.fetchone()[0] == 0
    with get_connection() as conn:
        assert import_bundle(conn, bundle, dry_run=False)['books'] == 1
    with get_connection() as conn:
        assert export_bundle(conn) == bundle
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("INSERT INTO books(title) VALUES('Next book') RETURNING book_id")
        assert cursor.fetchone()[0] > book_id
        cursor.execute('SELECT count(*) FROM users')
        assert cursor.fetchone()[0] == 0


def test_transfer_rejects_corruption_private_fields_and_stale_vectors():
    seed_catalogue()
    with get_connection() as conn:
        original = export_bundle(conn)
    corrupt = copy.deepcopy(original)
    corrupt['payload']['books'][0]['title'] = 'Changed'
    with pytest.raises(ValueError, match='checksum'):
        validate_bundle(corrupt)
    corrupt['sha256'] = content_digest(corrupt['payload'])
    with pytest.raises(ValueError, match='Stale'):
        validate_bundle(corrupt)
    corrupt = copy.deepcopy(original)
    corrupt['payload']['books'][0]['email'] = 'private@example.com'
    corrupt['sha256'] = content_digest(corrupt['payload'])
    with pytest.raises(ValueError):
        validate_bundle(corrupt)
    corrupt = copy.deepcopy(original)
    corrupt['payload']['embeddings'][0]['embedding'] = [0.0] * 768
    corrupt['sha256'] = content_digest(corrupt['payload'])
    with pytest.raises(Exception, match='zero vector'):
        validate_bundle(corrupt)


def test_transfer_refuses_target_with_private_records():
    seed_catalogue()
    with get_connection() as conn:
        bundle = export_bundle(conn)
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute('DELETE FROM book_embedding')
        cursor.execute('DELETE FROM books')
        cursor.execute("INSERT INTO users(username,name,email,password_hash) VALUES('existing','Existing','existing@example.com','not-a-real-hash')")
    with get_connection() as conn:
        with pytest.raises(ValueError, match='freshly migrated'):
            import_bundle(conn, bundle, dry_run=False)


def test_database_url_preserves_database_override_and_tls(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'postgresql://user:password@host/railway')
    monkeypatch.setenv('DB_NAME', 'bookaround_test_override')
    monkeypatch.setenv('DB_SSLMODE', 'require')
    calls = []
    monkeypatch.setattr(database.psycopg, 'connect', lambda *a, **kw: calls.append((a, kw)))
    database.get_connection()
    assert calls[-1][1]['dbname'] == 'bookaround_test_override'
    assert calls[-1][1]['sslmode'] == 'require'
    database.get_connection(dbname='explicit_database')
    assert calls[-1][1]['dbname'] == 'explicit_database'
    monkeypatch.delenv('DB_NAME')
    database.get_connection()
    assert 'dbname' not in calls[-1][1]


def test_production_settings_fail_closed(monkeypatch):
    monkeypatch.setenv('APP_ENV', 'production')
    for name in ('JWT_SECRET_KEY', 'HANDOVER_PIN_SECRET', 'SARVAM_API_KEY', 'GEOAPIFY_API_KEY',
                 'RAZORPAY_KEY_SECRET', 'RAZORPAY_WEBHOOK_SECRET'):
        monkeypatch.setenv(name, name + '-test-only-value-12345678901234567890')
    monkeypatch.setenv('RAZORPAY_KEY_ID', 'rzp_test_configured')
    monkeypatch.setenv('DATABASE_URL', 'postgresql://user:password@host/railway')
    monkeypatch.setenv('DB_SSLMODE', 'require')
    monkeypatch.setenv('CORS_ALLOWED_ORIGINS', 'https://bookaround.vercel.app')
    validate_production()
    for origin in ('*', 'http://localhost:5173', 'https://bookaround.vercel.app/', ''):
        monkeypatch.setenv('CORS_ALLOWED_ORIGINS', origin)
        with pytest.raises(RuntimeError, match='CORS_ALLOWED_ORIGINS'):
            validate_production()


def test_readiness_checks_migrations_and_hides_database_errors(client, monkeypatch):
    assert client.get('/health').status_code == 200
    assert client.get('/ready').status_code == 200
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("DELETE FROM schema_migrations WHERE version='016_reading_retention.sql'")
    try:
        assert client.get('/ready').status_code == 503
    finally:
        with get_connection() as conn, conn.cursor() as cursor:
            cursor.execute("INSERT INTO schema_migrations(version) VALUES('016_reading_retention.sql')")
    def unavailable():
        raise RuntimeError('sensitive connection details')
    monkeypatch.setattr('app.main.get_connection', unavailable)
    result = client.get('/ready')
    assert result.status_code == 503
    assert 'sensitive' not in result.text
