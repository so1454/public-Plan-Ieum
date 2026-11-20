// 표시용 문단 정리와 상태 판정. 원문 Memory/출처/조건은 변경하지 않는다.
// 버튼 선택 내역은 브라우저 세션의 표시 기록이며 모델 Memory에 넣지 않는다.
export function conversationTimeline(turns = [], choices = []) {
  const valid = choices.filter(item => item && typeof item.label === 'string' && typeof item.reply === 'string').slice(-40);
  const items = [];
  const appendChoices = anchor => {
    for (const item of valid.filter(value => value.afterRun === anchor)) {
      items.push({role:'user', text:item.label, selection:true});
      if (item.reply) items.push({role:'assistant', text:item.reply, selection:true});
    }
  };
  appendChoices(null);
  for (const turn of turns) {
    items.push({role:'user',text:turn.user},{role:'assistant',text:turn.assistant});
    if (turn.run_id) appendChoices(turn.run_id);
  }
  return items;
}

export function chatParagraphs(value) {
  const text=String(value??'').replace(/\r\n/g,'\n').trim();
  if(!text)return [];
  const lines=text.replace(/\s+(?=\d+[.)]\s)/g,'\n').replace(/\s+-\s+(?=(?:article_id|제목|출처|발행|날짜 정밀도|source_url)\s*[:/])/g,'\n- ').split(/\n+/);
  const blocks=[];
  for(const line of lines){
    const sentences=line.trim().split(/(?<=[.!?])\s+(?=[가-힣A-Z“"])/);
    let current='';
    for(const sentence of sentences){
      if(current&&current.length+sentence.length>150){blocks.push(current);current=sentence;}
      else current+=(current?' ':'')+sentence;
    }
    if(current)blocks.push(current);
  }
  return blocks;
}

export function conversationStage(workspace,lastRun){
  if(workspace?.persona_selection_required)return 'persona';
  if(!workspace?.personas&&!workspace?.sources?.length&&!lastRun)return 'start';
  const errors=lastRun?.errors||[];
  if(errors.some(e=>e.code?.startsWith('REQUEST_ANALYSIS_'))||lastRun?.execution_budget?.stop_reason==='analysis_error')return 'analysis_error';
  if(errors.some(e=>['AUTH_ERROR','API_KEY_MISSING','RATE_LIMIT','GMS_AUTH_ERROR','GMS_CONFIG_MISSING'].includes(e.code)))return 'blocked';
  if(errors.some(e=>['GMS_TIMEOUT','GMS_CONNECTION_ERROR','GMS_API_ERROR'].includes(e.code)))return 'connection';
  if(workspace?.draft_review_required)return 'review';
  if(errors.some(e=>e.code==='NO_RESULTS')||Object.values(lastRun?.checks?.missing_counts||{}).some(n=>n>0))return 'missing';
  if(!workspace?.sources?.length)return lastRun?'missing':'search';
  return workspace?.draft?'draft':'sources';
}

export function suggestedKeywords(issue,title=''){
  const ignore=new Set(['관련','프로젝트','기획','싶어요','합니다','위한','어떤','필요한','있도록','하고','정보를','싶어','추가로','모든','하는','경우']);
  return [...new Set((title+' '+issue).replace(/[^가-힣a-zA-Z0-9 ]/g,' ').split(/\s+/)
    .filter(v=>v.length>=2&&v.length<=12&&!ignore.has(v)))].slice(0,4);
}

export function clarificationKinds(text=''){
  // 문서 전체의 '지역', '필요'만 보고 이미 끝난 조사 질문을 다시 만들지 않는다.
  const asks=text.split(/[\n.!?]+/).filter(line=>/(알려|명시|선택|정해|정하|입력).{0,30}(주세요|까요|세요)|(어떤|어느).{0,70}(까요|인가요|주세요)/.test(line));
  const matches=pattern=>asks.some(line=>pattern.test(line));
  return [matches(/지역|공간|장소/)?'region':null,matches(/기간|최근|날짜/)?'period':null,
          matches(/자료 유형|우선순위|최소.{0,5}(개수|건수)/)?'types':null].filter(Boolean);
}
