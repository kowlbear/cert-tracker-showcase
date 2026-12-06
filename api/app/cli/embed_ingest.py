"""임베딩 적재 명령: control -> control_embedding, evidence -> evidence_embedding (embed 별칭).

    python -m app.cli.embed_ingest                       # 요구사항(공용 카탈로그)만
    python -m app.cli.embed_ingest --org <회사 UUID> ...  # + 그 회사의 증적
    python -m app.cli.embed_ingest --force               # 내용이 같아도 전부 다시 임베딩

계정·컨텍스트(CLAUDE.md 절대 규칙 2):
- 앱과 같은 DATABASE_URL(app_user)로 돈다. 마이그레이션 계정을 쓰지 않는다.
- control·control_embedding 은 RLS가 없는 공용 테이블이고 app_user 에게 쓰기 권한이 있다
  (schema_search.sql GRANT). 회사 컨텍스트는 nil UUID로 건다(회사 데이터는 0건으로 보인다).
- evidence·evidence_embedding 은 RLS 대상이다. 회사마다 org_session(app.current_org=그 회사)으로
  읽고 쓴다. app_user 는 organization 을 회사 밖에서 나열할 수 없으므로 대상 회사는 --org 로 받는다.
  RLS WITH CHECK 때문에 다른 회사 행은 읽지도 쓰지도 못한다.

재실행 안전: 기본키 upsert(ON CONFLICT DO UPDATE). 내용(content)과 별칭이 같은 행은 건너뛴다.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.copilot.gateway import EMBED_ALIAS, Embedder, GatewayClient, new_request_id
from app.db.models import Control, ControlEmbedding, Evidence, EvidenceEmbedding
from app.db.session import NIL_ORG, SessionFactory, get_session_factory, org_session


@dataclass
class IngestStats:
    kind: str
    total: int = 0
    embedded: int = 0
    skipped: int = 0

    def line(self) -> str:
        return (
            f"{self.kind}: 대상 {self.total}건, 임베딩·upsert {self.embedded}건, "
            f"변경 없음 건너뜀 {self.skipped}건"
        )


def control_content(code: str, title_ko: str, summary_ko: str | None, guide: str | None) -> str:
    """code + title_ko + summary_ko + evidence_guide_ko (schema_search.sql 주석과 같은 구성)."""
    return "\n".join(p for p in (code, title_ko, summary_ko or "", guide or "") if p)


def evidence_content(title: str, type_: str, description: str | None) -> str:
    """title + type + description. 설명 속 문장은 데이터로만 임베딩한다(지시로 쓰지 않음)."""
    return "\n".join(p for p in (title, type_, description or "") if p)


def _chunks(items: Sequence[Any], size: int) -> list[Sequence[Any]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def ingest_controls(
    factory: SessionFactory, embed: Embedder, *, force: bool = False, batch_size: int = 32
) -> IngestStats:
    stats = IngestStats("control")
    with org_session(NIL_ORG, factory) as s:
        todo = _pending_controls(s, force, stats)
    for part in _chunks(todo, batch_size):
        vectors = embed([content for _, content in part])
        with org_session(NIL_ORG, factory) as s:
            for (control_id, content), vec in zip(part, vectors, strict=True):
                _upsert(s, ControlEmbedding, {"control_id": control_id}, content, vec)
        stats.embedded += len(part)
    return stats


def _pending_controls(s: Session, force: bool, stats: IngestStats) -> list[tuple[UUID, str]]:
    existing = {
        cid: (content, model)
        for cid, content, model in s.execute(
            select(ControlEmbedding.control_id, ControlEmbedding.content, ControlEmbedding.model)
        )
    }
    rows = s.execute(
        select(Control.id, Control.code, Control.title_ko, Control.summary_ko,
               Control.evidence_guide_ko).order_by(Control.id)
    ).all()  # fmt: skip
    todo: list[tuple[UUID, str]] = []
    for cid, code, title, summary, guide in rows:
        content = control_content(code, title, summary, guide)
        stats.total += 1
        if not force and existing.get(cid) == (content, EMBED_ALIAS):
            stats.skipped += 1
            continue
        todo.append((cid, content))
    return todo


def ingest_evidence(
    factory: SessionFactory,
    org_id: UUID,
    embed: Embedder,
    *,
    force: bool = False,
    batch_size: int = 32,
) -> IngestStats:
    """한 회사의 증적만 적재한다. 회사 컨텍스트는 org_id 로만 정해지고 RLS가 강제한다."""
    stats = IngestStats(f"evidence[{org_id}]")
    with org_session(org_id, factory) as s:
        existing = {
            eid: (content, model)
            for eid, content, model in s.execute(
                select(
                    EvidenceEmbedding.evidence_id,
                    EvidenceEmbedding.content,
                    EvidenceEmbedding.model,
                )
            )
        }
        rows = s.execute(
            select(Evidence.id, Evidence.organization_id, Evidence.title, Evidence.type,
                   Evidence.description).order_by(Evidence.id)
        ).all()  # fmt: skip
    todo: list[tuple[UUID, UUID, str]] = []
    for eid, row_org, title, type_, description in rows:
        content = evidence_content(title, type_, description)
        stats.total += 1
        if not force and existing.get(eid) == (content, EMBED_ALIAS):
            stats.skipped += 1
            continue
        todo.append((eid, row_org, content))
    for part in _chunks(todo, batch_size):
        vectors = embed([content for _, _, content in part])
        with org_session(org_id, factory) as s:
            for (eid, row_org, content), vec in zip(part, vectors, strict=True):
                keys = {"evidence_id": eid, "organization_id": row_org}
                _upsert(s, EvidenceEmbedding, keys, content, vec)
        stats.embedded += len(part)
    return stats


def _upsert(s: Session, model: Any, keys: dict[str, Any], content: str, vec: list[float]) -> None:
    pk = next(iter(keys))
    stmt = insert(model).values(**keys, model=EMBED_ALIAS, content=content, embedding=vec)
    stmt = stmt.on_conflict_do_update(
        index_elements=[pk],
        set_={
            "model": stmt.excluded.model,
            "content": stmt.excluded.content,
            "embedding": stmt.excluded.embedding,
            "updated_at": func.now(),
        },
    )
    s.execute(stmt)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli.embed_ingest", description=__doc__)
    parser.add_argument("--org", action="append", type=UUID, default=[], help="증적을 적재할 회사")
    parser.add_argument("--force", action="store_true", help="변경이 없어도 다시 임베딩")
    parser.add_argument("--skip-controls", action="store_true", help="요구사항 적재를 건너뜀")
    args = parser.parse_args(argv)

    settings = get_settings()
    gateway = GatewayClient(settings)
    request_id = new_request_id("ingest")
    embed = gateway.embedder(request_id)
    factory = get_session_factory()
    batch = max(1, settings.ai_embed_batch_size)
    print(f"request_id={request_id}")
    if not args.skip_controls:
        print(ingest_controls(factory, embed, force=args.force, batch_size=batch).line())
    for org in args.org:
        print(ingest_evidence(factory, org, embed, force=args.force, batch_size=batch).line())
    return 0


if __name__ == "__main__":
    sys.exit(main())
