import { ApiRequestError, describeError } from '../api/client'
import type { EvidenceStatus } from '../api/types'

export const EVIDENCE_STATUS_LABEL: Record<string, string> = {
  draft: '작성 중',
  pending: '승인 대기',
  approved: '승인됨',
  rejected: '반려됨',
}

export const EVIDENCE_TYPE_LABEL: Record<string, string> = {
  procedure: '절차서',
  design: '설계 문서',
  test_report: '시험 보고서',
  record: '기록',
  guideline: '가이드',
}

export const DECISION_LABEL: Record<string, string> = {
  submitted: '제출',
  approved: '승인',
  rejected: '반려',
}

export const MAX_UPLOAD_MB = 25

// 서버가 허용 목록으로 내려 주는 콘텐츠 유형 → 고정 확장자. 목록에 없으면 확장자 없음.
const EXTENSION_BY_TYPE: Record<string, string> = {
  'application/pdf': '.pdf',
  'image/png': '.png',
  'image/jpeg': '.jpg',
  'text/plain': '.txt',
  'text/csv': '.csv',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': '.xlsx',
  'application/vnd.openxmlformats-officedocument.presentationml.presentation': '.pptx',
  'application/zip': '.zip',
}

export function extensionFor(contentType: string): string {
  return EXTENSION_BY_TYPE[contentType.split(';')[0].trim().toLowerCase()] ?? ''
}

export function evidenceStatusLabel(status: string): string {
  return EVIDENCE_STATUS_LABEL[status] ?? status
}

export function evidenceTypeLabel(type: string): string {
  return EVIDENCE_TYPE_LABEL[type] ?? type
}

export function EvidenceStatusBadge({ status }: { status: EvidenceStatus | string }) {
  return <span className={`status status--${status}`}>{evidenceStatusLabel(status)}</span>
}

function withRequestId(message: string, err: unknown): string {
  return err instanceof ApiRequestError && err.requestId
    ? `${message} (요청 ID: ${err.requestId})`
    : message
}

/** 검토(제출·승인·반려) 오류를 상황에 맞는 안내로 바꾼다. */
export function reviewErrorMessage(err: unknown): string {
  if (err instanceof ApiRequestError) {
    switch (err.code) {
      case 'self_approval_forbidden':
        return withRequestId('작성자 본인은 승인할 수 없습니다. 다른 편집자나 관리자가 승인해야 합니다.', err)
      case 'invalid_transition':
        return withRequestId(
          '현재 상태에서는 이 작업을 할 수 없습니다. 화면을 새로 고쳐 최신 상태를 확인해 주세요.',
          err,
        )
      case 'not_current_version':
        return withRequestId(
          '최신 버전만 검토할 수 있습니다. 새 버전이 올라왔는지 확인해 주세요.',
          err,
        )
      case 'approved_immutable':
        return withRequestId(
          '승인된 버전은 바꿀 수 없습니다. 새 버전을 올려 주세요.',
          err,
        )
      case 'comment_required':
        return withRequestId('반려 사유를 입력해 주세요.', err)
    }
  }
  return describeError(err)
}

/** 업로드(새 증적·새 버전) 오류 안내. 크기 초과와 빈 파일을 구분한다. */
export function uploadErrorMessage(err: unknown): string {
  if (err instanceof ApiRequestError) {
    if (err.status === 413 || err.code === 'file_too_large') {
      return withRequestId(`파일이 너무 큽니다. ${MAX_UPLOAD_MB}MB 이하만 올릴 수 있습니다.`, err)
    }
    if (err.code === 'empty_file') {
      return withRequestId('빈 파일은 올릴 수 없습니다. 내용이 있는 파일을 선택해 주세요.', err)
    }
  }
  return describeError(err)
}

export function MessageAlert({ message }: { message: string | null }) {
  if (!message) return null
  return (
    <p role="alert" className="alert">
      {message}
    </p>
  )
}

/** ISO 시각을 사람이 읽는 형태로(서버 값 그대로, 초 단위까지). */
export function shortTime(iso: string | null | undefined): string {
  return iso ? iso.replace('T', ' ').slice(0, 19) : '-'
}
