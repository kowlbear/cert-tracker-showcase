"""네 번째 리비전: CRA 제품 분류 값 제한·판정 기록, 제외 근거 (ADR-016).

- product.cra_class를 default·important_1·important_2·critical로 제한한다. 자유 텍스트로 들어 있던 다른 값은
  지우지 않고 notes 끝에 "[이전 CRA 분류 값: …]"으로 옮긴 뒤 비운다(미판정).
  downgrade는 열·제약만 지우고, notes로 옮긴 옛 값을 cra_class로 되돌리지 않는다.
- product에 판정 근거·판정자·판정 시각을 추가한다. 분류가 있으면 근거가 있어야 한다는 규칙은 서비스 계층이 지킨다
  (옮겨 온 기존 행 때문에 DB 제약으로 두지 않는다).
- target_control.exclusion_basis(not_applicable|scope)를 추가한다. 기존 제외 행은 근거를 알 수 없어 NULL로 둔다.
- 스킴·표준·수준 조합 검사는 서비스 계층(app/services/scheme_rules.py)에서 한다. 기존 시드 목표와
  충돌하므로 DB 제약으로 두지 않는다.
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

_CLASSES = "('default','important_1','important_2','critical')"


def upgrade() -> None:
    op.execute(
        f"""
        UPDATE product
           SET notes = concat_ws(' ', notes, '[이전 CRA 분류 값: ' || cra_class || ']'),
               cra_class = NULL
         WHERE cra_class IS NOT NULL AND cra_class NOT IN {_CLASSES}
        """  # noqa: S608 (모듈 상수)
    )
    op.execute(
        f"""
        ALTER TABLE product
          ADD CONSTRAINT product_cra_class_check CHECK (cra_class IS NULL OR cra_class IN {_CLASSES}),
          ADD COLUMN cra_class_basis text,
          ADD COLUMN cra_class_decided_by uuid REFERENCES member(id),
          ADD COLUMN cra_class_decided_at timestamptz
        """
    )
    op.execute(
        """
        ALTER TABLE target_control
          ADD COLUMN exclusion_basis text
              CHECK (exclusion_basis IS NULL OR exclusion_basis IN ('not_applicable','scope'))
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE target_control DROP COLUMN exclusion_basis")
    op.execute(
        """
        ALTER TABLE product
          DROP CONSTRAINT product_cra_class_check,
          DROP COLUMN cra_class_basis,
          DROP COLUMN cra_class_decided_by,
          DROP COLUMN cra_class_decided_at
        """
    )
