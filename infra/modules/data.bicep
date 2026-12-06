// 데이터 계층: Blob(키 인증 끔) · Key Vault(RBAC) · PostgreSQL Flexible Server(범용 D2ads_v5, Entra) + private endpoint 3종
param location string
param tags object
@minLength(13)
param resourceToken string
param tenantId string
param peSubnetId string
param dnsZonePostgresId string
param dnsZoneBlobId string
param dnsZoneVaultId string
param apiIdentity object
param gatewayIdentity object
param migrateIdentity object
param embedIdentity object
param evalIdentity object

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

param postgresAdminLogin string = 'pgadmin'
param blobContainerName string = 'evidence'
// 평가 리포트(md·json) 전용. 회사 증적(evidence)과 섞지 않는다. api ID 의 Blob 데이터 역할은 계정 범위라 이 컨테이너에도 쓸 수 있다
param evalReportsContainerName string = 'eval-reports'

var roleIds = {
  blobDataContributor: 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
  kvSecretsUser: '4633458b-17de-408a-b874-0445c86b69e6'
}

// ---- Blob ----
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'st${resourceToken}'
  location: location
  tags: tags
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    allowSharedKeyAccess: false
    allowBlobPublicAccess: false
    defaultToOAuthAuthentication: true
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    publicNetworkAccess: 'Disabled'
    networkAcls: { defaultAction: 'Deny', bypass: 'None' }
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
  properties: {
    deleteRetentionPolicy: { enabled: true, days: 7 }
  }
}

resource evidenceContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: blobContainerName
  properties: { publicAccess: 'None' }
}

resource evalReportsContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: evalReportsContainerName
  properties: { publicAccess: 'None' }
}

resource apiBlobRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: storage
  name: guid(storage.id, apiIdentity.principalId, roleIds.blobDataContributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.blobDataContributor)
    principalId: apiIdentity.principalId
    principalType: 'ServicePrincipal'
  }
}

// 평가 Job 전용 ID(M2): eval-reports 컨테이너 범위에만 쓰기. 회사 증적 컨테이너(evidence)에는 권한이 없다
resource evalReportsRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: evalReportsContainer
  name: guid(evalReportsContainer.id, evalIdentity.principalId, roleIds.blobDataContributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.blobDataContributor)
    principalId: evalIdentity.principalId
    principalType: 'ServicePrincipal'
  }
}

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
    enablePurgeProtection: true
    publicNetworkAccess: 'Disabled'
    networkAcls: { defaultAction: 'Deny', bypass: 'None' }
  }
}

// 비밀 값은 모두 secure 파라미터로만 들어온다(파일·저장소에 없음)
resource secretMaster 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'litellm-master-key'
  tags: tags
  properties: { value: litellmMasterKey }
}

resource secretGatewayKey 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'ai-gateway-key'
  tags: tags
  properties: { value: aiGatewayKey }
}

resource secretSigning 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'auth-signing-key'
  tags: tags
  properties: { value: authSigningKey }
}

resource secretLitellmDb 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'litellm-database-url'
  tags: tags
  properties: {
    value: 'postgresql://litellm_gw:${uriComponent(litellmDbPassword)}@${pg.properties.fullyQualifiedDomainName}:5432/litellm'
  }
}

resource secretPgAdmin 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'postgres-admin-password'
  tags: tags
  properties: { value: postgresAdminPassword }
}

// Key Vault 읽기 권한은 볼트 전체가 아니라 "비밀 단위"로만 준다(앱이 apps.bicep 에서 참조하는 비밀만, ADR-011).
// 근거: 데모 프로필에서 앱 ID 가 볼트 전체를 읽는 약점이 드러났다(infra/demo/README.md 위험 절).
// postgres-admin-password 는 어떤 앱 ID 에게도 주지 않는다(마이그레이션은 Entra 토큰을 쓰므로 읽을 일이 없다).
// web 은 비밀을 참조하지 않으므로 역할이 없다.
resource apiGatewayKeyRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: secretGatewayKey
  name: guid(secretGatewayKey.id, apiIdentity.principalId, roleIds.kvSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.kvSecretsUser)
    principalId: apiIdentity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource apiSigningKeyRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: secretSigning
  name: guid(secretSigning.id, apiIdentity.principalId, roleIds.kvSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.kvSecretsUser)
    principalId: apiIdentity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource gatewayMasterKeyRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: secretMaster
  name: guid(secretMaster.id, gatewayIdentity.principalId, roleIds.kvSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.kvSecretsUser)
    principalId: gatewayIdentity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource gatewayDbUrlRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: secretLitellmDb
  name: guid(secretLitellmDb.id, gatewayIdentity.principalId, roleIds.kvSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.kvSecretsUser)
    principalId: gatewayIdentity.principalId
    principalType: 'ServicePrincipal'
  }
}

// 임베딩 적재 Job 전용 ID(B2): ai-gateway-key 한 개에만 읽기 권한
resource embedGatewayKeyRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: secretGatewayKey
  name: guid(secretGatewayKey.id, embedIdentity.principalId, roleIds.kvSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.kvSecretsUser)
    principalId: embedIdentity.principalId
    principalType: 'ServicePrincipal'
  }
}

// 평가 Job 전용 ID(M2): ai-gateway-key 한 개에만 읽기 권한
resource evalGatewayKeyRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: secretGatewayKey
  name: guid(secretGatewayKey.id, evalIdentity.principalId, roleIds.kvSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.kvSecretsUser)
    principalId: evalIdentity.principalId
    principalType: 'ServicePrincipal'
  }
}

// ---- PostgreSQL Flexible Server ----
resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: 'psql-${resourceToken}'
  location: location
  tags: tags
  // Burstable(B2s·B2ms)는 이 구독의 Korea Central 에서 SkuNotAvailable. 범용 D2ads_v5 는 생성 확인(2026-11-30). ADR-013
  sku: { name: 'Standard_D2ads_v5', tier: 'GeneralPurpose' }
  properties: {
    version: '16'
    administratorLogin: postgresAdminLogin
    administratorLoginPassword: postgresAdminPassword
    authConfig: {
      activeDirectoryAuth: 'Enabled'
      passwordAuth: 'Enabled' // LiteLLM(litellm DB)이 비밀번호 연결만 지원. 앱·마이그레이션은 Entra. ADR-011 참고
      tenantId: tenantId
    }
    storage: { storageSizeGB: 32, autoGrow: 'Disabled' }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
    network: { publicNetworkAccess: 'Disabled' }
  }
}

// vector·pg_trgm 허용 (PostgreSQL 구성 변경은 직렬로)
resource pgExtensions 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2024-08-01' = {
  parent: pg
  name: 'azure.extensions'
  properties: { value: 'VECTOR,PG_TRGM', source: 'user-override' }
}

resource dbTracker 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: pg
  name: 'tracker'
  dependsOn: [pgExtensions]
}

resource dbLitellm 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: pg
  name: 'litellm'
  dependsOn: [dbTracker]
}

// 마이그레이션 ID가 Entra 관리자. 앱 ID(app_user 권한)는 마이그레이션 Job이 DB 역할로 만든다(README)
resource pgMigrateAdmin 'Microsoft.DBforPostgreSQL/flexibleServers/administrators@2024-08-01' = {
  parent: pg
  name: migrateIdentity.principalId
  properties: {
    principalType: 'ServicePrincipal'
    principalName: migrateIdentity.name
    tenantId: tenantId
  }
  dependsOn: [dbLitellm]
}

// ---- private endpoint ----
module peBlob 'privateEndpoint.bicep' = {
  name: 'pe-blob'
  params: {
    location: location
    tags: tags
    name: 'pe-blob-${resourceToken}'
    subnetId: peSubnetId
    targetResourceId: storage.id
    groupId: 'blob'
    dnsZoneId: dnsZoneBlobId
  }
}

module peVault 'privateEndpoint.bicep' = {
  name: 'pe-vault'
  params: {
    location: location
    tags: tags
    name: 'pe-kv-${resourceToken}'
    subnetId: peSubnetId
    targetResourceId: kv.id
    groupId: 'vault'
    dnsZoneId: dnsZoneVaultId
  }
}

module pePostgres 'privateEndpoint.bicep' = {
  name: 'pe-postgres'
  params: {
    location: location
    tags: tags
    name: 'pe-psql-${resourceToken}'
    subnetId: peSubnetId
    targetResourceId: pg.id
    groupId: 'postgresqlServer'
    dnsZoneId: dnsZonePostgresId
  }
  dependsOn: [pgMigrateAdmin]
}

output blobAccountUrl string = storage.properties.primaryEndpoints.blob
output blobContainer string = blobContainerName
output evalReportsContainer string = evalReportsContainerName
output keyVaultName string = kv.name
output keyVaultUri string = kv.properties.vaultUri
output postgresHost string = pg.properties.fullyQualifiedDomainName
output postgresName string = pg.name
output secretNames object = {
  litellmMasterKey: secretMaster.name
  aiGatewayKey: secretGatewayKey.name
  authSigningKey: secretSigning.name
  litellmDatabaseUrl: secretLitellmDb.name
}
output embedIdentityPrincipalId string = embedIdentity.principalId
