from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from . import models  # noqa: F401  (registra as tabelas)
from .db import Base, engine, ensure_columns

BACKEND = Path(__file__).resolve().parents[1]


def run_migrations() -> None:
    """Cria/atualiza o banco. Bancos criados antes do Alembic são completados e marcados como atuais."""
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    tables = set(inspect(engine).get_table_names())
    if "investigations" in tables and "alembic_version" not in tables:
        Base.metadata.create_all(engine)     # tabelas novas
        ensure_columns()                     # colunas novas
        command.stamp(cfg, "head")
        return
    command.upgrade(cfg, "head")
