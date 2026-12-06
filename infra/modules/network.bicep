// VNet: Container Apps 서브넷 / Ollama VM 서브넷 / private endpoint 서브넷, NSG, 사설 DNS 영역
param location string
param tags object
param resourceToken string
param vnetCidr string = '10.10.0.0/16'
param acaSubnetCidr string = '10.10.0.0/26'
param vmSubnetCidr string = '10.10.2.0/24'
param peSubnetCidr string = '10.10.3.0/24'
// true: 최초 부트스트랩(드라이버·Ollama·모델 내려받기)을 위해 VM 서브넷에 NAT 게이트웨이와 송신 허용 규칙을 둔다.
// false: 송신 완전 차단(운영 상태). 부트스트랩이 끝나면 false로 다시 배포한다.
param bootstrapEgress bool

var dnsZones = [
  'privatelink.postgres.database.azure.com'
  'privatelink.blob.${environment().suffixes.storage}'
  'privatelink.vaultcore.azure.net'
]

resource natIp 'Microsoft.Network/publicIPAddresses@2024-01-01' = if (bootstrapEgress) {
  name: 'pip-nat-${resourceToken}'
  location: location
  tags: tags
  sku: { name: 'Standard' }
  properties: { publicIPAllocationMethod: 'Static' }
}

resource nat 'Microsoft.Network/natGateways@2024-01-01' = if (bootstrapEgress) {
  name: 'ng-${resourceToken}'
  location: location
  tags: tags
  sku: { name: 'Standard' }
  properties: {
    idleTimeoutInMinutes: 10
    publicIpAddresses: [{ id: natIp.id }]
  }
}

var denyAllIn = {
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

var internetOutRule = bootstrapEgress ? {
  name: 'allow-bootstrap-internet-out'
  properties: {
    priority: 200
    direction: 'Outbound'
    access: 'Allow'
    protocol: 'Tcp'
    sourceAddressPrefix: '*'
    sourcePortRange: '*'
    destinationAddressPrefix: 'Internet'
    destinationPortRanges: ['80', '443']
  }
} : {
  name: 'deny-internet-out'
  properties: {
    priority: 200
    direction: 'Outbound'
    access: 'Deny'
    protocol: '*'
    sourceAddressPrefix: '*'
    sourcePortRange: '*'
    destinationAddressPrefix: 'Internet'
    destinationPortRange: '*'
  }
}

// Ollama VM 서브넷 NSG: 인바운드는 Container Apps 서브넷의 11434만, 아웃바운드는 인터넷 차단
resource vmNsg 'Microsoft.Network/networkSecurityGroups@2024-01-01' = {
  name: 'nsg-vm-${resourceToken}'
  location: location
  tags: tags
  properties: {
    securityRules: [
      {
        name: 'allow-gateway-ollama-in'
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
      denyAllIn
      internetOutRule
    ]
  }
}

resource peNsg 'Microsoft.Network/networkSecurityGroups@2024-01-01' = {
  name: 'nsg-pe-${resourceToken}'
  location: location
  tags: tags
  properties: {
    securityRules: [
      {
        name: 'allow-vnet-in'
        properties: {
          priority: 100
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefix: 'VirtualNetwork'
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRanges: ['443', '5432']
        }
      }
      denyAllIn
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
          natGateway: bootstrapEgress ? { id: nat.id } : null
          defaultOutboundAccess: false
        }
      }
      {
        name: 'snet-pe'
        properties: {
          addressPrefix: peSubnetCidr
          networkSecurityGroup: { id: peNsg.id }
          privateEndpointNetworkPolicies: 'Enabled'
        }
      }
    ]
  }
}

resource zones 'Microsoft.Network/privateDnsZones@2020-06-01' = [for z in dnsZones: {
  name: z
  location: 'global'
  tags: tags
}]

resource links 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = [for (z, i) in dnsZones: {
  parent: zones[i]
  name: 'link-${resourceToken}'
  location: 'global'
  tags: tags
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: vnet.id }
  }
}]

output vnetId string = vnet.id
output acaSubnetId string = '${vnet.id}/subnets/snet-aca'
output vmSubnetId string = '${vnet.id}/subnets/snet-vm'
output peSubnetId string = '${vnet.id}/subnets/snet-pe'
output dnsZonePostgresId string = zones[0].id
output dnsZoneBlobId string = zones[1].id
output dnsZoneVaultId string = zones[2].id
