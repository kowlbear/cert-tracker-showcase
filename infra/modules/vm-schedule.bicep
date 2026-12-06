// 정해진 시각에 VM 시작/할당 해제를 ARM REST로 호출하는 Logic App(소비). 시스템 관리 ID.
// - 시작(vmAutoStart=true): 평일 08:30. 할당 해제(autoOff): **매일** 지정 시각(기본 00:00 KST). weekdaysOnly·checkPower 로 구분한다.
// - checkPower=true 면 먼저 instanceView 를 읽어(실행 기록에 "그 시각의 전원 상태"가 남는다) 이미 할당 해제 상태가 아닐 때만 deallocate 를 호출한다.
//   이미 꺼져 있으면 아무 일도 하지 않는다. 경계: instanceView GET 이 실패하면 deallocate 단계는 건너뛴다(끄지 않음, 그 실행은 실패로 표시). 읽었는데 상태 항목이 없으면
//   `deallocated` 가 아니므로 끈다. `deallocating` 중에도 deallocate 를 부른다(충돌로 그 실행이 실패로 남을 수 있음 — 미검증). instanceView API: Microsoft Learn "Virtual Machines - Instance View"(states-billing 문서에서 연결).
// 미검증: 실제 배포·실행해 보지 못했다.
param location string
param tags object
param name string
param vmName string
@allowed(['start', 'deallocate'])
param action string
param uri string
@description('instanceView 읽기 주소(checkPower=true 일 때 사용)')
param instanceViewUri string = ''
param hour int
param minute int
@description('true 면 월~금만, false 면 매일')
param weekdaysOnly bool = true
@description('true 면 전원 상태를 읽어 이미 할당 해제면 건너뛴다')
param checkPower bool = false
param roleDefinitionId string

resource vm 'Microsoft.Compute/virtualMachines@2024-07-01' existing = {
  name: vmName
}

var recurrence = weekdaysOnly ? {
  frequency: 'Week'
  interval: 1
  timeZone: 'Korea Standard Time'
  schedule: {
    weekDays: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
    hours: [hour]
    minutes: [minute]
  }
} : {
  frequency: 'Day'
  interval: 1
  timeZone: 'Korea Standard Time'
  schedule: {
    hours: [hour]
    minutes: [minute]
  }
}

var callAuth = {
  type: 'ManagedServiceIdentity'
  audience: environment().resourceManager
}

var plainAction = {
  '${action}Vm': {
    type: 'Http'
    inputs: { method: 'POST', uri: uri, authentication: callAuth }
  }
}

var checkedActions = {
  getPower: {
    type: 'Http'
    inputs: { method: 'GET', uri: instanceViewUri, authentication: callAuth }
  }
  deallocateIfOn: {
    type: 'If'
    runAfter: { getPower: ['Succeeded'] }
    // 전원 상태 문자열에 deallocated 가 없으면(= 켜져 있거나 멈춤 상태) 할당 해제한다
    expression: {
      and: [
        { equals: ['@contains(string(body(\'getPower\')?[\'statuses\']), \'PowerState/deallocated\')', false] }
      ]
    }
    actions: {
      deallocateVm: {
        type: 'Http'
        inputs: { method: 'POST', uri: uri, authentication: callAuth }
      }
    }
  }
}

resource logic 'Microsoft.Logic/workflows@2019-05-01' = {
  name: name
  location: location
  tags: tags
  identity: { type: 'SystemAssigned' }
  properties: {
    state: 'Enabled'
    definition: {
      '$schema': 'https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#'
      contentVersion: '1.0.0.0'
      triggers: {
        schedule: {
          type: 'Recurrence'
          recurrence: recurrence
        }
      }
      actions: checkPower ? checkedActions : plainAction
    }
  }
}

resource role 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: vm
  name: guid(vm.id, logic.id, roleDefinitionId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleDefinitionId)
    principalId: logic.identity.principalId
    principalType: 'ServicePrincipal'
  }
}
