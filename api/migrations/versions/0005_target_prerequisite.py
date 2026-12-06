"""다섯 번째 리비전: 인증 목표의 선행 목표 (ADR-016 C10).

4-2 제품 목표가 어느 4-1 개발 프로세스 목표를 전제로 하는지 연결한다. ISASecure CSA·SSA는 ISASecure SDLA 목표를
선행으로 요구하고(동시 진행 허용), 그 밖의 스킴은 선택이다. 규칙 검사는 서비스 계층(scheme_rules.py)이 한다.
자기 자신은 연결할 수 없다(CHECK). 같은 회사의 목표만 연결된다: FK는 회사를 검사하지 않고 RLS도 우회하므로
트리거가 막는다(호출자 권한으로 돌려 app_user는 RLS 아래에서 보이는 행만 선행 후보가 된다).
선행 목표를 지우는 경로는 없지만, 지워지면 연결만 끊는다(ON DELETE SET NULL).
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE certification_target
          ADD COLUMN prerequisite_target_id uuid
              REFERENCES certification_target(id) ON DELETE SET NULL,
          ADD CONSTRAINT certification_target_prerequisite_not_self
              CHECK (prerequisite_target_id IS NULL OR prerequisite_target_id <> id)
        """
    )
    op.execute(
        """
        CREATE FUNCTION certification_target_prerequisite_same_org() RETURNS trigger AS $$
        BEGIN
            IF NEW.prerequisite_target_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM certification_target p
                 WHERE p.id = NEW.prerequisite_target_id
                   AND p.organization_id = NEW.organization_id
            ) THEN
                RAISE EXCEPTION 'prerequisite target must belong to the same organization'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_target_prerequisite_same_org
            BEFORE INSERT OR UPDATE OF prerequisite_target_id, organization_id
            ON certification_target
            FOR EACH ROW EXECUTE FUNCTION certification_target_prerequisite_same_org()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER trg_target_prerequisite_same_org ON certification_target")
    op.execute("DROP FUNCTION certification_target_prerequisite_same_org()")
    op.execute(
        """
        ALTER TABLE certification_target
          DROP CONSTRAINT certification_target_prerequisite_not_self,
          DROP COLUMN prerequisite_target_id
        """
    )
