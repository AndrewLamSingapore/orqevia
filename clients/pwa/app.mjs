import {mountFeedback,feedbackModel,InterfaceAPI,ClientError,errorMessage,sha256,taskID,resultText,terminal,safeID,retryable,continuationAction,submissionPayload,currentSteps,taskRevision,resultPresentation,artifactLabel,spokenText,sessionActive,authoritativeMetadataText,planPresentation} from './core.mjs';
import {TaskStore} from './storage.mjs';
import {t} from './i18n.mjs';
import {Voice} from './voice.mjs';
const $=id=>document.getElementById(id), api=new InterfaceAPI(), store=new TaskStore();
const taskFeedback=mountFeedback($('task-feedback'),{progress:$('progress-track'),result:$('task-result')});
let sessionEpoch=0, sessionRequest=0, accessState="restoring";
let session=null, currentTask=null, attachments=[], monitor=null, busy=false, currentResult='', resultMemory=null, installPrompt=null, voiceBase='', composerAction={kind:'new'};
const show=(id,visible)=>$(id).classList.toggle('hidden',!visible);
function openDialog(id){const dialog=$(id);try{if(typeof dialog.showModal==='function'){if(!dialog.open)dialog.showModal();return;}}catch{}dialog.setAttribute('open','');dialog.classList.add('dialog-fallback');}
function closeDialog(id){const dialog=$(id);try{if(typeof dialog.close==='function'&&dialog.open){dialog.close();return;}}catch{}dialog.removeAttribute('open');dialog.classList.remove('dialog-fallback');}
function message(text,error=false){$('message').textContent=text;$('message').classList.toggle('error',error);show('message',Boolean(text));}
function renderControls(){const ready=sessionActive(session)&&navigator.onLine,status=!navigator.onLine?t('offline'):ready?t('connected'):t('notConnected');for(const id of ['submit-button','attach-button'])$(id).disabled=!ready||busy;$('attach-button').disabled=!ready||busy||composerAction.kind==='continue';$('followup-button').disabled=!ready||busy||!currentTask||!terminal(currentTask.state)||!Number.isSafeInteger(currentTask.revision);$('new-objective-button').disabled=busy;$('cancel-task').disabled=!ready||!currentTask||terminal(currentTask.state);$('read-result').disabled=!currentResult||!currentTask||!terminal(currentTask.state);$('audio-output-test').disabled=!ready||busy;$('connection-label').textContent=status;$('mobile-connection-label').textContent=status;$('connection-dot').classList.toggle('offline',!ready);show('offline-banner',!navigator.onLine);show('enrollment',navigator.onLine&&accessState==='untrusted');document.documentElement.dataset.accessState=accessState;const recovery=$('access-recovery');if(recovery){recovery.classList.toggle('hidden',!['restoring','unavailable'].includes(accessState));$('access-recovery-message').textContent=accessState==='restoring'?'Restoring your trusted workspace…':'Connection unavailable. Your device trust has not been removed. Retry when online.';}}
function controls(){renderControls();document.documentElement.dataset.orqeviaUpdateBusy=String(busy);if(!busy)window.dispatchEvent(new CustomEvent('orqevia-shell-update-safe'));}
function context(){return {clientId:session?.clientId,epoch:sessionEpoch};}
function current(context){return Boolean(sessionActive(session)&&context.clientId===session.clientId&&context.epoch===sessionEpoch);}
function requireCurrent(context){if(!current(context))throw new DOMException('Session changed','AbortError');}
function clearPrivateView(){monitor?.abort();$('session-detail').textContent='Not connected.';$('objective').value='';voiceBase='';composerAction={kind:'new'};currentTask=null;currentResult='';resultMemory=null;attachments=[];$('file-input').value='';taskFeedback.update({state:'idle'});$('task-result').textContent='';$('previous-result-text').textContent='';$('execution-metadata').textContent='';$('artifact-list').replaceChildren();$('history-list').replaceChildren();$('agent-list').replaceChildren();renderAttachments();show('active-section',false);show('artifact-section',false);}
function announceSession(){window.dispatchEvent(new CustomEvent('orqevia-session',{detail:session?.authenticated?{clientId:session.clientId,interfaceClientId:session.interfaceClientId||session.clientId,role:session.role,generation:sessionEpoch}:null}));}
function setSession(value){const before=session?.clientId,changed=before!==value?.clientId||session?.role!==value?.role||session?.ownerAccountId!==value?.ownerAccountId;session=value;if(changed){if(before){location.hash='';$('command-objective').value='';}sessionEpoch++;clearPrivateView();}announceSession();}
window.addEventListener('orqevia-dashboard-ready',announceSession);
function setComposerMode(action){composerAction=action;const follow=action.kind==='continue';$('compose-title').textContent=follow?t('followUp'):t('newObjective');$('submit-button').textContent=follow?t('sendFollowUp'):t('sendObjective');$('composer-mode').textContent=follow?`Continuing task ${action.targetTaskId}. Earlier results remain available. Files cannot be attached to a follow-up yet.`:'';show('composer-mode',follow);show('new-objective-button',follow);controls();}
async function switchComposer(action,{preserveDraft=false}={}){const owner=context();if(session){const saved=await store.load(owner.clientId);requireCurrent(owner);if(saved.pending&&!saved.pending.taskId)throw new ClientError('pending');}if(preserveDraft&&($('objective').value.trim()||attachments.length||$('file-input').files?.length)){message('Finish your existing mission draft before reviewing another. Your new draft remains on the Command Center.',true);return false;}voice.stop({announce:false});attachments=[];renderAttachments();$('objective').value='';setComposerMode(action);$('compose').scrollIntoView({behavior:'smooth',block:'start'});$('objective').focus();return true;}
async function action(operation){if(busy)return;const epoch=sessionEpoch;busy=true;controls();try{await operation();}catch(error){if(epoch===sessionEpoch){message(errorMessage(error),true);if(error.status===401)await revalidateSession().catch(()=>{});}}finally{busy=false;controls();}}
function element(tag,text,className){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(className)node.className=className;return node;}
async function renderHistory(owner=context()){if(!current(owner))return;let state;try{state=await store.load(owner.clientId);}catch(error){if(!current(owner))return;throw error;}if(!current(owner))return;const list=$('history-list');list.replaceChildren();if(!state.history.length){list.append(element('p','Your recent task references will appear here. Results stay with ORQEVIA.','empty-state'));return;}for(const item of state.history){const button=element('button',undefined,'history-item');button.type='button';button.dataset.taskId=item.id;button.setAttribute('aria-label',`Open completed task ${item.id}`);button.append(element('span','↗','history-symbol'));const body=element('span');body.append(element('strong',item.id),element('small',`${item.state} · Last viewed ${new Date(item.updatedAt).toLocaleString()}`));button.append(body,element('span','→','arrow'));button.addEventListener('click',()=>void openTask(item.id,{reveal:true}));list.append(button);}}
async function revalidateSession(){const request=++sessionRequest,prior=context(),priorTask=currentTask&&taskID(currentTask);controls();try{const value=await api.session();if(request!==sessionRequest)return null;if(value.protocol!=='orqevia.interface.v1'||(value.authenticated&&(!safeID(value.clientId)||!['OWNER','MEMBER'].includes(value.role))))throw new ClientError('protocol');accessState=value.authenticated?'trusted':'untrusted';setSession(value.authenticated?{...value,verifiedAt:Date.now()/1000}:null);controls();if(priorTask&&session?.clientId===prior.clientId&&sessionEpoch!==prior.epoch)void openTask(priorTask);$('session-detail').textContent=session?`Device ${session.clientId} · Session ends ${new Date(session.expiresAt*1000).toLocaleString()}`:'Not connected.';return session;}catch(error){if(request!==sessionRequest)return null;accessState='unavailable';controls();throw error;}}
async function connectSession(){const prior=context(),connected=await revalidateSession();if(connected){const owner=context();let saved;try{saved=await store.load(owner.clientId);}catch(error){if(!current(owner))return;throw error;}if(!current(owner))return;if(prior.clientId!==owner.clientId||prior.epoch!==owner.epoch)attachments=(saved.pending?.uploads||[]).map(id=>({artifactId:id,name:'Saved attachment'}));if(saved.pending&&!saved.pending.taskId&&saved.pending.action?.kind==='continue')setComposerMode(saved.pending.action);renderAttachments();await renderHistory(owner);if(!current(owner))return;const fromHash=decodeURIComponent(location.hash.slice(1));const id=saved.pending?.action?.kind==='continue'&&!saved.pending.taskId?saved.pending.action.targetTaskId:safeID(fromHash)?fromHash:saved.pending?.taskId||saved.history[0]?.id;if(id)void openTask(id);}}
function renderAttachments(){const list=$('attachment-list');list.replaceChildren();for(const item of attachments){const chip=element('button',`${item.name} ×`,'attachment');chip.type='button';chip.title='Remove attachment';chip.addEventListener('click',()=>{attachments=attachments.filter(row=>row!==item);renderAttachments();});list.append(chip);}}
async function renderTask(task,owner=context()){
  if(!current(owner))return;
  const id=taskID(task),revision=taskRevision(task);
  if(currentTask&&taskID(currentTask)!==id)resultMemory=null;
  const presentation=resultPresentation(task,resultMemory);
  currentTask=task;currentResult=presentation.current;
  if(currentResult)resultMemory={taskId:id,revision,text:currentResult};
  show('active-section',true);$('task-id').textContent=id;
  const executionMetadata=authoritativeMetadataText(task);$('execution-metadata').textContent=executionMetadata;show('execution-metadata',Boolean(executionMetadata));
  $('task-state').textContent=`${task.internal_state||task.state} · revision ${revision}`;
  const finished=terminal(task.state),displayState=task.internal_state||task.state,success=displayState==='COMPLETED';
  const outcome=displayState==='FAILED'?'Mission failed':displayState==='CANCELLED'?'Mission cancelled':displayState==='COMPLETED_WITH_FAILURES'?'Mission completed with failures':success?(currentResult?'Your result':'Turn finished without a text result'):'Working on your objective';
  $('active-title').textContent=outcome;
  $('active-section').querySelector('.eyebrow').textContent=finished?'RETURNED BY ORQEVIA':'LIVE WORK';
  renderTaskFeedback(task);
  $('previous-result-label').textContent=presentation.previous?.label||'Previous result';
  $('previous-result-text').textContent=presentation.previous?.text||'';
  show('previous-result',Boolean(presentation.previous));
  const agents=$('agent-list');agents.replaceChildren();
  for(const step of currentSteps(task)){
    const state=step.job?.status||step.state||step.dispatch?.state||'Working';
    agents.append(element('span',`ORQEVIA · ${String(state).slice(0,60)}`,'agent'));
  }
  const plan=$('mission-plan');plan.replaceChildren();
  const planRows=planPresentation(currentSteps(task));
  for(const row of planRows){
    const text=row.reason?`${row.capability} · ${row.state} · ${row.reason}`:`${row.capability} · ${row.state}`;
    const item=element('span',text.slice(0,140),'plan-step');
    if(row.failed)item.classList.add('plan-failed');
    plan.append(item);
  }
  show('mission-plan-section',planRows.length>0);
  if(terminal(task.state)&&!currentResult)message(task.state==='COMPLETED'?'This turn completed without a text result. Review its files below.':'This turn did not finish successfully. Review its available files.',task.state!=='COMPLETED');
  window.dispatchEvent(new CustomEvent('orqevia-task',{detail:{clientId:owner.clientId,generation:owner.epoch,id,revision,state:task.state,agents:currentSteps(task).map(step=>step.job?.agent).filter(Boolean),updated:task.updatedAt||task.updated_at||task.executionMetadata?.completed_at||task.execution_metadata?.completed_at||null}}));
  await store.remember(owner.clientId,id,task.state);if(!current(owner))return;await renderHistory(owner);controls();
}
function renderTaskFeedback(task){
  const state=feedbackModel({state:task.internal_state||task.state}).state;
  taskFeedback.update({state,locale:document.documentElement.lang,result:currentResult,
    failure:state==='failed'?'This mission failed. Review the recorded output and available files.':state==='partial'?'Some work failed. Review the recorded steps and available files.':'',
    recovery:state==='failed'||state==='partial'?'Refresh to check the latest record, or follow up on this task.':''});
}
function showTaskObservationUnavailable(reason){
  if(!currentTask)return;
  taskFeedback.update({state:navigator.onLine?'unknown':'offline',locale:document.documentElement.lang,result:currentResult,
    detail:`Last recorded task state: ${feedbackModel({state:currentTask.internal_state||currentTask.state}).label}.`,
    recovery:reason+' Use Refresh to retrieve the latest record. No task was resubmitted.'});
}
async function renderArtifacts(id,signal,owner=context()){const items=await api.artifacts(id,signal);if(signal?.aborted||!current(owner))return;const list=$('artifact-list');list.replaceChildren();show('artifact-section',items.length>0);for(const item of items){const row=element('div',undefined,'artifact'),info=element('div');info.append(element('strong',artifactLabel(item)),element('small',`${Number(item.bytes).toLocaleString()} bytes · SHA-256 checked before download`));const button=element('button','Verify & save','secondary');button.type='button';button.addEventListener('click',()=>action(async()=>{requireCurrent(owner);const file=await api.artifact(item);requireCurrent(owner);const ext={json:'json',markdown:'md',csv:'csv',python:'py',patch:'patch'}[item.type]||'bin';const url=URL.createObjectURL(new Blob([file.bytes],{type:'application/octet-stream'}));const anchor=element('a');anchor.href=url;anchor.download=`orqevia-${file.id}.${ext}`;document.body.append(anchor);anchor.click();anchor.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);message(`Verified SHA-256: ${file.hash}. Download ready.`);}));row.append(info,button);list.append(row);}}
function revealActiveTask(){const section=$('active-section');section.scrollIntoView({behavior:'smooth',block:'start'});section.focus({preventScroll:true});}
async function openTask(id,{reveal=false,updateRoute=true}={}){if(!safeID(id)||!session?.authenticated)return;const owner=context();monitor?.abort();const controller=new AbortController();monitor=controller;if(updateRoute&&decodeURIComponent(location.hash.slice(1))!==id)history.pushState({taskId:id},'',`#${encodeURIComponent(id)}`);if(reveal){message('Opening the selected task…');if(currentTask&&taskID(currentTask)===id)revealActiveTask();}if(!currentTask||taskID(currentTask)!==id){show('artifact-section',false);currentResult='';}let cursor=null, failures=0;
  while(current(owner)&&!controller.signal.aborted&&!document.hidden&&navigator.onLine){try{const events=await api.events(id,cursor,controller.signal);cursor=events.at(-1)?.id||cursor;const task=await api.status(id,controller.signal);if(controller.signal.aborted||!current(owner))return;await renderTask(task,owner);if(!current(owner))return;if(currentResult)message('');if(reveal)revealActiveTask();if(terminal(task.state)){await renderArtifacts(id,controller.signal,owner);return;}failures=0;await wait(500,controller.signal);}catch(error){if(controller.signal.aborted||!current(owner))return;if([401,403].includes(error.status)){controls();const recovered=await revalidateSession().catch(()=>null);if(recovered&&current(owner)){message('Session refreshed. Recovering authoritative task state…');failures=0;continue;}message('Your session expired or access was denied. Your enrollment and submitted task were not changed.',true);return;}failures++;if(!retryable(error)||failures>=5){showTaskObservationUnavailable(errorMessage(error));message(errorMessage(error),true);return;}showTaskObservationUnavailable('Connection interrupted. Reconnecting.');message(`Connection interrupted. Reconnecting (${failures}/5)…`);await wait(Math.min(1000*2**failures,16000),controller.signal).catch(()=>{});}}
}
function wait(ms,signal){return new Promise((resolve,reject)=>{if(signal.aborted){reject(new DOMException('Paused','AbortError'));return;}const timer=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve();},ms);function abort(){clearTimeout(timer);reject(new DOMException('Paused','AbortError'));}signal.addEventListener('abort',abort,{once:true});});}
$('enrollment-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const code=$('enrollment-code').value;$('enrollment-code').value='';await api.enroll(code);message('Connected. Your workspace is ready.');await connectSession();});});
$('objective-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{if(!session?.authenticated)throw new ClientError('http',401);const owner=context();const objective=$('objective').value.trim();if(!objective||objective.length>20000)throw new ClientError('input');const uploads=attachments.map(item=>item.artifactId);const requestedAction={...composerAction};const digest=await sha256(new TextEncoder().encode(JSON.stringify(submissionPayload(objective,uploads,requestedAction))));requireCurrent(owner);const state=await store.prepare(owner.clientId,digest,uploads,requestedAction);requireCurrent(owner);message(requestedAction.kind==='continue'?'Sending your follow-up on the same task…':'Sending your objective…');const task=requestedAction.kind==='continue'?await api.continueTask(state.pending.action,objective,state.pending.key):await api.submit(objective,state.pending.key,uploads);await store.ack(owner.clientId,state.pending.key,task);requireCurrent(owner);message(requestedAction.kind==='continue'?'Follow-up received on the same task. Earlier results remain available.':'Objective received. ORQEVIA is taking it from here.');if(requestedAction.kind==='continue')setComposerMode({kind:'continue',targetTaskId:taskID(task),expectedRevision:task.revision});await renderTask(task,owner);requireCurrent(owner);openTask(taskID(task));$('active-section').scrollIntoView({behavior:'smooth',block:'start'});});});
$('attach-button').addEventListener('click',()=>$('file-input').click());$('file-input').addEventListener('change',()=>action(async()=>{const file=$('file-input').files[0];if(!file)return;if(attachments.length>=4)throw new ClientError('input');const owner=context();requireCurrent(owner);message('Uploading and verifying your file…');const value=await api.upload(file);requireCurrent(owner);attachments.push({...value,name:file.name});$('file-input').value='';renderAttachments();message('File verified and attached. Its text will accompany your objective.');}));
$('followup-button').addEventListener('click',()=>action(()=>switchComposer(continuationAction(currentTask))));$('new-objective-button').addEventListener('click',()=>action(()=>switchComposer({kind:'new'})));
$('reconnect').addEventListener('click',()=>{if(currentTask)openTask(taskID(currentTask));});$('cancel-task').addEventListener('click',()=>action(async()=>{const owner=context(),id=taskID(currentTask);requireCurrent(owner);await api.cancel(id);requireCurrent(owner);message('Cancellation requested. Waiting for ORQEVIA to confirm the final state.');openTask(id);}));$('copy-task').addEventListener('click',()=>action(async()=>{const owner=context();requireCurrent(owner);await navigator.clipboard.writeText(taskID(currentTask));requireCurrent(owner);message('Task ID copied.');}));
$('account-button').addEventListener('click',()=>openDialog('account-dialog'));$('close-account').addEventListener('click',()=>closeDialog('account-dialog'));$('logout-button').addEventListener('click',()=>action(async()=>{const clientId=session?.clientId;++sessionRequest;setSession(null);voice.stop();await api.logout();accessState='untrusted';if(clientId)await store.clear(clientId);setComposerMode({kind:'new'});$('objective').value='';taskFeedback.update({state:'idle'});$('task-result').textContent='';$('previous-result-text').textContent='';$('artifact-list').replaceChildren();$('history-list').replaceChildren();renderAttachments();location.hash='';show('active-section',false);closeDialog('account-dialog');message('Signed out. This device’s task references were cleared.');}));
$('mobile-account-button').addEventListener('click',()=>openDialog('account-dialog'));
$('verify-owner-button').addEventListener('click',async()=>{if(busy)return;const owner=context();if(!owner){message('This device is not connected to ORQEVIA yet. Complete device pairing with a pairing code, then verify again.',true);closeDialog('account-dialog');return;}busy=true;controls();try{requireCurrent(owner);await api.ownerAuthorityCheck();requireCurrent(owner);message('Owner authority verified by ORQEVIA.');}catch(error){if(!current(owner))return;if(error.status===403)message('Owner authority denied. This device remains Member.',true);else{message(errorMessage(error),true);if(error.status===401){setSession(null);}}}finally{busy=false;controls();closeDialog('account-dialog');}});
for(const button of document.querySelectorAll('[data-example]'))button.addEventListener('click',()=>{
  const objective=$('objective');
  if(busy||composerAction.kind==='continue'||objective.value.trim()||attachments.length){
    message('Your existing draft is preserved. Use a starting point only for an empty new objective.',true);
    objective.focus();return;
  }
  objective.value=button.dataset.example;objective.focus();
});
$('resume-button').addEventListener('click',()=>$('resume-dialog').showModal());$('resume-close').addEventListener('click',()=>$('resume-dialog').close());$('resume-form').addEventListener('submit',event=>{event.preventDefault();const id=$('resume-id').value.trim();if(!safeID(id)){message('Check the task ID.',true);return;}$('resume-dialog').close();void openTask(id,{reveal:true});});
const voice=new Voice({onText:text=>{$('objective').value=(voiceBase?voiceBase+'\n':'')+text;},onState:(text,state)=>{message(text,state==='error');$('audio-status').textContent=text;show('audio-status',Boolean(text));$('record-button').classList.toggle('recording',state==='recording');show('stop-audio',Boolean(state));}});
$('record-button').addEventListener('click',()=>{if(!voice.available){message('Dictation is unavailable in this browser. You can still type and read results.');return;}$('voice-dialog').showModal();});$('voice-decline').addEventListener('click',()=>$('voice-dialog').close());$('voice-accept').addEventListener('click',()=>{$('voice-dialog').close();voiceBase=$('objective').value.trim();voice.start();});$('stop-audio').addEventListener('click',()=>voice.stop());$('read-result').addEventListener('click',()=>voice.speak(spokenText(currentTask)));$('audio-output-test').addEventListener('click',()=>voice.testOutput());
document.addEventListener('visibilitychange',()=>{if(document.hidden){monitor?.abort();voice.stop({announce:false});}else connectSession().then(()=>{if(session&&currentTask)openTask(taskID(currentTask));}).catch(error=>message(errorMessage(error),true));});window.addEventListener('offline',()=>{monitor?.abort();voice.stop({announce:false});showTaskObservationUnavailable('You are offline.');controls();});window.addEventListener('online',()=>{controls();connectSession().then(()=>{if(session&&currentTask)openTask(taskID(currentTask));}).catch(error=>message(errorMessage(error),true));});window.addEventListener('orqevia-lang-change',()=>{renderControls();if(currentTask&&navigator.onLine)renderTaskFeedback(currentTask);if(composerAction)setComposerMode(composerAction);});
window.addEventListener('popstate',()=>{const id=decodeURIComponent(location.hash.slice(1));if(session?.authenticated&&safeID(id))void openTask(id,{reveal:true,updateRoute:false});});
window.addEventListener('beforeinstallprompt',event=>{event.preventDefault();installPrompt=event;show('install-button',true);$('install-help').textContent='Keep your workspace one tap away.';});$('install-button').addEventListener('click',async()=>{if(installPrompt){await installPrompt.prompt();installPrompt=null;show('install-button',false);}});if(matchMedia('(display-mode: standalone)').matches||navigator.standalone)show('install-card',false);
document.documentElement.dataset.orqeviaReady='1';
setInterval(()=>{if(!document.hidden&&navigator.onLine&&!busy)revalidateSession().catch(error=>{controls();message(errorMessage(error),true);});},60000);
$('retry-access').addEventListener('click',()=>{accessState='restoring';controls();connectSession().catch(error=>message(errorMessage(error),true));});
controls();connectSession().catch(error=>{controls();message(errorMessage(error),true);});



window.addEventListener('orqevia-objective-draft',event=>{
  const {text,onAccepted}=event.detail||{};
  if(typeof text!=='string'||!text.trim()||text.length>20000)return;
  if(busy){message('An operation is in progress. Your new draft remains on the Command Center.',true);return;}
  void action(async()=>{
    if(!await switchComposer({kind:'new'},{preserveDraft:true}))return;
    $('objective').value=text;
    if(typeof onAccepted==='function')onAccepted();
    window.dispatchEvent(new CustomEvent('orqevia-open-view',{detail:{name:'objective'}}));
  });
});

$('command-objective').addEventListener('input',()=>{if(!$('command-objective').value.trim())window.dispatchEvent(new CustomEvent('orqevia-shell-update-safe'));});
window.addEventListener('orqevia-before-shell-update',event=>{
  if(busy||attachments.length||$('file-input').files?.length||$('objective').value.trim()||$('command-objective').value.trim())event.preventDefault();
});
window.addEventListener('orqevia-open-owned-task',event=>{
  const id=event.detail?.id;if(!safeID(id)||!sessionActive(session))return;
  window.dispatchEvent(new CustomEvent('orqevia-open-view',{detail:{name:'evidence'}}));
  void openTask(id,{reveal:true}).catch(error=>message(errorMessage(error),true));
});
