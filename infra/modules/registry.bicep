// Azure Container Registry(관리자 계정 끔) + 관리 ID에 AcrPull
param location string
param tags object
@minLength(13)
param resourceToken string
param pullPrincipalIds array

var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'cr${resourceToken}'
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: {
    adminUserEnabled: false
  }
}

resource pull 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in pullPrincipalIds: {
  scope: acr
  name: guid(acr.id, p, acrPullRole)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
    principalId: p
    principalType: 'ServicePrincipal'
  }
}]

output name string = acr.name
output loginServer string = acr.properties.loginServer
