import type { BlobResult } from '../api/client'
import { ErrorAlert, useAction } from './common'
import { replaceMemberColumns, saveBlob } from '../lib/csv'
import { useMembers } from '../lib/members'

/** CSV 내려받기 두 가지: 서버 원본(member_id) / 화면에서 이름으로 치환한 파일. 이름은 메모리에만 있다. */
export default function CsvExport({
  fetchCsv,
  filename,
}: {
  fetchCsv: () => Promise<BlobResult>
  filename: string
}) {
  const { names, loaded } = useMembers()
  const { busy, error, run } = useAction()

  async function raw() {
    const res = await run(fetchCsv)
    if (res) saveBlob(res.blob, `${filename}.csv`)
  }

  async function named() {
    const res = await run(async () => {
      const got = await fetchCsv()
      const text = await got.blob.text()
      return new Blob([replaceMemberColumns(text, names)], { type: 'text/csv;charset=utf-8' })
    })
    if (res) saveBlob(res, `${filename}-names.csv`)
  }

  return (
    <div className="row">
      <button type="button" disabled={busy} onClick={() => void raw()}>
        CSV 내보내기(원본, member_id)
      </button>
      <button type="button" disabled={busy || !loaded} onClick={() => void named()}>
        CSV 내보내기(이름으로 치환)
      </button>
      <ErrorAlert error={error} />
    </div>
  )
}
