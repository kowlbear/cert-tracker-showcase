"""[공개판] 코파일럿 도구 등록부 — 원본의 도구 11종(읽기 9 + 제안 2)과 스키마(agent/tools.json)는
이 저장소에 없다. 기동 점검 함수만 남겼다.
"""

from app.config import Settings


def check_tool_registry(settings: Settings) -> None:
    """원본은 기동 때 도구 스키마와 구현이 일치하는지 검사한다. 공개판은 검사할 대상이 없다."""
    return None
