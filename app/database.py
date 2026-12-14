import logging
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import settings

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SECONDS = 30


def _direct_database_url(url: str) -> str:
    """Neon pooler URLs can hang on DDL; use the direct endpoint for migrations."""
    return url.replace("-pooler.", ".")


engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _get_alembic_config():
    from alembic.config import Config

    root = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    migration_url = _direct_database_url(settings.database_url)
    alembic_cfg.set_main_option("sqlalchemy.url", migration_url)
    return alembic_cfg


def _is_at_head() -> bool:
    alembic_cfg = _get_alembic_config()
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(alembic_cfg)
    head = script.get_current_head()
    if not head:
        return True

    try:
        with engine.connect() as connection:
            current = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar()
        return current == head
    except Exception:
        return False


def run_migrations() -> None:
    from alembic import command

    logger.info("Checking database migration status...")
    alembic_cfg = _get_alembic_config()

    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    if "alembic_version" not in table_names and "users" in table_names:
        logger.info("Existing schema detected without Alembic version; stamping head")
        command.stamp(alembic_cfg, "head")
        return

    if _is_at_head():
        logger.info("Database schema already at head; skipping migration")
        return

    logger.info("Applying Alembic migrations (using direct DB endpoint)...")
    command.upgrade(alembic_cfg, "head")
    logger.info("Alembic migrations applied")


def create_tables():
    from app.models import Base as ModelsBase

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    tables = [
        table
        for table in ModelsBase.metadata.sorted_tables
        if table.name not in existing_tables
    ]
    if not tables:
        return
    try:
        ModelsBase.metadata.create_all(bind=engine, tables=tables, checkfirst=True)
    except ProgrammingError as exc:
        if "already exists" not in str(exc):
            raise


def init_database() -> None:
    logger.info("Initializing database...")
    if settings.auto_migrate:
        run_migrations()
    else:
        create_tables()
    logger.info("Database initialized")


def check_database_connection() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
