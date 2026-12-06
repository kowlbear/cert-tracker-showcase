#!/usr/bin/env bash
# 데모 프로필 정리: 리소스 그룹 삭제 + Key Vault purge 안내. 포트폴리오 캡처(portfolio/captures/)를 먼저 남긴다.
# 사용: CONFIRM=yes bash infra/demo/teardown.sh
set -euo pipefail
ENV_NAME="${ENV_NAME:-certdemo}"
RG="rg-${ENV_NAME}"

if ! az group show -n "$RG" >/dev/null 2>&1; then echo "$RG 가 없습니다"; exit 0; fi
# 삭제 전 안전 확인: 데모 프로필이 만든 그룹(태그 profile=demo)만 지운다. ENV_NAME 오타로 다른 그룹을 지우지 않게
PROFILE_TAG="$(az group show -n "$RG" --query "tags.profile" -o tsv 2>/dev/null || true)"
if [ "$PROFILE_TAG" != "demo" ]; then
  echo "ERROR: $RG 의 태그 profile 이 'demo' 가 아닙니다(값: '${PROFILE_TAG:-없음}'). 데모 프로필이 만든 그룹이 아니므로 삭제하지 않습니다." >&2
  exit 3
fi
KV="$(az keyvault list -g "$RG" --query "[0].name" -o tsv 2>/dev/null || true)"
echo "삭제 대상: 리소스 그룹 $RG (Key Vault: ${KV:-없음})"
echo "Container Apps 환경이 만든 ME_ 관리 리소스 그룹은 환경 삭제 때 함께 지워집니다."
[ "${CONFIRM:-}" = "yes" ] || { echo "CONFIRM=yes 를 붙여 다시 실행하세요(캡처를 먼저 남겼는지 확인)."; exit 2; }

az group delete -n "$RG" --yes --no-wait
echo "삭제 요청 완료(--no-wait). 진행 확인: az group exists -n $RG"
if [ -n "$KV" ]; then
  cat <<EOF

Key Vault 는 soft delete 상태로 남습니다(보존 7일, purge protection 은 켜지 않음).
리소스 그룹 삭제가 끝난 뒤(az group exists -n $RG 가 false) 같은 이름이 필요하면:
  az keyvault purge --name $KV --location koreacentral
(이름은 환경 이름·구독 해시로 정해지므로 ENV_NAME 을 바꿔 다시 배포하면 purge 없이도 겹치지 않습니다.)
EOF
fi
echo "로컬 정리: docker rmi cert-demo-migrate-base (ACR 이미지는 그룹과 함께 삭제됨), ~/.ssh/cert-demo-ollama(.pub) 는 필요 없으면 삭제"
