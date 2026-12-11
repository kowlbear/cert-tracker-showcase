"""인증 스킴 규칙: 스킴별 허용 표준·최소 수준, 범위 축소 제외, 선행 목표 (ADR-016).

근거는 각 제도의 공개 안내다. 조회일과 출처는 RULES_CHECKED_ON·RULE_SOURCES에 있다.
- ISASecure 개발 수명주기 인증(SDLA)은 4-1 성숙도 2 이상을 인증한다
  (SDLA 3.0.1, ADR-017에서 3→2 정정).
- ISASecure 인증은 목표 수준의 요구사항을 모두 평가한다.
- ISASecure CSA·SSA는 SDLA를 전제로 한다. 두 인증을 동시에 신청할 수 있다.
- IECEE CB 스킴은 신청자가 평가 범위를 정할 수 있다.
- TÜV SÜD 자체 인증(TÜV SÜD Product Service 마크, ADR-017): 4-1 성숙도 2 프로파일이 있다.
  4-2·3-3 제품 인증서는 4-1 개발 프로세스를 함께 평가하므로 선행 4-1 목표가 필요하다(스킴 무관).
  범위 축소 제외 허용은 확인하지 못해 막는다. 인증서는 최대 약 3년, 사후 심사는 12개월마다(안내 값).

제도가 바뀌면 이 표만 고치고 RULES_VERSION과 RULES_CHECKED_ON을 올린다.
바꾼 규칙은 새 목표·새 요청에만 강제된다.
이미 있는 목표는 거부하지 않고 target_issues()가 화면·응답에 "규칙 불일치"로 알린다.
감사 로그에는 판단에 쓴 RULES_VERSION을 남긴다. 표준 본문은 넣지 않는다.
"""

from dataclasses import dataclass
from typing import Any

from app.errors import ApiError

RULES_VERSION = "2026-12-11.1"  # 규칙 내용을 바꿀 때마다 올린다
RULES_CHECKED_ON = "2026-12-11"  # 출처를 마지막으로 확인한 날
RULE_SOURCES = (
    "https://isasecure.org/certification/iec-62443-csa-certification",
    "https://isasecure.org/certification/iec-62443-sdla-certification",
    "https://isasecure.org/hubfs/ISASecure%20Specifications/SDLA/SDLA%203.0.0/SDLA-100%20Certification%20scheme(v2_1).pdf",
    "https://www.iecee.org/certification/iec-standards/iec-62443-4-22019",
    "https://www.tuvsud.com/en/services/testing/iec-62443-certification",
    "https://www.tuvsud.com/ko-kr/industries/manufacturing/machinery-and-robotics/iec-62443-industrial-security",
    "https://www.mm-software.com/fileadmin/user_upload/02_we/certificates/mmsoftware-mmcertificateiec62443-4-1iits11240470001rev00.pdf",
)
PROCESS_STANDARD = "IEC62443-4-1"


@dataclass(frozen=True)
class SchemeRule:
    standards: tuple[str, ...] | None  # None이면 표준 제한 없음
    min_level: int  # 목표 수준(4-1은 ML, 4-2·3-3은 SL)의 최솟값
    # 범위 축소(scope) 제외를 허용하는지. 기능 없음(not_applicable)은 항상 허용
    scope_exclusion: bool
    note: str  # 화면·오류 문구에 쓰는 짧은 설명
    # 선행 4-1 목표가 반드시 이 스킴이어야 한다(None이면 선행 목표는 선택)
    prerequisite_scheme: str | None = None
    # 4-2·3-3 목표에 선행 4-1 목표가 꼭 있어야 한다(선행 목표의 스킴은 묻지 않는다)
    prerequisite_required: bool = False
    # 4-1 목표의 성숙도(ML) 최솟값. None이면 min_level을 쓴다
    process_min_level: int | None = None
    # 안내 값(화면 표시용, 검사하지 않음): 인증서 최대 유효 연수, 사후 심사 주기(개월)
    validity_years_max: int | None = None
    surveillance_months: int | None = None


SCHEME_RULES: dict[str, SchemeRule] = {
    "ISASecure_SDLA": SchemeRule(
        ("IEC62443-4-1",), 2, False, "ISASecure SDLA는 4-1 성숙도(ML) 2 이상만 인증합니다"
    ),
    "ISASecure_CSA": SchemeRule(
        ("IEC62443-4-2",),
        1,
        False,
        "ISASecure CSA는 4-2 구성요소 인증이며 ISASecure SDLA를 전제로 합니다",
        "ISASecure_SDLA",
    ),
    "ISASecure_SSA": SchemeRule(
        ("IEC62443-3-3",),
        1,
        False,
        "ISASecure SSA는 3-3 시스템 인증이며 ISASecure SDLA를 전제로 합니다",
        "ISASecure_SDLA",
    ),
    "IECEE_CB": SchemeRule(None, 1, True, "IECEE CB 스킴은 신청자가 평가 범위를 정할 수 있습니다"),
    "TUV_mark": SchemeRule(None, 1, True, "인증기관 마크: 범위는 인증기관과 합의합니다"),
    "TUVSUD_mark": SchemeRule(
        ("IEC62443-4-1", "IEC62443-4-2", "IEC62443-3-3"),
        1,
        False,
        "TÜV SÜD 자체 인증은 4-1 성숙도 2 이상이며, "
        "4-2·3-3 제품 인증에는 4-1 개발 프로세스가 함께 필요합니다",
        prerequisite_required=True,
        process_min_level=2,
        validity_years_max=3,
        surveillance_months=12,
    ),
    "self_assessment": SchemeRule(None, 1, True, "자체 평가: 범위는 회사가 정합니다"),
}

EXCLUSION_BASES = ("not_applicable", "scope")


def rule_for(scheme: str) -> SchemeRule:
    rule = SCHEME_RULES.get(scheme)
    if rule is None:  # Pydantic Literal이 먼저 막는다. DB에만 있는 값이 들어온 경우의 방어
        raise ApiError(422, "unknown_scheme", f"알 수 없는 인증 방식입니다: {scheme}")
    return rule


@dataclass(frozen=True)
class Prereq:
    """선행 목표 검사에 필요한 값만 (ORM에 묶이지 않게)."""

    code: str
    scheme: str
    standard: str


def _target_problems(scheme: str, standard: str, level: int) -> list[tuple[str, str]]:
    rule = SCHEME_RULES.get(scheme)
    if rule is None:
        return [("unknown_scheme", f"알 수 없는 인증 방식입니다: {scheme}")]
    out: list[tuple[str, str]] = []
    if rule.standards is not None and standard not in rule.standards:
        allowed = ", ".join(rule.standards)
        out.append(
            (
                "scheme_mismatch",
                f"{rule.note}. 이 기준선의 표준({standard})은 쓸 수 없습니다(허용: {allowed})",
            )
        )
    min_level = rule.min_level
    if standard == PROCESS_STANDARD and rule.process_min_level is not None:
        min_level = rule.process_min_level
    if level < min_level:
        out.append(
            (
                "scheme_mismatch",
                f"{rule.note}. 목표 수준 {level}은(는) 최소 {min_level}보다 낮습니다",
            )
        )
    return out


def _prerequisite_problems(
    scheme: str, standard: str, prereq: Prereq | None
) -> list[tuple[str, str]]:
    rule = SCHEME_RULES.get(scheme)
    out: list[tuple[str, str]] = []
    if prereq is not None:
        if standard == PROCESS_STANDARD:
            out.append(
                ("prerequisite_invalid", "4-1 개발 프로세스 목표에는 선행 목표를 둘 수 없습니다")
            )
        elif prereq.standard != PROCESS_STANDARD:
            out.append(
                (
                    "prerequisite_invalid",
                    "선행 목표는 4-1 개발 프로세스 목표여야 합니다"
                    f"({prereq.code}: {prereq.standard})",
                )
            )
    if rule is not None and rule.prerequisite_scheme is not None:
        if prereq is None:
            out.append(
                (
                    "prerequisite_required",
                    f"{rule.note}. 선행 {rule.prerequisite_scheme} 목표를 지정해야 합니다",
                )
            )
        elif prereq.scheme != rule.prerequisite_scheme:
            out.append(
                (
                    "prerequisite_required",
                    f"{rule.note}. 선행 목표 {prereq.code}의 인증 방식({prereq.scheme})이 "
                    f"{rule.prerequisite_scheme}가 아닙니다",
                )
            )
    elif (
        rule is not None
        and rule.prerequisite_required
        and standard != PROCESS_STANDARD
        and prereq is None
    ):
        out.append(
            (
                "prerequisite_required",
                f"{rule.note}. 선행 4-1 개발 프로세스 목표를 지정해야 합니다",
            )
        )
    return out


def _raise_first(problems: list[tuple[str, str]]) -> None:
    if problems:
        code, message = problems[0]
        raise ApiError(422, code, message)


def check_target(scheme: str, standard: str, level: int) -> None:
    """인증 목표의 스킴·표준·수준 조합을 검사한다. 맞지 않으면 422 scheme_mismatch."""
    _raise_first(_target_problems(scheme, standard, level))


def check_prerequisite(scheme: str, standard: str, prereq: Prereq | None) -> None:
    """선행 목표 검사. 맞지 않으면 422 prerequisite_invalid 또는 prerequisite_required."""
    _raise_first(_prerequisite_problems(scheme, standard, prereq))


def target_issues(
    scheme: str, standard: str, level: int, prereq: Prereq | None
) -> list[dict[str, str]]:
    """이미 있는 목표가 지금 규칙에 맞지 않는 점(거부하지 않고 알리기만 한다)."""
    problems = _target_problems(scheme, standard, level)
    problems += _prerequisite_problems(scheme, standard, prereq)
    return [{"code": c, "message": m} for c, m in problems]


def check_exclusion(scheme: str, basis: str) -> None:
    """범위 축소 제외를 허용하지 않는 스킴이면 422 scope_exclusion_not_allowed."""
    if basis == "scope" and not rule_for(scheme).scope_exclusion:
        raise ApiError(
            422,
            "scope_exclusion_not_allowed",
            "이 인증 방식은 목표 수준의 요구사항을 모두 평가합니다. "
            "범위 축소 제외는 할 수 없습니다. "
            "해당 기능이 없는 경우(not_applicable)만 제외할 수 있습니다",
        )


def rules_view() -> dict[str, Any]:
    """화면이 규칙을 따로 하드코딩하지 않게 API로 내보낸다."""
    return {
        "version": RULES_VERSION,
        "checked_on": RULES_CHECKED_ON,
        "sources": list(RULE_SOURCES),
        "rules": {
            scheme: {
                "standards": list(r.standards) if r.standards else None,
                "min_level": r.min_level,
                "scope_exclusion": r.scope_exclusion,
                "prerequisite_scheme": r.prerequisite_scheme,
                "prerequisite_required": r.prerequisite_required
                or r.prerequisite_scheme is not None,
                "process_min_level": r.process_min_level,
                "validity_years_max": r.validity_years_max,
                "surveillance_months": r.surveillance_months,
                "note": r.note,
            }
            for scheme, r in SCHEME_RULES.items()
        },
    }
