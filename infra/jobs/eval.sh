#!/bin/sh
# 코파일럿 평가 Job 본문(평가 이미지 cert-tracker/api-eval, 평가 전용 관리 ID id-eval-* = DB app_user 로 동작). 로컬 하네스(.agentic-dev/harness.py eval)의 뒷부분과 같은 일:
#   임베딩 적재(평가 DB, 데모 회사) -> python -m app.eval.run --runs 3 --no-baseline --profile standard
# 앞부분(평가 DB 재생성·마이그레이션·데모 시드)은 마이그레이션 ID 가 해야 하므로 job-eval-db 가 먼저 한다(절대 규칙 2).
# 리포트(md·json)는 컨테이너 안 /tmp/eval-out 에 쓰고, 끝난 뒤(성공·실패 모두) 평가 리포트 전용 Blob 컨테이너로 올린다
# (관리 ID 로 인증, 회사 증적 컨테이너와 분리). 올리지 못해도 평가 종료 코드는 그대로 돌려준다.
# 이미지: 평가 이미지(cert-tracker/api-eval, api/Dockerfile 의 eval 단계 — /agent/eval_set.jsonl 등을 포함). 평가 전용 ID(id-eval-*)로 실행.
# 환경: EVAL_ALLOW_ENV EVAL_RUN_LOCATION EVAL_GIT_COMMIT(이미지 태그 = 커밋 SHA, run_job.sh 의 JOB_SET_ENV) EVAL_DEMO_ORG EVAL_RUNS EVAL_BLOB_ACCOUNT_URL EVAL_BLOB_CONTAINER AZURE_CLIENT_ID + 앱 DB·게이트웨이 변수(jobs.bicep)
# 미검증: 실행해 보지 못했다. 실행기의 Azure 지원(feat/eval-azure-db: DB_AUTH_MODE=entra, EVAL_ALLOW_ENV)이 함께 병합돼 있어야 한다(DEPLOY.md).
set -u
OUT=/tmp/eval-out
mkdir -p "$OUT"

# 실행기의 DB 이름 검사보다 임베딩이 먼저 도므로, 여기서 먼저 평가 DB 인지 확인한다(아니면 데모 회사 임베딩이 다른 DB 에 들어갈 수 있다)
case "${DB_NAME:-}" in
  ""|*[!a-z0-9_]*) echo "eval: DB_NAME 이 비었거나 허용되지 않는 문자(소문자·숫자·밑줄만)" >&2; exit 2 ;;
  tracker_eval) ;;
  tracker_eval_?*) [ "${#DB_NAME}" -le 53 ] || { echo "eval: DB_NAME 이 너무 길다(접미사 40자 이하, 실행기와 같은 상한)" >&2; exit 2; } ;;
  *) echo "eval: DB_NAME 이 평가 전용 DB(tracker_eval 또는 tracker_eval_*)가 아니다" >&2; exit 2 ;;
esac

echo "eval: embed_ingest (org=$EVAL_DEMO_ORG, db=$DB_NAME)"
python -m app.cli.embed_ingest --org "$EVAL_DEMO_ORG" || { echo "eval: embed_ingest 실패" >&2; exit 1; }

# 리포트·진행 파일은 비루트가 쓸 수 있는 /tmp 에(실행기 기본 위치는 이미지 루트 아래라 쓸 수 없다)
python -m app.eval.run --runs "${EVAL_RUNS:-3}" --no-baseline --profile standard --out-dir "$OUT" --progress-dir "$OUT/progress"
rc=$?
echo "eval: runner exit $rc"

# 리포트 업로드(Blob). 실행기가 --out-dir 에 쓴 파일만. 실패는 알리되 종료 코드를 덮어쓰지 않는다
python - <<'PY' || echo "eval: 리포트 업로드 실패 — 전체 리포트는 이 실행에서 회수되지 않았다(로그의 요약 줄만 남음)" >&2
import os, pathlib
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import BlobServiceClient

out = pathlib.Path("/tmp/eval-out")
files = [p for p in out.rglob("*") if p.is_file()]
if not files:
    raise SystemExit("업로드할 리포트 파일이 없다")
svc = BlobServiceClient(os.environ["EVAL_BLOB_ACCOUNT_URL"],
                        credential=ManagedIdentityCredential(client_id=os.environ.get("AZURE_CLIENT_ID") or None))
cont = svc.get_container_client(os.environ["EVAL_BLOB_CONTAINER"])
for p in files:
    name = p.relative_to(out).as_posix()
    with p.open("rb") as fh:
        cont.upload_blob(name, fh, overwrite=False)  # 같은 이름 덮어쓰지 않는다(리포트 파일명에 시각이 있음)
    print("eval: uploaded", name)
PY
exit "$rc"
