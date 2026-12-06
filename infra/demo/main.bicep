// 인증 트래커 Azure "데모 프로필" (Korea Central 고정). 구독 범위 배포: 리소스 그룹까지 만든다.
// 오늘 실제로 뜨는 것이 목적인 최소 구성이다. 표준 설계(infra/main.bicep, 1194ce8)와의 차이는 infra/demo/README.md.
// 실행은 사람(오케스트레이터)이 한다: infra/demo/deploy.sh. 먼저 `az bicep build` 와 what-if.
//
// stage 1: 기반(ID·로그·네트워크·ACR·Key Vault·PostgreSQL·Ollama VM) — 이미지 없이 가능
// stage 2: + Container Apps 환경·Job(이미지가 ACR 에 있어야 함)
// stage 3: + blob·ai-gateway·api·web (마이그레이션 Job 이 끝난 뒤)
targetScope = 'subscription'

@minLength(2)
@maxLength(16)
param environmentName string = 'certdemo'

@allowed(['koreacentral'])
param location string = 'koreacentral'

@allowed([1, 2, 3])
param stage int = 1

// ---- 과정 Azure Policy 필수 태그 ----
param tagTeam string = 'cert-tracker'
param tagWeek string = '7'
param tagOwner string = 'kowlbear'

// ---- 예산(구독 통화 기준 금액. 기본 50) ----
@minValue(1)
param monthlyBudget int = 50
param budgetContactEmail string

// ---- Ollama CPU VM ----
param ollamaSshPublicKey string
param ollamaVmSize string = 'Standard_D8s_v5'
param ollamaVersion string = ''
param ollamaModels array = ['qwen2.5:3b', 'bge-m3']
param ollamaAutoShutdownTime string = ''
param natEnabled bool = true

// ---- 접근 제어 ----
@description('web 외부 인그레스 IP 허용 목록(CIDR). 비어 있으면 전체 허용(AUTH_MODE=dev 노출 위험, README)')
param allowedCidrs array = []
@description('배포자의 Entra 개체 ID(az ad signed-in-user show --query id). Key Vault 비밀 읽기·쓰기 권한을 받는다')
param deployerObjectId string = ''

// ---- 이미지 ----
param imageTag string = 'demo'
@description('docker-compose.yml 의 Azurite 연결 문자열(공개된 개발용 값)')
param azuriteConnectionString string = ''
param copilotTodayOverride string = '2026-12-10'

// ---- 비밀: 파일에 쓰지 않는다. deploy.sh 가 실행 시점에 만들어 넘기고 Key Vault 에만 저장 ----
@secure()
param pgAdminPassword string
@secure()
param appUserPassword string
@secure()
param litellmMasterKey string
@secure()
param aiGatewayKey string
@secure()
param authSigningKey string

var tags = {
  team: tagTeam
  week: tagWeek
  owner: tagOwner
  profile: 'demo'
}
var resourceToken = toLower(uniqueString(subscription().id, environmentName, location))

resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: 'rg-${environmentName}'
  location: location
  tags: tags
}

module identity 'modules/identity.bicep' = {
  scope: rg
  name: 'demo-identity'
  params: { location: location, tags: tags, resourceToken: resourceToken }
}

// 표준 설계 모듈 재사용
module monitoring '../modules/monitoring.bicep' = {
  scope: rg
  name: 'demo-monitoring'
  params: { location: location, tags: tags, resourceToken: resourceToken, retentionDays: 30 }
}

module network 'modules/network.bicep' = {
  scope: rg
  name: 'demo-network'
  params: { location: location, tags: tags, resourceToken: resourceToken, natEnabled: natEnabled }
}

module registry '../modules/registry.bicep' = {
  scope: rg
  name: 'demo-registry'
  params: {
    location: location
    tags: tags
    resourceToken: resourceToken
    pullPrincipalIds: [identity.outputs.principalId]
  }
}

module data 'modules/data.bicep' = {
  scope: rg
  name: 'demo-data'
  params: {
    location: location
    tags: tags
    resourceToken: resourceToken
    tenantId: tenant().tenantId
    pgSubnetId: network.outputs.pgSubnetId
    pgZoneId: network.outputs.pgZoneId
    pgHost: ollama.outputs.privateIp
    identityPrincipalId: identity.outputs.principalId
    deployerObjectId: deployerObjectId
    pgAdminPassword: pgAdminPassword
    appUserPassword: appUserPassword
    litellmMasterKey: litellmMasterKey
    aiGatewayKey: aiGatewayKey
    authSigningKey: authSigningKey
  }
}

module ollama 'modules/ollama-vm.bicep' = {
  scope: rg
  name: 'demo-ollama-vm'
  params: {
    location: location
    tags: tags
    resourceToken: resourceToken
    vmSubnetId: network.outputs.vmSubnetId
    vmSize: ollamaVmSize
    sshPublicKey: ollamaSshPublicKey
    ollamaVersion: ollamaVersion
    models: ollamaModels
    autoShutdownTime: ollamaAutoShutdownTime
  }
}

module apps 'modules/apps.bicep' = if (stage >= 2) {
  scope: rg
  name: 'demo-apps'
  params: {
    location: location
    tags: tags
    resourceToken: resourceToken
    stage: stage >= 3 ? 3 : 2
    acaSubnetId: network.outputs.acaSubnetId
    logAnalyticsName: monitoring.outputs.workspaceName
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    acrLoginServer: registry.outputs.loginServer
    identityId: identity.outputs.id
    keyVaultUri: data.outputs.keyVaultUri
    postgresHost: data.outputs.postgresHost
    ollamaPrivateIp: ollama.outputs.privateIp
    apiImage: '${registry.outputs.loginServer}/cert-tracker/api:${imageTag}'
    webImage: '${registry.outputs.loginServer}/cert-tracker/web:${imageTag}'
    migrateImage: '${registry.outputs.loginServer}/cert-tracker/migrate:${imageTag}'
    azuriteConnectionString: azuriteConnectionString
    allowedCidrs: allowedCidrs
    copilotTodayOverride: copilotTodayOverride
  }
}

module budget '../modules/budget.bicep' = {
  scope: rg
  name: 'demo-budget'
  params: {
    budgetName: 'budget-${environmentName}'
    amount: monthlyBudget
    contactEmails: [budgetContactEmail]
  }
}

output AZURE_RESOURCE_GROUP string = rg.name
output ACR_NAME string = registry.outputs.name
output ACR_LOGIN_SERVER string = registry.outputs.loginServer
output KEY_VAULT_NAME string = data.outputs.keyVaultName
output POSTGRES_HOST string = data.outputs.postgresHost
output OLLAMA_VM_NAME string = ollama.outputs.vmName
output OLLAMA_PRIVATE_IP string = ollama.outputs.privateIp
output CONTAINER_APPS_ENV string = apps.?outputs.environmentName ?? ''
output LOG_ANALYTICS_CUSTOMER_ID string = apps.?outputs.logAnalyticsCustomerId ?? ''
