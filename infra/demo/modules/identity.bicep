// 데모 프로필: 사용자 할당 관리 ID 1개(ACR pull + Key Vault 비밀 참조). 표준 설계는 역할별 5개
param location string
param tags object
param resourceToken string

resource uami 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-demo-${resourceToken}'
  location: location
  tags: tags
}

output id string = uami.id
output principalId string = uami.properties.principalId
output clientId string = uami.properties.clientId
