"""Azure 관리 ID 자격 증명. Blob·ACS·DB가 같은 방식으로 쓴다(키·연결 문자열 없음).

ManagedIdentityCredential만 쓴다(DefaultAzureCredential의 환경 변수·CLI 체인을 타지 않는다).
AZURE_CLIENT_ID가 있으면 사용자 할당 ID, 없으면 시스템 할당 ID다.
SDK 임포트는 함수 안에서 한다(dev 모드에서 azure-identity 를 불러오지 않는다).
"""

from typing import Any

from app.config import Settings


def managed_identity_credential(settings: Settings) -> Any:
    from azure.identity import ManagedIdentityCredential

    return ManagedIdentityCredential(client_id=settings.azure_client_id or None)
