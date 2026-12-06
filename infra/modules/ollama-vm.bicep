// Ollama GPU VM: 사설 서브넷, 공용 IP 없음, SSH 키 전용, cloud-init로 드라이버 대기·Ollama·모델 고정 내려받기.
// 데모 때만 켠다(2026-11-30 결정, roadmap R1): 자동 시작은 기본 꺼짐(vmAutoStart). 자동 종료는 매일 00:00 KST 한 번(autoOff) — Logic App 이 전원 상태를 읽어 켜져 있으면 할당 해제한다(DevTest 일정은 두지 않는다).
param location string
param tags object
param resourceToken string
param vmSubnetId string
param vmSize string = 'Standard_NC4as_T4_v3'
param adminUsername string = 'ollamaadmin'
param sshPublicKey string
param ollamaVersion string
// 모델 이름은 인프라·게이트웨이 설정에만 둔다(앱 코드에는 없음). ai-gateway/litellm.config.yaml 과 같아야 한다.
// digest 는 `ollama list` 의 ID(12자리). 비어 있으면 부트스트랩이 실패한다.
param models array
param keepAlive string = '30m'
param startHour int = 8
param startMinute int = 30
@description('true(기본)면 매일 autoOffHour:autoOffMinute(KST)에 켜져 있으면 할당 해제하는 Logic App 을 만든다')
param autoOff bool = true
param autoOffHour int = 0
param autoOffMinute int = 0
@description('true 면 평일 08:30 자동 시작 Logic App 을 만든다. 기본 false: 데모 때 사람이 켠다(infra/scripts/env_up.sh)')
param vmAutoStart bool = false

var vmName = 'vm-ollama-${resourceToken}'

var modelLines = join(map(models, m => '${m.name}|${m.digest}'), '\n      ')
var cloudInit = replace(replace(replace(loadTextContent('../cloud-init/ollama.yaml'), '__OLLAMA_VERSION__', ollamaVersion), '__KEEP_ALIVE__', keepAlive), '__MODEL_LINES__', modelLines)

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
    // 보안 유형을 명시한다: 구독·API 버전의 기본값에 기대지 않으려고(기본값은 이 구독에서 검증하지 않았다).
    // 보안 부팅은 끈다: 켜 두면 NVIDIA 확장이 만든 커널 모듈이 서명되지 않아 적재되지 않는다(infra/eval-vm/README.md 에 기록된 실제 사례). vTPM 은 유지.
    securityProfile: {
      securityType: 'TrustedLaunch'
      uefiSettings: { secureBootEnabled: false, vTpmEnabled: true }
    }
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
        diskSizeGB: 128 // 모델 3종 약 12GB(14b 9.0 + 3b 1.9 + bge-m3 1.2) + OS·드라이버·로그에 충분
        managedDisk: { storageAccountType: 'StandardSSD_LRS' }
        deleteOption: 'Delete'
      }
    }
    networkProfile: {
      networkInterfaces: [{ id: nic.id, properties: { deleteOption: 'Delete' } }]
    }
  }
}

// NVIDIA 드라이버(Azure 제공 확장). 최초 부트스트랩 동안 송신 허용 필요
resource gpuDriver 'Microsoft.Compute/virtualMachines/extensions@2024-07-01' = {
  parent: vm
  name: 'NvidiaGpuDriverLinux'
  location: location
  tags: tags
  properties: {
    publisher: 'Microsoft.HpcCompute'
    type: 'NvidiaGpuDriverLinux'
    typeHandlerVersion: '1.9'
    autoUpgradeMinorVersion: true
  }
}

// ---- 자정 할당 해제(autoOff) · 평일 시작(vmAutoStart=true 일 때만) ----
// DevTest 자동 종료 일정을 쓰지 않은 이유: Microsoft Learn "Auto-shutdown a VM" 문서가 그 기능이 "할당 해제"까지 하는지 적지 않아 확인하지 못했다.
// 할당 해제(deallocate) REST 는 이미 이 템플릿이 쓰는 확인된 수단이다.
// Virtual Machine Contributor(VM 한 대 범위). 한계: `az role definition list --name "Virtual Machine Contributor"`(2026-12-01, 읽기 전용)로 확인한 actions 에
// Microsoft.Compute/virtualMachines/* 가 있어 그 VM 의 **삭제·구성 변경·확장 설치·Run Command** 까지 가능하다(start·deallocate 만 있는 내장 역할은 찾지 못함).
var vmContributorRole = '9980e02c-c2be-4d73-94e8-173b1dc7cf3c'
var armBase = '${environment().resourceManager}${substring(vm.id, 1)}'

module startLogic 'vm-schedule.bicep' = if (vmAutoStart) {
  name: 'vm-start-schedule'
  params: {
    location: location
    tags: tags
    name: 'logic-vm-start-${resourceToken}'
    vmName: vm.name
    action: 'start'
    uri: '${armBase}/start?api-version=2024-07-01'
    hour: startHour
    minute: startMinute
    roleDefinitionId: vmContributorRole
  }
}

module stopLogic 'vm-schedule.bicep' = if (autoOff) {
  name: 'vm-stop-schedule'
  params: {
    location: location
    tags: tags
    name: 'logic-vm-stop-${resourceToken}'
    vmName: vm.name
    action: 'deallocate'
    uri: '${armBase}/deallocate?api-version=2024-07-01'
    instanceViewUri: '${armBase}/instanceView?api-version=2024-07-01'
    hour: autoOffHour
    minute: autoOffMinute
    weekdaysOnly: false
    checkPower: true
    roleDefinitionId: vmContributorRole
  }
}

output vmName string = vm.name
output privateIp string = nic.properties.ipConfigurations[0].properties.privateIPAddress
