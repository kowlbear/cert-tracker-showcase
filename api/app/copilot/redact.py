"""도구 결과의 자유 서술 정리 (절대 규칙 5, AC-AI-04-2) — 최선 노력 수준의 1차 방어.

사람이 쓴 문장(검토 의견, 증적 제목·설명, 작업 제목, 목표·제품 이름)에는
이름·연락처가 들어 있을 수 있다. 모델로 가기 전에 차례로:
1. 이메일을 "[이메일 가림]"으로 바꾼다. 변형 표기도 포함한다:
   `a (at) b (dot) com`, `a [at] b.com`, `a at b.com`, 전각 ＠.
2. 전화번호를 "[전화번호 가림]"으로 바꾼다.
   - 국내 휴대: 010-1234-5678, 01012345678, 010 1234 5678
   - 국내 유선(구분자가 있어야 한다): 02-123-4567, 031.123.4567, (02) 123-4567
   - 국제(숫자 8자 이상): +82 10-1234-5678, +1 (415) 555-0100
   날짜(2026-12-10)·코드(EV-0008, CR 1.7)는 0이나 +로 시작하지 않아 걸리지 않는다.
3. 같은 회사 구성원의 표시 이름을 그 사람의 {{member:UUID}} 토큰으로 바꾼다.
   치환 대상을 줄이는 쪽을 우선한다(일반 문장을 훼손하지 않게):
   - 가입한 구성원만(초대 대기 'pending'은 표시 이름이 자리표시자라 뺀다)
   - 회사 안에서 표시 이름이 유일한 경우만(같은 이름이 둘 이상이면 치환하지 않는다)
   - 공백 없는 한 낱말이고 2자 이상인 이름만. '검증 담당'·'인증 PM' 같은 직무 문구
     이름은 뺀다(한국어 사람 이름은 띄어 쓰지 않는다. 띄어 쓴 영문 이름은 못 잡는다)
   - 낱말 경계: 이름 바로 앞이 한글·영문·숫자가 아니어야 한다. 바로 뒤는 문장 끝이나
     한글·영문·숫자가 아닌 글자, 또는 호칭(님·씨)과 조사(이·가·은·는·을·를·의·에게·께·
     께서·한테·과·와·도·만·로·으로)가 붙은 뒤 경계여야 한다.
     예: "김보안님께서"·"김보안이"는 치환, "정김보안"·"김보안팀장"·"김보안이다"는 안 함.
4. 길이를 자른다(잘린 토큰 조각은 남기지 않는다).

남는 한계(못 잡는 것): 성+직함("김 팀장"), 이름 일부, 별명, 다른 회사·외부 사람 이름,
띄어 쓴 이름, 구분자 없는 유선 번호, 주민번호 같은 그 밖의 식별자. 영문 "a at b.com"
규칙은 영어 문장("look at example.com")도 가릴 수 있다(가리는 쪽으로 틀린다).
2차 방어는 M8 critic K-4(사람 이름 금지)다. 이름 목록은 회사 트랜잭션 안에서
member_service 로 읽고 모델에 보내지 않는다. 문장은 데이터로만 다룬다. 내용 속 지시문은
해석하지 않고 그대로 둔다(주입 방어는 M8 래핑과 시스템 프롬프트).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any, Final

EMAIL_MASK: Final = "[이메일 가림]"
PHONE_MASK: Final = "[전화번호 가림]"
MIN_NAME_LEN: Final = 2
COMMENT_MAX_LEN: Final = 200
DESCRIPTION_MAX_LEN: Final = 300
TITLE_MAX_LEN: Final = 200

_LOCAL = r"[A-Za-z0-9._%+\-]+"
_LABEL = r"[A-Za-z0-9\-]+"
EMAIL_RE: Final = re.compile(rf"{_LOCAL}[@＠]{_LABEL}(?:\.{_LABEL})+")
_AT = r"(?:\s*[\(\[\{]\s*at\s*[\)\]\}]\s*|\s+at\s+)"
_DOT = r"(?:\s*[\(\[\{]\s*dot\s*[\)\]\}]\s*|\s+dot\s+|\.)"
OBFUSCATED_EMAIL_RE: Final = re.compile(
    rf"{_LOCAL}{_AT}{_LABEL}(?:{_DOT}{_LABEL})*{_DOT}[A-Za-z]{{2,}}\b", re.IGNORECASE
)
_SEP = r"[-. ]"
PHONE_RES: Final = (
    # 국내 휴대: 010-1234-5678, 01012345678, 010 1234 5678, 010.1234.5678
    re.compile(rf"(?<![\d+])01[016789]{_SEP}?\d{{3,4}}{_SEP}?\d{{4}}(?!\d)"),
    # 국내 유선(구분자 필수): 02-123-4567, 031-1234-5678, 070.1234.5678, (02) 123-4567
    re.compile(rf"(?<![\d+])(?:\(0\d{{1,2}}\)\s?|0\d{{1,2}}{_SEP})\d{{3,4}}{_SEP}\d{{4}}(?!\d)"),
    # 국제: +82 10-1234-5678, +82-2-123-4567, +1 (415) 555-0100
    re.compile(r"(?<![\w+])\+\d{1,3}(?:[-. ]?\(?\d{1,4}\)?){2,5}(?!\d)"),
)
_WORD = "가-힣ㄱ-ㅎㅏ-ㅣA-Za-z0-9"
_PARTICLES = "께서|에게|한테|으로|이|가|은|는|을|를|의|께|과|와|도|만|로"


def member_token(member_id: object | None) -> str | None:
    return f"{{{{member:{member_id}}}}}" if member_id else None


def replaceable_names(members: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """구성원 목록(member_service.list_members 형태) → 치환할 {표시 이름: 토큰}.

    가입한 구성원, 회사 안에서 유일한 이름, 공백 없는 2자 이상만.
    """
    rows = [m for m in members if m.get("display_name")]
    counts = Counter(m["display_name"].strip() for m in rows)
    out: dict[str, str] = {}
    for m in rows:
        name = m["display_name"].strip()
        if m.get("status", "active") != "active" or counts[name] > 1:
            continue
        if len(name) < MIN_NAME_LEN or any(ch.isspace() for ch in name):
            continue
        out[name] = member_token(m["member_id"]) or ""
    return out


def _names_pattern(names: Iterable[str]) -> re.Pattern[str]:
    """모든 이름을 한 번에 찾는 패턴(긴 이름 먼저). 한 번만 훑어 만든 토큰을 다시 보지 않는다."""
    alternation = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(
        rf"(?<![{_WORD}])(?:{alternation})(?=(?:님|씨)?(?:{_PARTICLES})?(?![{_WORD}]))"
    )


def find_names(value: str, names: Iterable[str]) -> list[str]:
    """글에 나온 구성원 이름(clean_text 와 같은 낱말 경계 규칙). M8 critic K-4 가 쓴다(추가만).

    치환하지 않고 찾기만 한다. 공백 있는 이름·한 글자 이름은 보지 않는다(clean_text 와 같음).
    """
    usable = [n for n in names if len(n) >= MIN_NAME_LEN and not any(c.isspace() for c in n)]
    if not usable or not value:
        return []
    return list(dict.fromkeys(m.group(0) for m in _names_pattern(usable).finditer(value)))


def _mask_phone(match: re.Match[str]) -> str:
    digits = sum(ch.isdigit() for ch in match.group(0))
    return PHONE_MASK if digits >= 8 else match.group(0)


def clean_text(
    value: str | None, names: Mapping[str, str] | None = None, *, max_len: int
) -> str | None:
    """이메일·전화번호 가림 → 구성원 이름을 토큰으로 → 길이 제한."""
    if value is None:
        return None
    text = EMAIL_RE.sub(EMAIL_MASK, str(value))
    text = OBFUSCATED_EMAIL_RE.sub(EMAIL_MASK, text)
    for pattern in PHONE_RES:
        text = pattern.sub(_mask_phone, text)
    usable = {k: v for k, v in (names or {}).items() if len(k) >= MIN_NAME_LEN}
    if usable:
        text = _names_pattern(usable).sub(lambda m: usable[m.group(0)], text)
    if len(text) > max_len:
        text = text[:max_len]
        cut = text.rfind("{{")
        if cut != -1 and text.find("}}", cut) == -1:  # 토큰 중간에서 잘렸으면 토큰째 뺀다
            text = text[:cut]
        text = text.rstrip() + "…"
    return text
