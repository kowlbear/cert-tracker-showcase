// Container Apps 환경(워크로드 프로필: Consumption) + web(외부) · api(외부) · ai-gateway(내부 전용 인그레스)
param location string
param tags object
param resourceToken string
param acaSubnetId string
param logAnalyticsName string
param appInsightsConnectionString string
param acrLoginServer string
param webIdentity object
param apiIdentity object
param gatewayIdentity object
param keyVaultUri string
param secretNames object
param blobAccountUrl string
param blobContainer string
param postgresHost string
param ollamaPrivateIp string
param appBaseUrl string = ''
param entraTenantId string
param entraClientId string
param entraTenantSubdomain string
param acsEndpoint string
param mailFrom string
// 꺼 둘 때(데모 사이)는 0 으로 내린다(env_down.sh 가 az 로 내리고, 재배포 때 이 값이 다시 적용된다). 데모 날은 1(냉 시작 방지)
@minValue(0)
param gatewayMinReplicas int = 1
@minValue(0)
param apiMinReplicas int = 1
// azd deploy 가 실제 이미지로 교체한다. 최초 provision 은 자리표시 이미지로 뜬다.
param webImage string = 'mcr.microsoft.com/k8se/quickstart:latest'
param apiImage string = 'mcr.microsoft.com/k8se/quickstart:latest'
// compose 와 같은 태그. 올릴 때 최신 LTS 확인(docker-compose.yml 주석)
param gatewayImage string = 'ghcr.io/berriai/litellm:v1.108.8-lts'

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

func kvSecret(vaultUri string, name string, identityId string) object => {
  name: name
  keyVaultUrl: '${vaultUri}secrets/${name}'
  identity: identityId
}

// ---- ai-gateway: 내부 전용. 모델 설정 파일은 ai-gateway/litellm.config.yaml(표준 구성) 그대로 ----
resource gateway 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'ai-gateway'
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${gatewayIdentity.id}': {} }
  }
  properties: {
    managedEnvironmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: false
        targetPort: 4000
        transport: 'auto'
        allowInsecure: false
      }
      registries: []
      secrets: [
        kvSecret(keyVaultUri, secretNames.litellmMasterKey, gatewayIdentity.id)
        kvSecret(keyVaultUri, secretNames.litellmDatabaseUrl, gatewayIdentity.id)
        {
          name: 'litellm-config'
          #disable-next-line use-secure-value-for-secure-inputs // 비밀이 아닌 게이트웨이 설정 파일(별칭·타임아웃)
          value: loadTextContent('../../ai-gateway/litellm.config.yaml')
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
            { name: 'LITELLM_MASTER_KEY', secretRef: secretNames.litellmMasterKey }
            { name: 'LITELLM_DATABASE_URL', secretRef: secretNames.litellmDatabaseUrl }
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
      scale: { minReplicas: gatewayMinReplicas, maxReplicas: 1 }
    }
  }
}

// ---- api ----
resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'api'
  location: location
  tags: union(tags, { 'azd-service-name': 'api' })
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${apiIdentity.id}': {} }
  }
  properties: {
    managedEnvironmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      registries: [{ server: acrLoginServer, identity: apiIdentity.id }]
      secrets: [
        kvSecret(keyVaultUri, secretNames.aiGatewayKey, apiIdentity.id)
        kvSecret(keyVaultUri, secretNames.authSigningKey, apiIdentity.id)
      ]
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          resources: { cpu: json('1.0'), memory: '2Gi' }
          env: [
            // 이름은 B3(feat/b3-azure-adapters)의 api/app/config.py·.env.example 과 같다. DATABASE_URL·BLOB_CONNECTION_STRING 은 주지 않는다(키·비밀번호 없는 관리 ID)
            { name: 'APP_ENV', value: 'azure' }
            { name: 'AUTH_MODE', value: 'entra' }
            { name: 'ENTRA_TENANT_ID', value: entraTenantId }
            { name: 'ENTRA_CLIENT_ID', value: entraClientId }
            { name: 'ENTRA_TENANT_SUBDOMAIN', value: entraTenantSubdomain }
            { name: 'MAIL_MODE', value: 'acs' }
            { name: 'ACS_ENDPOINT', value: acsEndpoint }
            { name: 'MAIL_FROM', value: mailFrom }
            { name: 'STORAGE_MODE', value: 'azure' }
            { name: 'BLOB_ACCOUNT_URL', value: blobAccountUrl }
            { name: 'BLOB_CONTAINER', value: blobContainer }
            { name: 'AI_GATEWAY_URL', value: 'https://${gateway.properties.configuration.ingress.fqdn}/v1' }
            { name: 'AI_GATEWAY_KEY', secretRef: secretNames.aiGatewayKey }
            { name: 'AUTH_SIGNING_KEY', secretRef: secretNames.authSigningKey }
            { name: 'APP_BASE_URL', value: empty(appBaseUrl) ? 'https://api.${env.properties.defaultDomain}' : appBaseUrl }
            { name: 'DB_AUTH_MODE', value: 'entra' }
            { name: 'DB_HOST', value: postgresHost }
            { name: 'DB_NAME', value: 'tracker' }
            { name: 'DB_USER', value: apiIdentity.name }
            { name: 'DB_ROLE', value: 'app_user' }
            { name: 'DB_SSLMODE', value: 'require' }
            { name: 'AZURE_CLIENT_ID', value: apiIdentity.clientId }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/healthz', port: 8000 }
              periodSeconds: 10
            }
          ]
        }
      ]
      scale: { minReplicas: apiMinReplicas, maxReplicas: 3 }
    }
  }
}

// ---- web ----
resource web 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'web'
  location: location
  tags: union(tags, { 'azd-service-name': 'web' })
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${webIdentity.id}': {} }
  }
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
      }
      registries: [{ server: acrLoginServer, identity: webIdentity.id }]
    }
    template: {
      containers: [
        {
          name: 'web'
          image: webImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'API_BASE_URL', value: 'https://${api.properties.configuration.ingress.fqdn}' }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 2 }
    }
  }
}

output environmentName string = env.name
output apiName string = api.name
output gatewayName string = gateway.name
output environmentId string = env.id
output webFqdn string = web.properties.configuration.ingress.fqdn
output apiFqdn string = api.properties.configuration.ingress.fqdn
output gatewayFqdn string = gateway.properties.configuration.ingress.fqdn
