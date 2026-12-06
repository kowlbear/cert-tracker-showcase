# 운영 증빙 절차 (데모 프로필)

`portfolio/captures/` 에 캡처를 저장한다(파일 이름 예: `scale-before.png`). 아래 명령은 `deploy.sh smoke`·`urls` 가 끝난 뒤 실행한다. 변수:

```bash
RG=rg-certdemo           # ENV_NAME 을 바꿨다면 맞춘다
az extension add -n containerapp -y --only-show-errors
WEB=https://$(az containerapp show -n web -g $RG --query properties.configuration.ingress.fqdn -o tsv)
```

## 1. 스케일 (api 레플리카 수 변경·확인)

api 는 기본 최소 1·최대 3, Multiple 리비전 모드다.

```bash
# 이전: 현재 레플리카
az containerapp replica list -n api -g $RG -o table
az containerapp show -n api -g $RG --query "properties.template.scale" -o json

# 수동으로 최소 3 으로 올린다
az containerapp update -n api -g $RG --min-replicas 3 --max-replicas 3
# (새 리비전이 생긴다. Multiple 모드라 새 리비전이 트래픽 100% 를 받는다. 최신 리비전만 확인)
REV=$(az containerapp revision list -n api -g $RG --query "[?properties.active] | sort_by(@,&properties.createdTime)[-1].name" -o tsv)
az containerapp replica list -n api -g $RG --revision $REV -o table   # 레플리카 3개 Running

# 되돌리기
az containerapp update -n api -g $RG --min-replicas 1 --max-replicas 3
```

캡처: (1) 위 `replica list` 결과(전·후), (2) 포털 > Container Apps > api > 크기 조정 및 복제본 화면에서 복제본 3개, (3) 포털 > 개요의 리비전 목록.

참고: 스케일 변경은 새 리비전을 만든다. 리비전 활성 수가 늘면 자원을 더 쓰니 끝나면 이전 리비전을 `az containerapp revision deactivate` 한다.

## 2. 리비전 롤백 1회 (새 리비전 배포 -> 이전 리비전으로 트래픽 전환)

```bash
ACR=$(az acr list -g $RG --query "[0].loginServer" -o tsv)
OLD=$(az containerapp revision list -n api -g $RG --query "sort_by([?properties.active], &properties.createdTime)[-1].name" -o tsv)
echo "현재(이전) 리비전: $OLD"

# 새 리비전: 같은 이미지에 환경 변수 하나를 바꿔 배포(표식으로 쓴다). 코드 변경 없이 "새 배포"를 만든다
az containerapp update -n api -g $RG --revision-suffix v2 --set-env-vars DEMO_REVISION_NOTE=v2
az containerapp revision list -n api -g $RG -o table                 # 두 리비전, v2 가 트래픽 100%
curl -fsS -o /dev/null -w '%{http_code}\n' $WEB/                      # 서비스 정상 확인

# 롤백: 트래픽을 이전 리비전으로 전환
az containerapp ingress traffic set -n api -g $RG --revision-weight $OLD=100
az containerapp revision list -n api -g $RG --query "[].{name:name,active:properties.active,traffic:properties.trafficWeight}" -o table

# 정리: v2 비활성화
az containerapp revision deactivate -n api -g $RG --revision api--v2
```

캡처: (1) 새 리비전 배포 직후 `revision list`(v2 100%), (2) 롤백 후 `revision list`(OLD 100%, v2 0%), (3) 포털 > api > 리비전 관리 화면 두 장, (4) 롤백 후 `deploy.sh smoke` 의 `OK` 줄(서비스 정상).

주의: `deploy.sh apps`(stage 3 재배포)는 api 를 Bicep 정의로 되돌려 새 리비전을 만들 수 있다. 증빙을 찍은 뒤에는 재배포하지 않는다. 롤백 대상 이름·`--revision-suffix` 동작은 미검증이다.

## 3. 모니터링 (Log Analytics: 요청 ID 로 api 로그 <-> 게이트웨이 로그 추적)

요청 ID 는 `deploy.sh smoke` 의 `X-Request-Id:` 출력이나 아래로 얻는다.

```bash
TOKEN=$(curl -fsS -X POST $WEB/api/v1/auth/dev-login -H 'Content-Type: application/json' -d '{"email":"security@demo.example"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
RID=demo-$(date +%s)
curl -fsS -D - -o /dev/null $WEB/api/v1/dashboard -H "Authorization: Bearer $TOKEN" -H "X-Request-Id: $RID" | grep -i x-request-id   # 응답 헤더로 같은 ID 반환
```

코파일럿 요청은 게이트웨이까지 같은 ID 를 전달한다(`X-Request-Id` 헤더 + 사용량 로그 메타데이터). 코파일럿 질문 1건을 `X-Request-Id: $RID` 로 보낸 뒤(smoke 의 curl 과 같은 방식) 포털 > Log Analytics 워크스페이스 > 로그에서 실행한다. 수집 지연은 수 분이다.

```kusto
// 앱 이름별로 한 번에: web(nginx) · api · ai-gateway
ContainerAppConsoleLogs_CL
| where Log_s has "<RID>"
| project TimeGenerated, ContainerAppName_s, Log_s
| order by TimeGenerated asc
```

```kusto
// 요청 수·지연 개요(캡처용)
ContainerAppConsoleLogs_CL
| where ContainerAppName_s in ("api", "ai-gateway")
| summarize lines = count() by ContainerAppName_s, bin(TimeGenerated, 5m)
| render timechart
```

```kusto
// 시스템 로그: 리비전 전환·스케일 이벤트(스케일·롤백 증빙 보조)
ContainerAppSystemLogs_CL
| where ContainerAppName_s == "api"
| project TimeGenerated, RevisionName_s, Reason_s, Log_s
| order by TimeGenerated desc
```

캡처: (1) 첫 쿼리 결과에서 api 와 ai-gateway 행이 같은 `<RID>` 로 나오는 화면, (2) 두 번째 쿼리 차트, (3) 시스템 로그 쿼리(스케일·리비전 이벤트), (4) 포털 > 컨테이너 앱 환경 > 로그 스트림 또는 Application Insights 개요(워크스페이스 기반, 현재 앱 텔레메트리 연결은 없고 환경 로그가 정본).

미검증·대안:
- 게이트웨이 콘솔 로그에 요청 ID 가 안 찍힐 수 있다(LiteLLM 기본 로그 수준). 그 경우 `ai-gateway` 앱에 환경 변수 `LITELLM_LOG=DEBUG` 를 추가해 다시 한 건 보내거나, 사용량 로그는 `litellm` DB 의 `LiteLLM_SpendLogs` 메타데이터에 있다(psql Job 으로 조회).
- 테이블 이름·컬럼(`ContainerAppConsoleLogs_CL`, `ContainerAppName_s`, `Log_s`)은 환경에 따라 `ContainerAppConsoleLogs`(비 `_CL`)일 수 있다. 쿼리가 비면 워크스페이스의 테이블 목록을 확인한다.
- api 앱은 OTel 콘솔 내보내기를 기본으로 켜므로(`OTEL_ENABLED`) span 이 콘솔 로그로 나가 요청 ID 를 포함할 수 있다.
