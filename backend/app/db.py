import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

ROOT = Path(__file__).resolve().parents[2]          # pasta sophia/
DB_URL = os.getenv("SOPHIA_DB_URL") or f"sqlite:///{(ROOT / 'data' / 'sophia.db').as_posix()}"

_url = make_url(DB_URL)
if _url.drivername.startswith("sqlite") and _url.database and _url.database != ":memory:":
    Path(_url.database).parent.mkdir(parents=True, exist_ok=True)   # cria data/ na primeira execução

engine = create_engine(DB_URL, connect_args={"check_same_thread": False}, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_columns():
    """Só para bancos criados antes do Alembic: adiciona colunas que faltam."""
    from sqlalchemy import Integer, inspect, text
    insp = inspect(engine)
    for table in Base.metadata.sorted_tables:
        if not insp.has_table(table.name):
            continue
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name in have:
                continue
            default = "DEFAULT 0" if isinstance(col.type, Integer) else "DEFAULT ''"
            if col.nullable and col.default is None:
                default = ""
            with engine.begin() as c:
                c.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(engine.dialect)} {default}"))
