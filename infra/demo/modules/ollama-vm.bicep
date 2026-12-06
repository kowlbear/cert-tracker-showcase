// 데모 프로필 Ollama CPU VM: 사설 서브넷, 공용 IP 없음, SSH 키 전용, cloud-init 로 Ollama 설치·모델 pull. GPU 확장 없음.
param location string
param tags object
param resourceToken string
param vmSubnetId string
// Standard_D8s_v5: 8 vCPU / 32 GiB. 근거는 README "VM 크기".
param vmSize string = 'Standard_D8s_v5'
param adminUsername string = 'ollamaadmin'
param sshPublicKey string
@description('비우면 최신. 데모 프로필은 버전을 고정하지 않는다')
param ollamaVersion string = ''
// ai-gateway/litellm.local.yaml 의 모델 이름과 같아야 한다(앱 코드에는 없음)
param models array = ['qwen2.5:3b', 'bge-m3']
param keepAlive string = '24h'
@description('KST 기준 HHmm 자동 종료 시각. 비우면 자동 종료 없음(발표 전날 밤 배포이므로 기본은 끔)')
param autoShutdownTime string = ''

var vmName = 'vm-ollama-${resourceToken}'
var modelLines = join(models, '\n      ')
var versionEnv = empty(ollamaVersion) ? 'env' : 'OLLAMA_VERSION="${ollamaVersion}"'
var cloudInit = replace(replace(replace(loadTextContent('../cloud-init/ollama-cpu.yaml'), '__VERSION_ENV__', versionEnv), '__KEEP_ALIVE__', keepAlive), '__MODEL_LINES__', modelLines)

resource nic 'Microsoft.Network/networkInterfaces@2024-01-01' = {
  name: 'nic-ollama-${resourceToken}'
  location: location
  tags: tags
  properties: {
    ipConfigurations: [
      {
        name: 'ipconfig1'
        properties: {
          privateIPAllocationMethod: 'Dynamic'
          subnet: { id: vmSubnetId }
          // publicIPAddress 없음
        }
      }
    ]
  }
}

resource vm 'Microsoft.Compute/virtualMachines@2024-07-01' = {
  name: vmName
  location: location
  tags: tags
  properties: {
    hardwareProfile: { vmSize: vmSize }
    osProfile: {
      computerName: 'ollama'
      adminUsername: adminUsername
      customData: base64(cloudInit)
      linuxConfiguration: {
        disablePasswordAuthentication: true
        ssh: {
          publicKeys: [
            {
              path: '/home/${adminUsername}/.ssh/authorized_keys'
              keyData: sshPublicKey
            }
          ]
        }
      }
    }
    storageProfile: {
      imageReference: {
        publisher: 'Canonical'
        offer: '0001-com-ubuntu-server-jammy'
        sku: '22_04-lts-gen2'
        version: 'latest'
      }
      osDisk: {
        createOption: 'FromImage'
        diskSizeGB: 64
        managedDisk: { storageAccountType: 'StandardSSD_LRS' }
        deleteOption: 'Delete'
      }
    }
    networkProfile: {
      networkInterfaces: [{ id: nic.id, properties: { deleteOption: 'Delete' } }]
    }
  }
}

resource autoShutdown 'Microsoft.DevTestLab/schedules@2018-09-15' = if (!empty(autoShutdownTime)) {
  name: 'shutdown-computevm-${vmName}'
  location: location
  tags: tags
  properties: {
    status: 'Enabled'
    taskType: 'ComputeVmShutdownTask'
    dailyRecurrence: { time: autoShutdownTime }
    timeZoneId: 'Korea Standard Time'
    notificationSettings: { status: 'Disabled' }
    targetResourceId: vm.id
  }
}

output vmName string = vm.name
output privateIp string = nic.properties.ipConfigurations[0].properties.privateIPAddress
