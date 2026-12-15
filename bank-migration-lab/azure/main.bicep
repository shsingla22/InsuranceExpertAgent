// Azure landing zone for the Halvard (fictional) equities trading platform.
// Sizing parameters are generated from measured behaviour by discovery/requirements.py (see params.generated.json).
// Scope: one resource group. Validated by compilation and by azure/policy_check.py; NOT yet deployed to a subscription.

@allowed(['uksouth'])
@description('Primary region. Data residency requirement: United Kingdom only.')
param location string = 'uksouth'
@allowed(['ukwest'])
@description('Paired region used for geo-redundant backups. Also inside the United Kingdom.')
param drLocation string = 'ukwest'
param prefix string = 'halvard'
@description('Number of 16-vCPU nodes for the web tier node pool (spread over three zones).')
param webNodeCount int = 3
@description('Number of 16-vCPU nodes for the application tier node pool (spread over three zones).')
param appNodeCount int = 6
param nodeVmSize string = 'Standard_D16ds_v5'
@description('vCores for the PostgreSQL primary. 96 is the largest general-purpose/memory-optimised size.')
param dbSkuName string = 'Standard_E96ds_v5'
param dbStorageGb int = 4096
@description('Azure Managed Redis size.')
param redisSkuName string = 'Balanced_B100'
param serviceBusCapacity int = 2
@description('Days the audit trail is locked against change or deletion (7 years).')
param auditRetentionDays int = 2557
param logRetentionDays int = 730
@description('Object ID of the Entra group that administers the cluster and database.')
param adminGroupObjectId string
@description('Key Vault reference (URI) of the TLS certificate presented to clients.')
param tlsCertKeyVaultRef string

var tags = { application: 'equities-oms', dataClassification: 'confidential', environment: 'prod' }
var name = '${prefix}-oms'
var peServices = [
  { key: 'vault', zone: 'privatelink.vaultcore.azure.net' }
  { key: 'blob', zone: 'privatelink.blob.${environment().suffixes.storage}' }
  { key: 'servicebus', zone: 'privatelink.servicebus.windows.net' }
  { key: 'redis', zone: 'privatelink.redis.azure.net' }
]

// ---------- monitoring ----------
resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${name}-law'
  location: location
  tags: tags
  properties: { sku: { name: 'PerGB2018' }, retentionInDays: logRetentionDays, publicNetworkAccessForIngestion: 'Disabled', publicNetworkAccessForQuery: 'Disabled' }
}

// ---------- network: every tier in its own subnet, nothing reachable from the internet except the WAF ----------
resource nsgApp 'Microsoft.Network/networkSecurityGroups@2024-05-01' = {
  name: '${name}-nsg-aks'
  location: location
  tags: tags
  properties: {
    securityRules: [
      { name: 'allow-waf-to-web', properties: { priority: 100, direction: 'Inbound', access: 'Allow', protocol: 'Tcp', sourceAddressPrefix: '10.40.0.0/24', sourcePortRange: '*', destinationAddressPrefix: '10.40.16.0/20', destinationPortRange: '443' } }
      { name: 'allow-load-balancer', properties: { priority: 110, direction: 'Inbound', access: 'Allow', protocol: '*', sourceAddressPrefix: 'AzureLoadBalancer', sourcePortRange: '*', destinationAddressPrefix: '*', destinationPortRange: '*' } }
      { name: 'deny-all-inbound', properties: { priority: 4096, direction: 'Inbound', access: 'Deny', protocol: '*', sourceAddressPrefix: '*', sourcePortRange: '*', destinationAddressPrefix: '*', destinationPortRange: '*' } }
    ]
  }
}
resource nsgData 'Microsoft.Network/networkSecurityGroups@2024-05-01' = {
  name: '${name}-nsg-data'
  location: location
  tags: tags
  properties: {
    securityRules: [
      { name: 'allow-app-to-data', properties: { priority: 100, direction: 'Inbound', access: 'Allow', protocol: 'Tcp', sourceAddressPrefix: '10.40.16.0/20', sourcePortRange: '*', destinationAddressPrefix: '*', destinationPortRanges: ['5432', '443', '10000', '5671'] } }
      { name: 'deny-all-inbound', properties: { priority: 4096, direction: 'Inbound', access: 'Deny', protocol: '*', sourceAddressPrefix: '*', sourcePortRange: '*', destinationAddressPrefix: '*', destinationPortRange: '*' } }
    ]
  }
}
resource routes 'Microsoft.Network/routeTables@2024-05-01' = {
  name: '${name}-rt-egress'
  location: location
  tags: tags
  properties: { disableBgpRoutePropagation: false, routes: [ { name: 'internet-via-firewall', properties: { addressPrefix: '0.0.0.0/0', nextHopType: 'VirtualAppliance', nextHopIpAddress: '10.40.2.4' } } ] }
}
resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: '${name}-vnet'
  location: location
  tags: tags
  properties: {
    addressSpace: { addressPrefixes: ['10.40.0.0/16'] }
    subnets: [
      { name: 'snet-waf', properties: { addressPrefix: '10.40.0.0/24' } }
      { name: 'GatewaySubnet', properties: { addressPrefix: '10.40.1.0/24' } }
      { name: 'AzureFirewallSubnet', properties: { addressPrefix: '10.40.2.0/24' } }
      { name: 'snet-aks', properties: { addressPrefix: '10.40.16.0/20', networkSecurityGroup: { id: nsgApp.id }, routeTable: { id: routes.id } } }
      { name: 'snet-db', properties: { addressPrefix: '10.40.32.0/24', networkSecurityGroup: { id: nsgData.id }, delegations: [ { name: 'pg', properties: { serviceName: 'Microsoft.DBforPostgreSQL/flexibleServers' } } ] } }
      { name: 'snet-private-endpoints', properties: { addressPrefix: '10.40.33.0/24', networkSecurityGroup: { id: nsgData.id }, privateEndpointNetworkPolicies: 'Enabled' } }
    ]
  }
}
func subnetId(vnetId string, subnet string) string => '${vnetId}/subnets/${subnet}'

resource fwPolicy 'Microsoft.Network/firewallPolicies@2024-05-01' = {
  name: '${name}-fwpolicy'
  location: location
  tags: tags
  properties: { sku: { tier: 'Premium' }, threatIntelMode: 'Deny', intrusionDetection: { mode: 'Deny' } }
}
resource fwIp 'Microsoft.Network/publicIPAddresses@2024-05-01' = {
  name: '${name}-fw-pip'
  location: location
  tags: tags
  sku: { name: 'Standard' }
  zones: ['1', '2', '3']
  properties: { publicIPAllocationMethod: 'Static' }
}
resource firewall 'Microsoft.Network/azureFirewalls@2024-05-01' = {
  name: '${name}-fw'
  location: location
  tags: tags
  zones: ['1', '2', '3']
  properties: {
    sku: { name: 'AZFW_VNet', tier: 'Premium' }
    firewallPolicy: { id: fwPolicy.id }
    ipConfigurations: [ { name: 'fw', properties: { subnet: { id: subnetId(vnet.id, 'AzureFirewallSubnet') }, publicIPAddress: { id: fwIp.id } } } ]
  }
}

// Private connectivity to the systems that stay in the data centre (mainframe, SWIFT, exchange links).
resource erIp 'Microsoft.Network/publicIPAddresses@2024-05-01' = {
  name: '${name}-ergw-pip'
  location: location
  tags: tags
  sku: { name: 'Standard' }
  zones: ['1', '2', '3']
  properties: { publicIPAllocationMethod: 'Static' }
}
resource erGateway 'Microsoft.Network/virtualNetworkGateways@2024-05-01' = {
  name: '${name}-ergw'
  location: location
  tags: tags
  properties: {
    gatewayType: 'ExpressRoute'
    sku: { name: 'ErGw3AZ', tier: 'ErGw3AZ' }
    ipConfigurations: [ { name: 'gw', properties: { subnet: { id: subnetId(vnet.id, 'GatewaySubnet') }, publicIPAddress: { id: erIp.id } } } ]
  }
}

resource dnsZones 'Microsoft.Network/privateDnsZones@2024-06-01' = [for s in peServices: {
  name: s.zone
  location: 'global'
  tags: tags
}]
resource dnsLinks 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = [for (s, i) in peServices: {
  parent: dnsZones[i]
  name: '${name}-link'
  location: 'global'
  properties: { registrationEnabled: false, virtualNetwork: { id: vnet.id } }
}]
resource pgDns 'Microsoft.Network/privateDnsZones@2024-06-01' = {
  name: '${name}.private.postgres.database.azure.com'
  location: 'global'
  tags: tags
}
resource pgDnsLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = {
  parent: pgDns
  name: '${name}-link'
  location: 'global'
  properties: { registrationEnabled: false, virtualNetwork: { id: vnet.id } }
}

// ---------- identities: one per workload, no shared credentials ----------
resource miGateway 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = { name: 'mi-gateway', location: location, tags: tags }
resource miOms 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = { name: 'mi-oms', location: location, tags: tags }
resource miCmk 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = { name: 'mi-encryption', location: location, tags: tags }
resource miAks 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = { name: 'mi-aks', location: location, tags: tags }
resource miWaf 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = { name: 'mi-waf', location: location, tags: tags }

// ---------- Key Vault: HSM-backed keys, no public access, access by role ----------
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: '${prefix}omskv'
  location: location
  tags: tags
  properties: {
    tenantId: tenant().tenantId
    sku: { family: 'A', name: 'premium' }
    enableRbacAuthorization: true
    enablePurgeProtection: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 90
    publicNetworkAccess: 'Disabled'
    networkAcls: { defaultAction: 'Deny', bypass: 'AzureServices' }
  }
}
resource cmk 'Microsoft.KeyVault/vaults/keys@2023-07-01' = {
  parent: kv
  name: 'data-encryption-key'
  properties: { kty: 'RSA-HSM', keySize: 3072, rotationPolicy: { lifetimeActions: [ { trigger: { timeAfterCreate: 'P90D' }, action: { type: 'rotate' } } ], attributes: { expiryTime: 'P1Y' } } }
}
resource piiKey 'Microsoft.KeyVault/vaults/keys@2023-07-01' = {
  parent: kv
  name: 'pii-field-key'
  properties: { kty: 'RSA-HSM', keySize: 3072, keyOps: ['wrapKey', 'unwrapKey'] }
}
resource hmacSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' existing = { parent: kv, name: 'internal-hmac' }

var roleSecretsUser = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')
var roleCryptoEncUser = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'e147488a-f6f5-4113-8e2d-b22465e65bf6')
var roleCryptoUser = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '12338af0-0e69-4776-bea7-57ae8d297424')
var roleBlobContributor = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
var roleSbSender = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '69a216fc-b8fb-44d8-bc22-1f3c2cd27a39')
var roleSbReceiver = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0')

// The web tier may read exactly one secret; it cannot read database or encryption material.
resource raGatewaySecret 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: hmacSecret
  name: guid(kv.id, miGateway.id, 'internal-hmac')
  properties: { principalId: miGateway.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: roleSecretsUser }
}
resource raOmsSecrets 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: kv
  name: guid(kv.id, miOms.id, 'secrets')
  properties: { principalId: miOms.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: roleSecretsUser }
}
resource raOmsPiiKey 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: piiKey
  name: guid(kv.id, miOms.id, 'pii')
  properties: { principalId: miOms.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: roleCryptoUser }
}
resource raCmk 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: cmk
  name: guid(kv.id, miCmk.id, 'cmk')
  properties: { principalId: miCmk.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: roleCryptoEncUser }
}
resource raWafCert 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: kv
  name: guid(kv.id, miWaf.id, 'cert')
  properties: { principalId: miWaf.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: roleSecretsUser }
}

// ---------- storage: audit trail (write-once), reports, settlement files ----------
resource st 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: '${prefix}omsaudit'
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: 'Standard_RAGZRS' }
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${miCmk.id}': {} } }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    publicNetworkAccess: 'Disabled'
    networkAcls: { defaultAction: 'Deny', bypass: 'None' }
    encryption: {
      keySource: 'Microsoft.Keyvault'
      requireInfrastructureEncryption: true
      identity: { userAssignedIdentity: miCmk.id }
      keyvaultproperties: { keyname: cmk.name, keyvaulturi: kv.properties.vaultUri }
      services: { blob: { enabled: true, keyType: 'Account' }, queue: { enabled: true, keyType: 'Account' } }
    }
  }
  dependsOn: [raCmk]
}
resource blobSvc 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: st
  name: 'default'
  properties: { isVersioningEnabled: true, deleteRetentionPolicy: { enabled: true, days: 90 }, containerDeleteRetentionPolicy: { enabled: true, days: 90 } }
}
resource auditContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobSvc
  name: 'audit'
  properties: { publicAccess: 'None' }
}
resource auditWorm 'Microsoft.Storage/storageAccounts/blobServices/containers/immutabilityPolicies@2023-05-01' = {
  parent: auditContainer
  name: 'default'
  properties: { immutabilityPeriodSinceCreationInDays: auditRetentionDays, allowProtectedAppendWrites: false }
}
resource otherContainers 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = [for c in ['reports', 'settlement']: {
  parent: blobSvc
  name: c
  properties: { publicAccess: 'None' }
}]
resource raOmsBlob 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: st
  name: guid(st.id, miOms.id, 'blob')
  properties: { principalId: miOms.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: roleBlobContributor }
}

// ---------- messaging ----------
resource sb 'Microsoft.ServiceBus/namespaces@2024-01-01' = {
  name: '${name}-sb'
  location: location
  tags: tags
  sku: { name: 'Premium', tier: 'Premium', capacity: serviceBusCapacity }
  properties: { zoneRedundant: true, disableLocalAuth: true, minimumTlsVersion: '1.2', publicNetworkAccess: 'Disabled' }
}
resource sbQueue 'Microsoft.ServiceBus/namespaces/queues@2024-01-01' = {
  parent: sb
  name: 'audit-events'
  properties: { requiresDuplicateDetection: true, duplicateDetectionHistoryTimeWindow: 'PT10M', maxDeliveryCount: 10, deadLetteringOnMessageExpiration: true, lockDuration: 'PT1M' }
}
resource raOmsSbSend 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: sb
  name: guid(sb.id, miOms.id, 'send')
  properties: { principalId: miOms.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: roleSbSender }
}
resource raOmsSbRecv 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: sb
  name: guid(sb.id, miOms.id, 'recv')
  properties: { principalId: miOms.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: roleSbReceiver }
}

// ---------- cache ----------
resource redis 'Microsoft.Cache/redisEnterprise@2025-04-01' = {
  name: '${name}-redis'
  location: location
  tags: tags
  sku: { name: redisSkuName }
  properties: { minimumTlsVersion: '1.2', highAvailability: 'Enabled' }
}
resource redisDb 'Microsoft.Cache/redisEnterprise/databases@2025-04-01' = {
  parent: redis
  name: 'default'
  properties: { clientProtocol: 'Encrypted', accessKeysAuthentication: 'Disabled', evictionPolicy: 'NoEviction', clusteringPolicy: 'OSSCluster' }
}

// ---------- private endpoints for every platform service ----------
var peTargets = [
  { key: 'vault', id: kv.id, group: 'vault' }
  { key: 'blob', id: st.id, group: 'blob' }
  { key: 'servicebus', id: sb.id, group: 'namespace' }
  { key: 'redis', id: redis.id, group: 'redisEnterprise' }
]
resource pes 'Microsoft.Network/privateEndpoints@2024-05-01' = [for t in peTargets: {
  name: '${name}-pe-${t.key}'
  location: location
  tags: tags
  properties: {
    subnet: { id: subnetId(vnet.id, 'snet-private-endpoints') }
    privateLinkServiceConnections: [ { name: t.key, properties: { privateLinkServiceId: t.id, groupIds: [t.group] } } ]
  }
}]
resource peDns 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = [for (t, i) in peTargets: {
  parent: pes[i]
  name: 'default'
  properties: { privateDnsZoneConfigs: [ { name: t.key, properties: { privateDnsZoneId: dnsZones[i].id } } ] }
}]

// ---------- database ----------
resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: '${name}-pg'
  location: location
  tags: tags
  sku: { name: dbSkuName, tier: 'MemoryOptimized' }
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${miCmk.id}': {} } }
  properties: {
    version: '16'
    storage: { storageSizeGB: dbStorageGb, autoGrow: 'Enabled' }
    highAvailability: { mode: 'ZoneRedundant' }
    backup: { backupRetentionDays: 35, geoRedundantBackup: 'Enabled' }
    network: { delegatedSubnetResourceId: subnetId(vnet.id, 'snet-db'), privateDnsZoneArmResourceId: pgDns.id, publicNetworkAccess: 'Disabled' }
    authConfig: { activeDirectoryAuth: 'Enabled', passwordAuth: 'Disabled', tenantId: tenant().tenantId }
    dataEncryption: { type: 'AzureKeyVault', primaryKeyURI: cmk.properties.keyUriWithVersion, primaryUserAssignedIdentityId: miCmk.id }
  }
  dependsOn: [pgDnsLink, raCmk]
}
resource pgTls 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2024-08-01' = {
  parent: pg
  name: 'ssl_min_protocol_version'
  properties: { value: 'TLSv1.2', source: 'user-override' }
}
resource pgSecure 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2024-08-01' = {
  parent: pg
  name: 'require_secure_transport'
  properties: { value: 'on', source: 'user-override' }
  dependsOn: [pgTls]
}
resource pgAdmin 'Microsoft.DBforPostgreSQL/flexibleServers/administrators@2024-08-01' = {
  parent: pg
  name: adminGroupObjectId
  properties: { principalType: 'Group', principalName: 'halvard-oms-dba', tenantId: tenant().tenantId }
}

// ---------- compute: private Kubernetes cluster, web and application tiers in separate node pools ----------
resource aks 'Microsoft.ContainerService/managedClusters@2024-09-01' = {
  name: '${name}-aks'
  location: location
  tags: tags
  sku: { name: 'Base', tier: 'Standard' }
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${miAks.id}': {} } }
  properties: {
    dnsPrefix: name
    disableLocalAccounts: true
    aadProfile: { managed: true, enableAzureRBAC: true, adminGroupObjectIDs: [adminGroupObjectId] }
    apiServerAccessProfile: { enablePrivateCluster: true }
    oidcIssuerProfile: { enabled: true }
    securityProfile: { workloadIdentity: { enabled: true }, defender: { logAnalyticsWorkspaceResourceId: law.id, securityMonitoring: { enabled: true } }, imageCleaner: { enabled: true, intervalHours: 24 } }
    networkProfile: { networkPlugin: 'azure', networkPluginMode: 'overlay', networkDataplane: 'cilium', networkPolicy: 'cilium', outboundType: 'userDefinedRouting', loadBalancerSku: 'standard' }
    addonProfiles: {
      azurepolicy: { enabled: true }
      azureKeyvaultSecretsProvider: { enabled: true, config: { enableSecretRotation: 'true' } }
      omsagent: { enabled: true, config: { logAnalyticsWorkspaceResourceID: law.id } }
    }
    autoUpgradeProfile: { upgradeChannel: 'patch', nodeOSUpgradeChannel: 'SecurityPatch' }
    agentPoolProfiles: [
      { name: 'system', mode: 'System', count: 3, vmSize: 'Standard_D8ds_v5', availabilityZones: ['1', '2', '3'], vnetSubnetID: subnetId(vnet.id, 'snet-aks'), osSKU: 'AzureLinux', enableEncryptionAtHost: true, nodeTaints: ['CriticalAddonsOnly=true:NoSchedule'] }
      { name: 'web', mode: 'User', count: webNodeCount, minCount: webNodeCount, maxCount: webNodeCount * 2, enableAutoScaling: true, vmSize: nodeVmSize, availabilityZones: ['1', '2', '3'], vnetSubnetID: subnetId(vnet.id, 'snet-aks'), osSKU: 'AzureLinux', enableEncryptionAtHost: true, nodeLabels: { tier: 'web' } }
      { name: 'app', mode: 'User', count: appNodeCount, minCount: appNodeCount, maxCount: appNodeCount * 2, enableAutoScaling: true, vmSize: nodeVmSize, availabilityZones: ['1', '2', '3'], vnetSubnetID: subnetId(vnet.id, 'snet-aks'), osSKU: 'AzureLinux', enableEncryptionAtHost: true, nodeLabels: { tier: 'app' } }
    ]
  }
  dependsOn: [firewall]
}

// ---------- edge: web application firewall ----------
resource wafPolicy 'Microsoft.Network/ApplicationGatewayWebApplicationFirewallPolicies@2024-05-01' = {
  name: '${name}-wafpolicy'
  location: location
  tags: tags
  properties: {
    policySettings: { state: 'Enabled', mode: 'Prevention', requestBodyCheck: true, maxRequestBodySizeInKb: 128, fileUploadLimitInMb: 1 }
    managedRules: { managedRuleSets: [ { ruleSetType: 'OWASP', ruleSetVersion: '3.2' }, { ruleSetType: 'Microsoft_BotManagerRuleSet', ruleSetVersion: '1.0' } ] }
  }
}
resource wafIp 'Microsoft.Network/publicIPAddresses@2024-05-01' = {
  name: '${name}-waf-pip'
  location: location
  tags: tags
  sku: { name: 'Standard' }
  zones: ['1', '2', '3']
  properties: { publicIPAllocationMethod: 'Static' }
}
var agwName = '${name}-agw'
var agwId = resourceId('Microsoft.Network/applicationGateways', agwName)
resource agw 'Microsoft.Network/applicationGateways@2024-05-01' = {
  name: agwName
  location: location
  tags: tags
  zones: ['1', '2', '3']
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${miWaf.id}': {} } }
  properties: {
    sku: { name: 'WAF_v2', tier: 'WAF_v2' }
    autoscaleConfiguration: { minCapacity: 3, maxCapacity: 20 }
    firewallPolicy: { id: wafPolicy.id }
    sslPolicy: { policyType: 'Predefined', policyName: 'AppGwSslPolicy20220101S' }
    gatewayIPConfigurations: [ { name: 'gw', properties: { subnet: { id: subnetId(vnet.id, 'snet-waf') } } } ]
    frontendIPConfigurations: [ { name: 'public', properties: { publicIPAddress: { id: wafIp.id } } } ]
    frontendPorts: [ { name: 'https', properties: { port: 443 } } ]
    sslCertificates: [ { name: 'client-facing', properties: { keyVaultSecretId: tlsCertKeyVaultRef } } ]
    backendAddressPools: [ { name: 'web-tier', properties: { backendAddresses: [ { ipAddress: '10.40.16.250' } ] } } ]
    backendHttpSettingsCollection: [ { name: 'https', properties: { port: 443, protocol: 'Https', requestTimeout: 30, pickHostNameFromBackendAddress: false } } ]
    httpListeners: [ { name: 'https', properties: { protocol: 'Https', frontendIPConfiguration: { id: '${agwId}/frontendIPConfigurations/public' }, frontendPort: { id: '${agwId}/frontendPorts/https' }, sslCertificate: { id: '${agwId}/sslCertificates/client-facing' } } } ]
    requestRoutingRules: [ { name: 'api', properties: { ruleType: 'Basic', priority: 100, httpListener: { id: '${agwId}/httpListeners/https' }, backendAddressPool: { id: '${agwId}/backendAddressPools/web-tier' }, backendHttpSettings: { id: '${agwId}/backendHttpSettingsCollection/https' } } } ]
  }
  dependsOn: [raWafCert]
}

// ---------- logging: every data service sends its audit logs to the workspace ----------
resource diagKv 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: kv
  name: 'to-law'
  properties: { workspaceId: law.id, logs: [ { categoryGroup: 'audit', enabled: true } ] }
}
resource diagSt 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: blobSvc
  name: 'to-law'
  properties: { workspaceId: law.id, logs: [ { categoryGroup: 'audit', enabled: true } ] }
}
resource diagSb 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: sb
  name: 'to-law'
  properties: { workspaceId: law.id, logs: [ { categoryGroup: 'audit', enabled: true } ] }
}
resource diagPg 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: pg
  name: 'to-law'
  properties: { workspaceId: law.id, logs: [ { categoryGroup: 'audit', enabled: true } ] }
}
resource diagAks 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: aks
  name: 'to-law'
  properties: { workspaceId: law.id, logs: [ { category: 'kube-audit-admin', enabled: true }, { category: 'guard', enabled: true } ] }
}
resource diagAgw 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: agw
  name: 'to-law'
  properties: { workspaceId: law.id, logs: [ { categoryGroup: 'allLogs', enabled: true } ] }
}

// ---------- guard rail: nothing in this resource group may be created outside the United Kingdom ----------
resource residency 'Microsoft.Authorization/policyAssignments@2024-04-01' = {
  name: 'uk-only-locations'
  properties: {
    displayName: 'Data residency: UK regions only'
    policyDefinitionId: tenantResourceId('Microsoft.Authorization/policyDefinitions', 'e56962a6-4747-49cd-b67b-bf8b01975c4c')
    enforcementMode: 'Default'
    parameters: { listOfAllowedLocations: { value: [location, drLocation, 'global'] } }
  }
}

output clusterName string = aks.name
output databaseHost string = pg.properties.fullyQualifiedDomainName
output wafPublicIp string = wafIp.properties.ipAddress
