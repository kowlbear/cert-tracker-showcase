"""여섯 번째 리비전: 인증 방식에 TÜV SÜD 자체 인증(TUVSUD_mark) 추가 (ADR-017).

certification_target.scheme CHECK 제약에 'TUVSUD_mark'를 더한다. 기존 'TUV_mark'(인증기관 마크 일반)는 그대로 둔다.
첫 리비전이 schema.sql을 그대로 실행하므로 제약 이름은 PostgreSQL 기본 이름(certification_target_scheme_check)이다.
스킴별 규칙 검사는 서비스 계층(app/services/scheme_rules.py)이 한다.
downgrade는 TUVSUD_mark 목표가 남아 있으면 제약 추가에서 실패한다(데이터를 임의로 바꾸지 않는다).
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

_OLD = "('ISASecure_SDLA','ISASecure_CSA','ISASecure_SSA','IECEE_CB','TUV_mark','self_assessment')"
_NEW = (
    "('ISASecure_SDLA','ISASecure_CSA','ISASecure_SSA','IECEE_CB','TUV_mark','TUVSUD_mark',"
    "'self_assessment')"
)


def _replace_check(values: str) -> None:
    op.execute(
        f"""
        ALTER TABLE certification_target
          DROP CONSTRAINT certification_target_scheme_check,
          ADD CONSTRAINT certification_target_scheme_check CHECK (scheme IN {values})
        """  # noqa: S608 (모듈 상수)
    )


def upgrade() -> None:
    _replace_check(_NEW)


def downgrade() -> None:
    _replace_check(_OLD)
