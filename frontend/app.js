import {safeURL,kst,localKST,slotISO,wbsCSV,documentMarkdown,readableError} from './helpers.mjs';
import {chatParagraphs,conversationStage,suggestedKeywords,clarificationKinds,conversationTimeline} from './conversation.mjs';
import {workflowSteps,workflowState,resolveView} from './workflow.mjs';
import {createNoticeController} from './notifications.mjs';
import {icon} from './icons.mjs';
import {mountRangeCalendar,rangeLabel} from './calendar.mjs';
import {readStored,writeStored,restoreScreen,synchronizeDatasetRevision} from './ui-state.mjs';

const $ = selector => document.querySelector(selector);
const state = {projects:[],project:null,workspace:null,draft:null,busy:false,revision:0,pending:null,currentPlan:null,planRows:[],lastRun:null,lastQuestion:'',logsOffset:0,logsHasNext:false,taskCounter:0};
let tabStorage;try{tabStorage=sessionStorage;}catch{tabStorage={getItem:()=>null,setItem:()=>{}};}
const statusLabels={completed:'완료',partial:'일부 완료',failed:'실패',limit_reached:'상한 도달',running:'실행 중',saved:'저장됨',unavailable:'저장 불가',unmet:'조건 미충족',ready:'배치 완료',insufficient_time:'시간 부족'};
const stages={analysis:'요청 분석',plan:'계획',model:'모델 선택',execute:'도구 실행',tool:'도구 결과',judge:'조건 판단',respond:'응답 처리',response:'최종 응답',replan:'재계획',draft:'초안 생성',schedule:'일정 계산',request:'요청',run:'실행'};
const eventNames={REQUEST_RECEIVED:'요청 접수',STAGE_ENTER:'단계 시작',STAGE_EXIT:'단계 종료',INTENT_ANALYZED:'조건 확인',PLAN_CREATED:'도구 선택',TOOL_STARTED:'도구 시작',TOOL_COMPLETED:'도구 완료',TOOL_FAILED:'도구 실패',TOOL_RETRIED:'도구 재시도',CONSTRAINT_CHECKED:'자료 조건 검사',REPLAN_STARTED:'재계획 시작',REPLAN_FINISHED:'재계획 선택 완료',RESPONSE_GENERATED:'응답 생성',RUN_FINISHED:'실행 종료',MODEL_FAILED:'모델 실패',DRAFT_STARTED:'초안 생성 시작',DRAFT_GENERATED:'초안 검사 완료',DRAFT_FAILED:'초안 생성 실패',SCHEDULE_STARTED:'일정 계산 시작',SCHEDULE_CHECKED:'가용 시간 비교',SCHEDULE_GENERATED:'일정 배치 완료',SCHEDULE_FAILED:'일정 생성 실패'};

function node(tag, className='', text=null) {
  const value=document.createElement(tag);
  if(className)value.className=className;
  if(text!==null)value.textContent=String(text);
  return value;
}
function button(text, callback, className='button') {
  const value=node('button',className,text); value.type='button';
  value.addEventListener('click',callback); return value;
}
function badge(text, kind='neutral') { return node('span',`badge ${kind}`,text); }
const notices=createNoticeController({
  show(message,kind){const target=$('#status');target.className=`notice toast ${kind}`;const close=button('닫기',()=>notices.dismiss(),'toast-close');close.dataset.noticeClose='true';close.setAttribute('aria-label','알림 닫기');target.replaceChildren(node('span','toast-message',message),close);target.hidden=false;$('#landing-status').textContent=message;},
  hide(){const target=$('#status');target.hidden=true;target.replaceChildren();$('#landing-status').textContent='';},
});
function notice(message,kind=''){notices.notify(message,kind);}
function syncButtons() {
  document.querySelectorAll('input,textarea,select').forEach(value=>value.disabled=state.busy);
  document.querySelectorAll('button').forEach(value=>value.disabled=state.busy);
  document.querySelectorAll('[data-action]').forEach(value=>{value.disabled=state.busy||(!state.project&&!value.closest('#project-form'));});
  $('#new-project').disabled=state.busy; $('#empty-create').disabled=state.busy;
  $('#project-select').disabled=state.busy||!state.projects.length;
  $('#open-project-picker').disabled=state.busy;
  $('#generate-draft').disabled=state.busy||!state.project||state.workspace?.persona_selection_required||!(state.workspace?.sources?.length);
  $('#work-next').disabled=$('#generate-draft').disabled;
  $('#generate-personas').disabled=state.busy||!state.project;
  $('#chat-form button[type=submit]').disabled=state.busy||state.workspace?.persona_selection_required;
  $('#generate-schedule').disabled=state.busy||!state.draft||state.workspace?.draft_review_required;
  $('#download-draft').disabled=state.busy||!state.draft;
  $('#download-plan').disabled=state.busy||!state.currentPlan;$('#download-csv').disabled=state.busy||!state.currentPlan;
  $('#logs-prev').disabled=state.busy||state.logsOffset===0;$('#logs-next').disabled=state.busy||!state.logsHasNext;
  if($('input[name=work-mode]:checked')?.value==='model')$('#manual-work').querySelectorAll('input,select').forEach(value=>value.disabled=true);
  if($('#save-preview'))$('#save-preview').disabled=state.busy||!state.pending;
  document.querySelectorAll('[data-notice-close]').forEach(value=>value.disabled=false);
  document.querySelectorAll('[data-ui-only]').forEach(value=>value.disabled=false);
  if($('#project-picker').open)$('#apply-project-picker').disabled=state.busy||!state.pickerSelection;
}
async function api(path, options={}) {
  const controller=new AbortController(); const timer=setTimeout(()=>controller.abort(),180000);
  try {
    const response=await fetch(path,{...options,headers:{'Content-Type':'application/json'},signal:controller.signal});
    if(response.status===204)return null;
    let data;try{data=await response.json();}catch{throw new Error('서버 응답 형식을 확인할 수 없습니다. 서버 상태를 확인해 주세요.');}
    if(!response.ok)throw new Error(readableError(data.detail));
    return data;
  } catch(error) {
    if(error.name==='AbortError'||controller.signal.aborted)throw new Error('응답 대기시간이 지났습니다. 서버 실행은 계속될 수 있으니 실행 기록을 확인해 주세요.');
    if(error instanceof TypeError)throw new Error('서버에 연결할 수 없습니다. 실행 중인 서버와 연결을 확인해 주세요.');
    throw error;
  } finally {clearTimeout(timer);}
}
async function act(message, callback) {
  if(state.busy)return;
  state.busy=true;state.lastUiError=null;$('#chat-form').setAttribute('aria-busy','true'); notice(''); $('#busy-text').textContent=message; $('#busy').hidden=false; syncButtons();
  $('#landing-status').textContent=message;
  try {await callback();}
  catch(error){state.lastUiError=error.message||'처리 중 문제가 생겼습니다.';notice(state.lastUiError,'error');if(state.workspace){renderChat();renderConversationActions();state.focusAfterAction=document.body.dataset.view==='work'?'choices':{target:`${document.body.dataset.view}-view`};}}
  finally {state.busy=false;$('#chat-form').setAttribute('aria-busy','false'); $('#busy').hidden=true;if($('#landing-status').textContent===message)$('#landing-status').textContent='';syncButtons();
    renderWorkflow();
    persistScreen();
    if(state.focusAfterAction){const target=state.focusAfterAction;state.focusAfterAction=null;requestAnimationFrame(()=>{
      if(typeof target==='object'){if(target.view)showView(target.view);focusDestination(target.target);}
      else if(target==='document')moveTo('document','draft-content');else focusConversation(target);
    });}}
}
function remember(value) {try{localStorage.setItem('gihoek.selectedProject',value);}catch{}}
function remembered() {try{return localStorage.getItem('gihoek.selectedProject');}catch{return null;}}
function persistScreen(){
  if(state.restoring||state.loadingProject)return;
  if(!state.project&&!document.body.classList.contains('is-landing'))return;
  writeStored(tabStorage,'gihoek.screen.v2',document.body.classList.contains('is-landing')?{mode:'landing'}:
    {mode:'project',projectId:state.project?.project_id,view:document.body.dataset.view||'work',planId:state.currentPlan?.plan_id||null,scrollY:window.scrollY});
}
function persistForm(){
  if(state.restoring||state.loadingProject||!state.project)return;
  const fields={};for(const id of ['message','min-statistics','min-services','min-research','required-terms','date-from','date-to','query-statistics','query-services','query-research','daily-limit'])fields[id]=$('#'+id).value;
  const value={fields,apply:$('#apply-conditions').checked,conditionStage:state.pendingSearchOptions,showSettings:state.showConversationSettings,mode:$('input[name=work-mode]:checked').value,
    slots:[...$('#slot-list').children].map(row=>{const inputs=row.querySelectorAll('input');return {day:inputs[0].value,start:inputs[1].value,end:inputs[2].value};}),
    tasks:[...$('#task-list').children].map(row=>({id:row.dataset.taskId,name:row.querySelector('[data-field=task_name]').value,phase:row.querySelector('[data-field=phase]').value,minutes:row.querySelector('[data-field=estimated_minutes]').value,dependency:[...row.querySelector('[data-field=dependency]').selectedOptions].map(option=>option.value).filter(Boolean)})),
    preview:state.previewResult&&state.pending?{runId:state.draft?.run_id,result:state.previewResult}:null};
  if(state.currentPlan)value.editor={id:state.currentPlan.plan_id,baseline:state.currentPlan.updated_at,title:$('#plan-edit-title').value,markdown:$('#plan-edit-document').value,times:state.planRows.map(row=>row.inputs.map(input=>input.value))};
  else{const previous=readStored(tabStorage,'gihoek.form.'+state.project.project_id);if(previous?.editor)value.editor=previous.editor;}
  writeStored(tabStorage,'gihoek.form.'+state.project.project_id,value);
}
function restoreForm(){
  const saved=readStored(tabStorage,'gihoek.form.'+state.project.project_id);if(!saved)return;
  for(const [id,value] of Object.entries(saved.fields||{})){const target=document.getElementById(id);if(target&&typeof value==='string')target.value=value;}
  $('#apply-conditions').checked=Boolean(saved.apply);state.pendingSearchOptions=['period','ready'].includes(saved.conditionStage)?saved.conditionStage:null;state.showConversationSettings=Boolean(saved.showSettings);
  if(Array.isArray(saved.slots)&&saved.slots.length&&saved.slots.length<=62){$('#slot-list').replaceChildren();for(const slot of saved.slots)addSlot(slot.day,slot.start,slot.end);}
  if(Array.isArray(saved.tasks)&&saved.tasks.length&&saved.tasks.length<=20){$('#task-list').replaceChildren();state.taskCounter=0;for(const task of saved.tasks)addTask(task);updateTaskDependencies();for(const select of $('#task-list').querySelectorAll('[data-field=dependency]'))select._restore=null;state.taskCounter=Math.max(state.taskCounter,...saved.tasks.map(task=>Number(task.id?.slice(1))||0));}
  const mode=saved.mode==='model'?'model':'manual';$('input[name=work-mode][value='+mode+']').checked=true;$('#manual-work').hidden=mode!=='manual';$('#model-work-note').hidden=mode==='manual';
  if(saved.preview?.runId===state.draft?.run_id&&!state.workspace?.draft_review_required&&saved.preview?.result?.schedule?.status==='ready')renderSchedule(saved.preview.result);
  updateRangeLabel();renderConversationActions();syncButtons();
}
function restoreEditor(){
  if(!state.currentPlan)return;
  const editor=readStored(tabStorage,'gihoek.form.'+state.project.project_id)?.editor;
  if(!editor||editor.id!==state.currentPlan.plan_id||editor.baseline!==state.currentPlan.updated_at)return;
  if(typeof editor.title==='string')$('#plan-edit-title').value=editor.title;
  if(typeof editor.markdown==='string')$('#plan-edit-document').value=editor.markdown;
  if(Array.isArray(editor.times)&&editor.times.length===state.planRows.length)editor.times.forEach((times,i)=>times.forEach((value,j)=>{if(state.planRows[i].inputs[j]&&typeof value==='string'){state.planRows[i].inputs[j].value=value;state.planRows[i].inputs[j].dispatchEvent(new Event('change'));}}));
}
function updateRangeLabel(){$('#research-range-label').textContent=rangeLabel($('#date-from').value,$('#date-to').value);}
function openProjectPicker(){
  state.pickerSelection=state.project?.project_id||null;const list=$('#project-picker-list');list.replaceChildren();
  for(const project of state.projects){
    const card=node('label','project-choice'),radio=node('input');radio.type='radio';radio.name='project-choice';radio.value=project.project_id;radio.checked=radio.value===state.pickerSelection;
    const content=node('span','project-choice-content');content.append(node('strong','',project.title),node('span','small muted',project.issue.slice(0,95)),node('span','small muted','최근 작업 '+kst(project.updated_at)));
    card.append(radio,icon('folder'),content);radio.addEventListener('change',()=>{state.pickerSelection=radio.value;$('#apply-project-picker').disabled=false;});list.append(card);
  }
  if(!state.projects.length)list.append(node('p','empty-inline','아직 시작한 프로젝트가 없어요. 새 기획을 시작해 보세요.'));
  $('#apply-project-picker').disabled=!state.pickerSelection;$('#project-picker').showModal();
}
function download(content,name,type) {
  const url=URL.createObjectURL(new Blob([content],{type})); const link=node('a');
  link.href=url;link.download=name.replace(/[<>:"/\\|?*\u0000-\u001f]/g,'_').slice(0,100);
  document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function confirmAction(title,text,label='삭제') {
  const dialog=$('#confirm-dialog'); $('#confirm-title').textContent=title;$('#confirm-text').textContent=text;
  dialog.querySelector('[value=confirm]').textContent=label;dialog.returnValue='cancel';dialog.showModal();
  return new Promise(resolve=>dialog.addEventListener('close',()=>resolve(dialog.returnValue==='confirm'),{once:true}));
}
function showView(view) {
  setWorkflowExpanded(false);
  const resolved=resolveView(view,state.workspace);view=resolved.view;
  for(const name of ['work','document','schedule','plans','logs'])$(`#${name}-view`).hidden=name!==view;
  document.querySelectorAll('[data-view]').forEach(value=>{if(value.dataset.view===view)value.setAttribute('aria-current','page');else value.removeAttribute('aria-current');});
  document.body.dataset.view=view;
  persistScreen();
  renderWorkflow();
  if(resolved.reason)notice(resolved.reason,'warning');
  if(!state.busy)focusDestination(resolved.target||(view==='work'?'chat-history':`${view}-view`));
  return resolved;
}
function scrollToElement(value) {value?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'});}
function focusDestination(id) {
  if(id==='conversation-settings'&&document.body.dataset.view==='work'&&!state.workspace?.persona_selection_required){state.showConversationSettings=true;$('#conversation-settings').hidden=false;}
  const target=id?document.getElementById(id):null;if(!target||target.closest('[hidden]'))return;
  if(!target.matches('button,input,textarea,select,a[href]'))target.tabIndex=-1;
  target.focus({preventScroll:true});scrollToElement(target);target.classList.remove('attention');
  requestAnimationFrame(()=>target.classList.add('attention'));
}
function moveTo(view,target) {
  const resolved=showView(view);const destination={target:resolved.target||target||`${resolved.view}-view`};
  if(state.busy)state.focusAfterAction=destination;else focusDestination(destination.target);
}
function renderWorkflow() {
  if(!state.workspace)return;
  const currentPlan=document.body.dataset.view==='plans'?state.currentPlan:null;
  const flow=workflowState({workspace:state.workspace,pending:state.pending,currentPlan});
  $('#workflow-title').textContent=flow.title;$('#workflow-description').textContent=flow.description;
  const steps=$('#workflow-steps');steps.replaceChildren();
  workflowSteps.forEach((label,index)=>{const item=node('li',index<flow.step?'done':index===flow.step?'current':'');item.append(node('span','workflow-step-label',label));item.title=`${index+1}. ${label}`;item.setAttribute('aria-label',`${index+1}단계 ${label}${index===flow.step?' · 현재 단계':''}`);if(index===flow.step)item.setAttribute('aria-current','step');steps.append(item);});
  $('#workflow-next').textContent=flow.label+' →';
  $('#workflow-toggle').title=`진행 순서 · 현재 ${flow.step+1}/5 ${workflowSteps[flow.step]}`;
}
function setWorkflowExpanded(expanded){
  $('#workflow-guide').classList.toggle('is-expanded',expanded);$('#workflow-toggle').setAttribute('aria-expanded',String(expanded));
  $('#workflow-toggle').setAttribute('aria-label',expanded?'기획 진행 순서 접기':'기획 진행 순서 펼치기');
}
let scrollFrame=null;
function updateScrollControls(){
  if(scrollFrame!==null)return;
  scrollFrame=requestAnimationFrame(()=>{$('#back-to-top').hidden=window.scrollY<280;scrollFrame=null;});
}

async function loadProjects(preferred=null) {
  const values=await api('/projects');state.projects=values;
  const select=$('#project-select');select.replaceChildren();
  for(const item of values){const option=node('option','',item.title);option.value=item.project_id;select.append(option);}
  renderProjectCards();
  $('#empty-project').hidden=Boolean(values.length);$('#project-content').hidden=Boolean(state.restoring)||!values.length;
  if(!values.length){select.append(new Option('아직 프로젝트가 없어요',''));return;}
  if(preferred){select.value=preferred;await loadProject(preferred);}
}
async function loadProject(projectId) {
  persistForm();
  state.loadingProject=true;
  document.body.classList.remove('is-landing');
  const revision=++state.revision;state.project=state.projects.find(item=>item.project_id===projectId);
  state.pending=null;state.currentPlan=null;state.lastRun=null;state.workspace=null;state.draft=null;state.logsOffset=0;
  state.previewResult=null;state.planRows=[];state.taskCounter=0;
  $('#slot-list').replaceChildren();addSlot();addSlot('','13:30','14:40');$('#task-list').replaceChildren();addTask();$('#daily-limit').value=150;
  $('input[name=work-mode][value=manual]').checked=true;$('#manual-work').hidden=false;$('#model-work-note').hidden=true;
  state.lastQuestion='';state.lastUiError=null;state.showPersonaEditor=false;state.showConversationSettings=false;state.pendingSearchOptions=null;state.userScrolledDuringWait=false;
  try{state.uiChoices=JSON.parse(sessionStorage.getItem(`gihoek.choices.${projectId}`)||'[]');if(!Array.isArray(state.uiChoices))state.uiChoices=[];}catch{state.uiChoices=[];}
  $('#project-content').hidden=true;$('#run-summary').hidden=true;$('#message').value='';
  $('#schedule-result').hidden=true;$('#plan-editor').hidden=true;$('#log-detail').replaceChildren(node('p','empty-inline','실행 기록을 선택해 주세요.'));
  $('#project-title').textContent=state.project.title;$('#project-issue').textContent=state.project.issue;
  $('#current-project-name').textContent=state.project.title;$('#project-select').value=projectId;
  remember(projectId);showView('work');
  try{await hydrate(revision);await Promise.all([loadPlans(revision),loadLogs(revision)]);}finally{state.loadingProject=false;}
  if(revision===state.revision)$('#project-content').hidden=false;
  restoreForm();
  moveTo('work','chat-history');
}
async function hydrate(revision=state.revision) {
  const id=state.project.project_id;const data=await api(`/projects/${encodeURIComponent(id)}/workspace`);
  if(revision!==state.revision)return;
  if(state.pending&&(state.draft?.run_id!==data.draft?.run_id||data.draft_review_required||data.checks?.passed===false))invalidateSchedule();
  state.workspace=data;state.draft=data.draft;renderChat();renderSources(data.sources);renderDraft();fillConditions(data.constraints);
  renderPersonas();
  renderConversationActions();
  $('#next-step-copy').textContent=data.persona_selection_required?'아래 대상 후보 중 하나를 골라주세요.':(!data.sources.length?'이제 어떤 자료가 도움이 될지 함께 살펴볼까요?':'자료를 확인했어요. 문서 메뉴에서 기획 초안으로 이어가세요.');
  $('#draft-review').hidden=!data.draft_review_required;
  $('#schedule-prerequisite').textContent=state.draft&&!data.draft_review_required?'현재 부분 초안으로 사전기획 일정을 계산할 수 있어요.':'기획 초안과 연결된 자료를 먼저 확인해 주세요.';
  renderWorkflow();
  syncButtons();
}
function renderChat() {
  const target=$('#chat-history'),actions=state.conversationPanel||$('#conversation-actions');
  state.conversationPanel=actions;actions.remove();target.replaceChildren();
  const add=(role,text,selection=false)=>{
    const item=node('article',`chat-message ${role}${selection?' choice-message':''}`);item.append(node('strong','',role==='user'?(selection?'나 · 버튼으로 선택':'나'):(selection?'기획 도우미 · 선택 안내':'기획 도우미')));
    text=String(text||'');
    const paragraphs=chatParagraphs(text);const shown=text.length>1400?paragraphs.slice(0,5):paragraphs;
    for(const paragraph of shown)item.append(node('p','',paragraph));
    if(shown.length<paragraphs.length){const details=node('details');details.append(node('summary','','답변 전체 펼치기'));for(const paragraph of paragraphs.slice(shown.length))details.append(node('p','',paragraph));item.append(details);}
    target.append(item);
  };
  if(!state.workspace?.turns?.length){add('user',state.project.issue);add('assistant',state.workspace?.persona_selection_required?'누구를 위한 기획인지 먼저 골라볼까요? 이 메시지 안에서 대상 후보를 선택하거나 다듬을 수 있어요.':'필요한 자료를 함께 찾아볼까요? 편하게 질문해도 좋고, 이 메시지의 버튼으로 조사 조건을 골라도 좋아요.');}
  for(const item of conversationTimeline(state.workspace?.turns||[],state.uiChoices||[]))add(item.role,item.text,item.selection);
  if(state.lastRun&&!state.lastRun.memory?.saved){add('user',state.lastQuestion);add('assistant',state.lastRun.response);}
  if(state.busy&&state.pendingQuestion){add('user',state.pendingQuestion);add('assistant','요청을 확인하고 있어요. 완료되면 답변과 다음 선택지를 여기에 보여드릴게요.');}
  const host=target.lastElementChild;host.append(actions);
}
function recordChoice(label,reply='선택한 작업을 이어서 안내할게요.') {
  if(!state.project)return;
  const afterRun=state.workspace?.turns?.at(-1)?.run_id||null;
  state.uiChoices=[...(state.uiChoices||[]),{label:String(label).slice(0,220),reply:String(reply).slice(0,400),afterRun}].slice(-40);
  try{sessionStorage.setItem(`gihoek.choices.${state.project.project_id}`,JSON.stringify(state.uiChoices));}catch{}
  queueMicrotask(()=>{if(state.project){renderChat();if(!state.busy)focusConversation('selection',true);}});
}
function openConversationSettings(){
  state.showConversationSettings=true;$('#conversation-settings').hidden=false;
  moveTo('work','conversation-settings');
}
function renderSources(values) {
  $('#source-count').textContent=`${values.length}개`;const target=$('#source-list');target.replaceChildren();
  const names={statistics:'통계표',public_services:'공공서비스',research:'논문'};
  for(const source of values){
    const item=node('article','source-item');item.append(badge(names[source.kind]||'자료'),node('h4','',source.title),node('p','source-id',source.source_id));
    const period=source.publication_date||source.updated_at||(source.period_start?`${source.period_start} ~ ${source.period_end}`:source.period_end);
    if(period)item.append(node('p','small muted',`자료 시점: ${period}`));
    if(source.retrieved_at)item.append(node('p','small muted',`조회: ${kst(source.retrieved_at)}`));
    const url=safeURL(source.source_url);if(url){const link=node('a','source-link','원문 보기');link.href=url;link.target='_blank';link.rel='noopener noreferrer';link.setAttribute('aria-label',`${source.title} 원문 보기`);item.append(link);}
    for(const limit of source.limitations||[])item.append(node('p','small muted',limit));target.append(item);
  }
  if(!values.length)target.append(node('p','empty-inline','현재 조건을 통과한 자료가 아직 없어요. 질문을 보내 자료를 찾아보세요.'));
}
function renderDraft() {
  const target=$('#draft-content');target.replaceChildren();
  if(!state.draft){target.append(node('p','empty-inline','확인한 자료로 기획 초안을 생성해 주세요.'));return;}
  const doc=state.draft.document;target.append(badge('AI 제안 · 사용자 미확정','warning'),node('h4','document-title',doc.title));
  for(const [title,values] of [['사업 개요 — 제안',[doc.overview]],['문제와 대상 — 가설',[doc.problem_hypothesis,doc.target_hypothesis]]]){target.append(node('h4','',title));for(const text of values)target.append(node('p','',text));}
  target.append(node('h4','','아이디어 3종'));
  const grid=node('div','idea-grid');for(const idea of doc.ideas){const selected=idea.idea_id===doc.selected_idea_id;const card=node('article',`idea-card ${selected?'proposed':''}`);card.append(badge(selected?'선택 제안':idea.idea_id,selected?'teal':'neutral'),node('h4','',idea.title),node('p','',idea.description),node('p','source-id',`참고: ${idea.source_ids.join(', ')}`));grid.append(card);}target.append(grid,node('p','small muted',`선택 제안 이유: ${doc.selection_reason}`),node('h4','','기능·비기능 요구사항'));
  for(const req of doc.requirements){const item=node('article','requirement');item.append(badge(`${req.requirement_id} · ${req.priority}`),node('p','',req.description),node('p','small',`검증 기준(제안): ${req.acceptance}`),node('p','source-id',`참고: ${req.source_ids.join(', ')}`));target.append(item);}
  target.append(node('h4','','후속 검토'));const list=node('ul');for(const value of doc.follow_up)list.append(node('li','',value));target.append(list);
  target.replaceChildren();
  const choices=node('div','idea-grid');
  for(const idea of doc.ideas){const card=node('article','idea-card');const selected=state.draft.selection?.selected_idea_id===idea.idea_id;
    card.append(badge(selected?'내가 선택한 안':'아이디어'),node('h4','',idea.title),node('p','',idea.description),button(selected?'이 안을 선택했어요':'이 방향으로 기획하기',()=>act('선택한 방향을 기억하고 있어요.',async()=>{
      await api(`/projects/${state.project.project_id}/idea-selection`,{method:'POST',body:JSON.stringify({session_id:state.project.session_id,draft_run_id:state.draft.run_id,selected_idea_id:idea.idea_id,reason:'이 방향을 우선 기획하기로 선택했습니다.'})});invalidateSchedule();await hydrate();await loadLogs();notice(state.workspace.draft_review_required?'선택을 기억했어요. 위의 초안 만들기로 새 방향을 반영해 주세요.':'선택을 기억했어요. 문서를 검토한 뒤 작업 시간 정하기로 이어가세요.','success');moveTo('document',state.workspace.draft_review_required?'generate-draft':'draft-content');}),selected?'button':'button primary'));choices.append(card);}
  target.append(choices,button('문서 검토 후 일정 만들기 →',()=>showView('schedule'),'button primary'));
  const full=node('div','full-document');renderMarkdown(full,state.draft.markdown);target.append(full);
}
function fillConditions(value) {
  const min=value.minimum_counts||{};$('#min-statistics').value=min.statistics||0;$('#min-services').value=min.public_services||0;$('#min-research').value=min.research||0;
  $('#required-terms').value=(value.required_terms||[]).join(', ');$('#date-from').value=value.date_from||'';$('#date-to').value=value.date_to||'';
  for(const [id,kind] of [['statistics','statistics'],['services','public_services'],['research','research']])$(`#query-${id}`).value=value.fixed_queries?.[kind]||'';
  $('#apply-conditions').checked=false;
  updateRangeLabel();
  const fixed=Object.values(value.fixed_queries||{}).filter(Boolean);
  $('#condition-summary').textContent=`적용 중인 최소 개수: 통계 ${min.statistics||0} · 서비스 ${min.public_services||0} · 논문 ${min.research||0}${fixed.length?' / 고정 검색어: '+fixed.join(', '):''}`;
}
function readConditions() {
  const fixed={};for(const [id,kind] of [['statistics','statistics'],['services','public_services'],['research','research']]){const value=$(`#query-${id}`).value.trim();if(value)fixed[kind]=value;}
  return {minimum_counts:{statistics:Number($('#min-statistics').value),public_services:Number($('#min-services').value),research:Number($('#min-research').value)},required_terms:$('#required-terms').value.split(',').map(value=>value.trim()).filter(Boolean),date_from:$('#date-from').value||null,date_to:$('#date-to').value||null,fixed_queries:fixed};
}
function renderRun(result) {
  const target=$('#run-summary');target.hidden=false;target.replaceChildren();target.className='run-summary';
  target.append(badge(statusLabels[result.status]||result.status,result.status==='completed'?'teal':'warning'));
  target.append(node('p','small muted',`이전 대화 ${result.memory?.loaded_turns||0}회 · 자료 ${result.memory?.loaded_sources||0}개 사용 / 추가 도구 ${result.execution_budget?.tool_executions||0}회 / 기록 ${statusLabels[result.logging?.status]||result.logging?.status||'미확인'}`));
  const details=node('details');details.append(node('summary','','이번 실행 과정 보기'));const list=node('ol');for(const item of result.trace||[])list.append(node('li','small',`${stages[item.stage]||item.stage}${item.tool_name?' · '+item.tool_name:''}${item.tool_names?.length?' · '+item.tool_names.join(', '):''}`));details.append(list);target.append(details);
  for(const error of result.errors||[])target.append(node('p','small',`${error.code}: ${error.safe_message}`));
  const unverified=result.checks?.unverified_project_conditions||[];if(unverified.length)target.append(node('p','small muted','자동 검증되지 않은 프로젝트 조건: '+unverified.join(', ')));
}
async function sendChat(message,intent='chat',extra={}) {
  const body={project_id:state.project.project_id,message,intent,...extra};
  if(intent==='chat'&&body.auto_conditions===undefined)body.auto_conditions=true;
  if($('#apply-conditions').checked)body.constraints=readConditions();
  state.pendingSearchOptions=null;state.showConversationSettings=false;
  state.userScrolledDuringWait=false;state.lastQuestion=message;state.pendingQuestion=message;renderChat();focusConversation('question');
  let result;try{result=await api('/chat',{method:'POST',body:JSON.stringify(body)});}finally{state.pendingQuestion=null;}
  state.lastRun=result;
  await hydrate();renderRun(result);await loadLogs();
  if(result.memory?.saved===false&&body.constraints){fillConditions(body.constraints);$('#apply-conditions').checked=true;}
  if(result.status==='failed'||(result.status==='partial'&&!result.schedule))notice(result.errors?.map(item=>item.safe_message).join('\n')||result.response,'warning');
  else if(result.logging?.status!=='saved')notice('응답은 받았지만 실행 기록 저장이 완전하지 않습니다. 이번 실행 과정에서 확인해 주세요.','warning');
  state.focusAfterAction=intent==='chat'?'answer':intent==='draft'&&result.draft?'document':{target:document.body.dataset.view==='work'?'conversation-actions':`${document.body.dataset.view}-view`};
  return result;
}

function renderProjectCards(){
  const target=$('#project-cards');target.replaceChildren();$('#project-total').textContent=`${state.projects.length}개 프로젝트`;
  for(const project of state.projects){const card=node('article','project-card');card.append(node('span','project-icon','↗'),node('h3','',project.title),node('p','project-excerpt',project.issue));const footer=node('div','project-card-footer');footer.append(node('span','small muted',kst(project.updated_at)),button('이어서 기획하기',()=>act('기획을 불러오고 있어요.',()=>loadProject(project.project_id)),'button'));card.append(footer);target.append(card);}
  if(!state.projects.length)target.append(node('p','empty-inline','아직 시작한 기획이 없어요. 위에 관심 있는 문제를 적어보세요.'));
}
function focusConversation(kind='answer',force=false){
  if(document.body.classList.contains('is-landing')||document.body.dataset.view!=='work')return;
  if(!force&&kind==='answer'&&state.userScrolledDuringWait){$('#new-answer').hidden=false;document.body.classList.add('has-new-answer');return;}
  const messages=[...$('#chat-history').querySelectorAll('.chat-message')];
  const target=kind==='choices'?$('#conversation-actions'):messages.at(['question','selection'].includes(kind)?-2:-1)||$('#chat-history');
  if(kind!=='question'&&!state.busy){target.tabIndex=-1;target.focus({preventScroll:true});}
  scrollToElement(target);target.classList.remove('attention');requestAnimationFrame(()=>target.classList.add('attention'));$('#new-answer').hidden=true;document.body.classList.remove('has-new-answer');
}
function focusComposer(){showView('work');requestAnimationFrame(()=>{$('#message').focus({preventScroll:true});$('#chat-form').classList.add('attention');});}
function askFromChoice(message,extra={}){
  return act('확인한 선택으로 자료와 다음 단계를 살펴보고 있어요.',async()=>{showView('work');state.userScrolledDuringWait=false;await sendChat(message,'chat',extra);$('#message').value='';});
}
function renderConversationActions(){
  const target=state.conversationPanel||$('#conversation-actions'),panel=state.personaPanel||$('#persona-panel');
  const settings=state.settingsPanel||$('#conversation-settings'),workNext=state.workNext||$('#work-next');
  state.personaPanel=panel;state.settingsPanel=settings;state.workNext=workNext;
  target.replaceChildren();target.append(settings,panel,workNext);workNext.hidden=true;
  const stage=state.lastUiError?'connection':state.pendingSearchOptions?'options':conversationStage(state.workspace,state.lastRun);
  // 패널은 replaceChildren 직후 잠시 DOM 밖에 있다. 보관한 패널에서 찾는다.
  panel.querySelector('#generate-personas').hidden=stage==='start';
  const titles={persona:'아래에서 누구를 위한 기획인지 골라주세요',start:'먼저 대상부터 함께 정해볼까요?',search:'어떤 자료부터 살펴볼까요?',missing:'자료가 부족해도 여기서 이어갈 수 있어요',sources:'자료를 모았어요. 다음은 어떻게 할까요?',draft:'초안을 만들었어요. 검토할 단계를 골라주세요',review:'선택이 바뀌었어요. 새 방향에 맞춰 이어갈까요?',blocked:'조회가 제한됐어요. 가능한 다음 단계를 확인해요',connection:'연결을 확인한 뒤 다시 이어갈 수 있어요',analysis_error:'말로 적은 조건을 읽지 못했어요. 선택한 조건으로 이어갈까요?'};
  target.append(node('p','conversation-prompt',stage==='options'?(state.pendingSearchOptions==='period'?'자료 기간도 골라볼까요?':'이 조건으로 자료를 찾아볼까요?'):titles[stage]),node('p','small muted','직접 적지 않아도 괜찮아요. 이 메시지에서 버튼으로 골라볼까요?'));
  const group=node('div','conversation-choice-buttons');target.append(group);
  const choose=(label,callback,primary=false)=>group.append(button(label,callback,primary?'button primary':'button'));
  if(stage==='persona'||stage==='start'||state.showPersonaEditor){panel.hidden=false;target.append(panel);}
  else{panel.hidden=true;target.append(panel);}
  settings.hidden=!state.showConversationSettings||['persona','start'].includes(stage);
  if(stage==='persona'){target.append(node('p','small muted','대상은 조사 전 가설이에요. 카드의 선택 버튼으로 정하거나, ‘다듬기’에서 수정할 수 있어요.'));}
  else if(stage==='start'){choose('대상 3개를 제안해 주세요',()=>act('대상 후보를 준비하고 있어요.',generatePersonas),true);}
  else if(stage==='options'){
    if(state.pendingSearchOptions==='period'){
      for(const [period,label] of [['all','기간 제한 없이'],['3','최근 3년']]){const pick=button(label,()=>applyPeriod(period));pick.dataset.period=period;group.append(pick);}
      choose('달력에서 기간 고르기',()=>datePicker.open('research',{start:$('#date-from').value,end:$('#date-to').value}));
    }else{
      target.append(node('p','small muted',`다음 조사: 통계 ${$('#min-statistics').value} · 서비스 ${$('#min-services').value} · 논문 ${$('#min-research').value} / ${$('#date-from').value||'시작 제한 없음'} ~ ${$('#date-to').value||'종료 제한 없음'}`));
      choose('선택한 조건으로 자료 찾기',searchWithSelectedOptions,true);
    }
    choose('조건을 더 자세히 고를게요',openConversationSettings);
  }
  else if(stage==='sources'||stage==='draft'){
    if(stage==='sources'){workNext.hidden=false;group.append(workNext);}
    else choose('기획 문서 검토하기',()=>moveTo('document','draft-content'),true);
    if(stage==='draft')choose('시간을 골라 일정 만들기',()=>showView('schedule'));
    choose('추가로 필요한 자료 고르기',openConversationSettings);
  }else if(stage==='review'){
    target.append(node('p','small muted','이전 초안을 덮어쓰지 않고 선택한 대상·아이디어에 맞춰 다시 작성해요. 기존 저장 계획은 보관돼요.'));
    if(state.workspace?.sources?.length)choose('선택한 방향으로 초안 다시 작성',()=>{showView('document');$('#generate-draft').click();},true);
    else choose('초안에 연결할 자료부터 고르기',openConversationSettings,true);
    choose('선택한 대상 다시 보기',()=>{state.showPersonaEditor=true;renderConversationActions();focusConversation('choices',true);});
  }else if(stage==='analysis_error'){
    target.append(node('p','small muted','현재 선택한 개수·기간·검색어를 먼저 확인해 주세요. 아래 버튼은 자연어 조건 해석만 생략하고 선택한 조건을 그대로 전달해요. 자료 판단과 재계획 검사는 유지해요.'));
    choose('선택한 조건으로 바로 찾기 · 해석 생략',()=>{$('#apply-conditions').checked=true;askFromChoice(`기획 문제: ${state.project.issue}\n이미 선택한 대상과 명시 조건으로 필요한 자료를 실제로 찾아줘. 확인할 수 없는 조건은 미확인으로 구분해줘.`,{auto_conditions:false});},true);
    choose('조건을 먼저 다시 고를게요',openConversationSettings);
  }else if(stage==='blocked'){
    target.append(node('p','small muted','인증·호출 한도 문제는 검색어를 반복해도 해결되지 않을 수 있어요. 실행 기록에서 원인을 확인해 주세요.'));
    choose('실행 기록에서 원인 보기',()=>showView('logs'),true);
    if(state.workspace?.sources?.length)choose('확인된 자료로 초안 만들기',()=>{showView('document');$('#generate-draft').click();});
  }else if(stage==='connection'){
    target.append(node('p','small muted',state.lastUiError||'응답을 기다리다 연결이 끝났어요. 서버 작업이 계속될 수 있으니 실행 기록을 먼저 확인해 주세요.'));
    choose('실행 기록 확인하기',()=>showView('logs'),true);
    if(state.lastQuestion)choose('확인 후 같은 요청 다시 보내기',()=>askFromChoice(state.lastQuestion));
    choose('조사 조건을 먼저 바꿔볼게요',openConversationSettings);
  }else{
    if(stage==='missing'){
      target.append(node('p','small muted','현재 조건을 충족하는 자료가 없거나 부족해요. 자동으로 조건을 풀지 않아요. 아래에서 다음 방법을 골라주세요.'));
      choose('조건 유지하고 다른 전략으로 찾기',()=>askFromChoice('현재 기간·최소 개수·필수 단어·고정 검색어를 유지하고, 부족한 유형만 다른 유효한 검색 전략으로 찾아줘. 확인할 수 없으면 부족한 점을 구분해줘.'),true);
      if((state.lastRun?.checks?.missing_counts?.public_services||0)>0)choose('정부24 조회 범위 안에서 더 살펴보기',()=>askFromChoice('기존 조건과 고정 검색어를 유지하고 정부24는 허용된 최대5페이지 범위 안에서 부족한 공공서비스를 더 확인해줘. 전체 검색으로 표현하지 마.'));
      const keywords=suggestedKeywords(state.project.issue,state.project.title);
      if(keywords.length){const hint=node('div','keyword-choices');hint.append(node('p','small muted','검색어가 너무 넓거나 구체적일까요? 키워드를 고르면 해당 자료의 검색어만 명시적으로 바꿔요.'));
        const missing=state.lastRun?.checks?.missing_counts||{};const kind=['statistics','public_services','research'].find(key=>missing[key]>0)||'statistics';const field={statistics:'statistics',public_services:'services',research:'research'}[kind];
        for(const word of keywords)hint.append(button(`‘${word}’로 찾아보기`,()=>{$('#query-'+field).value=word;$('#apply-conditions').checked=true;askFromChoice(`자료 유형 ${kind}의 고정 검색어를 '${word}'로 바꿔서 찾아줘. 그 외 기간·최소 개수·필수 단어는 유지해줘.`);}));target.append(hint);}
    }
    choose(stage==='search'?'조사 깊이와 기간을 골라볼게요':'자료 종류·기간을 다시 고를게요',openConversationSettings,stage==='search');
  }
  const questions=state.lastRun?.request_analysis?.questions||[];
  const lastAnswer=state.lastRun?.response||state.workspace?.turns?.at(-1)?.assistant||'';
  const kinds=clarificationKinds(questions.length?questions.join(' '):lastAnswer);
  if(questions.length||kinds.length){const prompt=node('div','clarification-options');prompt.append(node('p','','더 필요한 정보는 여기서 골라도 돼요.'));
    if(kinds.includes('region')){prompt.append(button('전국 범위로 살펴볼게요',()=>askFromChoice('지역은 전국으로 고려해줘. 현재의 기간·자료별 최소 개수는 유지하고 확인 가능한 자료부터 실제로 찾아줘. API에서 확인하지 못하는 지역 적합성은 미확인으로 표시해줘.')));
      prompt.append(button('공공장소를 중심으로 볼게요',()=>askFromChoice('장소는 공공장소를 중심으로 고려해줘. 장소 적합성을 API로 확인하지 못하면 미확인으로 표시하고, 다른 확정 조건은 유지해 확인 가능한 자료부터 찾아줘.')));}
    if(kinds.includes('period'))prompt.append(button('기간 버튼에서 고를게요',openConversationSettings));
    if(kinds.includes('types'))prompt.append(button('조사 깊이에서 자료 종류 고르기',openConversationSettings));
    prompt.append(button('현재 조건으로 확인 가능한 자료부터 찾기',()=>askFromChoice('이미 정한 대상과 자료별 최소 개수·기간·고정 검색어를 유지하고 확인 가능한 자료부터 실제 Tool로 찾아줘. 추가로 검증할 수 없는 조건은 미확인으로 표시하고, 없는 조건을 임의로 확정하거나 완화하지 마.')));
    prompt.append(button('내 상황을 직접 설명할게요',()=>focusComposer()));target.append(prompt);}
  if(state.workspace?.personas?.selection&&!state.showPersonaEditor){choose('선택한 대상 확인·수정',()=>{state.showPersonaEditor=true;renderConversationActions();focusConversation('choices',true);});}
  target.append(settings);
}
function showLanding(){persistForm();document.body.classList.add('is-landing');renderProjectCards();window.scrollTo({top:0});$('#landing-message').focus();persistScreen();}
async function generatePersonas(){
  await api(`/projects/${state.project.project_id}/personas`,{method:'POST',body:JSON.stringify({session_id:state.project.session_id,expected_generation_id:state.workspace?.personas?.generation_id||null})});await hydrate();await loadLogs();state.focusAfterAction='choices';
}
function renderPersonas(){
  const target=$('#persona-cards');target.replaceChildren();const data=state.workspace?.personas;
  $('#generate-personas').textContent=data?'대상 다시 제안받기':'대상 3개 제안받기';
  if(!data){target.append(node('p','empty-inline','대상을 제안받으면 조사 방향을 더 구체적으로 정할 수 있어요.'));return;}
  for(const p of data.candidates){const chosen=data.selection?.persona.persona_id===p.persona_id;const value=chosen?data.selection.persona:p;const card=node('article',`persona-card ${chosen?'selected':''}`);
    card.append(badge(chosen?'선택한 대상 · 가설':'조사 전 가설',chosen?'teal':'neutral'),node('h4','',value.label),node('p','',value.situation),node('p','small muted','목표: '+value.goal));
    const details=node('details');details.append(node('summary','','내 기획에 맞게 다듬기'));const fields={};
    for(const [key,label] of [['label','대상 이름'],['situation','상황'],['goal','목표'],['pain_point','어려움']]){const wrap=node('label','',label);const input=node('textarea');input.rows=2;input.value=value[key];input.maxLength=key==='label'?80:180;fields[key]=input;wrap.append(input);details.append(wrap);}card.append(details,button(chosen?'수정 내용 반영하기':'이 대상을 선택할게요',()=>act('선택한 대상을 기억하고 있어요.',async()=>{
      const edits=Object.fromEntries(Object.entries(fields).map(([key,input])=>[key,input.value.trim()]));
      await api(`/projects/${state.project.project_id}/persona-selection`,{method:'POST',body:JSON.stringify({session_id:state.project.session_id,generation_id:data.generation_id,selected_persona_id:p.persona_id,reason:'이번 기획에서 우선 고려할 대상으로 선택했습니다.',edits})});state.showPersonaEditor=false;invalidateSchedule();await hydrate();await loadLogs();moveTo('work','conversation-settings');notice('대상을 정했어요. 조사 깊이와 기간을 고른 뒤 자료 찾기로 이어가세요.','success');
    }),'button primary'));target.append(card);}
}
function renderMarkdown(target,value){
  const clean=text=>text.replace(/\\([\\`*_{}\[\]()#+.!|>~-])/g,'$1');const lines=value.split('\n');
  for(let i=0;i<lines.length;i++){const line=lines[i];if(!line.trim())continue;
    if(line.startsWith('|')&&lines[i+1]?.includes('---')){const wrap=node('div','table-scroll'),table=node('table'),head=node('thead'),body=node('tbody');let first=true;
      while(i<lines.length&&lines[i].startsWith('|')){if(!/^\|[-:| ]+\|$/.test(lines[i])){const row=node('tr');for(const cell of lines[i].split(/(?<!\\)\|/).slice(1,-1))row.append(node(first?'th':'td','',clean(cell.trim())));(first?head:body).append(row);first=false;}i++;}i--;table.append(head,body);wrap.append(table);target.append(wrap);continue;}
    const heading=line.match(/^(#{1,3})\s+(.*)/);if(heading){target.append(node(heading[1].length===1?'h3':heading[1].length===2?'h4':'h5','',clean(heading[2])));continue;}
    const url=line.trim().match(/^<(https?:\/\/[^>]+)>$/);if(url&&safeURL(url[1])){const link=node('a','source-link','출처 원문 열기 ↗');link.href=safeURL(url[1]);link.target='_blank';link.rel='noopener noreferrer';target.append(link);continue;}
    target.append(node(line.startsWith('>')?'blockquote':'p','',clean(line.replace(/^>\s?/,''))));
  }
}
async function serverDownload(kind){
  if(!state.currentPlan)return;const response=await fetch(`/plans/${state.currentPlan.plan_id}/export/${kind}`);if(!response.ok){const body=await response.json();throw new Error(readableError(body.detail));}
  download(await response.blob(),`${state.currentPlan.title}.${kind==='csv'?'csv':'md'}`,response.headers.get('Content-Type'));
}
function applyPreset(name){
  const counts=name==='evidence'?[2,3,3]:name==='light'?[1,1,0]:[0,0,0];['statistics','services','research'].forEach((key,i)=>$('#min-'+key).value=counts[i]);
  $('#apply-conditions').checked=true;$('#preset-feedback').textContent=`다음 질문에 적용할게요: 통계 ${counts[0]} · 서비스 ${counts[1]} · 논문 ${counts[2]}. 기존 검색어·기간은 유지해요. 부족한 자료는 알려드릴게요.`;
  if(!$('#message').value)$('#message').value=name==='reuse'?'기존에 확인한 자료를 바탕으로 다음 기획 방향을 제안해줘.':`기획할 문제: ${state.project.issue}\n선택한 대상을 고려해 필요한 공공자료를 찾아줘. 지정한 자료별 최소 개수는 유지해줘.`;
  document.querySelectorAll('[data-preset]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.preset===name)));
  state.lastUiError=null;state.pendingSearchOptions='period';state.showConversationSettings=false;renderConversationActions();
}
function applyPeriod(period){
  const ymd=localKST(new Date().toISOString()).slice(0,10);$('#date-to').value=period==='all'?'':ymd;
  const prior=new Date(`${Number(ymd.slice(0,4))-3}${ymd.slice(4)}T12:00:00+09:00`);
  // 윤년의2월29일은 해당 연도의2월28일로 맞춰 유효한 날짜만 넣는다.
  if(period!=='all'&&localKST(prior.toISOString()).slice(5,7)!==ymd.slice(5,7))prior.setUTCDate(prior.getUTCDate()-1);
  $('#date-from').value=period==='all'?'':localKST(prior.toISOString()).slice(0,10);
  $('#apply-conditions').checked=true;$('#preset-feedback').textContent=period==='all'?'기간 제한 없이 살펴볼게요.':'오늘 기준 최근 3년으로 살펴볼게요. 날짜가 불명확한 자료는 제외될 수 있어요.';
  updateRangeLabel();
  state.lastUiError=null;state.pendingSearchOptions='ready';state.showConversationSettings=false;renderConversationActions();
}
function searchWithSelectedOptions(){
  $('#apply-conditions').checked=true;return askFromChoice($('#message').value.trim()||`기획 문제: ${state.project.issue}\n현재 선택한 자료 조건으로 필요한 근거를 찾아줘.`);
}
function inputLabel(text,type,value='',required=true) {
  const label=node('label','',text);const input=node('input');input.type=type;input.value=value;input.required=required;input.setAttribute('aria-label',text);label.append(input);return {label,input};
}
function addSlot(day='',start='11:00',end='12:20') {
  invalidateSchedule();
  const row=node('div','slot-row');const fields=[inputLabel('작업 날짜','date',day),inputLabel('시작','time',start),inputLabel('종료','time',end)];
  fields.forEach(({label})=>row.append(label));row.append(button('삭제',()=>{if(state.busy)return;if($('#slot-list').children.length>1){invalidateSchedule();row.remove();}else notice('가용 시간대는 하나 이상 필요합니다.','warning');}));$('#slot-list').append(row);
}
function addTask(saved=null) {
  invalidateSchedule();
  const ordinal=++state.taskCounter,id=saved?.id||`W${String(ordinal).padStart(2,'0')}`;const row=node('div','task-row');row.dataset.taskId=id;
  const name=inputLabel('작업 '+ordinal+' 이름','text',saved?.name??(ordinal===1?'초안 검토':''));name.input.placeholder='예: 자료 조사';name.input.maxLength=160;name.input.dataset.field='task_name';
  const phaseLabel=node('label','','진행 단계');const phase=node('select');phase.setAttribute('aria-label','작업 '+ordinal+' 진행 단계');for(const value of ['문제 정의','자료 조사','아이디어 비교·선정','요구사항 작성','기획 검증'])phase.append(new Option(value,value));phase.value=saved?.phase||(ordinal===1?'기획 검증':'문제 정의');phase.dataset.field='phase';phaseLabel.append(phase);
  const minutes=inputLabel('필요한 시간 (분)','number',saved?.minutes??(ordinal===1?'120':'30'));minutes.input.min=1;minutes.input.max=480;minutes.input.dataset.field='estimated_minutes';
  const deps=node('label','','먼저 끝낼 작업');const select=node('select');select.multiple=true;select.size=2;select.dataset.field='dependency';select.setAttribute('aria-label','작업 '+ordinal+' 전에 끝낼 작업');select._restore=saved?.dependency||null;select.addEventListener('change',()=>{select._restore=null;});deps.append(select,node('span','small muted','선택하지 않으면 바로 시작해요.'));
  name.input.addEventListener('input',updateTaskDependencies);
  row.append(name.label,phaseLabel,minutes.label,deps,button('작업 삭제',()=>{if(state.busy)return;if($('#task-list').children.length>1){invalidateSchedule();row.remove();updateTaskDependencies();}else notice('작업은 하나 이상 필요합니다.','warning');}));$('#task-list').append(row);updateTaskDependencies();
}
function updateTaskDependencies(){
  const rows=[...$('#task-list').children];
  for(const row of rows){const select=row.querySelector('[data-field=dependency]'),chosen=new Set(select._restore||[...select.selectedOptions].map(option=>option.value));select.replaceChildren();
    rows.forEach((other,index)=>{if(other===row)return;const name=other.querySelector('[data-field=task_name]').value.trim()||'이름 없는 작업';const option=new Option('작업 '+(index+1)+' · '+name,other.dataset.taskId);option.selected=chosen.has(option.value);select.append(option);});
    if(!select.options.length){const empty=new Option('다른 작업을 추가하면 선택할 수 있어요.','');empty.disabled=true;select.append(empty);}
  }
}
function invalidateSchedule(){if(!state.pending)return;state.pending=null;$('#schedule-result').prepend(node('p','notice warning','일정 입력이 바뀌었습니다. 다시 배치한 뒤 저장해 주세요.'));renderWorkflow();syncButtons();}
function readSchedule() {
  const available_slots=[...$('#slot-list').children].map(row=>{const inputs=row.querySelectorAll('input');return {start_at:slotISO(inputs[0].value,inputs[1].value),end_at:slotISO(inputs[0].value,inputs[2].value)};});
  const value={available_slots,daily_limit_minutes:Number($('#daily-limit').value)};
  if($('input[name=work-mode]:checked').value==='manual')value.tasks=[...$('#task-list').children].map(row=>({task_id:row.dataset.taskId,phase:row.querySelector('[data-field=phase]').value,task_name:row.querySelector('[data-field=task_name]').value.trim(),estimated_minutes:Number(row.querySelector('[data-field=estimated_minutes]').value),dependency:[...row.querySelector('[data-field=dependency]').selectedOptions].map(option=>option.value).filter(Boolean)}));
  return value;
}
function wbsTable(rows) {
  const names=new Map(rows.map(row=>[row.task_id,row.task_name]));
  const wrap=node('div','table-scroll');const table=node('table');const head=node('thead');const heading=node('tr');
  for(const name of ['작업','단계','시작 · KST','종료 · KST','예상 분','선행 작업'])heading.append(node('th','',name));head.append(heading);const body=node('tbody');
  for(const item of rows){const tr=node('tr');for(const [index,text] of [item.task_name,item.phase,kst(item.start_at),kst(item.end_at),item.estimated_minutes,(item.dependency||[]).map(id=>names.get(id)||'이전 작업').join(', ')||'바로 시작'].entries())tr.append(node('td',index===2||index===3?'time-cell':'',text));body.append(tr);}table.append(head,body);wrap.append(table);return wrap;
}
function renderSchedule(result) {
  state.previewResult=result;
  const target=$('#schedule-result');target.hidden=false;target.replaceChildren();target.className='result-separator';state.pending=null;
  if(!result.schedule){target.append(node('p','notice warning',result.response));return;}
  const value=result.schedule,ready=value.status==='ready';target.append(badge(ready?'예상 일정 · 아직 저장 전':'시간이 부족해요',ready?'teal':'warning'));
  const metrics=node('div','metrics');for(const [label,count] of [['예상 작업시간',value.required_minutes],['가용 시간',value.available_minutes],[ready?'남는 시간':'부족한 시간',ready?value.unused_minutes:value.shortage_minutes]]){const box=node('div','metric');box.append(node('span','',label),node('strong','',`${count}분`));metrics.append(box);}target.append(metrics);
  if(!ready){target.append(node('p','notice warning',value.next_action));target.append(button('작업 시간과 가용 시간 조정하기 ↑',()=>focusDestination('schedule-form'),'button primary'));renderWorkflow();return;}
  state.pending=structuredClone(value.plan_payload);target.append(wbsTable(value.wbs),node('p','small muted','예상시간을 가용 슬롯으로 나누어 배치했어요. 휴식 공백은 작업시간에 포함하지 않습니다.'));
  const actions=node('div','form-actions');actions.append(button('WBS CSV 내려받기',()=>download(wbsCSV(value.wbs),'기획이음_WBS.csv','text/csv;charset=utf-8')));
  const save=button('이 계획 저장하기',()=>act('기획 문서와 일정을 저장하고 있습니다.',savePreview),'button primary');save.id='save-preview';actions.append(save);target.append(actions);renderWorkflow();syncButtons();
}
function overlapMessage(warnings) {
  if(!warnings?.length)return '';
  return `작업시간 겹침 ${warnings.length}건이 있어요. 계획은 저장됐습니다. 저장한 계획에서 함께 검토해 주세요.`;
}
async function savePreview() {
  if(!state.pending)return;
  const result=await api('/plans',{method:'POST',body:JSON.stringify(state.pending)});state.pending=null;
  $('#schedule-result').append(node('p','notice success','계획이 저장됐습니다. 저장한 결과를 열어드릴게요.'));
  notice(overlapMessage(result.overlap_warnings)||'문서와 일정을 저장했어요. 저장한 결과를 확인하거나 내려받아 보세요.',result.overlap_warnings.length?'warning':'success');
  // 저장은 한 번만 한다. 목록/상세를 다시 읽는 과정에서 실패해도 중복 저장하지 않는다.
  await loadPlans();await openPlan(result.plan.plan_id);syncButtons();
}

async function loadPlans(revision=state.revision) {
  if(!state.project)return;const data=await api(`/plans?project_id=${encodeURIComponent(state.project.project_id)}`);if(revision!==state.revision)return;
  const target=$('#plan-list');target.replaceChildren();
  for(const item of data){const card=node('article','card plan-card');card.append(node('h3','',item.title),node('p','small muted',`${kst(item.start_at)} ~ ${kst(item.end_at)}`),node('p','small',`작업 ${item.wbs.length}구간 · 자료 ${item.sources.length}개`));const actions=node('div','button-group');actions.append(button('계획 열기',()=>act('저장한 계획을 불러오고 있습니다.',()=>openPlan(item.plan_id))),button('삭제',async()=>{if(state.busy)return;if(await confirmAction('계획을 삭제할까요?',`“${item.title}” 계획을 삭제합니다. 프로젝트의 대화와 실행 기록은 유지됩니다.`))await act('계획을 삭제하고 있습니다.',async()=>{await api(`/plans/${encodeURIComponent(item.plan_id)}`,{method:'DELETE'});if(state.currentPlan?.plan_id===item.plan_id){state.currentPlan=null;$('#plan-editor').hidden=true;}await loadPlans();notice('계획을 삭제했습니다.','success');});},'button danger'));card.append(actions);target.append(card);}
  if(!data.length){const empty=node('div','empty-inline');empty.append(node('p','','아직 저장한 계획이 없어요. 기획 초안과 일정을 만든 뒤 함께 저장해 보세요.'),button('이어서 기획하기 →',followWorkflow,'button primary'));target.append(empty);}
}
async function openPlan(id) {
  persistForm();const value=await api(`/plans/${encodeURIComponent(id)}`);
  const full=await fetch(`/plans/${encodeURIComponent(id)}/export/markdown`);const markdown=full.ok?await full.text():documentMarkdown(value.document,value.sources);
  state.currentPlan=value;$('#plan-edit-title').value=value.title;$('#plan-edit-document').value=markdown;
  state.originalMarkdown=$('#plan-edit-document').value;state.planRows=[];const wrap=node('div','table-scroll');const table=node('table');const head=node('tr');for(const label of ['작업','시작 · KST','종료 · KST','배정 분'])head.append(node('th','',label));const thead=node('thead');thead.append(head);const body=node('tbody');
  for(const task of value.wbs){const tr=node('tr');tr.append(node('td','',task.task_name));const inputs=[];for(const key of ['start_at','end_at']){const td=node('td');const input=node('input','edit-time');input.type='datetime-local';input.step=60;input.required=true;input.value=localKST(task[key]);input.setAttribute('aria-label',`${task.task_name} ${key==='start_at'?'시작':'종료'}`);inputs.push(input);td.append(input);tr.append(td);}const minutes=node('td','',task.estimated_minutes);const update=()=>{const value=(Date.parse(inputs[1].value+':00+09:00')-Date.parse(inputs[0].value+':00+09:00'))/60000;minutes.textContent=Number.isInteger(value)&&value>0?value:'시간 확인';};inputs.forEach(input=>input.addEventListener('change',update));tr.append(minutes);body.append(tr);state.planRows.push({task,inputs});}table.append(thead,body);wrap.append(table);$('#plan-edit-wbs').replaceChildren(wrap);$('#plan-editor').hidden=false;moveTo('plans','plan-editor');
}
function editedRows() {
  return state.planRows.map(({task,inputs})=>{const start=inputs[0].value+':00+09:00',end=inputs[1].value+':00+09:00';const minutes=(Date.parse(end)-Date.parse(start))/60000;if(!Number.isInteger(minutes)||minutes<=0)throw new Error('각 작업의 시작·종료 시각을 확인하세요.');return {...task,start_at:start,end_at:end,estimated_minutes:minutes};});
}
async function savePlanChanges() {
  if(!state.currentPlan)return;
  const plan=state.currentPlan,changes={},title=$('#plan-edit-title').value.trim(),markdown=$('#plan-edit-document').value;
  if(title!==plan.title)changes.title=title;
  if(markdown!==state.originalMarkdown)changes.document={...plan.document,edited_markdown:markdown,content_mode:'manual_markdown',schedule_needs_review:true};
  const rows=editedRows();if(JSON.stringify(rows)!==JSON.stringify(plan.wbs)){changes.wbs=rows;changes.start_at=rows.reduce((min,item)=>Date.parse(item.start_at)<Date.parse(min)?item.start_at:min,rows[0].start_at);changes.end_at=rows.reduce((max,item)=>Date.parse(item.end_at)>Date.parse(max)?item.end_at:max,rows[0].end_at);}
  if(!Object.keys(changes).length){notice('변경한 내용이 없습니다.');return;}
  const result=await api(`/plans/${encodeURIComponent(plan.plan_id)}`,{method:'PATCH',body:JSON.stringify(changes)});await loadPlans();await openPlan(plan.plan_id);notice(overlapMessage(result.overlap_warnings)||'변경 내용을 저장했습니다.',result.overlap_warnings.length?'warning':'success');
}

async function loadLogs(revision=state.revision) {
  if(!state.project)return;const data=await api(`/logs?project_id=${encodeURIComponent(state.project.project_id)}&limit=20&offset=${state.logsOffset}`);if(revision!==state.revision)return;
  const target=$('#log-list');target.replaceChildren();
  for(const item of data){const value=button('',()=>act('실행 기록을 불러오고 있습니다.',()=>openLog(item.run_id)),'log-button');value.dataset.runId=item.run_id;value.append(badge(statusLabels[item.status]||item.status,item.status==='completed'?'teal':'warning'),node('span','small',kst(item.created_at)),node('span','small muted',`이벤트 ${item.event_count}개${item.elapsed_ms!==null?' · '+(item.elapsed_ms/1000).toFixed(1)+'초':''}`));target.append(value);}
  if(!data.length)target.append(node('p','empty-inline','아직 실행 기록이 없어요. 새 질문을 보내면 실행 과정을 기록합니다.'));
  state.logsHasNext=data.length===20;$('#logs-prev').disabled=state.logsOffset===0;$('#logs-next').disabled=!state.logsHasNext;$('#logs-page').textContent=`${Math.floor(state.logsOffset/20)+1}페이지`;
}
async function openLog(id) {
  const value=await api(`/logs/${encodeURIComponent(id)}`);const target=$('#log-detail');target.replaceChildren();
  document.querySelectorAll('.log-button').forEach(item=>item.setAttribute('aria-pressed',String(item.dataset.runId===id)));
  const head=node('div','card-head');head.append(node('h3','','실행 과정'),button('기록 삭제',async()=>{if(state.busy)return;if(await confirmAction('이 실행 기록을 삭제할까요?','해당 실행의 이벤트만 삭제합니다. 계획과 대화 Memory는 유지됩니다.'))await act('실행 기록을 삭제하고 있습니다.',async()=>{await api(`/logs/${encodeURIComponent(id)}`,{method:'DELETE'});target.replaceChildren(node('p','empty-inline','기록을 삭제했습니다.'));await loadLogs();});},'button danger'));target.append(head,node('p','small muted',kst(value.created_at)),badge(value.complete?'시작부터 종료까지 기록됨':'진행 중 또는 일부 기록','neutral'));
  if(!value.complete)target.append(node('p','notice warning','아직 실행이 끝나지 않았거나 종료 기록이 저장되지 않았습니다.'));
  const timeline=node('ol','timeline');for(const event of value.events){const li=node('li','timeline-item');li.append(node('span','sequence',event.seq));const body=node('div','event-body'),heading=node('div','event-heading');heading.append(node('strong','',eventNames[event.event_type]||event.event_type),badge(statusLabels[event.status]||event.status,event.status==='failed'||event.status==='unmet'?'warning':'neutral'));body.append(heading,node('p','small muted',`${stages[event.stage]||event.stage}${event.tool_name?' · '+event.tool_name:''} · ${event.elapsed_ms}ms`));if(event.decision_reason)body.append(node('p','small',event.decision_reason));if(event.error_code)body.append(node('p','small',`오류 코드: ${event.error_code}`));if(event.input_summary||event.output_summary){const details=node('details');details.append(node('summary','','입출력 요약 보기'),node('pre','',JSON.stringify({input:event.input_summary,output:event.output_summary},null,2)));body.append(details);}li.append(body);timeline.append(li);}target.append(timeline);
}

function followWorkflow(){
  const flow=workflowState({workspace:state.workspace,pending:state.pending,currentPlan:document.body.dataset.view==='plans'?state.currentPlan:null});
  moveTo(flow.view,flow.target);
}
$('#workflow-next').addEventListener('click',followWorkflow);
document.querySelectorAll('[data-view]').forEach(value=>value.addEventListener('click',()=>{if(!state.busy)showView(value.dataset.view);}));
$('#context-toggle').addEventListener('click',()=>{const expanded=$('#context-toggle').getAttribute('aria-expanded')!=='true';$('#context-toggle').setAttribute('aria-expanded',String(expanded));$('.page-header').classList.toggle('context-open',expanded);});
$('#chat-launcher').addEventListener('click',()=>focusComposer());
$('#new-answer').addEventListener('click',()=>{state.userScrolledDuringWait=false;focusConversation('answer',true);});
$('#composer-choices').addEventListener('click',()=>focusConversation('choices',true));
window.addEventListener('wheel',()=>{if(state.busy)state.userScrolledDuringWait=true;},{passive:true});
window.addEventListener('touchmove',()=>{if(state.busy)state.userScrolledDuringWait=true;},{passive:true});
$('#message').addEventListener('keydown',event=>{if(event.key==='Enter'&&(event.ctrlKey||event.metaKey)&&!event.isComposing&&event.keyCode!==229){event.preventDefault();if(!state.busy&&!$('#chat-form button[type=submit]').disabled)$('#chat-form').requestSubmit();}});
$('#open-project-picker').addEventListener('click',openProjectPicker);
$('#cancel-project-picker').addEventListener('click',()=>$('#project-picker').close());
$('#picker-new-project').addEventListener('click',()=>{$('#project-picker').close();showLanding();});
$('#apply-project-picker').addEventListener('click',()=>{const id=state.pickerSelection;if(!id)return;$('#project-picker').close();if(id===state.project?.project_id)return;act('선택한 프로젝트의 작업을 불러오고 있어요.',()=>loadProject(id));});
for(const id of ['new-project','empty-create'])$('#'+id).addEventListener('click',()=>showLanding());
$('.brand').addEventListener('click',event=>{event.preventDefault();showLanding();});
$('#landing-form').addEventListener('submit',event=>{event.preventDefault();const message=$('#landing-message').value.trim();if(!message)return;
  act('새 기획과 대상 후보를 준비하고 있어요. 잠시만 기다려주세요.',async()=>{
    if(state.createdFor!==message){const project=await api('/projects',{method:'POST',body:JSON.stringify({title:message.slice(0,45),issue:message})});state.createdFor=message;state.createdProjectId=project.project_id;}
    await loadProjects(state.createdProjectId);if(!state.workspace.personas)await generatePersonas();
  });
});
document.querySelectorAll('[data-starter]').forEach(value=>value.addEventListener('click',()=>{$('#landing-message').value=value.dataset.starter;$('#landing-message').focus();}));
document.querySelectorAll('[data-preset]').forEach(value=>value.addEventListener('click',()=>applyPreset(value.dataset.preset)));
document.querySelectorAll('[data-period]').forEach(value=>value.addEventListener('click',()=>applyPeriod(value.dataset.period)));
$('#generate-personas').addEventListener('click',()=>act('기획할 문제에 맞는 대상 후보를 제안하고 있어요.',generatePersonas));
$('#work-next').addEventListener('click',()=>{showView('document');$('#generate-draft').click();});
$('#schedule-template').addEventListener('click',()=>{const day=localKST(new Date(Date.now()+86400000).toISOString()).slice(0,10);$('#slot-list').replaceChildren();addSlot(day,'11:00','12:20');addSlot(day,'13:30','14:40');$('#daily-limit').value=150;notice('내일 11:00~12:20, 13:30~14:40을 넣었어요. 날짜와 시간을 확인해 주세요.');});
$('#cancel-project').addEventListener('click',()=>$('#project-dialog').close());
$('#project-form').addEventListener('submit',event=>{event.preventDefault();act('프로젝트를 만들고 있습니다.',async()=>{try{const result=await api('/projects',{method:'POST',body:JSON.stringify({title:$('#new-title').value.trim(),issue:$('#new-issue').value.trim()})});$('#project-dialog').close();$('#project-form').reset();await loadProjects(result.project_id);notice('프로젝트를 만들었습니다.','success');}catch(error){$('#project-error').textContent=error.message;$('#project-error').hidden=false;}});});
$('#chat-form').addEventListener('submit',event=>{event.preventDefault();const message=$('#message').value.trim();if(!message)return;act('AI가 요청과 자료를 확인하고 있습니다. 완료 후 실제 실행 과정을 보여드려요.',async()=>{await sendChat(message);$('#message').value='';});});
$('#condition-fields').addEventListener('input',()=>$('#apply-conditions').checked=true);
$('#sample-search').addEventListener('click',()=>{$('#message').value="검색어 '청년 고용'으로 KOSIS 통계표 후보 2개를 찾아줘. 실제 수치는 필요 없어.";$('#message').focus();});
$('#sample-memory').addEventListener('click',()=>{$('#message').value='방금 목록의 두 번째 자료 제목과 ID를 알려줘. 기존 자료를 사용하고 새로 검색하지 마.';$('#message').focus();});
$('#generate-draft').addEventListener('click',()=>act('확인한 자료를 11개 항목의 기획 초안으로 잇고 있어요.',async()=>{const result=await sendChat('기존 자료로 교육용 기획 초안을 제안해줘. 아이디어와 요구사항은 간결하게 작성해줘.','draft');if(result.draft){showView('document');notice('초안이 준비됐어요. 아이디어를 고르고 내용과 출처를 검토해 주세요.','success');scrollToElement($('#draft-content'));}}));
$('#download-draft').addEventListener('click',()=>{if(state.draft)download(state.draft.markdown,`${state.draft.document.title}.md`,'text/markdown;charset=utf-8');});
$('#add-slot').addEventListener('click',()=>{if($('#slot-list').children.length>=62){notice('시간대는 최대 62개입니다.','warning');return;}const last=$('#slot-list').lastElementChild;addSlot(last?.querySelector('input[type=date]').value||'','13:30','14:40');});
$('#add-task').addEventListener('click',()=>{if($('#task-list').children.length>=20){notice('작업은 최대 20개입니다.','warning');return;}addTask();});
document.querySelectorAll('input[name=work-mode]').forEach(value=>value.addEventListener('change',()=>{const manual=$('input[name=work-mode]:checked').value==='manual';$('#manual-work').hidden=!manual;$('#model-work-note').hidden=manual;$('#manual-work').querySelectorAll('input,select').forEach(input=>input.disabled=!manual);}));
$('#schedule-form').addEventListener('submit',event=>{event.preventDefault();act('가용 시간과 예상 작업시간을 비교하고 일정을 배치하고 있습니다.',async()=>{const schedule=readSchedule();const result=await sendChat('현재 초안의 사전기획 일정을 제안해줘.','schedule',{schedule});renderSchedule(result);moveTo('schedule','schedule-result');});});
$('#schedule-form').addEventListener('input',invalidateSchedule);
$('#refresh-plans').addEventListener('click',()=>act('계획 목록을 불러오고 있습니다.',()=>loadPlans()));
$('#close-plan').addEventListener('click',()=>{persistForm();state.currentPlan=null;$('#plan-editor').hidden=true;renderWorkflow();persistScreen();focusDestination('plan-list');});
$('#plan-edit-form').addEventListener('submit',event=>{event.preventDefault();act('변경 내용을 검사하고 저장하고 있습니다.',savePlanChanges);});
$('#download-plan').textContent='저장본 Markdown';$('#download-csv').textContent='저장본 WBS CSV';
$('#download-plan').addEventListener('click',()=>act('저장한 문서를 내려받고 있어요.',()=>serverDownload('markdown')));
$('#download-csv').addEventListener('click',()=>act('저장한 일정을 내려받고 있어요.',()=>serverDownload('csv')));
$('#refresh-logs').addEventListener('click',()=>act('실행 목록을 불러오고 있습니다.',()=>loadLogs()));
$('#logs-prev').addEventListener('click',()=>act('이전 기록을 불러오고 있습니다.',async()=>{state.logsOffset=Math.max(0,state.logsOffset-20);await loadLogs();}));
$('#logs-next').addEventListener('click',()=>act('다음 기록을 불러오고 있습니다.',async()=>{state.logsOffset+=20;await loadLogs();}));
$('#retry-load').addEventListener('click',()=>initialize());
async function initialize(){
  $('#retry-load').hidden=true;state.restoring=true;
  try{
    const response=await fetch('/static/dataset-version.json',{cache:'no-store'});
    if(response.ok){const dataset=await response.json();let persistent;try{persistent=localStorage;}catch{}
      synchronizeDatasetRevision([tabStorage,persistent],dataset.revision);
    }
  }catch{/* 오프라인/이전 배포에는 데이터 교체 표식이 없어도 복원한다. */}
  const previous=readStored(tabStorage,'gihoek.screen.v2')||(remembered()?{mode:'project',projectId:remembered(),view:'work'}:{mode:'landing'});
  if(previous.mode==='project'){document.body.classList.remove('is-landing');$('#project-title').textContent='작업을 이어 불러오고 있어요';}
  await act('프로젝트와 저장된 작업을 불러오고 있습니다.',async()=>{try{
    await loadProjects();const target=restoreScreen(previous,state.projects);
    if(target.mode==='project'){
      await loadProject(target.projectId);showView(target.view);
      if(target.view==='plans'&&target.planId){try{await openPlan(target.planId);restoreEditor();}catch{state.currentPlan=null;$('#plan-editor').hidden=true;showView('plans');notice('이전에 열었던 계획이 없어 목록으로 돌아왔어요.','warning');}}
      state.focusAfterAction=null;requestAnimationFrame(()=>window.scrollTo({top:target.scrollY,behavior:'instant'}));
    }else{document.body.classList.add('is-landing');state.focusAfterAction=null;}
  }catch(error){$('#retry-load').hidden=false;throw error;}finally{state.restoring=false;persistScreen();}});
}
// 선택지는 마지막 도우미 메시지 안으로, 입력은 플로팅으로 유지한다.
$('.page-header').append($('#chat-launcher'));
document.querySelectorAll('[data-icon]').forEach(element=>element.append(icon(element.dataset.icon)));
$('#workflow-toggle').replaceChildren(icon('checklist'));$('#back-to-top').replaceChildren(icon('up'));$('#toggle-menu').append(icon('menu'));
document.body.classList.toggle('nav-collapsed',readStored(tabStorage,'gihoek.navCollapsed',false));
$('#toggle-menu').setAttribute('aria-expanded',String(!document.body.classList.contains('nav-collapsed')));$('#toggle-menu').setAttribute('aria-label',document.body.classList.contains('nav-collapsed')?'메뉴 펼치기':'메뉴 접기');
$('#toggle-menu').addEventListener('click',()=>{const collapsed=document.body.classList.toggle('nav-collapsed');$('#toggle-menu').setAttribute('aria-expanded',String(!collapsed));$('#toggle-menu').setAttribute('aria-label',collapsed?'메뉴 펼치기':'메뉴 접기');writeStored(tabStorage,'gihoek.navCollapsed',collapsed);});
const datePicker=mountRangeCalendar({
  onResearch(range){$('#date-from').value=range.start||'';$('#date-to').value=range.end||'';$('#apply-conditions').checked=true;state.pendingSearchOptions='ready';state.showConversationSettings=false;state.lastUiError=null;updateRangeLabel();renderConversationActions();recordChoice('자료 기간: '+rangeLabel(range.start,range.end),'자료 기간을 골랐어요. 이 조건으로 자료 찾기를 눌러 시작해 보세요.');persistForm();},
  onSchedule(range){invalidateSchedule();$('#slot-list').replaceChildren();range.slots.forEach(slot=>addSlot(slot.day,slot.start,slot.end));$('#daily-limit').value=range.dailyMinutes;notice(rangeLabel(range.start,range.end)+' · 매일 '+range.dailyMinutes+'분을 넣었어요.','success');persistForm();},
});
$('#open-research-calendar').addEventListener('click',()=>datePicker.open('research',{start:$('#date-from').value,end:$('#date-to').value}));
$('.period-choice').append(button('달력에서 기간 선택',()=>datePicker.open('research',{start:$('#date-from').value,end:$('#date-to').value})));
$('#open-schedule-calendar').addEventListener('click',()=>{const days=[...$('#slot-list').querySelectorAll('input[type=date]')].map(input=>input.value).filter(Boolean).sort();datePicker.open('schedule',{start:days[0],end:days.at(-1)});});
state.conversationPanel=$('#conversation-actions');state.personaPanel=$('#persona-panel');
state.settingsPanel=$('#conversation-settings');state.workNext=$('#work-next');
state.settingsPanel.append($('#condition-summary'),$('.condition-guide'),$('.conditions'));
const searchOptions=button('선택한 조건으로 자료 찾기 →',searchWithSelectedOptions,'button primary');
const foldSettings=button('조건 선택 접기',()=>{state.showConversationSettings=false;state.settingsPanel.hidden=true;focusConversation('choices',true);},'text-button');foldSettings.dataset.noChoiceRecord='true';
state.settingsPanel.append(searchOptions,foldSettings);
state.conversationPanel.append(state.personaPanel,state.settingsPanel,state.workNext);$('.step-actions').remove();
state.conversationPanel.addEventListener('click',event=>{
  const selected=event.target.closest('button');if(!selected||selected.disabled||state.busy||selected.dataset.noChoiceRecord)return;
  let label=selected.textContent.trim(),reply='선택한 작업을 진행할게요. 결과를 확인한 뒤 다음 단계를 안내할게요.';
  if(selected.dataset.preset){label={light:'가볍게 탐색 · 통계 1개, 서비스 1개',evidence:'근거 모으기 · 통계 2개, 서비스 3개, 논문 3개',reuse:'기존 자료 활용 · 추가 자료 개수 조건 없음'}[selected.dataset.preset];reply='조사 깊이를 골랐어요. 기존 검색어와 기간은 유지해요. 기간까지 확인한 뒤 이 메시지의 자료 찾기 버튼을 눌러주세요.';}
  else if(selected.dataset.period){label=selected.dataset.period==='all'?'자료 기간: 제한 없이':'자료 기간: 최근 3년';reply='다음 요청에 적용할 기간을 골랐어요. 선택한 조건으로 자료 찾기를 눌러 조사를 시작할 수 있어요.';}
  else if(selected.closest('.persona-card')){label='기획 대상 선택: '+(selected.closest('.persona-card').querySelector('textarea')?.value||'선택한 대상');reply='이 대상으로 저장을 요청할게요. 반영되면 같은 대화에서 조사 조건을 골라볼 수 있어요.';}
  else if(/(조건|기간|조사 깊이).*(고르|골라|확인|직접)/.test(label)){reply='이 메시지 안에서 자료 종류와 기간을 골라주세요. 직접 입력하는 대신 버튼으로 진행해도 좋아요.';}
  recordChoice(label,reply);
},true);
$('#status').addEventListener('focusin',()=>notices.pause());
$('#status').addEventListener('focusout',event=>{if(!$('#status').contains(event.relatedTarget))notices.resume();});
$('#workflow-toggle').addEventListener('click',()=>setWorkflowExpanded($('#workflow-toggle').getAttribute('aria-expanded')!=='true'));
document.addEventListener('click',event=>{if(!$('#workflow-guide').contains(event.target))setWorkflowExpanded(false);});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&$('#workflow-toggle').getAttribute('aria-expanded')==='true'){setWorkflowExpanded(false);$('#workflow-toggle').focus({preventScroll:true});}});
$('#back-to-top').addEventListener('click',()=>{
  if(state.busy)state.userScrolledDuringWait=true;
  const heading=document.body.classList.contains('is-landing')?$('#landing-title'):$('#project-title');heading.tabIndex=-1;heading.focus({preventScroll:true});
  window.scrollTo({top:0,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
});
window.addEventListener('scroll',updateScrollControls,{passive:true});updateScrollControls();
let persistTimer=null;document.addEventListener('input',()=>{clearTimeout(persistTimer);persistTimer=setTimeout(()=>{persistForm();persistScreen();},300);});
document.addEventListener('change',()=>{persistForm();persistScreen();});
window.addEventListener('pagehide',()=>{persistForm();persistScreen();});
if(typeof ResizeObserver!=='undefined')new ResizeObserver(entries=>{const height=entries[0]?.target.getBoundingClientRect().height;if(height)document.documentElement.style.setProperty('--chat-composer-space',`${Math.ceil(height)+28}px`);}).observe($('#chat-form'));
addSlot();addSlot('','13:30','14:40');addTask();
if($('#startup-notice'))$('#startup-notice').hidden=true;
initialize();
