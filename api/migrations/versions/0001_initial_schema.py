"""첫 리비전: db/schema.sql과 db/schema_search.sql을 그대로 실행한다(재작성 금지).

SQL 파일 위치: 환경 변수 DB_SQL_DIR(컨테이너는 /kit/db), 없으면 저장소의 db/.
파일에 %가 들어 있으므로 파라미터 없는 단순 쿼리로 드라이버에 직접 보낸다.
"""

import os
from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _sql_dir() -> Path:
    env = os.environ.get("DB_SQL_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[3] / "db"


def upgrade() -> None:
    raw = op.get_bind().connection.driver_connection
    for name in ("schema.sql", "schema_search.sql"):
        raw.execute((_sql_dir() / name).read_text(encoding="utf-8"))


def downgrade() -> None:
    raise NotImplementedError("첫 리비전은 되돌리지 않는다(새 DB로 다시 만든다)")
