"""DB 뷰의 가벼운 테이블 표현. 진척 숫자는 이 두 뷰에서만 읽는다(파이썬에서 다시 계산하지 않는다).

뷰는 security_invoker라 호출 세션의 RLS(회사 격리)가 그대로 적용된다.
"""

from sqlalchemy import column, table

v_target_progress = table(
    "v_target_progress",
    column("organization_id"),
    column("target_id"),
    column("target_code"),
    column("name"),
    column("total"),
    column("done"),
    column("progress_pct"),
    column("gap_count"),
)

v_target_group_progress = table(
    "v_target_group_progress",
    column("organization_id"),
    column("target_id"),
    column("group_code"),
    column("group_name_ko"),
    column("total"),
    column("done"),
    column("excluded"),
    column("progress_pct"),
    column("level_target"),
    column("level_achieved"),
)
