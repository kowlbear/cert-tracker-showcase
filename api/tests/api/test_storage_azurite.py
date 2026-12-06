"""Azurite(로컬 Blob) 통합 테스트 1건. AZURITE_INTEGRATION=1일 때만 켠다(localhost:10000)."""

import os
from uuid import uuid4

import pytest

from app.adapters.storage import AzureBlobStorage, BlobNotFound, make_blob_path

pytestmark = pytest.mark.skipif(
    os.environ.get("AZURITE_INTEGRATION") != "1", reason="AZURITE_INTEGRATION=1 일 때만 실행"
)


def test_azurite_put_get_delete_roundtrip() -> None:
    container = f"evidence-test-{uuid4().hex[:8]}"  # 전용 컨테이너, 끝나면 삭제
    # 공개된 Azurite 개발 계정 약식 표기(키를 코드에 쓰지 않는다)
    storage = AzureBlobStorage(connection_string="UseDevelopmentStorage=true", container=container)
    path = make_blob_path(uuid4(), uuid4(), 1)
    try:
        storage.put(path, b"azurite body", "application/pdf")
        got = storage.get(path)
        assert got.data == b"azurite body" and got.content_type == "application/pdf"
        with pytest.raises(Exception, match="Blob 쓰기 실패"):
            storage.put(path, b"again", "application/pdf")  # 덮어쓰기 금지
        storage.delete(path)
        with pytest.raises(BlobNotFound):
            storage.get(path)
    finally:
        storage._client().delete_container()
