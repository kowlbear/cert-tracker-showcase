"""증적 파일 저장소. 같은 인터페이스로 dev(Azurite)·azure(Blob)·memory(테스트) 구현을 바꾼다.

경로는 서버가 만든다(`make_blob_path`). 클라이언트가 준 파일 이름은 경로에 쓰지 않는다.
경로의 첫 조각은 항상 회사 ID라서, 다른 회사 경로는 `ensure_org_path`가 거부한다.
"""

from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.config import Settings


class StorageError(RuntimeError):
    """저장소 쓰기·읽기 실패. 호출자는 DB 트랜잭션을 롤백한다."""


class BlobNotFound(StorageError):
    pass


@dataclass(frozen=True)
class StoredBlob:
    data: bytes
    content_type: str


class Storage(Protocol):
    def put(self, path: str, data: bytes, content_type: str) -> None: ...
    def get(self, path: str) -> StoredBlob: ...
    def delete(self, path: str) -> None: ...


def make_blob_path(org_id: UUID, evidence_id: UUID, version: int) -> str:
    """`<organization_id>/evidence/<evidence_id>/v<version>-<임의값>` — 서버만 만든다."""
    return f"{org_id}/evidence/{evidence_id}/v{version}-{uuid4().hex[:12]}"


def ensure_org_path(org_id: UUID, path: str) -> None:
    """저장소 읽기 직전의 방어선: 경로가 호출 회사의 접두어가 아니면 거부한다."""
    if not path.startswith(f"{org_id}/") or ".." in path.split("/"):
        raise BlobNotFound("다른 회사의 경로입니다")


class MemoryStorage:
    """테스트용 메모리 구현."""

    def __init__(self) -> None:
        self.blobs: dict[str, StoredBlob] = {}

    def put(self, path: str, data: bytes, content_type: str) -> None:
        if path in self.blobs:
            raise StorageError("이미 있는 경로입니다")
        self.blobs[path] = StoredBlob(data, content_type)

    def get(self, path: str) -> StoredBlob:
        try:
            return self.blobs[path]
        except KeyError:
            raise BlobNotFound(path) from None

    def delete(self, path: str) -> None:
        self.blobs.pop(path, None)


class AzureBlobStorage:
    """Azure Blob 구현. dev(Azurite)는 연결 문자열, azure는 관리 ID(account_url + credential).

    azure 모드는 컨테이너를 만들지 않는다(인프라가 만든다. 앱 ID는 Blob 데이터 쓰기 권한만 가진다).

    SDK 클라이언트는 처음 쓸 때 만든다(연결 설정이 없는 환경에서도 앱이 뜬다).
    """

    def __init__(
        self,
        *,
        connection_string: str = "",
        account_url: str = "",
        container: str = "evidence",
        credential: Any = None,
    ) -> None:
        self._credential = credential
        self._connection_string = connection_string
        self._account_url = account_url
        self._container_name = container
        self._container: Any = None

    def _client(self) -> Any:
        if self._container is None:
            from azure.core.exceptions import ResourceExistsError
            from azure.storage.blob import BlobServiceClient

            if self._connection_string:  # dev(Azurite): 컨테이너를 만든다
                service = BlobServiceClient.from_connection_string(self._connection_string)
                container = service.get_container_client(self._container_name)
                try:
                    container.create_container()
                except ResourceExistsError:
                    pass
            elif self._account_url and self._credential is not None:  # azure: 관리 ID
                service = BlobServiceClient(self._account_url, credential=self._credential)
                container = service.get_container_client(self._container_name)
            else:
                raise StorageError("Blob 연결 설정이 없습니다")
            self._container = container
        return self._container

    def put(self, path: str, data: bytes, content_type: str) -> None:
        from azure.storage.blob import ContentSettings

        try:
            self._client().upload_blob(
                path,
                data,
                overwrite=False,
                content_settings=ContentSettings(content_type=content_type),
            )
        except Exception as exc:
            raise StorageError(f"Blob 쓰기 실패: {type(exc).__name__}") from exc

    def get(self, path: str) -> StoredBlob:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            stream = self._client().download_blob(path)
            return StoredBlob(stream.readall(), stream.properties.content_settings.content_type)
        except ResourceNotFoundError:
            raise BlobNotFound(path) from None
        except Exception as exc:
            raise StorageError(f"Blob 읽기 실패: {type(exc).__name__}") from exc

    def delete(self, path: str) -> None:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            self._client().delete_blob(path)
        except ResourceNotFoundError:
            pass
        except Exception as exc:
            raise StorageError(f"Blob 삭제 실패: {type(exc).__name__}") from exc


def build_storage(settings: Settings, credential: Any = None) -> Storage:
    mode = settings.storage_mode
    if mode == "memory":
        return MemoryStorage()
    if mode == "dev":
        return AzureBlobStorage(
            connection_string=settings.blob_connection_string, container=settings.blob_container
        )
    if mode == "azure":
        if credential is None:
            from app.adapters.azure_identity import managed_identity_credential

            credential = managed_identity_credential(settings)
        return AzureBlobStorage(
            account_url=settings.blob_account_url,
            container=settings.blob_container,
            credential=credential,
        )
    raise ValueError(f"STORAGE_MODE는 dev|azure|memory여야 합니다: {mode!r}")
