// 사용자 할당 관리 ID. 앱·게이트웨이·마이그레이션·임베딩 적재를 서로 분리한다(절대 규칙 2).
param location string
param tags object
param resourceToken string

resource web 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-web-${resourceToken}'
  location: location
  tags: tags
}

// DB에서는 app_user 권한으로만 쓰는 ID
resource api 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-api-${resourceToken}'
  location: location
  tags: tags
}

resource gateway 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-gw-${resourceToken}'
  location: location
  tags: tags
}

// PostgreSQL Entra 관리자. 마이그레이션 Job 전용(B2)
resource migrate 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-migrate-${resourceToken}'
  location: location
  tags: tags
}

// 임베딩 적재 Job 전용(B2)
resource embed 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-embed-${resourceToken}'
  location: location
  tags: tags
}

// 평가 Job 전용(M2): eval-reports 컨테이너 범위 Blob 쓰기 + ai-gateway-key 한 개 읽기 + ACR pull + DB app_user 멤버십.
// api ID 와 달리 회사 증적 컨테이너에는 아무 권한이 없다.
resource evalId 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-eval-${resourceToken}'
  location: location
  tags: tags
}

output web object = { id: web.id, principalId: web.properties.principalId, clientId: web.properties.clientId, name: web.name }
output api object = { id: api.id, principalId: api.properties.principalId, clientId: api.properties.clientId, name: api.name }
output gateway object = { id: gateway.id, principalId: gateway.properties.principalId, clientId: gateway.properties.clientId, name: gateway.name }
output migrate object = { id: migrate.id, principalId: migrate.properties.principalId, clientId: migrate.properties.clientId, name: migrate.name }
output embed object = { id: embed.id, principalId: embed.properties.principalId, clientId: embed.properties.clientId, name: embed.name }
output eval object = { id: evalId.id, principalId: evalId.properties.principalId, clientId: evalId.properties.clientId, name: evalId.name }
