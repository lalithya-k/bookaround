"""Read-only local release checks. Reports flags/paths, never credential values."""
import json
import os
from pathlib import Path
import re
import subprocess

from app.database import get_connection
from app.migrations import migration_files


def main():
    root=Path(__file__).resolve().parents[3]
    tracked=subprocess.check_output(['git','ls-files','-z'],cwd=root).decode().split('\0')
    secret_names=['JWT_SECRET_KEY','HANDOVER_PIN_SECRET','SARVAM_API_KEY','GEOAPIFY_API_KEY','RAZORPAY_KEY_SECRET','RAZORPAY_WEBHOOK_SECRET','DB_PASSWORD','DATABASE_URL']
    values={name:os.getenv(name,'') for name in secret_names}
    values={name:value for name,value in values.items() if len(value)>=16 and not value.startswith('replace_')}
    tracked_env=[name for name in tracked if Path(name).name.startswith('.env') and not name.endswith('.example')]
    hits=[]
    paths=[root/name for name in tracked if name]+list((root/'frontend'/'dist').rglob('*.js'))
    for path in paths:
        if not path.is_file():continue
        try:text=path.read_text(encoding='utf-8')
        except (UnicodeError,OSError):continue
        for name,value in values.items():
            if value in text:hits.append({'path':str(path.relative_to(root)),'configured_secret':name})
        if re.search(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',text):
            hits.append({'path':str(path.relative_to(root)),'private_key_header':True})
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('SELECT version FROM schema_migrations');applied={r[0] for r in cursor.fetchall()}
        cursor.execute('SELECT (SELECT count(*) FROM books),(SELECT count(*) FROM book_embedding)');catalogue,embeddings=cursor.fetchone()
    pending=[p.name for p in migration_files() if p.name not in applied]
    bundles=list((root/'frontend'/'dist').rglob('*.js'))
    loopback=any('http://127.0.0.1:8000' in p.read_text(encoding='utf-8') for p in bundles)
    https_origin=any(value.strip().startswith('https://') for value in os.getenv('CORS_ALLOWED_ORIGINS','').split(','))
    report={'tracked_environment_files':tracked_env,'credential_or_key_matches':hits,
        'scan_scope':'Tracked UTF-8 files and built JS; exact configured non-placeholder secret values >=16 characters plus private-key headers. Short/generic values and comprehensive secret detection are not certified.',
        'migrations_applied':len(applied),'migrations_pending':pending,'catalogue_records':catalogue,'embedding_records':embeddings,
        'built_frontend_present':bool(bundles),'built_frontend_uses_loopback_api':loopback,'https_cors_origin_configured':https_origin,
        'jwt_non_placeholder_32_plus':len(os.getenv('JWT_SECRET_KEY',''))>=32 and not os.getenv('JWT_SECRET_KEY','').startswith('replace_'),
        'deployment_verified':False,'blockers':['Public HTTPS hosting, production secrets/CORS/API URL and deployed smoke tests are not verified.',
            'Production database TLS/backups/restore/monitoring and shared edge rate limits are not verified.',
            'Paid production is blocked by the existing test-mode-only Razorpay adapter and unverified funded refund/settlement/deployed webhook delivery.'],
        'notes':['This audit performs no deployment or database writes.',
            'Production requires APP_ENV=production, DATABASE_URL and explicit DB_SSLMODE; see DEPLOYMENT.md. No deployment migration was added.']}
    if loopback:report['blockers'].append('The current production-build artifact targets localhost; rebuild with the deployment VITE_API_URL before publishing.')
    if not https_origin:report['blockers'].append('No approved production HTTPS CORS origin was found in local configuration.')
    output=root/'logs'/'release-configuration-audit.json';output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))
    if tracked_env or hits or pending:raise SystemExit('Release audit found items requiring review; see safe report paths/flags.')


if __name__=='__main__':main()
