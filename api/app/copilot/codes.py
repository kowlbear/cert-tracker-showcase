"""업무 코드 인식(라우터·목표 결정·critic 공용). 모델 없이 정규식으로만.

- 요구사항: 4-1 실천영역 `SM-6`, `SVV-3` … / 4-2 `CR 1.7`, `NDR 3.10` …(공백 하나로 정규화)
- 증적 `EV-0004`, 목표 `T-IS2000-SL2`,
  제품 `IS-2000`·`HMI-20`(요구사항·수준 표기가 아닌 `영문-숫자`)
- 그룹: `FR1`~`FR7`, 4-1 실천영역 이름(`SVV`, `DM` …)이 번호 없이 홀로 쓰인 것
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Final

PRACTICES_41: Final = ("SVV", "SUM", "SM", "SR", "SD", "SI", "DM", "SG")
PREFIXES_42: Final = ("NDR", "EDR", "HDR", "SAR", "CR")
_B: Final = r"(?<![A-Za-z0-9])"  # 앞 경계(한글 조사는 뒤에 붙어도 된다)

CONTROL_41_RE: Final = re.compile(rf"{_B}((?:{'|'.join(PRACTICES_41)})-\d{{1,2}})(?![\d.])")
CONTROL_42_RE: Final = re.compile(
    rf"{_B}({'|'.join(PREFIXES_42)})\s?(\d{{1,2}}\.\d{{1,2}})(?![\d])"
)
EVIDENCE_RE: Final = re.compile(rf"{_B}(EV-\d{{3,6}})(?!\d)")
TARGET_RE: Final = re.compile(rf"{_B}(T-[A-Z0-9]+(?:-[A-Z0-9]+)*)(?![A-Za-z0-9])")
_PRODUCT_RE: Final = re.compile(r"(?<![A-Za-z0-9-])([A-Z][A-Z0-9]{0,7}-\d{1,6})(?![\d.])")
_NOT_PRODUCT_PREFIX: Final = frozenset({*PRACTICES_41, "SL", "ML", "FR", "EV", "T", "RE"})
FR_GROUP_RE: Final = re.compile(rf"{_B}FR\s?([1-7])(?!\d)")
PRACTICE_GROUP_RE: Final = re.compile(rf"{_B}({'|'.join(PRACTICES_41)})(?![A-Za-z0-9-])")
MEMBER_TOKEN_RE: Final = re.compile(r"\{\{member:([0-9a-fA-F-]{36})\}\}")
# 쓰기(작업 생성·증적 연결) 요청.
# 제안 도구 노출(subagents)과 critic K-6(viewer 권한 안내)·K-6m·K-6p, 제안 도구 재요청(graph),
# 제안 없는 완료 주장 안전망이 같이 쓴다.
# (2차 검토, 2026-12-01) 명령·부탁형만 쓰기 요청으로 본다: …해줘·…해 주세요·…해라·…하자·…할래·
# …부탁. 당위·조건·피동·관형형("추가해야 할", "등록해야 하는", "작업이 생성된", "연결하려면",
# "연결된")과 그 의문은 읽기 질문이다
_WRITE_VERB: Final = r"(?:만들어|생성해|추가해|등록해|연결해|제안해|연결시켜|넣어)"
WRITE_REQUEST_RE: Final = re.compile(
    rf"{_WRITE_VERB}\s?(?:줘|주세요|주십시오|주시겠|줄래|줄\s?수\s?있|라(?![가-힣]))"
    r"|(?:만들|생성하|추가하|등록하|연결하|제안하)자(?![가-힣])"
    r"|(?:만들|생성할|추가할|등록할|연결할|제안할)래"
    r"|(?:생성|추가|등록|연결|제안)\s?(?:을\s?|를\s?)?부탁"
)


def control_codes(text: str) -> list[str]:
    """글에 나온 요구사항 코드(등장 순서, 중복 없음, 4-2는 'CR 1.7' 형태)."""
    found: list[tuple[int, str]] = [(m.start(), m.group(1)) for m in CONTROL_41_RE.finditer(text)]
    found += [(m.start(), f"{m.group(1)} {m.group(2)}") for m in CONTROL_42_RE.finditer(text)]
    return _unique(code for _, code in sorted(found))


def is_control_code(text: str) -> bool:
    """글 전체가 요구사항 코드 하나인가(화면 문맥 control_code 검증)."""
    found = control_codes(text)
    return len(found) == 1 and normalize_code(found[0]) == normalize_code(text)


def evidence_codes(text: str) -> list[str]:
    return _unique(m.group(1) for m in EVIDENCE_RE.finditer(text))


def target_codes(text: str) -> list[str]:
    return _unique(m.group(1) for m in TARGET_RE.finditer(text))


def product_codes(text: str) -> list[str]:
    out = []
    for m in _PRODUCT_RE.finditer(text):
        code = m.group(1)
        if code.split("-", 1)[0] in _NOT_PRODUCT_PREFIX:
            continue
        out.append(code)
    return _unique(out)


def group_codes(text: str) -> list[str]:
    """FR1~FR7 과 번호 없이 쓰인 4-1 실천영역(SVV, DM …)."""
    found = [(m.start(), f"FR{m.group(1)}") for m in FR_GROUP_RE.finditer(text)]
    found += [(m.start(), m.group(1)) for m in PRACTICE_GROUP_RE.finditer(text)]
    return _unique(code for _, code in sorted(found))


def normalize_code(code: str) -> str:
    """비교용: 공백 제거·대문자."""
    return re.sub(r"\s+", "", code).upper()


def all_codes(text: str) -> set[str]:
    """글 속의 업무 코드(요구사항·증적·목표·제품) 정규화 집합."""
    codes = control_codes(text) + evidence_codes(text) + target_codes(text) + product_codes(text)
    return {normalize_code(c) for c in codes}


def _unique(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(items))
