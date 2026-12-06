"""코파일럿 SSE 응답 검사기(배포 스모크·데모 deploy.sh 공용).

사용: python sse_check.py <파일|-> [--http-code N]   /   python sse_check.py --selftest
종료 코드: 0 = done 이벤트가 있고 error 가 없음, 1 = 그 밖(원인을 출력).

서버 형식(api/app/copilot/events.py format_sse): "id: N\\nevent: 이름\\ndata: JSON\\n\\n", 15초마다 ": keepalive".
이 검사기는 CRLF·`event:` 뒤 공백 유무·여러 줄 data·주석 줄을 모두 견딘다. 표준 라이브러리만 쓴다.
"""

from __future__ import annotations

import json
import sys


def parse(raw: bytes) -> tuple[list[tuple[str, dict]], int]:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    events: list[tuple[str, dict]] = []
    keepalives = 0
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        name, data = "", []
        comment_only = True
        for line in block.split("\n"):
            if line.startswith(":"):
                continue
            comment_only = False
            field, _, value = line.partition(":")
            value = value[1:] if value.startswith(" ") else value
            if field == "event":
                name = value
            elif field == "data":
                data.append(value)
        if comment_only:
            keepalives += 1
            continue
        try:
            payload = json.loads("\n".join(data)) if data else {}
        except ValueError:
            payload = {"_raw": "\n".join(data)[:200]}
        events.append((name, payload if isinstance(payload, dict) else {"_raw": payload}))
    return events, keepalives


def summarize(raw: bytes, http_code: str = "") -> int:
    events, keepalives = parse(raw)
    count: dict[str, int] = {}
    for name, _ in events:
        count[name] = count.get(name, 0) + 1
    print(
        "SSE 이벤트: agent=%d token=%d done=%d error=%d keepalive=%d (HTTP %s, %d bytes)"
        % (count.get("agent", 0), count.get("token", 0), count.get("done", 0),
           count.get("error", 0), keepalives, http_code or "?", len(raw))
    )  # fmt: skip
    if http_code and not http_code.startswith("2"):
        print("FAIL HTTP 오류(스트림이 열리기 전). 본문 앞부분:", raw[:300].decode("utf-8", "replace"))
        return 1
    if not events:
        print("FAIL 이벤트 0건. 본문 앞부분:", raw[:300].decode("utf-8", "replace"))
        return 1
    for name, payload in events:
        if name == "error":
            print("FAIL error 이벤트 code=%s request_id=%s" % (payload.get("code"), payload.get("request_id")))
            return 1
    if count.get("done", 0) != 1:
        print("FAIL done 이벤트가 없다(타임아웃·중단)")
        return 1
    done = next(p for n, p in events if n == "done")
    print("OK   코파일럿 응답 완료 request_id=%s" % done.get("request_id", "?"))
    return 0


SAMPLE = (
    b': keepalive\n\n'
    b'id: 1\nevent: agent\ndata: {"name":"worker","step":"start","scenario":null,"request_id":"r1"}\n\n'
    b'id: 2\nevent: token\ndata: {"text":"\xec\xa7\x84\xec\xb2\x99","request_id":"r1"}\n\n'
    b'id: 3\nevent: done\ndata: {"request_id":"r1","message_id":"m"}\n\n'
)


def selftest() -> int:
    assert summarize(SAMPLE, "200") == 0
    assert summarize(SAMPLE.replace(b"\n", b"\r\n"), "200") == 0  # CRLF
    assert summarize(SAMPLE.replace(b"event: ", b"event:"), "200") == 0  # 공백 없는 필드
    assert summarize(SAMPLE.replace(b"event: done", b"event: error"), "200") == 1
    assert summarize(SAMPLE.rsplit(b"id: 3", 1)[0], "200") == 1  # done 없음
    assert summarize(b'{"code":"VALIDATION","message":"x","request_id":"r"}', "422") == 1
    assert summarize(b"", "") == 1
    print("selftest ok")
    return 0


def main(argv: list[str]) -> int:
    if "--selftest" in argv:
        return selftest()
    code = ""
    if "--http-code" in argv:
        i = argv.index("--http-code")
        code = argv[i + 1]
        del argv[i : i + 2]
    src = argv[1] if len(argv) > 1 else "-"
    raw = sys.stdin.buffer.read() if src == "-" else open(src, "rb").read()
    return summarize(raw, code)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
