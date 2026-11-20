export function safeURL(value) {
  if (typeof value !== 'string' || !/^https?:\/\//i.test(value)) return null;
  try { const url = new URL(value); return !url.username && !url.password ? url.href : null; }
  catch { return null; }
}

export function kst(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '시각 미확인';
  return new Intl.DateTimeFormat('ko-KR', {timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(date);
}

export function localKST(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) throw new Error('시각을 확인하세요.');
  const shifted = new Date(date.getTime()+9*60*60*1000);
  return shifted.toISOString().slice(0,16);
}

export function slotISO(day, time) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || !/^\d{2}:\d{2}$/.test(time)) throw new Error('날짜와 시간을 입력하세요.');
  const result = `${day}T${time}:00+09:00`;
  if (Number.isNaN(Date.parse(result))) throw new Error('올바른 날짜와 시간을 입력하세요.');
  if (localKST(result)!==`${day}T${time}`) throw new Error('올바른 날짜와 시간을 입력하세요.');
  return result;
}

function csvCell(value) {
  let text = String(value ?? '');
  if (/^[\s]*[=+\-@]/.test(text) || /^[\t\r]/.test(text)) text = "'"+text;
  return '"'+text.replaceAll('"','""')+'"';
}

export function wbsCSV(rows) {
  const header = ['작업 ID','단계','작업명','시작 시각(KST)','종료 시각(KST)','예상 분','선행 작업','산출물','상태'];
  const values = rows.map(row => [row.task_id,row.phase,row.task_name,localKST(row.start_at).replace('T',' '),localKST(row.end_at).replace('T',' '),row.estimated_minutes,(row.dependency||[]).join(', '),row.deliverable,row.status]);
  return '\uFEFF'+[header,...values].map(row=>row.map(csvCell).join(',')).join('\r\n');
}

export function documentMarkdown(document, sources=[]) {
  if (typeof document.edited_markdown === 'string') return document.edited_markdown;
  const lines = [`# ${document.title||'기획 초안'}`,'> 교육용 부분 초안 · AI 제안 · 사용자 검토 필요',
    '## 사업 개요',document.overview||'', '## 문제·대상 가설',document.problem_hypothesis||'',document.target_hypothesis||'', '## 아이디어'];
  for (const idea of document.ideas||[]) lines.push(`### ${idea.idea_id} ${idea.title}`,idea.description,`참고 자료: ${(idea.source_ids||[]).join(', ')}`);
  lines.push(`선택 제안: ${document.selected_idea_id||'미정'}`,document.selection_reason||'','## 요구사항');
  for (const item of document.requirements||[]) lines.push(`### ${item.requirement_id} · ${item.priority}`,item.description,`검증 기준(제안): ${item.acceptance}`,`참고 자료: ${(item.source_ids||[]).join(', ')}`);
  lines.push('## 후속 검토',...(document.follow_up||[]).map(value=>'- '+value),'## 출처');
  for (const source of sources) lines.push(`- ${source.source_id} · ${source.title} · ${source.source_url}`);
  return lines.join('\n\n');
}

export function readableError(detail) {
  if (typeof detail === 'string') return detail;
  if(detail&&typeof detail.safe_message==='string')return detail.safe_message;
  if (!Array.isArray(detail)) return '요청을 처리하지 못했습니다. 다시 확인해 주세요.';
  const names={title:'제목',issue:'기획할 문제',document:'기획 문서',available_slots:'가용 시간대',daily_limit_minutes:'일별 한도',tasks:'작업',estimated_minutes:'예상 분',date_from:'시작 기간',date_to:'종료 기간',wbs:'작업 일정',start_at:'시작 시각',end_at:'종료 시각'};
  return detail.slice(0,5).map(item=>{
    const field=[...(item.loc||[])].reverse().find(key=>names[key]);
    const message=String(item.msg||'입력값을 확인하세요.').replace(/^Value error, /,'');
    return `${field?names[field]+': ':''}${message}`;
  }).join('\n');
}
