// 데모 프로필: Container Apps 환경(워크로드 프로필 Consumption, VNet 통합) + Job 3개 + (stage 3) blob·ai-gateway·api·web
// stage 2: 환경 + Job(마이그레이션·임베딩·스모크). stage 3: 앱 4개. 앱은 DB 가 준비된 뒤에 올려야 크래시 루프를 피한다.
param location string
param tags object
param resourceToken string
@allowed([2, 3])
param stage int
param acaSubnetId string
param logAnalyticsName string
param appInsightsConnectionString string
param acrLoginServer string
param identityId string
param keyVaultUri string
param postgresHost string
param ollamaPrivateIp string
param apiImage string
param webImage string
param migrateImage string
param gatewayImage string = 'ghcr.io/berriai/litellm:v1.108.8-lts' // docker-compose.yml 과 같은 태그
param blobImage string = 'mcr.microsoft.com/azure-storage/azurite'
@description('Azurite 연결 문자열(공개된 개발용 고정 값, docker-compose.yml 과 같다). 배포 스크립트가 넘긴다')
param azuriteConnectionString string
@description('web 외부 인그레스 IP 허용 목록(CIDR). 비어 있으면 전체 허용')
param allowedCidrs array = []
@description('데모 기준일. db/demo_seed.sql 시드 기준')
param copilotTodayOverride string = '2026-12-10'
param apiMaxReplicas int = 3

resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: logAnalyticsName
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${resourceToken}'
  location: location
  tags: tags
  properties: {
    vnetConfiguration: {
      infrastructureSubnetId: acaSubnetId
      internal: false
    }
    workloadProfiles: [
      { name: 'Consumption', workloadProfileType: 'Consumption' }
    ]
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: law.properties.customerId
        sharedKey: law.listKeys().primarySharedKey
      }
    }
  }
}

var userIdentity = {
  type: 'UserAssigned'
  userAssignedIdentities: { '${identityId}': {} }
}

func kvSecret(vaultUri string, name string, identityId string) object => {
  name: name
  keyVaultUrl: '${vaultUri}secrets/${name}'
  identity: identityId
}

var registries = [{ server: acrLoginServer, identity: identityId }]
var gatewayUrl = 'http://ai-gateway/v1'
var webUrl = 'https://web.${env.properties.defaultDomain}'

// api·embed·smoke 가 같이 쓰는 환경 변수 (이름은 docker-compose.yml·.env.example 과 같다)
var appEnv = [
  // AUTH_MODE=dev 는 APP_ENV 가 local|test 일 때만 기동한다(app/config.py resolve_runtime_settings).
  // APP_ENV=local 은 코파일럿 로컬(CPU 라이트) 프로필도 자동 선택한다. 값은 바꾸지 않고 README 에 선택지만 적는다.
  { name: 'APP_ENV', value: 'local' }
  { name: 'AUTH_MODE', value: 'dev' }
  { name: 'DATABASE_URL', secretRef: 'database-url' }
  { name: 'STORAGE_MODE', value: 'dev' }
  { name: 'BLOB_CONNECTION_STRING', value: azuriteConnectionString }
  { name: 'BLOB_CONTAINER', value: 'evidence' }
  { name: 'AI_GATEWAY_URL', value: gatewayUrl }
  { name: 'AI_GATEWAY_KEY', secretRef: 'ai-gateway-key' }
  { name: 'AUTH_SIGNING_KEY', secretRef: 'auth-signing-key' }
  { name: 'APP_BASE_URL', value: webUrl }
  { name: 'MAIL_MODE', value: 'smtp' }
  { name: 'SMTP_HOST', value: 'mail' } // 데모 프로필은 Mailpit 을 두지 않는다(초대 메일 발송만 실패)
  { name: 'SMTP_PORT', value: '1025' }
  { name: 'EMBED_MODEL', value: 'embed' }
  { name: 'COPILOT_TODAY_OVERRIDE', value: copilotTodayOverride }
  { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
]
var appSecrets = [
  kvSecret(keyVaultUri, 'database-url', identityId)
  kvSecret(keyVaultUri, 'ai-gateway-key', identityId)
  kvSecret(keyVaultUri, 'auth-signing-key', identityId)
]

// ---- Job: 마이그레이션·시드 (compose migrate 서비스: alembic -> 시드 -> litellm DB) ----
resource jobMigrate 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-migrate'
  location: location
  tags: tags
  identity: userIdentity
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 1800
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: [
        kvSecret(keyVaultUri, 'pg-admin-password', identityId)
        kvSecret(keyVaultUri, 'app-user-password', identityId)
      ]
    }
    template: {
      containers: [
        {
          name: 'migrate'
          image: migrateImage
          command: ['sh', '-c']
          args: [loadTextContent('../jobs/migrate.sh')]
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'PGHOST', value: postgresHost }
            { name: 'PGUSER', value: 'migrator' }
            { name: 'PGPASSWORD', secretRef: 'pg-admin-password' }
            { name: 'APP_USER_PASSWORD', secretRef: 'app-user-password' }
            { name: 'DB_SQL_DIR', value: '/kit/db' }
            { name: 'SEED_PILOT', value: 'false' }
          ]
        }
      ]
    }
  }
}

// ---- Job: 임베딩 적재 (두 회사: 데모전자 d001, 타사산업 e001). 컨트롤은 공용이라 첫 회사에서 함께 적재 ----
resource jobEmbed 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-embed'
  location: location
  tags: tags
  identity: userIdentity
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 3600
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: appSecrets
    }
    template: {
      containers: [
        {
          name: 'embed'
          image: apiImage
          command: ['python', '-m', 'app.cli.embed_ingest']
          args: [
            '--org'
            '00000000-0000-0000-0000-00000000d001'
            '--org'
            '00000000-0000-0000-0000-00000000e001'
          ]
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: appEnv
        }
      ]
    }
  }
}

// ---- Job: 게이트웨이 별칭 3종 스모크 (python -m app.cli.smoke, 실패하면 종료 코드 1) ----
resource jobSmoke 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-smoke'
  location: location
  tags: tags
  identity: userIdentity
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 900
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: appSecrets
    }
    template: {
      containers: [
        {
          name: 'smoke'
          image: apiImage
          command: ['python', '-m', 'app.cli.smoke']
          args: ['--alias', 'chat-small', '--alias', 'chat-large', '--alias', 'embed']
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: appEnv
        }
      ]
    }
  }
}

// ---- stage 3 ----
// Azurite(Blob): 내부 전용, 임시 저장소(재시작하면 증적 파일 소실 — 데모 한정)
resource blob 'Microsoft.App/containerApps@2024-03-01' = if (stage >= 3) {
  name: 'blob'
  location: location
  tags: tags
  properties: {
    managedEnvironmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: false, targetPort: 10000, transport: 'http', allowInsecure: true }
    }
    template: {
      containers: [
        {
          name: 'blob'
          image: blobImage
          command: ['azurite-blob']
          args: ['--blobHost', '0.0.0.0', '--skipApiVersionCheck']
          resources: { cpu: json('0.5'), memory: '1Gi' }
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

// ai-gateway: 내부 전용. 설정은 ai-gateway/litellm.local.yaml(라이트 프로필) 그대로, OLLAMA_BASE_URL 만 VM 사설 IP
resource gateway 'Microsoft.App/containerApps@2024-03-01' = if (stage >= 3) {
  name: 'ai-gateway'
  location: location
  tags: tags
  identity: userIdentity
  properties: {
    managedEnvironmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: false, targetPort: 4000, transport: 'auto', allowInsecure: true }
      secrets: [
        kvSecret(keyVaultUri, 'litellm-master-key', identityId)
        kvSecret(keyVaultUri, 'litellm-database-url', identityId)
        {
          name: 'litellm-config'
          #disable-next-line use-secure-value-for-secure-inputs // 비밀이 아닌 게이트웨이 설정 파일(별칭·타임아웃)
          value: loadTextContent('../../../ai-gateway/litellm.local.yaml')
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'ai-gateway'
          image: gatewayImage
          args: ['--config', '/etc/litellm/config.yaml', '--port', '4000']
          resources: { cpu: json('1.0'), memory: '2Gi' }
          env: [
            { name: 'OLLAMA_BASE_URL', value: 'http://${ollamaPrivateIp}:11434' }
            { name: 'LITELLM_MASTER_KEY', secretRef: 'litellm-master-key' }
            { name: 'LITELLM_DATABASE_URL', secretRef: 'litellm-database-url' }
          ]
          volumeMounts: [{ volumeName: 'config', mountPath: '/etc/litellm' }]
        }
      ]
      volumes: [
        {
          name: 'config'
          storageType: 'Secret'
          secrets: [{ secretRef: 'litellm-config', path: 'config.yaml' }]
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

// api: 내부 전용(web 의 nginx /api/ 프록시만 거친다). 리비전 롤백 증빙을 위해 Multiple 모드
resource api 'Microsoft.App/containerApps@2024-03-01' = if (stage >= 3) {
  name: 'api'
  location: location
  tags: tags
  identity: userIdentity
  properties: {
    managedEnvironmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Multiple'
      ingress: {
        external: false
        targetPort: 8000
        transport: 'auto'
        allowInsecure: true
        traffic: [{ latestRevision: true, weight: 100 }]
      }
      registries: registries
      secrets: appSecrets
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          resources: { cpu: json('1.0'), memory: '2Gi' }
          env: appEnv
          probes: [
            { type: 'Liveness', httpGet: { path: '/healthz', port: 8000 }, periodSeconds: 10 }
            { type: 'Startup', httpGet: { path: '/healthz', port: 8000 }, periodSeconds: 5, failureThreshold: 24 }
          ]
        }
      ]
      scale: { minReplicas: 1, maxReplicas: apiMaxReplicas }
    }
  }
  dependsOn: [blob, gateway]
}

// web: 외부 인그레스(데모의 유일한 공개 지점). nginx 가 /api/ 를 http://api(환경 내부 이름)로 프록시 — 이미지 수정 없음
resource web 'Microsoft.App/containerApps@2024-03-01' = if (stage >= 3) {
  name: 'web'
  location: location
  tags: tags
  identity: userIdentity
  properties: {
    managedEnvironmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 80
        transport: 'auto'
        allowInsecure: false
        ipSecurityRestrictions: [for (cidr, i) in allowedCidrs: {
          name: 'allow-${i}'
          ipAddressRange: cidr
          action: 'Allow'
        }]
      }
      registries: registries
    }
    template: {
      containers: [
        {
          name: 'web'
          image: webImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'API_BASE_URL', value: 'http://api' }
          ]
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 2 }
    }
  }
  dependsOn: [api]
}

output environmentName string = env.name
output defaultDomain string = env.properties.defaultDomain
output logAnalyticsCustomerId string = law.properties.customerId
