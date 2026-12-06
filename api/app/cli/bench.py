"""채팅 별칭 지연 실측: 대표 질문 3개(분류형 1, 요약형 2)의 첫 토큰·전체 시간.

    python -m app.cli.bench [--alias chat-small] [--runs 1] [--warmup]

별칭만 부른다. 응답의 served 모델은 게이트웨이가 적은 값을 그대로 보여 준다(폴백 확인용).
결과는 마크다운 표로 출력한다(보고서 붙여넣기용). 질문은 지연 측정용 예시 문장이다.
(코드·수치는 데모 시드 형식을 흉내 낸 것으로, DB에서 읽은 값이 아니다.)
"""

from __future__ import annotations

import argparse
import sys

from app.config import get_settings
from app.copilot.gateway import CHAT_ALIASES, GatewayClient, GatewayError, new_request_id

QUESTIONS: list[tuple[str, str, int]] = [
    (
        "Q1 분류",
        "다음 질문의 유형을 현황·갭·증적·심사·기타 중 하나로만 답하세요. "
        "질문: 'T-SDLA 목표에서 아직 증적이 없는 요구사항이 몇 개야?'",
        8,
    ),
    (
        "Q2 요약",
        "다음 인증 준비 현황을 한국어 3문장 이내로 요약하세요. "
        "목표 T-IS2000-SL2: 진척 20.8%, 갭 42건. 목표 T-SDLA: 진척 38.3%, 갭 29건. "
        "승인 대기 증적 3건.",
        160,
    ),
    (
        "Q3 요약",
        "다음 증적 상태를 보고 심사 전에 보완할 점을 한국어 3가지 이내로 요약하세요. "
        "EV-0001 비밀번호 정책 문서(승인됨), EV-0002 취약점 스캔 결과(승인 대기, 만료 임박), "
        "EV-0003 보안 코딩 교육 기록(초안).",
        160,
    ),
]


def _fmt(sec: float | None) -> str:
    return "-" if sec is None else f"{sec:.1f}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli.bench", description=__doc__)
    parser.add_argument("--alias", action="append", choices=sorted(CHAT_ALIASES), default=[])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--warmup", action="store_true", help="측정 전에 별칭마다 한 번 불러 적재")
    args = parser.parse_args(argv)
    aliases = args.alias or ["chat-small", "chat-large"]
    gateway = GatewayClient(get_settings())

    print("| alias | 질문 | run | 첫 토큰(s) | 전체(s) | 출력 글자 | served | 결과 | request_id |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for alias in aliases:
        if args.warmup:
            try:
                gateway.chat(alias, [{"role": "user", "content": "안녕"}],  # type: ignore[arg-type]
                             request_id=new_request_id("bench"), max_tokens=1)  # fmt: skip
            except GatewayError:
                pass
        for qid, prompt, max_tokens in QUESTIONS:
            for run in range(1, args.runs + 1):
                rid = new_request_id("bench")
                try:
                    t = gateway.timed_stream(
                        alias,  # type: ignore[arg-type]
                        [{"role": "user", "content": prompt}],
                        request_id=rid,
                        max_tokens=max_tokens,
                        temperature=0,
                    )
                    cells = [alias, qid, str(run), _fmt(t.first_token_s), _fmt(t.total_s),
                             str(len(t.text)), str(t.served_model), "OK", rid]  # fmt: skip
                    print("| " + " | ".join(cells) + " |")
                except GatewayError as exc:
                    print(f"| {alias} | {qid} | {run} | - | - | - | - | "
                          f"FAIL {exc.code}: {exc.message} | {rid} |")  # fmt: skip
                sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
