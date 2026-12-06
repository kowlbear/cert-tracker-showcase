"""코파일럿 세션·메시지 저장 (M8, phase0-kit 3장 copilot 경로).

- 세션은 본인 것만. 남의 세션·타사 세션은 404
  (타사는 RLS 로 보이지 않고, 같은 회사 남의 세션은 숨긴다).
- 질문 처리 준비(prepare_message)는 한 회사 트랜잭션에서: DB 의 현재 역할 확인, 세션 소유 확인,
  라우터·목표 결정에 쓸 회사 목표 코드와 증적 제목(사용자 권한·RLS 그대로),
  구성원 이름(모델에 보내지 않고 치환·critic 용),
  사용자 메시지와 답변 자리(assistant, 빈 본문) 기록.
- 답변 본문은 사람 이름 없이 저장한다({{member:UUID}} 토큰 그대로. 치환은 화면).
- 새 SQL 없음: 기존 서비스(target_service·evidence_service·member_service)와 ORM 만 쓴다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.copilot import redact
from app.copilot.routing import EvidenceTitle
from app.copilot.targets import TargetRef
from app.copilot.view import QUESTION_MAX_LEN, View
from app.db.models import CopilotMessage, CopilotSession
from app.db.session import SessionFactory, org_session
from app.errors import ApiError
from app.services import evidence_service, member_service, product_service, target_service
from app.services.authz import Principal, ensure_org_role
from app.services.common import iso

TITLE_SCAN_LIMIT = 200  # 라우터 증적 제목 부분 일치용(evidence_service.list_evidence 상한)
CLARIFY = "CLARIFY"


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "코파일럿 세션을 찾을 수 없습니다")


def create_session(session: Session, principal: Principal, view: View | None) -> dict[str, Any]:
    ensure_org_role(principal, "viewer")  # viewer 도 질문할 수 있다
    cs = CopilotSession(
        organization_id=principal.organization_id,
        member_id=principal.member_id,
        view_context=(view.compact() if view else {}),
    )
    session.add(cs)
    session.flush()
    session.refresh(cs)
    return {"session_id": str(cs.id), "view": cs.view_context, "started_at": iso(cs.started_at)}


def _own_session(session: Session, principal: Principal, session_id: UUID) -> CopilotSession:
    cs = session.get(CopilotSession, session_id)  # RLS: 타사 세션은 None
    if cs is None or cs.member_id != principal.member_id:
        raise _not_found()
    return cs


def _own_view(view: View, target_codes: set[str], product_codes: set[str]) -> View:
    """화면 문맥의 목표·제품 코드는 이 회사에 있을 때만 남긴다(클라이언트 값 — 타사 코드가 프롬프트·
    조회로 가지 않게). page·요구사항 코드(카탈로그 공통)는 그대로."""
    return view.model_copy(
        update={
            "target_code": view.target_code if view.target_code in target_codes else None,
            "product_code": view.product_code if view.product_code in product_codes else None,
        }
    )


@dataclass
class Prepared:
    principal: Principal  # DB 의 현재 역할이 반영된 주체
    session_id: UUID
    user_message_id: UUID
    message_id: UUID  # 답변(assistant) 행 — done.message_id, 제안의 message_id
    question: str  # 이름·연락처를 정리한 질문(모델·저장에 쓰는 값)
    view: View
    targets: list[TargetRef] = field(default_factory=list)
    titles: list[EvidenceTitle] = field(default_factory=list)
    member_names: dict[str, str] = field(default_factory=dict)  # 치환 가능한 이름 → 토큰
    all_names: list[str] = field(default_factory=list)  # critic K-4 용(가입 구성원 이름 전부)
    company_codes: list[str] = field(default_factory=list)  # 목표 코드 + 목표가 있는 제품 코드
    prior_clarify: bool = False


def _last_assistant_scenario(session: Session, session_id: UUID) -> str | None:
    row = session.scalars(
        select(CopilotMessage)
        .where(CopilotMessage.session_id == session_id, CopilotMessage.role == "assistant")
        .order_by(CopilotMessage.created_at.desc(), CopilotMessage.id.desc())
        .limit(1)
    ).first()
    return row.scenario if row else None


def prepare_message(
    factory: SessionFactory,
    principal: Principal,
    session_id: UUID,
    question: str,
    view: View | None,
    request_id: str,
) -> Prepared:
    with org_session(principal.organization_id, factory) as session:
        current = member_service.load_current_principal(session, principal)
        ensure_org_role(current, "viewer")
        cs = _own_session(session, current, session_id)
        members = member_service.list_members(session, current)
        names = redact.replaceable_names(members)
        all_names = sorted(
            {
                m["display_name"].strip()
                for m in members
                if m.get("status") == "active" and m.get("display_name")
            }
        )
        clean = redact.clean_text(question, names, max_len=QUESTION_MAX_LEN) or ""
        targets = [
            TargetRef(t["target_code"], t["standard_label"], t.get("product_code"))
            for t in target_service.list_targets(session, current)["items"]
        ]
        titles = [
            EvidenceTitle(e["evidence_code"], e["title"])
            for e in evidence_service.list_evidence(session, current, limit=TITLE_SCAN_LIMIT)[
                "items"
            ]
        ]
        raw_view = view if view is not None else View.model_validate(cs.view_context or {})
        products = {
            p["product_code"] for p in product_service.list_products(session, current)["items"]
        }
        effective_view = _own_view(raw_view, {t.code for t in targets}, products)
        prior_clarify = _last_assistant_scenario(session, cs.id) == CLARIFY
        user_msg = CopilotMessage(
            organization_id=current.organization_id,
            session_id=cs.id,
            role="user",
            content=clean,
            request_id=request_id,
        )
        answer = CopilotMessage(
            organization_id=current.organization_id,
            session_id=cs.id,
            role="assistant",
            content="",
            request_id=request_id,
        )
        session.add_all([user_msg, answer])
        session.flush()
        return Prepared(
            principal=current,
            session_id=cs.id,
            user_message_id=user_msg.id,
            message_id=answer.id,
            question=clean,
            view=effective_view,
            targets=targets,
            titles=titles,
            member_names=names,
            all_names=all_names,
            company_codes=sorted(
                {t.code for t in targets} | {t.product_code for t in targets if t.product_code}
            ),
            prior_clarify=prior_clarify,
        )


@dataclass
class Outcome:
    content: str
    scenario: str | None
    model: str | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    first_token_ms: int | None = None
    citation_count: int = 0
    revisions: int = 0
    tools: list[tuple[str, dict[str, Any], dict[str, Any]]] = field(default_factory=list)
    # 답변 출처 표시(model | model_annotated | code | interrupted)·코드가 덧붙인 안내문.
    # copilot_message 에 컬럼이 없어 답변 행의 tool_args(JSONB)에 {"answer": …} 로 남긴다
    meta: dict[str, Any] = field(default_factory=dict)


def finish_message(
    factory: SessionFactory,
    principal: Principal,
    prepared: Prepared,
    outcome: Outcome,
    request_id: str,
) -> None:
    """답변 행을 채우고 도구 호출을 tool 행으로 남긴다(결과 본문은 남기지 않고 성공·오류 코드만)."""
    with org_session(principal.organization_id, factory) as session:
        answer = session.get(CopilotMessage, prepared.message_id)
        if answer is None:
            raise _not_found()
        answer.content = outcome.content
        answer.scenario = outcome.scenario
        answer.model = outcome.model
        answer.tokens_in = outcome.tokens_in
        answer.tokens_out = outcome.tokens_out
        answer.first_token_ms = outcome.first_token_ms
        answer.citation_count = outcome.citation_count
        answer.revisions = outcome.revisions
        if outcome.meta:
            answer.tool_args = {"answer": outcome.meta}
        user_msg = session.get(CopilotMessage, prepared.user_message_id)
        if user_msg is not None:
            user_msg.scenario = outcome.scenario
        for name, args, env in outcome.tools:
            status = {"ok": True} if env.get("ok") else {"ok": False, "code": env["error"]["code"]}
            session.add(
                CopilotMessage(
                    organization_id=principal.organization_id,
                    session_id=prepared.session_id,
                    role="tool",
                    content=json.dumps(status),
                    tool_name=name,
                    tool_args=args,
                    request_id=request_id,
                    scenario=outcome.scenario,
                )
            )
