"""AI 게이트웨이 스모크 테스트 (AC-AI-00-3): 별칭 3종을 한 번씩 불러 성공·지연을 출력한다.

    python -m app.cli.smoke [--alias chat-small --alias embed ...]

채팅 별칭은 스트리밍으로 첫 토큰·전체 시간을, embed 는 전체 시간과 차원을 잰다.
호출마다 요청 ID를 게이트웨이 사용량 로그 메타데이터(spend_logs_metadata.request_id)로 넘긴다.
하나라도 실패하면 종료 코드 1.
"""

from __future__ import annotations

import argparse
import sys
import time

from app.config import get_settings
from app.copilot.gateway import ALIASES, CHAT_ALIASES, GatewayClient, GatewayError, new_request_id

SMOKE_PROMPT = "연결 확인입니다. '준비됨' 한 단어로만 답하세요."
SMOKE_EMBED_TEXT = "비밀번호 정책"


def _fmt(sec: float | None) -> str:
    return "-" if sec is None else f"{sec:.2f}s"


def run(aliases: list[str], gateway: GatewayClient) -> int:
    failures = 0
    print(f"{'alias':<11} {'status':<6} {'first_token':>11} {'total':>8}  request_id / 비고")
    for alias in aliases:
        request_id = new_request_id("smoke")
        try:
            if alias in CHAT_ALIASES:
                t = gateway.timed_stream(
                    alias,  # type: ignore[arg-type]
                    [{"role": "user", "content": SMOKE_PROMPT}],
                    request_id=request_id,
                    max_tokens=16,
                    temperature=0,
                )
                note = f"served={t.served_model} text={t.text.strip()[:30]!r}"
                print(f"{alias:<11} {'OK':<6} {_fmt(t.first_token_s):>11} {_fmt(t.total_s):>8}  "
                      f"{request_id} {note}")  # fmt: skip
            else:
                start = time.perf_counter()
                [vec] = gateway.embed([SMOKE_EMBED_TEXT], request_id=request_id)
                total = time.perf_counter() - start
                note = f"dim={len(vec)}"
                print(f"{alias:<11} {'OK':<6} {'-':>11} {_fmt(total):>8}  {request_id} {note}")
        except GatewayError as exc:
            failures += 1
            print(f"{alias:<11} {'FAIL':<6} {'-':>11} {'-':>8}  {request_id} "
                  f"{exc.code} retryable={exc.retryable} {exc.message}")  # fmt: skip
    print(f"결과: {len(aliases) - failures}/{len(aliases)} 성공")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli.smoke", description=__doc__)
    parser.add_argument("--alias", action="append", choices=sorted(ALIASES), default=[])
    args = parser.parse_args(argv)
    aliases = args.alias or ["chat-small", "chat-large", "embed"]
    return run(aliases, GatewayClient(get_settings()))


if __name__ == "__main__":
    sys.exit(main())
