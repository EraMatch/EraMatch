"""insert a data set into postgres."""

from datetime import datetime

from sqlalchemy import create_engine, func, select, text
from sqlmodel import SQLModel

from app import models

from . import results_adapter
from .core import ANCHOR
from .safety import ensure_safe, is_local


class AlreadyLoaded(RuntimeError):
    pass


def _sync_url(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://")


def _defaults() -> dict:
    """column defaults that live on the models, which plain inserts would skip."""
    out = {}
    for mapper in SQLModel._sa_registry.mappers:
        columns = {}
        for attr in mapper.column_attrs:
            field = mapper.class_.model_fields.get(attr.key)
            if field is None or field.is_required():
                continue
            value = field.get_default(call_default_factory=True)
            if isinstance(value, datetime):
                value = ANCHOR
            if value is not None:
                columns[attr.columns[0].name] = value
        out[mapper.local_table.name] = columns
    return out


def load(ds, url: str, replace: bool = False, allow_remote: bool = False) -> dict:
    ensure_safe(url, allow_remote)
    engine = create_engine(_sync_url(url))
    tables = SQLModel.metadata.sorted_tables
    defaults = _defaults()
    with engine.begin() as conn:
        orgs = models.Organization.__table__
        ids = [o["organization_id"] for o in ds.rows["organizations"]]
        existing = conn.execute(select(func.count()).select_from(orgs)).scalar()
        if existing:
            if not replace:
                raise AlreadyLoaded("the database already has data; use --replace on a throwaway database")
            if not is_local(url):
                raise AlreadyLoaded("--replace only empties a local database")
            names = ", ".join(f'"{t.name}"' for t in tables)
            conn.execute(text(f"TRUNCATE {names} CASCADE"))
        for table in tables:
            rows = ds.rows.get(table.name)
            if not rows:
                continue
            keys = {k for row in rows for k in row}
            fill = defaults.get(table.name, {})
            keys |= set(fill)
            conn.execute(table.insert(), [{k: row.get(k, fill.get(k)) for k in keys} for row in rows])
        written = results_adapter.write(conn, ds)
        loaded = conn.execute(select(func.count()).select_from(orgs).where(orgs.c.organization_id.in_(ids))).scalar()
    engine.dispose()
    return {"organizations": loaded, "rows": sum(map(len, ds.rows.values())), **written}
