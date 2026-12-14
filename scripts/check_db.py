import time
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
import os

load_dotenv()
url = os.environ["DATABASE_URL"]
direct = url.replace("-pooler.", ".")

for label, db_url in [("pooler", url), ("direct", direct)]:
    engine = create_engine(db_url, connect_args={"connect_timeout": 15})
    start = time.time()
    try:
        with engine.connect() as conn:
            print(f"{label}: connected in {time.time() - start:.2f}s")
            tables = conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' ORDER BY 1"
                )
            ).fetchall()
            print(f"{label}: tables = {[t[0] for t in tables]}")
            if any(t[0] == "alembic_version" for t in tables):
                version = conn.execute(
                    text("SELECT version_num FROM alembic_version")
                ).fetchall()
                print(f"{label}: alembic_version = {version}")
    except Exception as exc:
        print(f"{label}: FAILED ({time.time() - start:.2f}s) -> {exc}")
