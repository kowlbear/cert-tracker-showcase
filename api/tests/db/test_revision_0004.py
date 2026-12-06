"""네 번째 리비전: CRA 제품 분류 값 제한·판정 기록, 제외 근거 (ADR-016)."""

import os
from collections.abc import Iterator
from contextlib import contextmanager

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text

from tests.db.conftest import API_DIR, DEMO, OWNER, _recreate_db, _url, make_engine

COLS_SQL = """
    select table_name || '.' || column_name from information_schema.columns
     where table_schema = 'public'
       and ((table_name = 'product' and column_name like 'cra_class%')
         or (table_name = 'target_control' and column_name = 'exclusion_basis'))
     order by 1
"""


@contextmanager
def _clone(test_db: str, owner_engine: Engine, app_engine: Engine) -> Iterator[tuple[Config, str]]:
    name = f"{test_db}_r4"
    owner_engine.dispose()
    app_engine.dispose()
    _recreate_db(name, template=test_db)
    try:
        pw = os.environ.get("PGPASSWORD", "migrator-local-only")
        cfg = Config(str(API_DIR / "alembic.ini"))
        cfg.set_main_option("sqlalchemy.url", _url(OWNER, pw, name).render_as_string(False))
        yield cfg, name
    finally:
        admin = make_engine(OWNER, "postgres").execution_options(isolation_level="AUTOCOMMIT")
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_legacy_free_text_moves_to_notes_and_roundtrip(
    test_db: str, owner_engine: Engine, app_engine: Engine
) -> None:
    with _clone(test_db, owner_engine, app_engine) as (cfg, name):
        eng = make_engine(OWNER, name)
        with eng.connect() as c:
            head_cols = [r[0] for r in c.execute(text(COLS_SQL))]
        assert head_cols == [
            "product.cra_class",
            "product.cra_class_basis",
            "product.cra_class_decided_at",
            "product.cra_class_decided_by",
            "target_control.exclusion_basis",
        ]
        command.downgrade(cfg, "0003")
        with eng.begin() as c:
            assert [r[0] for r in c.execute(text(COLS_SQL))] == ["product.cra_class"]
            # 0003까지는 자유 텍스트였다
            c.execute(
                text(
                    "INSERT INTO product (organization_id, code, name, type, cra_class, notes) VALUES "
                    "(:o,'L-1','옛 값','digital_product','Class I',NULL),"
                    "(:o,'L-2','옛 값+메모','digital_product','중요 1등급','기존 메모'),"
                    "(:o,'L-3','올바른 값','digital_product','important_1',NULL)"
                ),
                {"o": str(DEMO)},
            )
        command.upgrade(cfg, "head")
        with eng.connect() as c:
            rows = dict(
                (r.code, (r.cra_class, r.notes))
                for r in c.execute(
                    text("SELECT code, cra_class, notes FROM product WHERE code LIKE 'L-%'")
                )
            )
        assert rows["L-1"] == (None, "[이전 CRA 분류 값: Class I]")
        assert rows["L-2"] == (None, "기존 메모 [이전 CRA 분류 값: 중요 1등급]")
        assert rows["L-3"] == ("important_1", None)
        command.downgrade(cfg, "0003")
        command.upgrade(cfg, "head")
        with eng.connect() as c:
            assert [r[0] for r in c.execute(text(COLS_SQL))] == head_cols
        eng.dispose()
