import { useState, type ReactNode } from 'react'
import { describeError } from '../api/client'

export function ErrorAlert({ error }: { error: unknown }) {
  if (!error) return null
  return (
    <p role="alert" className="alert">
      {describeError(error)}
    </p>
  )
}

export function Loading({ what = '불러오는 중입니다' }: { what?: string }) {
  return (
    <p role="status" className="muted">
      {what}…
    </p>
  )
}

export function Field({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  )
}

/** 서버가 준 진척 값을 그대로 보여 준다(다시 계산하지 않는다). */
export function Pct({ value }: { value: number | null | undefined }) {
  return <span className="pct">{value === null || value === undefined ? '-' : `${value}%`}</span>
}

export function ProgressBar({ value, label }: { value: number | null; label: string }) {
  if (value === null) return null
  return (
    <progress className="bar" max={100} value={value} aria-label={label} />
  )
}

export const STATUS_LABEL: Record<string, string> = {
  not_started: '시작 전',
  in_progress: '진행 중',
  done: '완료',
  excluded: '제외됨',
  preparing: '준비 중',
  in_audit: '심사 중',
  certified: '인증 완료',
  expired: '만료',
}

export const PRODUCT_TYPE_LABEL: Record<string, string> = {
  digital_product: '디지털 제품',
  packaging: '패키징',
  process: '프로세스',
}

export const SCHEME_LABEL: Record<string, string> = {
  ISASecure_SDLA: 'ISASecure SDLA',
  ISASecure_CSA: 'ISASecure CSA',
  ISASecure_SSA: 'ISASecure SSA',
  IECEE_CB: 'IECEE CB',
  TUV_mark: 'TÜV 마크',
  TUVSUD_mark: 'TÜV SÜD 자체 인증',
  self_assessment: '자체 평가',
}

export const CRA_CLASS_LABEL: Record<string, string> = {
  default: '기본 제품',
  important_1: '중요 제품 1등급',
  important_2: '중요 제품 2등급',
  critical: '핵심 제품',
}

export const EXCLUSION_BASIS_LABEL: Record<string, string> = {
  not_applicable: '해당 기능 없음',
  scope: '평가 범위 축소',
}

export function statusLabel(status: string): string {
  return STATUS_LABEL[status] ?? status
}

/** 쓰기 요청 훅: 실행 중·오류 상태를 관리한다. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(true)
    setError(null)
    try {
      return await fn()
    } catch (e) {
      setError(e)
      return undefined
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, setError, run }
}
