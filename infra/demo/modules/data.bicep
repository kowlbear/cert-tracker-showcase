// 데모 프로필 데이터 계층: Key Vault(비밀 7개) + PostgreSQL Flexible Server B2s(VNet 통합, 비밀번호 인증)
param location string
param tags object
param resourceToken string
param tenantId string
param pgSubnetId string
param pgZoneId string
param identityPrincipalId string
@description('배포를 실행하는 사람의 Entra 개체 ID. Key Vault Secrets Officer(비밀 읽기·쓰기)를 받는다. 비우면 건너뜀')
param deployerObjectId string = ''
@description('PostgreSQL 호스트(VM 사설 IP)')
param pgHost string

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

var kvSecretsUserRole = '4633458b-17de-408a-b874-0445c86b69e6'
var kvSecretsOfficerRole = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'

// ---- PostgreSQL ----
// 이 구독은 Korea Central 에서 PostgreSQL Flexible Server 를 만들 수 없다(B2s·B2ms 모두 SkuNotAvailable, 2026-11-30).
// 데모 프로필은 PostgreSQL 16 + pgvector 를 Ollama VM 의 컨테이너로 올린다(로컬 compose 와 같은 이미지). 호스트는 VM 사설 IP.

// ---- Key Vault ----
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: 'kv-${resourceToken}'
  location: location
  tags: tags
  properties: {
    tenantId: tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    // purge protection 은 켜지 않는다(켜면 정리 때 purge 불가). 데모 환경은 정리가 목적
    publicNetworkAccess: 'Enabled' // 배포 PC 에서 비밀을 읽고 쓴다. 접근은 RBAC 로만. README "차이" 참고
  }
}

var pgFqdn = pgHost

// 비밀 7개. 이름은 apps.bicep 의 Key Vault 참조와 같다. 값은 파라미터에서만 온다.
resource sPgAdmin 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'pg-admin-password'
  tags: tags
  properties: { value: pgAdminPassword }
}
resource sAppUser 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'app-user-password'
  tags: tags
  properties: { value: appUserPassword }
}
resource sMaster 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'litellm-master-key'
  tags: tags
  properties: { value: litellmMasterKey }
}
resource sGateway 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'ai-gateway-key'
  tags: tags
  properties: { value: aiGatewayKey }
}
resource sSigning 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'auth-signing-key'
  tags: tags
  properties: { value: authSigningKey }
}
resource sDbUrl 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'database-url'
  tags: tags
  properties: { value: 'postgresql+psycopg://app_user:${appUserPassword}@${pgFqdn}:5432/tracker' }
}
resource sLitellmUrl 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'litellm-database-url'
  tags: tags
  properties: { value: 'postgresql://migrator:${pgAdminPassword}@${pgFqdn}:5432/litellm' }
}

resource identityRead 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: kv
  name: guid(kv.id, identityPrincipalId, kvSecretsUserRole)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', kvSecretsUserRole)
    principalId: identityPrincipalId
    principalType: 'ServicePrincipal'
  }
}

// 배포자 역할은 2026-11-30 에 az role assignment 로 직접 부여했다(같은 역할의 중복 할당은 거부된다)
resource deployerOfficer 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (false) {
  scope: kv
  name: guid(kv.id, deployerObjectId, kvSecretsOfficerRole)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', kvSecretsOfficerRole)
    principalId: deployerObjectId
    principalType: 'User'
  }
}

output keyVaultName string = kv.name
output keyVaultUri string = kv.properties.vaultUri
output postgresHost string = pgFqdn
output postgresName string = ''
