// Authorized projections only. No credentials, prompts or result bodies are cached.
const $=id=>document.getElementById(id);
const make=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)copyText(node,text);if(cls)node.className=cls;return node;};
let session=null,epoch=0,pending=null,active=new URL(location.href).searchParams.get('view')||'home';
const ownViews=new Set(['intelligence','settings']);
let modelChinese=false;
const COPY=Object.freeze({
  "MODELS & MEMORY": "模型与记忆",
  "Intelligence, with context.": "有上下文的智能",
  "Inspect configured models, available capabilities and persistent memory.": "查看已配置的模型、可用能力与持久化记忆。",
  "Refresh observations": "刷新观察记录",
  "Restore your trusted connection.": "恢复可信连接。",
  "Plan a mission": "规划任务",
  "Prepare a focused plan, then use it in a mission. The plan itself does not execute tools.": "准备明确的计划，再将其用于任务。计划本身不会执行工具。",
  "What outcome do you need?": "您需要什么结果？",
  "Describe a bounded objective": "描述范围明确的目标",
  "Prepare plan": "准备计划",
  "CONSEQUENTIAL ACTIONS": "有重大影响的操作",
  "Action permissions": "操作授权",
  "Review the existing approval queue. GOD’S EYE remains a separate read-only observatory.": "检查现有审批队列。GOD’S EYE 仍是独立的只读观察平台。",
  "Refresh action records": "刷新操作记录",
  "Memory & continuity": "记忆与连续性",
  "Open knowledge": "打开知识库",
  "Agent capabilities": "智能体能力",
  "Registration is distinct from activity. Queue observations show recorded execution state and its timestamp, rather than an invented heartbeat.": "注册不等于活跃。队列观察仅展示已记录的执行状态与时间，而非虚构的心跳。",
  "Read-only observation of the existing server store.": "对现有服务端存储的只读观察。",
  "No recorded queue activity.": "没有已记录的队列活动。",
  "Restore your trusted connection to load this private view.": "请恢复可信连接以加载此私有界面。",
  "The bound owner account is required for this view.": "此界面仅限已绑定的所有者账号。",
  "Offline. Reconnect and refresh to obtain a current observation.": "当前离线。重新连接并刷新以获取最新观察记录。",
  "Loading an authorized service observation…": "正在加载获授权的服务观察记录…",
  "The service timed out. Refresh to retry.": "服务超时，请刷新重试。",
  "Consequential action records": "重大操作记录",
  "Review a pending action and record a decision. The originating executor must re-evaluate its original action; recording a decision does not execute it.": "审查待处理操作并记录决定。原执行方必须重新评估原操作；记录决定并不执行操作。",
  "No pending consequential actions were returned.": "未返回待审批的重大操作。",
  "Record the reason for your decision": "记录您的决定理由",
  "Approve action": "批准操作",
  "Reject action": "拒绝操作",
  "A decision note is required.": "必须填写决定理由。",
  "Action records loaded. No action was executed.": "操作记录已加载；未执行任何操作。",
  "Preparing a bounded plan from available agent capabilities…": "正在根据可用智能体能力准备范围明确的计划…",
  "Use as objective": "用作任务目标",
  "Offline. Private observations were cleared. Reconnect to refresh.": "当前离线，私有观察记录已清除。重新连接后刷新。",
  "Your session has expired. Restore your connection.": "会话已过期，请恢复连接。",
  "This view requires the bound owner account.": "此界面仅限已绑定的所有者账号。",
  "Request limit reached. Wait a moment before retrying.": "已达到请求限制，请稍后重试。",
  "The service returned an unsupported contract.": "服务返回了不受支持的协议。",
  "task state": "任务状态",
  "session continuity": "会话连续性",
  "semantic retrieval": "语义检索",
  "Query the existing owner-scoped knowledge service; task persistence is not semantic memory.": "查询现有所有者专属知识服务；任务持久化并不等同于语义记忆。"
});
function copyText(node,english){
  if(typeof english==='string'&&Object.hasOwn(COPY,english)){node.dataset.oqCopy=english;node.textContent=modelChinese?COPY[english]:english;}
  else{delete node.dataset.oqCopy;node.textContent=english;}
}
function copyPlaceholder(node,english){node.dataset.oqPlaceholder=english;node.placeholder=modelChinese?COPY[english]:english;}
function refreshLanguage(){
  for(const id of ['osip-view','approval-view'])$(id).lang=modelChinese?'zh-CN':'en';
  document.querySelectorAll('[data-oq-copy]').forEach(node=>{node.textContent=modelChinese?COPY[node.dataset.oqCopy]:node.dataset.oqCopy;});
  document.querySelectorAll('[data-oq-placeholder]').forEach(node=>{node.placeholder=modelChinese?COPY[node.dataset.oqPlaceholder]:node.dataset.oqPlaceholder;});
  document.querySelectorAll('[data-osip-language]').forEach(node=>{node.textContent=modelChinese?'English':'简体中文';node.lang=modelChinese?'en':'zh-CN';node.setAttribute('aria-pressed',String(modelChinese));});
}
for(const selector of ['#osip-view .oq-eyebrow','#osip-title','#osip-view .oq-page-heading p','#osip-refresh','#osip-state','#osip-view .oq-stack > section > h2','#osip-view .oq-stack > section > p:not([id])','#osip-plan-form label','#osip-plan-submit','#approval-view .oq-eyebrow','#approval-title','#approval-view .oq-page-heading p','#approval-refresh','#approval-state']){
  const node=document.querySelector(selector);if(node)copyText(node,node.textContent);
}
copyPlaceholder($('osip-objective'),'Describe a bounded objective');
for(const id of ['osip-language','approval-language'])$(id)?.addEventListener('click',()=>{
  const model=$('osip-content')?.querySelector('[data-model-language]');
  if(model)model.click();else{modelChinese=!modelChinese;refreshLanguage();}
});
refreshLanguage();
function invalidate(){epoch++;pending?.abort();pending=null;for(const id of ['osip-content','approval-content'])$(id)?.replaceChildren();}
function state(id,text,error=false){const node=$(id);if(node){copyText(node,text);node.dataset.state=error?'error':'ready';}}
async function api(path,{body,signal}={}){
  const response=await fetch('/interface/v1/osip/'+path,{method:body===undefined?'GET':'POST',credentials:'same-origin',cache:'no-store',redirect:'error',signal,
    headers:{'Content-Type':'application/json','X-ORQEVIA-PWA':'1'},body:body===undefined?undefined:JSON.stringify(body)});
  if(!response.ok){const error=new Error(response.status===401?'Your session has expired. Restore your connection.':response.status===403?'This view requires the bound owner account.':response.status===429?'Request limit reached. Wait a moment before retrying.':`Service unavailable (${response.status}). Retry when the service is ready.`);error.status=response.status;throw error;}
  const value=await response.json();if(value?.protocol!=='orqevia.osip.v1')throw new Error('The service returned an unsupported contract.');return value;
}
function module(title){const node=make('section',undefined,'oq-module');node.append(make('h2',title));return node;}
function detail(parent,title,value,description){const row=make('div',undefined,'oq-detail'),name=make('strong',title);if(description){const label=make('span',title);name.replaceChildren(label);delete name.dataset.oqCopy;}if(description)name.append(make('small',description));row.append(name,make('span',value,'oq-tag'));parent.append(row);}
function drawPlane(value){
  const root=$('osip-content');root.replaceChildren();const grid=make('div',undefined,'oq-grid');
  const models=module('Model intelligence');
  const language=make('button',modelChinese?'English':'简体中文');language.type='button';language.dataset.modelLanguage='1';language.setAttribute('aria-pressed',String(modelChinese));language.lang=modelChinese?'en':'zh-CN';
  const body=make('div');models.append(language,body);
  function drawModels(){
    const zh=modelChinese,t=(en,cn)=>zh?cn:en;
    models.lang=zh?'zh-CN':'en';models.querySelector('h2').textContent=t('Model intelligence','模型智能与推理政策');
    body.replaceChildren();
    body.append(make('p',t('Configuration and model availability are observations. They do not establish inference quality or certification.','配置与可用性仅为观察记录，并不证明推理质量或认证结果。')));
    const policy=value.models?.inference_policy;
    const mode={STRICT_OFFLINE:t('Strict offline','严格离线'),CHINA_CLOUD:t('Explicit China cloud','中国云端显式授权'),LEGACY_CONFIGURED:t('Legacy configuration','既有配置')};
    const labels={DISABLED:t('Disabled','已禁用'),LOCAL_CONFIGURATION:t('Local configuration','本地配置'),POLICY_BLOCKED:t('Blocked by policy','政策禁止'),EXPLICIT_AUTHORIZATION_REQUIRED:t('Authorization required','须明确授权'),LEGACY_POLICY_NOT_EVALUATED:t('Policy not evaluated','政策未评估')};
    detail(body,t('Current inference profile','当前推理模式'),mode[policy?.profile]||t('Unknown','未知'),t('Read-only observation; no inference or provider probe is performed here.','只读观察；此处不调用模型或探测供应商。'));
    if(policy?.profile==='CHINA_CLOUD')body.append(make('p',t('Each cloud request requires a chosen provider, authorized positive cost ceiling and permission to disclose the data. No automatic provider fallback.','每次云端请求必须明确选择供应商、授权正数费用上限并允许数据披露。不会自动切换供应商。')));
    if(policy?.profile==='STRICT_OFFLINE')body.append(make('p',t('Cloud inference is blocked. This is not proof of machine-wide network isolation.','云端推理已被政策禁止；这不证明整台设备已隔绝网络。')));
    for(const entry of value.models?.entries||[])detail(body,entry.model||entry.id,labels[entry.policy_status]||(entry.enabled?t('Configured; policy unknown','已配置；政策未知'):t('Disabled','已禁用')),`${entry.location||t('unknown locality','位置未知')} · ${entry.tier||t('unclassified tier','级别未知')} · ${entry.qualification_status||t('qualification not supplied','未提供资格记录')}`);
    if(!value.models?.entries?.length)body.append(make('p',t('The configured provider catalog is unavailable.','无法取得已配置的供应商目录。')));
    const runtime=value.models?.runtime;detail(body,t('Local runtime','本地运行环境'),runtime?.status||'UNAVAILABLE',runtime?.ready?t('Required configured models are present.','已观察到必需的配置模型。'):t('One or more required model roles are unavailable.','一个或多个必需模型角色不可用。'));
    language.textContent=zh?'English':'简体中文';language.lang=zh?'en':'zh-CN';language.setAttribute('aria-pressed',String(zh));
  }
  language.addEventListener('click',()=>{modelChinese=!modelChinese;refreshLanguage();drawModels();});
  drawModels();
  const memory=module('Memory & continuity');for(const [key,record] of Object.entries(value.memory||{}))detail(memory,key.replaceAll('_',' '),record.status||'UNAVAILABLE',record.disclosure||'Read-only observation of the existing server store.');
  const memoryLink=make('button','Open knowledge');memoryLink.type='button';memoryLink.addEventListener('click',()=>window.dispatchEvent(new CustomEvent('orqevia-open-view',{detail:{name:'knowledge'}})));memory.append(memoryLink);
  const agents=module('Agent capabilities');agents.append(make('p','Registration is distinct from activity. Queue observations show recorded execution state and its timestamp, rather than an invented heartbeat.'));
  for(const agent of value.agents||[])detail(agents,`${agent.agent_id} · ${agent.name}`,agent.last_observed_state||'NOT OBSERVED',agent.observed_at?`Recorded ${agent.observed_at}`:'No recorded queue activity.');
  grid.append(models,memory,agents);root.append(grid);state('osip-state',`Observed ${value.observed_at}. Correlation ${value.correlation_id}. Quality measurements remain attached to their source evidence.`);
}
async function load(){
  if(!ownViews.has(active))return;const panel=active==='intelligence'?'osip':'approval';
  pending?.abort();const controller=new AbortController();pending=controller;const generation=epoch,view=active;
  $(panel+'-content').replaceChildren();
  if(!session){state(panel+'-state','Restore your trusted connection to load this private view.');return;}
  if(session.role!=='OWNER'){state(panel+'-state','The bound owner account is required for this view.',true);return;}
  if(!navigator.onLine){state(panel+'-state','Offline. Reconnect and refresh to obtain a current observation.');return;}
  state(panel+'-state','Loading an authorized service observation…');
  const timeout=setTimeout(()=>controller.abort(),12000);
  try{const value=await api(view==='intelligence'?'status':'approvals',{signal:controller.signal});if(generation!==epoch||view!==active||controller.signal.aborted)return;if(view==='intelligence')drawPlane(value);else drawApprovals(value,generation);}
  catch(error){if(generation===epoch&&view===active)state(panel+'-state',controller.signal.aborted?'The service timed out. Refresh to retry.':error.message,true);}
  finally{clearTimeout(timeout);if(pending===controller)pending=null;}
}
function drawApprovals(value,generation){
  const root=$('approval-content');root.replaceChildren();const section=module('Consequential action records');
  section.append(make('p','Review a pending action and record a decision. The originating executor must re-evaluate its original action; recording a decision does not execute it.'));
  if(!value.approvals?.length)section.append(make('p','No pending consequential actions were returned.'));
  for(const record of value.approvals||[]){
    const row=make('article',undefined,'oq-approval');row.append(make('h3',record.action_type),make('small',`Status: ${record.status}`),make('small',`Correlation: ${record.correlation_id}`),make('small',`Reference: ${record.idempotency_key}`));
    if(record.review){const details=make('pre',JSON.stringify(record.review,null,2));row.append(details,make('small',`Original action SHA-256: ${record.envelope_sha256}`));}
    if(record.status==='PENDING'&&record.reviewable){
      const note=make('textarea');note.maxLength=1000;copyPlaceholder(note,'Record the reason for your decision');note.setAttribute('aria-label',`Decision note for ${record.idempotency_key}`);row.append(note);const actions=make('div',undefined,'oq-approval-actions');
      for(const [decision,label] of [['approve','Approve action'],['reject','Reject action']]){const button=make('button',label);button.type='button';button.addEventListener('click',async()=>{
        if(!note.value.trim()){note.focus();state('approval-state','A decision note is required.',true);return;}
        actions.querySelectorAll('button').forEach(b=>b.disabled=true);
        try{const result=await api('approvals/'+encodeURIComponent(record.idempotency_key),{body:{decision,note:note.value.trim(),envelope_sha256:record.envelope_sha256},signal:AbortSignal.timeout(12000)});if(generation!==epoch||active!=='settings')return;await load();state('approval-state',`${result.status}. ${result.disclosure}`);}
        catch(error){if(generation===epoch)state('approval-state',error.message,true);}
        finally{actions.querySelectorAll('button').forEach(b=>b.disabled=false);}
      });actions.append(button);}row.append(actions);
    }section.append(row);
  }root.append(section);state('approval-state','Action records loaded. No action was executed.');
}
function showView(name){active=name;pending?.abort();$('osip-view')?.classList.toggle('hidden',name!=='intelligence');$('approval-view')?.classList.toggle('hidden',name!=='settings');if(ownViews.has(name))void load();}
for(const id of ['osip-refresh','approval-refresh'])$(id)?.addEventListener('click',()=>void load());
$('osip-plan-form')?.addEventListener('submit',async event=>{
  event.preventDefault();const objective=$('osip-objective').value.trim();if(!objective||!session)return;const generation=epoch,button=$('osip-plan-submit');button.disabled=true;$('osip-plan-result').replaceChildren();state('osip-plan-state','Preparing a bounded plan from available agent capabilities…');
  try{const value=await api('plans',{body:{objective},signal:AbortSignal.timeout(12000)});if(generation!==epoch)return;const result=$('osip-plan-result'),list=make('ol');for(const step of value.steps||[])list.append(make('li',step.purpose+(step.capabilities?.length?' Capabilities: '+step.capabilities.join(', '):'')));result.append(list,make('p',value.disclosure));const use=make('button','Use as objective','oq-primary');use.type='button';use.addEventListener('click',()=>window.dispatchEvent(new CustomEvent('orqevia-objective-draft',{detail:{text:objective}})));result.append(use);state('osip-plan-state',`Plan prepared. No model invocation or execution was performed. Correlation ${value.correlation_id}.`);}
  catch(error){if(generation===epoch)state('osip-plan-state',error.message,true);}
  finally{button.disabled=false;}
});
const more=$('mobile-more-dialog');$('mobile-more-open')?.addEventListener('click',()=>more.showModal());$('mobile-more-close')?.addEventListener('click',()=>more.close());more?.querySelectorAll('[data-view]').forEach(button=>button.addEventListener('click',()=>more.close()));
window.addEventListener('orqevia-view',event=>showView(event.detail.name));
window.addEventListener('orqevia-session',event=>{
  const next=event.detail;if(next?.clientId!==session?.clientId||next?.role!==session?.role||next?.generation!==session?.generation){invalidate();$('osip-plan-result')?.replaceChildren();if($('osip-objective'))$('osip-objective').value='';}
  session=next;void load();
});
window.addEventListener('offline',()=>{invalidate();if(ownViews.has(active))state(active==='intelligence'?'osip-state':'approval-state','Offline. Private observations were cleared. Reconnect to refresh.');});
window.addEventListener('online',()=>void load());
document.addEventListener('visibilitychange',()=>{if(document.hidden)pending?.abort();else void load();});
setInterval(()=>{if(!document.hidden&&ownViews.has(active))void load();},60000);
showView(active);window.dispatchEvent(new CustomEvent('orqevia-dashboard-ready'));
