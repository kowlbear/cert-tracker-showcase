"""메일 어댑터: MAIL_MODE=smtp(로컬 Mailpit)|acs(Azure Communication Services) 구현 교체."""

import logging
import smtplib
from collections.abc import Mapping
from email.message import EmailMessage
from typing import Any, Protocol

from app.config import Settings

logger = logging.getLogger(__name__)


class MailError(RuntimeError):
    pass


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpMailer:
    def __init__(self, host: str, port: int, sender: str) -> None:
        self._host, self._port, self._sender = host, port, sender

    def send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self._sender, to, subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(self._host, self._port, timeout=10) as smtp:
                smtp.send_message(msg)
        except (OSError, smtplib.SMTPException):
            # 원인 예외 문자열에는 수신 주소가 들어갈 수 있어 연결하지 않는다
            raise MailError("메일 발송에 실패했습니다") from None


class AcsMailer:
    """Azure Communication Services Email. 관리 ID(TokenCredential)로 인증한다(키 없음).

    SDK 클라이언트는 처음 보낼 때 만든다. 보낸 뒤 결과가 Succeeded가 될 때까지 기다린다
    (초대 API는 발송 실패를 502로 알려야 하므로). 수신 주소·원인 문자열은 오류에 싣지 않는다.
    """

    def __init__(
        self, endpoint: str, sender: str, credential: Any = None, timeout_s: float = 30.0
    ) -> None:
        self._endpoint, self._sender = endpoint, sender
        self._credential = credential
        self._timeout_s = timeout_s
        self._client: Any = None

    def _get_client(self) -> Any:
        if self._client is None:
            from azure.communication.email import EmailClient

            self._client = EmailClient(
                self._endpoint,
                self._credential,
                connection_timeout=self._timeout_s,
                read_timeout=self._timeout_s,
            )
        return self._client

    def send(self, to: str, subject: str, body: str) -> None:
        message = {
            "senderAddress": self._sender,
            "recipients": {"to": [{"address": to}]},
            "content": {"subject": subject, "plainText": body},
        }
        try:
            poller = self._get_client().begin_send(message)
            result = poller.result(timeout=self._timeout_s)
        except TimeoutError:
            self._log_unconfirmed()
            raise MailError("메일 발송에 실패했습니다") from None
        except Exception:
            raise MailError("메일 발송에 실패했습니다") from None
        if not isinstance(result, Mapping) or result.get("status") != "Succeeded":
            done = getattr(poller, "done", None)
            if callable(done) and not done():  # 시간 안에 끝나지 않음: 결과 없이 돌아온 경우
                self._log_unconfirmed()
            raise MailError("메일 발송에 실패했습니다")

    @staticmethod
    def _log_unconfirmed() -> None:
        # 발송 요청은 접수됐을 수 있다(상태 미확인). 수신 주소·원인 문자열은 남기지 않는다
        logger.warning("ACS 메일 발송 상태를 시간 안에 확인하지 못했습니다(발송됐을 수 있음)")


def build_mailer(settings: Settings, credential: Any = None) -> Mailer:
    if settings.mail_mode == "acs":
        if credential is None:
            from app.adapters.azure_identity import managed_identity_credential

            credential = managed_identity_credential(settings)
        return AcsMailer(settings.acs_endpoint, settings.mail_from, credential)
    return SmtpMailer(settings.smtp_host, settings.smtp_port, settings.mail_from)
