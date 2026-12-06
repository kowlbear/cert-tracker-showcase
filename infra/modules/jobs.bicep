// 수동 실행 Container Apps Job(B2). 이미지는 배포 워크플로가 `az containerapp job update --image` 로 바꾼다.
// - job-migrate / job-verify: 마이그레이션 ID(DB Entra 관리자). api·embed ID 와 분리(절대 규칙 2)
// - job-embed: 임베딩 적재 전용 ID(ai-gateway-key 한 개만 읽음)
// - job-smoke: 게이트웨이 별칭 3종(api ID, 내부 게이트웨이 호출)
// - job-pilot-seed: 파일럿 목업 회사 시드 적재(마이그레이션 ID, 수동. migrate.sh 의 MIGRATE_MODE=pilot)
// - job-eval-db: 평가 전용 DB(tracker_eval) 재생성·마이그레이션·데모 시드(마이그레이션 ID, 수동. MIGRATE_MODE=eval-db)
// - job-eval: 평가 DB 임베딩 적재 + 코파일럿 평가 실행기(api ID = app_user 로 동작, 절대 규칙 2) + 리포트를 Blob 으로 업로드
// 미검증: 이 템플릿은 `az bicep build` 로만 확인했다. 실제 배포·Entra 토큰 연결은 사람이 확인한다(infra/DEPLOY.md).
param location string
param tags object
param environmentId string
param acrLoginServer string
param migrateIdentity object
param embedIdentity object
param apiIdentity object
param evalIdentity object
param keyVaultUri string
param secretNames object
param postgresHost string
param gatewayFqdn string
param blobAccountUrl string
param evalReportsContainer string
// 평가 이미지(api 이미지 + 평가 세트, cert-tracker/api-eval). 워크플로·run_job.sh 가 실제 이미지로 교체한다
// 최초 provision 은 자리표시 이미지(워크플로가 실제 이미지로 교체)
param placeholderImage string = 'mcr.microsoft.com/k8se/quickstart:latest'

func kvSecret(vaultUri string, name string, identityId string) object => {
  name: name
  keyVaultUrl: '${vaultUri}secrets/${name}'
  identity: identityId
}

func userIdentity(id string) object => {
  type: 'UserAssigned'
  userAssignedIdentities: { '${id}': {} }
}

var pgEnv = [
  { name: 'PGHOST', value: postgresHost }
  { name: 'PGPORT', value: '5432' }
  { name: 'PGSSLMODE', value: 'require' }
]

resource jobMigrate 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-migrate'
  location: location
  tags: tags
  identity: userIdentity(migrateIdentity.id)
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 1800
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: acrLoginServer, identity: migrateIdentity.id }]
    }
    template: {
      containers: [
        {
          name: 'migrate'
          image: placeholderImage
          command: ['sh', '-c']
          args: [loadTextContent('../jobs/migrate.sh')]
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(pgEnv, [
            { name: 'PGUSER', value: migrateIdentity.name }
            { name: 'PGDATABASE', value: 'tracker' }
            { name: 'AZURE_CLIENT_ID', value: migrateIdentity.clientId }
            { name: 'API_IDENTITY_NAME', value: apiIdentity.name }
            { name: 'EMBED_IDENTITY_NAME', value: embedIdentity.name }
            { name: 'DB_SQL_DIR', value: '/kit/db' }
            { name: 'SEED_PILOT', value: 'false' }
            { name: 'EVAL_IDENTITY_NAME', value: evalIdentity.name }
          ])
        }
      ]
    }
  }
}

// 배포 후 DB 수치 확인(읽기 전용 쿼리). 같은 마이그레이션 이미지·ID
resource jobVerify 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-verify'
  location: location
  tags: tags
  identity: userIdentity(migrateIdentity.id)
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 300
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: acrLoginServer, identity: migrateIdentity.id }]
    }
    template: {
      containers: [
        {
          name: 'verify'
          image: placeholderImage
          command: ['sh', '-c']
          args: [loadTextContent('../jobs/verify.sh')]
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: concat(pgEnv, [
            { name: 'PGUSER', value: migrateIdentity.name }
            { name: 'PGDATABASE', value: 'tracker' }
            { name: 'AZURE_CLIENT_ID', value: migrateIdentity.clientId }
          ])
        }
      ]
    }
  }
}

// 임베딩 적재: 회사 ID 는 Job 인자(--org)로 사람이 정한다(파일럿 회사는 B4 에서)
resource jobEmbed 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-embed'
  location: location
  tags: tags
  identity: userIdentity(embedIdentity.id)
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 3600
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: acrLoginServer, identity: embedIdentity.id }]
      secrets: [kvSecret(keyVaultUri, secretNames.aiGatewayKey, embedIdentity.id)]
    }
    template: {
      containers: [
        {
          name: 'embed'
          image: placeholderImage
          command: ['python', '-m', 'app.cli.embed_ingest']
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            // B3(feat/b3-azure-adapters)의 변수 이름. 관리 ID 토큰으로 접속해 app_user 로 전환한다(DATABASE_URL 없음)
            { name: 'APP_ENV', value: 'azure' }
            { name: 'DB_AUTH_MODE', value: 'entra' }
            { name: 'DB_HOST', value: postgresHost }
            { name: 'DB_NAME', value: 'tracker' }
            { name: 'DB_USER', value: embedIdentity.name }
            { name: 'DB_ROLE', value: 'app_user' }
            { name: 'DB_SSLMODE', value: 'require' }
            { name: 'AZURE_CLIENT_ID', value: embedIdentity.clientId }
            { name: 'AI_GATEWAY_URL', value: 'https://${gatewayFqdn}/v1' }
            { name: 'AI_GATEWAY_KEY', secretRef: secretNames.aiGatewayKey }
          ]
        }
      ]
    }
  }
}

resource jobSmoke 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-smoke'
  location: location
  tags: tags
  identity: userIdentity(apiIdentity.id)
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 900
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: acrLoginServer, identity: apiIdentity.id }]
      secrets: [kvSecret(keyVaultUri, secretNames.aiGatewayKey, apiIdentity.id)]
    }
    template: {
      containers: [
        {
          name: 'smoke'
          image: placeholderImage
          command: ['python', '-m', 'app.cli.smoke']
          args: ['--alias', 'chat-small', '--alias', 'chat-large', '--alias', 'embed']
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'AI_GATEWAY_URL', value: 'https://${gatewayFqdn}/v1' }
            { name: 'AI_GATEWAY_KEY', secretRef: secretNames.aiGatewayKey }
          ]
        }
      ]
    }
  }
}

// 파일럿 목업 회사 시드. migrate 이미지·마이그레이션 ID 를 그대로 쓰되 모드만 다르다(env 로 고정, 시작 때 덮어쓰지 않는다)
resource jobPilotSeed 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-pilot-seed'
  location: location
  tags: tags
  identity: userIdentity(migrateIdentity.id)
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 900
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: acrLoginServer, identity: migrateIdentity.id }]
    }
    template: {
      containers: [
        {
          name: 'pilot-seed'
          image: placeholderImage
          command: ['sh', '-c']
          args: [loadTextContent('../jobs/migrate.sh')]
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(pgEnv, [
            { name: 'MIGRATE_MODE', value: 'pilot' }
            { name: 'PGUSER', value: migrateIdentity.name }
            { name: 'PGDATABASE', value: 'tracker' }
            { name: 'AZURE_CLIENT_ID', value: migrateIdentity.clientId }
            { name: 'DB_SQL_DIR', value: '/kit/db' }
          ])
        }
      ]
    }
  }
}

// 평가 전용 DB 준비(마이그레이션 ID). DB 이름은 여기서 고정한다(tracker_eval). 실행기가 허용하는 이름 규칙: api/app/eval/dbname.py
resource jobEvalDb 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-eval-db'
  location: location
  tags: tags
  identity: userIdentity(migrateIdentity.id)
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 1800
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: acrLoginServer, identity: migrateIdentity.id }]
    }
    template: {
      containers: [
        {
          name: 'eval-db'
          image: placeholderImage
          command: ['sh', '-c']
          args: [loadTextContent('../jobs/migrate.sh')]
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(pgEnv, [
            { name: 'MIGRATE_MODE', value: 'eval-db' }
            { name: 'EVAL_DATABASE', value: 'tracker_eval' }
            { name: 'PGUSER', value: migrateIdentity.name }
            { name: 'PGDATABASE', value: 'postgres' }
            { name: 'AZURE_CLIENT_ID', value: migrateIdentity.clientId }
            { name: 'DB_SQL_DIR', value: '/kit/db' }
          ])
        }
      ]
    }
  }
}

// 코파일럿 평가 실행기. 평가 이미지(api 이미지 + 평가 세트)·평가 전용 ID(app_user 멤버, eval-reports 컨테이너 쓰기만)로 평가 DB 에 붙는다.
// 마이그레이션 계정은 쓰지 않는다(절대 규칙 2). 실행기의 Azure 지원(feat/eval-azure-db)이 함께 병합돼야 돈다. 미검증(infra/DEPLOY.md 2.6).
resource jobEval 'Microsoft.App/jobs@2024-03-01' = {
  name: 'job-eval'
  location: location
  tags: tags
  identity: userIdentity(evalIdentity.id)
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 14400 // 26건 x 3회, 14b 모델. 로컬 실측이 없어 넉넉히 4시간(8시간 환경 안에서)
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: acrLoginServer, identity: evalIdentity.id }]
      secrets: [kvSecret(keyVaultUri, secretNames.aiGatewayKey, evalIdentity.id)]
    }
    template: {
      containers: [
        {
          name: 'eval'
          image: placeholderImage
          command: ['sh', '-c']
          args: [loadTextContent('../jobs/eval.sh')]
          resources: { cpu: json('1.0'), memory: '2Gi' }
          env: [
            // 실행기는 APP_ENV 가 local·test 가 아니면 EVAL_ALLOW_ENV 가 APP_ENV 와 정확히 같을 때만 돈다(feat/eval-azure-db). DB 는 Entra + SET ROLE app_user, DATABASE_URL 없음
            { name: 'APP_ENV', value: 'azure' }
            { name: 'EVAL_ALLOW_ENV', value: 'azure' }
            { name: 'EVAL_RUN_LOCATION', value: 'azure:job-eval' }
            { name: 'EVAL_GATEWAY_CONFIG', value: 'litellm.config.yaml' } // 이미지의 /ai-gateway/litellm.config.yaml 해시를 실행기가 직접 계산(EVAL_GATEWAY_CONFIG_SHA256 은 주지 않는다)
            // EVAL_GIT_COMMIT(= 이미지 태그 = 커밋 SHA)은 실행 때 run_job.sh 의 JOB_SET_ENV 로 넣는다(Bicep 은 태그를 모른다)
            { name: 'COPILOT_PROFILE', value: 'standard' }
            { name: 'OTEL_ENABLED', value: 'false' }
            { name: 'DB_AUTH_MODE', value: 'entra' }
            { name: 'DB_HOST', value: postgresHost }
            { name: 'DB_NAME', value: 'tracker_eval' }
            { name: 'DB_USER', value: evalIdentity.name }
            { name: 'DB_ROLE', value: 'app_user' }
            { name: 'DB_SSLMODE', value: 'require' }
            { name: 'AZURE_CLIENT_ID', value: evalIdentity.clientId }
            { name: 'AI_GATEWAY_URL', value: 'https://${gatewayFqdn}/v1' }
            { name: 'AI_GATEWAY_KEY', secretRef: secretNames.aiGatewayKey }
            { name: 'EVAL_DEMO_ORG', value: '00000000-0000-0000-0000-00000000d001' }
            { name: 'EVAL_RUNS', value: '3' }
            { name: 'EVAL_BLOB_ACCOUNT_URL', value: blobAccountUrl }
            { name: 'EVAL_BLOB_CONTAINER', value: evalReportsContainer }
            { name: 'TZ', value: 'KST-9' }
          ]
        }
      ]
    }
  }
}

output migrateJobName string = jobMigrate.name
