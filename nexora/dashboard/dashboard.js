const api='/api/v1';
async function call(path,body){const token=document.getElementById('apiToken')?.value?.trim();const headers={'Content-Type':'application/json'};if(token)headers.Authorization='Bearer '+token;const r=await fetch(api+path,{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined});const d=await r.json();if(!r.ok)throw Error(d.detail||r.statusText);return d}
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
document.querySelectorAll('[data-action]').forEach(button=>button.addEventListener('click',()=>{const action=button.dataset.action;if(typeof window[action]==='function')window[action]()}));
loadStatus();loadDomains();
