import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")



def get_connection(*, dbname: str | None = None, autocommit: bool = False):
    options = {"autocommit": autocommit, "connect_timeout": 10}
    sslmode = os.getenv("DB_SSLMODE")
    if sslmode:
        options["sslmode"] = sslmode
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        # Explicit overrides keep disposable test/evaluation databases isolated.
        if dbname or os.getenv("DB_NAME"):
            options["dbname"] = dbname or os.getenv("DB_NAME")
        return psycopg.connect(database_url, **options)
    return psycopg.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=dbname or os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        **options,
    )
