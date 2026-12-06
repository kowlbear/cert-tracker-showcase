// 리소스 그룹 월 예산 알림(50·80·100%). 예산 리소스는 태그를 지원하지 않는다.
param budgetName string
param amount int
@minLength(1)
@description('monthlyBudget > 0 일 때 필수. 비어 있으면 배포 검증이 실패한다')
param contactEmail string
param startDate string = utcNow('yyyy-MM-01')

var thresholds = [50, 80, 100]

resource budget 'Microsoft.Consumption/budgets@2023-05-01' = {
  name: budgetName
  properties: {
    category: 'Cost'
    amount: amount
    timeGrain: 'Monthly'
    timePeriod: { startDate: startDate }
    notifications: toObject(thresholds, t => 'actual_${t}', t => {
      enabled: true
      operator: 'GreaterThanOrEqualTo'
      threshold: t
      thresholdType: 'Actual'
      contactEmails: [contactEmail]
    })
  }
}
