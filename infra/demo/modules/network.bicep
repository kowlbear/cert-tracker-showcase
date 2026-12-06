// 데모 프로필 VNet: Container Apps 서브넷 / Ollama VM 서브넷 / PostgreSQL 위임 서브넷, NSG, NAT 게이트웨이, PG 사설 DNS
param location string
param tags object
param resourceToken string
param vnetCidr string = '10.10.0.0/16'
// 워크로드 프로필 환경은 서브넷 최소 /27. 여유로 /26
param acaSubnetCidr string = '10.10.0.0/26'
param vmSubnetCidr string = '10.10.2.0/24'
param pgSubnetCidr string = '10.10.4.0/28'
// 신규 VNet 서브넷은 기본 아웃바운드가 막혀 있을 수 있어 NAT 게이트웨이로 송신을 보장한다(README "송신 방식").
// 모델·이미지를 다 받은 뒤 false 로 재배포하면 VM·앱의 송신이 닫힌다(앱 이미지가 이미 떠 있어도 새 리비전 pull 은 실패할 수 있음).
param natEnabled bool = true

resource natIp 'Microsoft.Network/publicIPAddresses@2024-01-01' = if (natEnabled) {
  name: 'pip-nat-${resourceToken}'
  location: location
  tags: tags
  sku: { name: 'Standard' }
  properties: { publicIPAllocationMethod: 'Static' }
}

resource nat 'Microsoft.Network/natGateways@2024-01-01' = if (natEnabled) {
  name: 'ng-${resourceToken}'
  location: location
  tags: tags
  sku: { name: 'Standard' }
  properties: {
    idleTimeoutInMinutes: 10
    publicIpAddresses: [{ id: natIp.id }]
  }
}

// Ollama VM NSG: 인바운드는 Container Apps 서브넷의 11434만, 나머지 거부. 송신은 데모 프로필에서 열어 둔다(모델 pull)
resource vmNsg 'Microsoft.Network/networkSecurityGroups@2024-01-01' = {
  name: 'nsg-vm-${resourceToken}'
  location: location
  tags: tags
  properties: {
    securityRules: [
      {
        name: 'allow-aca-ollama-in'
        properties: {
          priority: 100
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefix: acaSubnetCidr
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '11434'
        }
      }
      {
        name: 'allow-aca-postgres-in'
        properties: {
          priority: 110
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefix: acaSubnetCidr
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '5432'
        }
      }
      {
        name: 'deny-all-in'
        properties: {
          priority: 4000
          direction: 'Inbound'
          access: 'Deny'
          protocol: '*'
          sourceAddressPrefix: '*'
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '*'
        }
      }
    ]
  }
}

resource vnet 'Microsoft.Network/virtualNetworks@2024-01-01' = {
  name: 'vnet-${resourceToken}'
  location: location
  tags: tags
  properties: {
    addressSpace: { addressPrefixes: [vnetCidr] }
    subnets: [
      {
        name: 'snet-aca'
        properties: {
          addressPrefix: acaSubnetCidr
          natGateway: natEnabled ? { id: nat.id } : null
          delegations: [
            {
              name: 'aca'
              properties: { serviceName: 'Microsoft.App/environments' }
            }
          ]
        }
      }
      {
        name: 'snet-vm'
        properties: {
          addressPrefix: vmSubnetCidr
          networkSecurityGroup: { id: vmNsg.id }
          natGateway: natEnabled ? { id: nat.id } : null
        }
      }
      {
        name: 'snet-pg'
        properties: {
          addressPrefix: pgSubnetCidr
          delegations: [
            {
              name: 'pg'
              properties: { serviceName: 'Microsoft.DBforPostgreSQL/flexibleServers' }
            }
          ]
        }
      }
    ]
  }
}

// VNet 통합 PostgreSQL용 사설 DNS 영역(이름이 *.private.postgres.database.azure.com 이어야 한다)
resource pgZone 'Microsoft.Network/privateDnsZones@2020-06-01' = {
  name: '${resourceToken}.private.postgres.database.azure.com'
  location: 'global'
  tags: tags
}

resource pgZoneLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = {
  parent: pgZone
  name: 'link-${resourceToken}'
  location: 'global'
  tags: tags
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: vnet.id }
  }
}

output acaSubnetId string = '${vnet.id}/subnets/snet-aca'
output vmSubnetId string = '${vnet.id}/subnets/snet-vm'
output pgSubnetId string = '${vnet.id}/subnets/snet-pg'
output pgZoneId string = pgZone.id
