// 인증 트래커 Azure 인프라 (Korea Central 고정). 구독 범위 배포: 리소스 그룹까지 이 템플릿이 만든다.
// 실행은 사람이 한다. 먼저 `az bicep build` 와 what-if / `azd provision --preview` 로 확인(infra/README.md).
targetScope = 'subscription'

@minLength(2)
@maxLength(16)
@description('azd 환경 이름. 리소스 그룹 rg-<이름>')
param environmentName string

@allowed(['koreacentral'])
param location string = 'koreacentral'

// ---- 과정 Azure Policy가 요구하는 태그. 값은 사람이 채운다(자리표시를 지어내지 않는다) ----
@minLength(1)
param tagTeam string
@minLength(1)
param tagWeek string
@minLength(1)
param tagOwner string

// ---- 예산(선택) ----
// 2026-12-01 결정: 금액 기준 예산은 선택 사항이다. 금액은 사람이 정하지 않았으므로 기본값으로 지어 넣지 않는다.
// 0(기본)이면 예산 리소스를 만들지 않는다. 0 보다 크면 budgetContactEmail 도 필요하다.
@minValue(0)
param monthlyBudget int = 0
@description('예산 알림 수신 메일. monthlyBudget > 0 일 때만 쓴다(값은 사람이 넣는다)')
param budgetContactEmail string = ''

// ---- Ollama VM ----
@minLength(20)
@description('SSH 공개 키(공개 키는 비밀이 아님). 비밀번호 로그인은 꺼져 있다')
param ollamaSshPublicKey string
@minLength(1)
@description('로컬에서 검증한 Ollama 버전(ollama --version)')
param ollamaVersion string
@description('최초 부트스트랩 동안만 true(NAT 게이트웨이·송신 허용). 모델을 받은 뒤 false로 다시 배포')
param bootstrapEgress bool = true
@description('ai-gateway/litellm.config.yaml 의 모델과 같은 이름. digest 는 ollama list 의 ID(12자리)')
// 표준 구성: chat-small 3b, chat-large 14b, embed bge-m3 (Ollama 0.40.19에서 확인한 ID).
// 7b 를 폴백·비교용으로 더 올리면 디스크 약 4.7GB·받는 시간이 늘고, 세 모델 12.2GB 에 7b(약 5GB)를 더하면 16GB 를 넘어 동시 상주가 안 된다(교체 적재). 표준에서는 뺀다.
param ollamaModels array = [
  { name: 'qwen2.5:3b', digest: '357c53fb659c' }
  { name: 'qwen2.5:14b', digest: '7cdf5a0187d5' }
  { name: 'bge-m3', digest: '790764642607' }
]

// ---- 가동 운영(2026-11-30 결정, roadmap R1): 데모 때만 켠다 ----
@description('true 면 평일 08:30 GPU VM 자동 시작 Logic App 을 만든다. 기본 false(데모 때 env_up.sh 로 켠다). 자동 종료는 항상 있다')
param vmAutoStart bool = false
@description('true(기본)면 매일 지정 시각(KST)에 켜져 있는 과금 자원을 끈다: GPU VM 할당 해제, PostgreSQL 중지(중지해도 7일 뒤 자동 재시작되므로), api·ai-gateway 최소 복제본 0. 끄려면 false(그날 자정을 넘겨 켜 둘 때)')
param autoOff bool = true
@description('자동 끄기 시각(시, KST). 기본 0 = 00:00. VM·DB·앱 세 일정이 같은 시각을 쓴다')
@minValue(0)
@maxValue(23)
param autoOffHour int = 0
@description('자동 끄기 시각(분)')
@minValue(0)
@maxValue(59)
param autoOffMinute int = 0
@description('api 최소 복제본. 데모 날 1, 꺼 둘 때 0')
@minValue(0)
param apiMinReplicas int = 1
@description('ai-gateway 최소 복제본. 데모 날 1, 꺼 둘 때 0')
@minValue(0)
param gatewayMinReplicas int = 1

// ---- 비밀: 파일·파라미터 파일에 쓰지 않는다. 배포 시 입력(azd 프롬프트/환경)으로만 받아 Key Vault에 저장 ----
@secure()
param postgresAdminPassword string
@secure()
param litellmDbPassword string
@secure()
param litellmMasterKey string
@secure()
param aiGatewayKey string
@secure()
param authSigningKey string

param appBaseUrl string = ''

// ---- 앱 설정(B3 의 AUTH_MODE=entra·MAIL_MODE=acs 필수 값). 기본값 없음: 배포 때 사람이 입력한다(값을 지어내지 않는다) ----
@description('Entra External ID 테넌트 ID(GUID) -> ENTRA_TENANT_ID')
param entraTenantId string
@description('SPA 앱 등록의 클라이언트 ID(토큰 aud) -> ENTRA_CLIENT_ID')
param entraClientId string
@description('External ID 테넌트의 서브도메인(<이름>.ciamlogin.com 의 이름) -> ENTRA_TENANT_SUBDOMAIN')
param entraTenantSubdomain string
@description('ACS 엔드포인트(https://...) -> ACS_ENDPOINT. 관리 ID 로 인증하므로 키는 없다')
param acsEndpoint string
@description('ACS 에서 인증한 도메인의 발신 주소 -> MAIL_FROM')
param mailFrom string

var tags = {
  team: tagTeam
  week: tagWeek
  owner: tagOwner
  'azd-env-name': environmentName
}
var resourceToken = toLower(uniqueString(subscription().id, environmentName, location))

resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: 'rg-${environmentName}'
  location: location
  tags: tags
}

module identity 'modules/identity.bicep' = {
  scope: rg
  name: 'identity'
  params: { location: location, tags: tags, resourceToken: resourceToken }
}

module monitoring 'modules/monitoring.bicep' = {
  scope: rg
  name: 'monitoring'
  params: { location: location, tags: tags, resourceToken: resourceToken }
}

module network 'modules/network.bicep' = {
  scope: rg
  name: 'network'
  params: {
    location: location
    tags: tags
    resourceToken: resourceToken
    bootstrapEgress: bootstrapEgress
  }
}

module data 'modules/data.bicep' = {
  scope: rg
  name: 'data'
  params: {
    location: location
    tags: tags
    resourceToken: resourceToken
    tenantId: tenant().tenantId
    peSubnetId: network.outputs.peSubnetId
    dnsZonePostgresId: network.outputs.dnsZonePostgresId
    dnsZoneBlobId: network.outputs.dnsZoneBlobId
    dnsZoneVaultId: network.outputs.dnsZoneVaultId
    apiIdentity: identity.outputs.api
    gatewayIdentity: identity.outputs.gateway
    migrateIdentity: identity.outputs.migrate
    embedIdentity: identity.outputs.embed
    evalIdentity: identity.outputs.eval
    postgresAdminPassword: postgresAdminPassword
    litellmDbPassword: litellmDbPassword
    litellmMasterKey: litellmMasterKey
    aiGatewayKey: aiGatewayKey
    authSigningKey: authSigningKey
  }
}

module registry 'modules/registry.bicep' = {
  scope: rg
  name: 'registry'
  params: {
    location: location
    tags: tags
    resourceToken: resourceToken
    pullPrincipalIds: [
      identity.outputs.web.principalId
      identity.outputs.api.principalId
      identity.outputs.migrate.principalId
      identity.outputs.embed.principalId
      identity.outputs.eval.principalId
    ]
  }
}

module ollama 'modules/ollama-vm.bicep' = {
  scope: rg
  name: 'ollama-vm'
  params: {
    location: location
    tags: tags
    resourceToken: resourceToken
    vmSubnetId: network.outputs.vmSubnetId
    sshPublicKey: ollamaSshPublicKey
    ollamaVersion: ollamaVersion
    models: ollamaModels
    vmAutoStart: vmAutoStart
    autoOff: autoOff
    autoOffHour: autoOffHour
    autoOffMinute: autoOffMinute
  }
}

module apps 'modules/apps.bicep' = {
  scope: rg
  name: 'apps'
  params: {
    location: location
    tags: tags
    resourceToken: resourceToken
    acaSubnetId: network.outputs.acaSubnetId
    logAnalyticsName: monitoring.outputs.workspaceName
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    acrLoginServer: registry.outputs.loginServer
    webIdentity: identity.outputs.web
    apiIdentity: identity.outputs.api
    gatewayIdentity: identity.outputs.gateway
    keyVaultUri: data.outputs.keyVaultUri
    secretNames: data.outputs.secretNames
    blobAccountUrl: data.outputs.blobAccountUrl
    blobContainer: data.outputs.blobContainer
    postgresHost: data.outputs.postgresHost
    ollamaPrivateIp: ollama.outputs.privateIp
    appBaseUrl: appBaseUrl
    entraTenantId: entraTenantId
    entraClientId: entraClientId
    entraTenantSubdomain: entraTenantSubdomain
    acsEndpoint: acsEndpoint
    mailFrom: mailFrom
    apiMinReplicas: apiMinReplicas
    gatewayMinReplicas: gatewayMinReplicas
  }
}

// 배포 파이프라인(B2)이 시작하는 수동 Job: 마이그레이션·검증(마이그레이션 ID), 임베딩 적재(임베딩 ID), 별칭 스모크(api ID)
module jobs 'modules/jobs.bicep' = {
  scope: rg
  name: 'jobs'
  params: {
    location: location
    tags: tags
    environmentId: apps.outputs.environmentId
    acrLoginServer: registry.outputs.loginServer
    migrateIdentity: identity.outputs.migrate
    embedIdentity: identity.outputs.embed
    apiIdentity: identity.outputs.api
    evalIdentity: identity.outputs.eval
    keyVaultUri: data.outputs.keyVaultUri
    secretNames: data.outputs.secretNames
    postgresHost: data.outputs.postgresHost
    gatewayFqdn: apps.outputs.gatewayFqdn
    blobAccountUrl: data.outputs.blobAccountUrl
    evalReportsContainer: data.outputs.evalReportsContainer
  }
}

// 자정 자동 끄기(2026-12-01 결정): 매일 autoOffHour:autoOffMinute(KST)에 켜져 있으면 끈다. VM 은 ollama-vm.bicep 안에 있다.
// 세 일정은 서로 독립이라 순서를 보장하지 않는다(env_down.sh 는 복제본 0 -> VM -> DB 순서). 앱이 DB 없이 몇 분 떠 있어도 자정이라 문제없다고 판단했다.
// 실행 기록(Logic App > 실행 기록)이 "그 시각에 무엇이 켜져 있었고 무엇을 껐는지"의 확인 수단이다(README).
module pgStop 'modules/pg-schedule.bicep' = if (autoOff) {
  scope: rg
  name: 'pg-stop-schedule'
  params: {
    location: location
    tags: tags
    name: 'logic-pg-stop-${resourceToken}'
    serverName: data.outputs.postgresName
    hour: autoOffHour
    minute: autoOffMinute
  }
}

module appsOff 'modules/app-schedule.bicep' = if (autoOff) {
  scope: rg
  name: 'apps-off-schedule'
  params: {
    location: location
    tags: tags
    name: 'logic-apps-off-${resourceToken}'
    apiAppName: apps.outputs.apiName
    gatewayAppName: apps.outputs.gatewayName
    hour: autoOffHour
    minute: autoOffMinute
  }
}

module budget 'modules/budget.bicep' = if (monthlyBudget > 0) {
  scope: rg
  name: 'budget'
  params: {
    budgetName: 'budget-${environmentName}'
    amount: monthlyBudget
    contactEmail: budgetContactEmail
  }
}

output AZURE_RESOURCE_GROUP string = rg.name
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = registry.outputs.loginServer
output AZURE_KEY_VAULT_NAME string = data.outputs.keyVaultName
output POSTGRES_HOST string = data.outputs.postgresHost
output OLLAMA_VM_NAME string = ollama.outputs.vmName
output WEB_URL string = 'https://${apps.outputs.webFqdn}'
output AZURE_ACA_ENVIRONMENT string = apps.outputs.environmentName
output POSTGRES_SERVER_NAME string = data.outputs.postgresName
output API_URL string = 'https://${apps.outputs.apiFqdn}'
