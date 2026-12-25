const api='/api/v1';
async function call(path,body,method){const token=document.getElementById('apiToken')?.value?.trim();const headers={'Content-Type':'application/json'};if(token)headers.Authorization='Bearer '+token;const r=await fetch(api+path,{method:method||(body?'POST':'GET'),headers,body:body?JSON.stringify(body):undefined});const raw=await r.text();let d=null;if(raw){try{d=JSON.parse(raw)}catch{d={detail:raw}}}if(!r.ok)throw Error((d&&typeof d==='object'&&d.detail)||r.statusText||('HTTP '+r.status));return d??{status:'success',status_code:r.status}}
function show(id,d){document.getElementById(id).textContent=JSON.stringify(d,null,2)}
function err(e){show('errors',{error:e.message})}
async function loadStatus(){try{show('status',await call('/system/diagnostics'))}catch(e){err(e)}}
async function loadDomains(){try{const d=await call('/capabilities');document.getElementById('domains').textContent=d.items.map(x=>x.name||x.id||JSON.stringify(x)).join(' · ')}catch(e){err(e)}}
async function askAI(){try{show('aiResult',await call('/ai/generate',{provider:document.getElementById('provider').value,prompt:document.getElementById('prompt').value}))}catch(e){err(e)}}
async function loadTwinHistory(){try{const id=encodeURIComponent(document.getElementById('twinId').value);show('twinResult',await call('/digital-twins/'+id+'/history?limit=50'))}catch(e){err(e)}}
async function saveTwin(){try{show('twinResult',await call('/digital-twins/state',{twin_id:document.getElementById('twinId').value,state:JSON.parse(document.getElementById('twinState').value)}))}catch(e){err(e)}}
async function runResearch(){try{const route=document.getElementById('researchRoute').value;const payload=JSON.parse(document.getElementById('researchInput').value);show('researchResult',await call(route,payload))}catch(e){err(e)}}
async function runCodeAudit(){try{show('codeAuditResult',await call('/security/code-audit',{source:document.getElementById('auditSource').value}))}catch(e){err(e)}}
async function runBaseline(){try{show('securityResult',await call('/security/baseline',{debug:false,https:true,secret_is_default:false,least_privilege:true,backups:true}))}catch(e){err(e)}}
async function loadTasks(){try{show('agentResult',await call('/agents/tasks'))}catch(e){err(e)}}
async function runAgent(){try{const tool=document.getElementById('agentTool').value;const input=tool==='read_capabilities'?{}:JSON.parse(document.getElementById('agentInput').value);show('agentResult',await call('/agents/tasks',{agent_name:'dashboard-operator',tool_name:tool,input_data:input,approved:tool==='energy_balance'||tool==='robot_simulation'}))}catch(e){err(e)}}
async function runWorkflow(){try{const steps=JSON.parse(document.getElementById('workflowSteps').value);show('workflowResult',await call('/agents/workflows',{agent_name:'dashboard-workflow',steps}))}catch(e){err(e)}}
async function loadWorkflows(){try{show('workflowResult',await call('/agents/workflows?limit=20'))}catch(e){err(e)}}
async function runLabs(){try{show('labResult',{robot:await call('/hardware/robot-simulator',{command:'move_demo',parameters:{distance_m:1}}),quantum:await call('/quantum/circuit-validation',{qubits:2,gates:['H','CNOT']})})}catch(e){err(e)}}
async function loginUser(){try{const response=await fetch(api+'/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:document.getElementById('loginEmail').value,password:document.getElementById('loginPassword').value,otp_code:document.getElementById('loginOTP').value||undefined})});const data=await response.json();if(response.status===202&&(data.email_verification_required||data.mfa_required)){show('authStatus',data);return}if(!response.ok)throw Error(data.detail||response.statusText);document.getElementById('apiToken').value=data.access_token;document.getElementById('loginPassword').value='';document.getElementById('loginOTP').value='';show('authStatus',{user:data.user,expires_at:data.expires_at});loadStatus();loadDomains()}catch(e){err(e)}}
async function setupMFA(){try{show('authStatus',await call('/auth/mfa/setup',{}))}catch(e){err(e)}}
async function confirmMFA(){try{show('authStatus',await call('/auth/mfa/confirm',{code:document.getElementById('mfaCode').value}))}catch(e){err(e)}}
async function bootstrapAdmin(){try{const headers={'Content-Type':'application/json'};const master=document.getElementById('apiToken').value.trim();if(master)headers.Authorization='Bearer '+master;const response=await fetch(api+'/auth/bootstrap',{method:'POST',headers,body:JSON.stringify({email:document.getElementById('loginEmail').value,password:document.getElementById('loginPassword').value})});const data=await response.json();if(!response.ok)throw Error(data.detail||response.statusText);document.getElementById('apiToken').value=data.access_token;document.getElementById('loginPassword').value='';show('authStatus',{message:'Administrator created. Store the bearer token securely.',user:data.user,expires_at:data.expires_at});loadStatus();loadDomains()}catch(e){err(e)}}
async function logoutUser(){try{await call('/auth/logout',{});document.getElementById('apiToken').value='';show('authStatus',{status:'logged_out'})}catch(e){err(e)}}
async function loadIdentity(){try{show('authStatus',await call('/auth/me'))}catch(e){err(e)}}
async function createSchedule(){try{const payload=JSON.parse(document.getElementById('scheduleInput').value);show('scheduleResult',await call('/agents/schedules',payload))}catch(e){err(e)}}
async function loadSchedules(){try{show('scheduleResult',await call('/agents/schedules?limit=100'))}catch(e){err(e)}}
async function updateSchedule(){try{const id=encodeURIComponent(document.getElementById('scheduleId').value.trim());if(!id)throw Error('Enter a scheduled job ID');show('scheduleResult',await call('/agents/schedules/'+id,{enabled:document.getElementById('scheduleEnabled').checked},'PATCH'))}catch(e){err(e)}}
async function deleteSchedule(){try{const id=encodeURIComponent(document.getElementById('scheduleId').value.trim());if(!id)throw Error('Enter a scheduled job ID');show('scheduleResult',await call('/agents/schedules/'+id,null,'DELETE'))}catch(e){err(e)}}
async function loadScheduleRuns(){try{const id=encodeURIComponent(document.getElementById('scheduleId').value.trim());if(!id)throw Error('Enter a scheduled job ID');show('scheduleResult',await call('/agents/schedules/'+id+'/runs'))}catch(e){err(e)}}
document.querySelectorAll('[data-action]').forEach(button=>button.addEventListener('click',()=>{const action=button.dataset.action;if(typeof window[action]==='function')window[action]()}));
loadStatus();loadDomains();loadBridges();loadHardware();loadHardwareApprovals();

async function requestPasswordReset(){try{show('authStatus',await fetch(api+'/auth/password-reset/request',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:document.getElementById('loginEmail').value})}).then(async r=>{const d=await r.json();if(!r.ok)throw Error(d.detail||r.statusText);return d}))}catch(e){err(e)}}
async function completePasswordReset(){try{show('authStatus',await fetch(api+'/auth/password-reset/confirm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:document.getElementById('passwordResetToken').value,new_password:document.getElementById('newPassword').value})}).then(async r=>{const d=await r.json();if(!r.ok)throw Error(d.detail||r.statusText);return d}));document.getElementById('passwordResetToken').value='';document.getElementById('newPassword').value='';document.getElementById('loginPassword').value=''}catch(e){err(e)}}

const resetTokenFromUrl = new URLSearchParams(window.location.hash.slice(1)).get('password_reset_token');
if (resetTokenFromUrl) { document.getElementById('passwordResetToken').value = resetTokenFromUrl; window.history.replaceState(null, '', window.location.pathname); }

async function requestEmailVerification(){try{const r=await fetch(api+'/auth/email-verification/request',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:document.getElementById('loginEmail').value})});const d=await r.json();if(!r.ok)throw Error(d.detail||r.statusText);show('authStatus',d)}catch(e){err(e)}}
const verificationTokenFromUrl = new URLSearchParams(window.location.hash.slice(1)).get('email_verification_token');
if (verificationTokenFromUrl) {
  window.history.replaceState(null, '', window.location.pathname);
  fetch(api+'/auth/email-verification/confirm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:verificationTokenFromUrl})})
    .then(async r=>{const d=await r.json();if(!r.ok)throw Error(d.detail||r.statusText);show('authStatus',d)})
    .catch(err);
}

async function loginWithOidc(){window.location.href=api+'/auth/oidc/login'}
const ssoHash = new URLSearchParams(window.location.hash.slice(1));
const oidcAccessToken = ssoHash.get('oidc_access_token') || ssoHash.get('saml_access_token');
if (oidcAccessToken) {
  document.getElementById('apiToken').value = oidcAccessToken;
  window.history.replaceState(null, '', window.location.pathname);
  show('authStatus', {message:'Single sign-on successful.'});
  loadStatus();
}


async function loadBridges(){try{const d=await call('/integrations/bridges');show('bridgeStatus',d);const select=document.getElementById('bridgeProvider');if(select&&!select.options.length){for(const item of d.items){const option=document.createElement('option');option.value=item.provider;option.textContent=item.provider;select.appendChild(option)}}}catch(e){err(e)}}
async function invokeBridge(){try{const provider=document.getElementById('bridgeProvider').value;const operation=document.getElementById('bridgeOperation').value.trim();if(!operation)throw Error('Enter an operation');const payload=JSON.parse(document.getElementById('bridgePayload').value||'{}');const approved=document.getElementById('bridgeApproved').checked;show('bridgeResult',await call('/integrations/bridges/'+encodeURIComponent(provider),{operation,payload,approved}))}catch(e){err(e)}}

async function loadHardware(){try{show('hardwareDevices',await call('/hardware/devices'))}catch(e){err(e)}}
async function checkHardware(){try{const id=encodeURIComponent(document.getElementById('hardwareDeviceId').value.trim());if(!id)throw Error('Enter a configured device ID');show('hardwareResult',await call('/hardware/devices/'+id+'/health',{},'POST'))}catch(e){err(e)}}
async function loadHardwareCapabilities(){try{const id=encodeURIComponent(document.getElementById('hardwareDeviceId').value.trim());if(!id)throw Error('Enter a configured device ID');show('hardwareResult',await call('/hardware/devices/'+id+'/capabilities'))}catch(e){err(e)}}
async function executeHardware(){try{const id=encodeURIComponent(document.getElementById('hardwareDeviceId').value.trim());if(!id)throw Error('Enter a configured device ID');const operation=document.getElementById('hardwareOperation').value.trim();const payload=JSON.parse(document.getElementById('hardwarePayload').value);show('hardwareOperationResult',await call('/hardware/devices/'+id+'/operations',{operation,payload,approved:false}))}catch(e){err(e)}}
async function requestHardwareApproval(){try{const id=encodeURIComponent(document.getElementById('hardwareDeviceId').value.trim());if(!id)throw Error('Enter a configured device ID');const operation=document.getElementById('hardwareOperation').value.trim();const payload=JSON.parse(document.getElementById('hardwarePayload').value);const result=await call('/hardware/devices/'+id+'/approvals',{operation,payload});document.getElementById('hardwareApprovalId').value=result.approval_id;show('hardwareApprovalResult',result);await loadHardwareApprovals()}catch(e){err(e)}}
async function loadHardwareApprovals(){try{show('hardwareApprovals',await call('/hardware/approvals?status=pending&limit=100'))}catch(e){err(e)}}
async function decideHardwareApproval(){try{const id=encodeURIComponent(document.getElementById('hardwareApprovalId').value.trim());if(!id)throw Error('Enter an approval ID');const decision=document.getElementById('hardwareApprovalDecision').value;const reason=document.getElementById('hardwareApprovalReason').value.trim();show('hardwareApprovalResult',await call('/hardware/approvals/'+id+'/decision',{decision,reason}));await loadHardwareApprovals()}catch(e){err(e)}}
async function executeHardwareApproval(){try{const id=encodeURIComponent(document.getElementById('hardwareApprovalId').value.trim());if(!id)throw Error('Enter an approval ID');show('hardwareApprovalResult',await call('/hardware/approvals/'+id+'/execute',{}));await loadHardwareApprovals()}catch(e){err(e)}}
async function loginWithSaml(){window.location.href=api+'/auth/saml/login'}

async function createGraphEntity(){try{show('graphResult',await call('/platform/knowledge-graph/entities',JSON.parse(document.getElementById('graphEntityInput').value)));await loadGraphEntities()}catch(e){err(e)}}
async function loadGraphEntities(){try{show('graphEntities',await call('/platform/knowledge-graph/entities?limit=100'))}catch(e){err(e)}}
async function createGraphRelation(){try{show('graphResult',await call('/platform/knowledge-graph/relations',JSON.parse(document.getElementById('graphRelationInput').value)))}catch(e){err(e)}}
async function loadGraphSubgraph(){try{const id=encodeURIComponent(document.getElementById('graphEntityId').value.trim());if(!id)throw Error('Enter an entity ID');show('graphResult',await call('/platform/knowledge-graph/entities/'+id+'/subgraph'))}catch(e){err(e)}}
async function registerResearchSource(){try{show('researchSourcesResult',await call('/platform/research/sources',JSON.parse(document.getElementById('researchSourceRecord').value)));await loadResearchSources()}catch(e){err(e)}}
async function loadResearchSources(){try{show('researchSourcesResult',await call('/platform/research/sources?limit=100'))}catch(e){err(e)}}
async function createResearchClaim(){try{show('researchClaimsResult',await call('/platform/research/claims',JSON.parse(document.getElementById('researchClaimRecord').value)));await loadResearchClaims()}catch(e){err(e)}}
async function loadResearchClaims(){try{show('researchClaimsResult',await call('/platform/research/claims?limit=100'))}catch(e){err(e)}}
async function assessResearchClaim(){try{const id=encodeURIComponent(document.getElementById('researchClaimId').value.trim());if(!id)throw Error('Enter a claim ID');show('researchClaimsResult',await call('/platform/research/claims/'+id+'/assess',JSON.parse(document.getElementById('researchAssessment').value)));await loadResearchClaims()}catch(e){err(e)}}
async function addVectorDocument(){try{show('vectorResult',await call('/platform/vector-memory/documents',JSON.parse(document.getElementById('vectorDocument').value)))}catch(e){err(e)}}
async function searchVectorMemory(){try{show('vectorResult',await call('/platform/vector-memory/search',JSON.parse(document.getElementById('vectorQuery').value)))}catch(e){err(e)}}
async function runStateSpace(){try{show('stateSpaceResult',await call('/simulation/state-space',JSON.parse(document.getElementById('stateSpaceInput').value)))}catch(e){err(e)}}

async function loadResearchSourceDetail(){try{const id=encodeURIComponent(document.getElementById('researchSourceId').value.trim());if(!id)throw Error('Enter a source ID');show('researchSourcesResult',await call('/platform/research/sources/'+id))}catch(e){err(e)}}

async function runStateSpaceForTwin(){try{const id=encodeURIComponent(document.getElementById('twinId').value.trim());if(!id)throw Error('Enter a saved digital twin ID');show('stateSpaceResult',await call('/digital-twins/'+id+'/simulate',JSON.parse(document.getElementById('stateSpaceInput').value)))}catch(e){err(e)}}

async function ingestVectorText(){try{show('vectorResult',await call('/platform/vector-memory/ingest-text',JSON.parse(document.getElementById('vectorTextIngest').value)))}catch(e){err(e)}}
async function searchVectorText(){try{show('vectorResult',await call('/platform/vector-memory/search-text',JSON.parse(document.getElementById('vectorTextSearch').value)))}catch(e){err(e)}}

async function runAIToolAgent(){try{const provider=document.getElementById('aiToolAgentProvider').value;const prompt=document.getElementById('aiToolAgentPrompt').value;const max_tool_calls=Number(document.getElementById('aiToolAgentLimit').value);if(!Number.isInteger(max_tool_calls)||max_tool_calls<1||max_tool_calls>5)throw Error('Maximum tool calls must be 1 to 5');show('aiToolAgentResult',await call('/ai/agent-run',{provider,prompt,max_tool_calls}))}catch(e){err(e)}}
async function loadAITools(){try{show('aiToolAgentResult',await call('/ai/tools'))}catch(e){err(e)}}

async function loadAIRegistry(){try{show('aiRegistryResult',await call('/ai/models'))}catch(e){err(e)}}
async function loadAIRuntimeMetrics(){try{show('aiRegistryResult',await call('/ai/metrics/runtime?window_hours=24'))}catch(e){err(e)}}
async function registerAIModel(){try{show('aiModelActionResult',await call('/ai/models',JSON.parse(document.getElementById('aiModelRegistration').value)));await loadAIRegistry()}catch(e){err(e)}}
async function evaluateAIModel(){try{const id=encodeURIComponent(document.getElementById('aiModelId').value.trim());if(!id)throw Error('Enter a registered model ID');show('aiModelActionResult',await call('/ai/models/'+id+'/evaluate',JSON.parse(document.getElementById('aiModelEvaluation').value)))}catch(e){err(e)}}
async function loadAIModelEvaluations(){try{const id=encodeURIComponent(document.getElementById('aiModelId').value.trim());if(!id)throw Error('Enter a registered model ID');show('aiModelActionResult',await call('/ai/models/'+id+'/evaluations?limit=50'))}catch(e){err(e)}}
async function transitionAIModel(){try{const id=encodeURIComponent(document.getElementById('aiModelId').value.trim());if(!id)throw Error('Enter a registered model ID');show('aiModelActionResult',await call('/ai/models/'+id+'/lifecycle',JSON.parse(document.getElementById('aiModelLifecycle').value)))}catch(e){err(e)}}
async function loadAIModelHealth(){try{const id=encodeURIComponent(document.getElementById('aiModelId').value.trim());if(!id)throw Error('Enter a registered model ID');show('aiModelActionResult',await call('/ai/models/'+id+'/health'))}catch(e){err(e)}}

async function createPlatformMemory(){try{show('platformMemoryResult',await call('/platform/memory',JSON.parse(document.getElementById('platformMemoryInput').value)))}catch(e){err(e)}}
async function loadPlatformMemories(){try{show('platformMemoryResult',await call('/platform/memory?limit=100'))}catch(e){err(e)}}
async function recallPlatformMemory(){try{const q=encodeURIComponent(document.getElementById('platformMemoryQuery').value.trim());if(!q)throw Error('Enter a memory query');show('platformMemoryResult',await call('/platform/memory/recall?q='+q))}catch(e){err(e)}}
async function createEvolutionCandidate(){try{show('evolutionResult',await call('/platform/evolution/candidates',JSON.parse(document.getElementById('evolutionCandidateInput').value)));await loadEvolutionCandidates()}catch(e){err(e)}}
async function loadEvolutionCandidates(){try{show('evolutionResult',await call('/platform/evolution/candidates?limit=200'))}catch(e){err(e)}}
async function transitionEvolutionCandidate(){try{const id=encodeURIComponent(document.getElementById('evolutionCandidateId').value.trim());if(!id)throw Error('Enter a candidate ID');show('evolutionResult',await call('/platform/evolution/candidates/'+id+'/transition',JSON.parse(document.getElementById('evolutionTransitionInput').value)));await loadEvolutionCandidates()}catch(e){err(e)}}
async function loadFutureRoadmap(){try{show('futureTechnologyResult',await call('/future/roadmap'))}catch(e){err(e)}}
async function loadFutureTechnologies(){try{show('futureTechnologyResult',await call('/future/technologies?limit=200'))}catch(e){err(e)}}
async function registerFutureTechnology(){try{show('futureTechnologyResult',await call('/future/technologies',JSON.parse(document.getElementById('futureTechnologyInput').value)));await loadFutureTechnologies()}catch(e){err(e)}}
async function transitionFutureTechnology(){try{const id=encodeURIComponent(document.getElementById('futureTechnologyId').value.trim());if(!id)throw Error('Enter a technology ID');show('futureTechnologyResult',await call('/future/technologies/'+id+'/transition',JSON.parse(document.getElementById('futureTechnologyTransition').value)));await loadFutureTechnologies()}catch(e){err(e)}}
async function registerPatentRecord(){try{show('patentResult',await call('/future/patents',JSON.parse(document.getElementById('patentRecordInput').value)));await loadPatentRecords()}catch(e){err(e)}}
async function loadPatentRecords(){try{show('patentResult',await call('/future/patents?limit=200'))}catch(e){err(e)}}
async function assessPatentRecord(){try{const id=encodeURIComponent(document.getElementById('patentRecordId').value.trim());if(!id)throw Error('Enter a patent ID');show('patentResult',await call('/future/patents/'+id+'/assessment'))}catch(e){err(e)}}

async function searchResearchDiscovery(){try{const provider=document.getElementById('researchDiscoveryProvider').value;const q=encodeURIComponent(document.getElementById('researchDiscoveryQuery').value.trim());const limit=Number(document.getElementById('researchDiscoveryLimit').value);if(!q)throw Error('Enter a research topic');if(!Number.isInteger(limit)||limit<1||limit>10)throw Error('Limit must be 1 to 10');show('researchDiscoveryResult',await call('/platform/research/discovery?provider='+provider+'&q='+q+'&limit='+limit))}catch(e){err(e)}}
async function importResearchDiscovery(){try{const provider=document.getElementById('researchDiscoveryProvider').value;const query=document.getElementById('researchDiscoveryQuery').value.trim();const external_id=document.getElementById('researchDiscoveryExternalId').value.trim();if(!query||!external_id)throw Error('Enter the search query and exact DOI/arXiv ID');show('researchDiscoveryImportResult',await call('/platform/research/discovery/import',{provider,query,external_id}));await loadResearchSources()}catch(e){err(e)}}

async function probeAIProvider(){try{const provider=document.getElementById('aiProbeProvider').value;show('aiProbeResult',await call('/ai/providers/probe',{provider}))}catch(e){err(e)}}

async function loadHardwareIntelligence(){try{show('hardwareIntelligenceResult',await call('/hardware-intelligence/discover'))}catch(e){err(e)}}
async function loadHardwareProtocols(){try{show('hardwareIntelligenceResult',await call('/hardware-intelligence/protocols'))}catch(e){err(e)}}
async function loadKnownHardwareProfiles(){try{show('hardwareIntelligenceResult',await call('/hardware-intelligence/devices'))}catch(e){err(e)}}
async function identifyHardwareObservation(){try{const payload={transport:document.getElementById('hiTransport').value,identifiers:JSON.parse(document.getElementById('hiIdentifiers').value),metadata:JSON.parse(document.getElementById('hiMetadata').value),capabilities:JSON.parse(document.getElementById('hiCapabilities').value)};const result=await call('/hardware-intelligence/identify',payload);show('hiIdentifyResult',result);document.getElementById('hiProfileId').value=result.profile_id}catch(e){err(e)}}
async function createHardwareResearchPlan(){try{const id=encodeURIComponent(document.getElementById('hiProfileId').value.trim());if(!id)throw Error('Enter a device profile ID');show('hiResearchResult',await call('/hardware-intelligence/devices/'+id+'/research-plan'))}catch(e){err(e)}}
async function createHardwareDriverProposal(){try{const id=document.getElementById('hiProfileId').value.trim();if(!id)throw Error('Identify a device first');const operations=document.getElementById('hiOperations').value.split(',').map(x=>x.trim()).filter(Boolean);show('hiProposalResult',await call('/hardware-intelligence/driver-proposals',{profile_id:id,protocol:document.getElementById('hiProtocol').value.trim(),operations}))}catch(e){err(e)}}

async function registerHardwareCatalogEntry(){try{const payload={manufacturer:document.getElementById('hiManufacturer').value.trim(),model:document.getElementById('hiModel').value.trim(),category:document.getElementById('hiCategory').value.trim(),source_url:document.getElementById('hiSourceUrl').value.trim(),source_title:document.getElementById('hiSourceTitle').value.trim(),identifiers:JSON.parse(document.getElementById('hiCatalogIdentifiers').value)};const result=await call('/hardware-intelligence/catalog',payload);show('hiCatalogResult',result);document.getElementById('hiProfileId').value=result.profile_id}catch(e){err(e)}}

async function analyzeHardwareWithAI(){try{const id=document.getElementById('hiProfileId').value.trim();if(!id)throw Error('Identify a device first');show('hiAIResult',await call('/hardware-intelligence/ai-analyze',{profile_id:id,provider:document.getElementById('hiAIProvider').value}))}catch(e){err(e)}}

async function verifyHardwareProfile(){try{const id=encodeURIComponent(document.getElementById('hiProfileId').value.trim());const evidence_note=document.getElementById('hiVerifyNote').value.trim();if(!id||!evidence_note)throw Error('Enter a profile ID and verification evidence');show('hiVerifyResult',await call('/hardware-intelligence/devices/'+id+'/verify',{evidence_note}))}catch(e){err(e)}}
