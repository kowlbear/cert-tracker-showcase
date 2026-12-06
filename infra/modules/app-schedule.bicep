// 매일 지정 시각(기본 00:00 KST)에 api·ai-gateway Container App 의 최소 복제본이 1 이상이면 0 으로 내리는 Logic App(소비, 시스템 관리 ID).
// 동작(앱마다): GET 앱 -> properties.template.scale.minReplicas >= 1 이면 PATCH 로 minReplicas 만 0. 이미 0 이면 아무것도 하지 않는다.
//   실행 기록(Logic App > 실행 기록)에 GET 결과가 남아 "그 시각에 무엇이 켜져 있었고 무엇을 껐는지"를 볼 수 있다.
// API(공식 문서 확인, Microsoft Learn "Container Apps - Update"): PATCH {arm}/subscriptions/.../providers/Microsoft.App/containerApps/{name}?api-version=2025-01-01,
//   "Patches a Container App using JSON Merge Patch", 응답 200 또는 202. 요청 본문 표에서 location 이 필수라 GET 으로 읽은 값을 넣는다.
//   template 아래를 바꾸면 **새 리비전이 만들어진다**("Any changes to this section Will result in a new revision being created"). 그래서 minReplicas 변경도 새 리비전을 만든다
//   (같은 이미지, 활성 리비전 모드 Single 이라 이전 리비전은 비활성). JSON Merge Patch 라 template.scale 만 보내면 containers·maxReplicas 는 그대로다(RFC 7396 의미 — 문서의 본문 예시는 전체 형태).
//   Content-Type 헤더는 문서에 적혀 있지 않아 기본 application/json 으로 보낸다(미검증).
// 권한: 이 두 앱 각각의 범위에만 Contributor 를 준다(리소스 그룹·구독 범위 아님). Container Apps 전용 내장 역할(Microsoft.App/containerApps/write 만 있는 것)은
//   찾지 못했다(Microsoft Learn 내장 역할 "Containers" 문서의 일부만 확인 — 전부 읽지 못했으니 있을 수 있음, 확인 필요). Contributor 의 한계: 그 앱에 대해 변경뿐 아니라
//   삭제·시크릿 읽기(listSecrets)까지 가능하다. 사용자 지정 역할은 구독 범위 정의가 남아 쓰지 않았다.
// 순서: 두 앱은 **병렬**(서로 runAfter 없음)로 처리한다 — 한 앱의 GET·PATCH 가 실패해도 다른 앱은 끈다. env_down.sh(복제본 0 -> VM -> DB)와 달리 세 자동 일정도 서로 독립이다. 앱이 DB 없이 몇 분 떠 있어도 문제없다고 판단(앱은 요청이 없고 자정이다).
// 미검증: 실제 배포·실행해 보지 못했다(Logic App 의 PATCH 가 이 형태로 받아들여지는지, 새 리비전이 Running 이 되는지, 정책의 Logic App 거부).
param location string
param tags object
param name string
param apiAppName string
param gatewayAppName string
param hour int
param minute int

var contributorRoleId = 'b24988ac-6180-42a0-ab88-20f7382dd24c' // Contributor(내장)
var apiVersion = '2025-01-01'
var armBase = environment().resourceManager

resource apiApp 'Microsoft.App/containerApps@2024-03-01' existing = {
  name: apiAppName
}

resource gatewayApp 'Microsoft.App/containerApps@2024-03-01' existing = {
  name: gatewayAppName
}

// 앱 하나: 읽기 -> 켜져 있으면(minReplicas >= 1) 0 으로. key 는 액션 이름 접두사, previous 는 앞 단계 액션 이름(빈 문자열이면 runAfter 없음 = 병렬)
func appOff(key string, appUri string, armAudience string, previous string) object => {
  '${key}Get': {
    type: 'Http'
    runAfter: empty(previous) ? {} : { '${previous}': ['Succeeded'] }
    inputs: {
      method: 'GET'
      uri: appUri
      authentication: { type: 'ManagedServiceIdentity', audience: armAudience }
    }
  }
  '${key}OffIfOn': {
    type: 'If'
    runAfter: { '${key}Get': ['Succeeded'] }
    expression: {
      and: [
        { greaterOrEquals: ['@coalesce(body(\'${key}Get\')?[\'properties\']?[\'template\']?[\'scale\']?[\'minReplicas\'], 0)', 1] }
      ]
    }
    actions: {
      '${key}Patch': {
        type: 'Http'
        inputs: {
          method: 'PATCH'
          uri: appUri
          authentication: { type: 'ManagedServiceIdentity', audience: armAudience }
          body: {
            location: '@body(\'${key}Get\')?[\'location\']'
            properties: { template: { scale: { minReplicas: 0 } } }
          }
        }
      }
    }
  }
}

var apiUri = '${armBase}${substring(apiApp.id, 1)}?api-version=${apiVersion}'
var gatewayUri = '${armBase}${substring(gatewayApp.id, 1)}?api-version=${apiVersion}'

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
        nightly: {
          type: 'Recurrence'
          recurrence: {
            frequency: 'Day'
            interval: 1
            timeZone: 'Korea Standard Time'
            schedule: { hours: [hour], minutes: [minute] }
          }
        }
      }
      // api 와 ai-gateway 는 병렬(서로 runAfter 없음): 한쪽 실패가 다른 쪽을 막지 않는다. 한쪽이 실패하면 그 실행은 실패로 표시된다
      actions: union(
        appOff('api', apiUri, armBase, ''),
        appOff('gateway', gatewayUri, armBase, '')
      )
    }
  }
}

resource apiRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: apiApp
  name: guid(apiApp.id, logic.id, contributorRoleId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', contributorRoleId)
    principalId: logic.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource gatewayRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: gatewayApp
  name: guid(gatewayApp.id, logic.id, contributorRoleId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', contributorRoleId)
    principalId: logic.identity.principalId
    principalType: 'ServicePrincipal'
  }
}
