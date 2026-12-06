// 매일 지정 시각(기본 00:00 KST, main.bicep 의 autoOffHour·autoOffMinute)에 PostgreSQL Flexible Server 가 켜져 있으면 중지하는 Logic App(소비, 시스템 관리 ID).
// 이유: Flexible Server 는 중지해도 7일 뒤 자동으로 다시 시작한다(ADR-013). 데모 때만 켜는 운영에서 그 재시작을 사람이 놓치면
//       컴퓨트 요금(시간당 약 $0.246)이 계속 나간다. 그래서 매일 확인해 켜져 있으면 끈다.
// 동작: GET 서버 -> properties.state 가 Ready 일 때만 POST .../stop (이미 Stopped 면 아무것도 하지 않는다. 오류도 나지 않는다)
// API(공식 문서 확인, Microsoft Learn "Servers - Stop"): POST {arm}/subscriptions/.../flexibleServers/{name}/stop?api-version=... -> 202.
//   api-version 2024-08-01 은 그 문서의 지원 버전 목록에 있다. 권한 이름: Microsoft.DBforPostgreSQL/flexibleServers/stop/action,
//   .../start/action, .../read (Microsoft Learn "Azure permissions for Databases").
// 역할: stop/action·read 만 가진 내장 역할은 없다(내장 PostgreSQL 역할 검색: LTR 백업 역할뿐). 가장 좁은 내장 역할은 Contributor 이고,
//   **서버 한 개 범위**에만 준다(리소스 그룹·구독 범위 아님). 그 서버에 대해서는 stop 말고도 설정 변경·**서버 삭제·관리자(Entra 관리자·비밀번호) 변경**까지
//   할 수 있다(Logic App 정의를 바꿀 수 있는 사람이 그 권한을 쓸 수 있다). 다른 리소스는 건드리지 못한다.
//   더 줄이려면 stop·read 두 권한만 담은 사용자 지정 역할이 필요한데, 구독 범위 정의가 남아 azd down 으로 지워지지 않아 쓰지 않았다(사람이 정할 수 있음).
// 미검증: 실제 배포·실행해 보지 못했다(Logic App 의 관리 ID 인증 HTTP 액션, 서버 범위 Contributor 로 stop 이 되는지, 정책의 Logic App 거부 여부).
param location string
param tags object
param name string
param serverName string
param hour int
param minute int

// Contributor(서버 범위). 위 주석 참고
var contributorRoleId = 'b24988ac-6180-42a0-ab88-20f7382dd24c'
var apiVersion = '2024-08-01'

resource server 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' existing = {
  name: serverName
}

var serverUri = '${environment().resourceManager}${substring(server.id, 1)}'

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
            schedule: {
              hours: [hour]
              minutes: [minute]
            }
          }
        }
      }
      actions: {
        getServer: {
          type: 'Http'
          inputs: {
            method: 'GET'
            uri: '${serverUri}?api-version=${apiVersion}'
            authentication: {
              type: 'ManagedServiceIdentity'
              audience: environment().resourceManager
            }
          }
        }
        stopIfReady: {
          type: 'If'
          runAfter: { getServer: ['Succeeded'] }
          expression: {
            and: [
              { equals: ['@body(\'getServer\')?[\'properties\']?[\'state\']', 'Ready'] }
            ]
          }
          actions: {
            stopServer: {
              type: 'Http'
              inputs: {
                method: 'POST'
                uri: '${serverUri}/stop?api-version=${apiVersion}'
                authentication: {
                  type: 'ManagedServiceIdentity'
                  audience: environment().resourceManager
                }
              }
            }
          }
        }
      }
    }
  }
}

resource role 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: server
  name: guid(server.id, logic.id, contributorRoleId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', contributorRoleId)
    principalId: logic.identity.principalId
    principalType: 'ServicePrincipal'
  }
}
