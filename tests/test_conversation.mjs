import test from 'node:test';
import assert from 'node:assert/strict';
import {chatParagraphs,conversationStage,suggestedKeywords,clarificationKinds,conversationTimeline} from '../frontend/conversation.mjs';

test('문단·목록을 읽기 좋게 나누되 URL과 출처ID는 유지한다',()=>{
  const original='확인한 자료입니다. 1) 첫 번째 자료 - article_id: ART001 - 제목: 충전소 안내 - source_url: https://example.org/a?q=one.two\n\n다음 단계입니다.';
  const paragraphs=chatParagraphs(original);
  assert.ok(paragraphs.length>=4);
  assert.ok(paragraphs.some(p=>p.includes('https://example.org/a?q=one.two')));
  assert.ok(paragraphs.some(p=>p.includes('ART001')));
  assert.equal(original.includes('\n\n'),true);
});
test('긴 답변의 문장 사이를 문단으로 나누고 HTML은 실행하지 않는다',()=>{
  const value=chatParagraphs(('자료를 확인하고 다음 방향을 검토합니다. ').repeat(20)+'<script>bad()</script>');
  assert.ok(value.length>3);
  assert.ok(value.join(' ').includes('<script>bad()</script>'));
});
test('대상 미선택 시 자료 요청보다 대상 선택을 먼저 안내한다',()=>{
  assert.equal(conversationStage({persona_selection_required:true,sources:[]},null),'persona');
  assert.equal(conversationStage({sources:[]},null),'start');
});
test('자료 부족과 인증·통신 실패를 구분해 반복 조회를 부추기지 않는다',()=>{
  const workspace={sources:[]};
  assert.equal(conversationStage(workspace,{errors:[{code:'NO_RESULTS'}]}),'missing');
  assert.equal(conversationStage(workspace,{errors:[{code:'AUTH_ERROR'}]}),'blocked');
  assert.equal(conversationStage(workspace,{errors:[{code:'RATE_LIMIT'}]}),'blocked');
  assert.equal(conversationStage(workspace,{errors:[{code:'GMS_TIMEOUT'}]}),'connection');
});
test('부분 자료가 있어도 부족한 유형과 초안 재검토를 안내한다',()=>{
  const workspace={sources:[{source_id:'S1'}]};
  assert.equal(conversationStage(workspace,{checks:{missing_counts:{research:2}}}),'missing');
  assert.equal(conversationStage({...workspace,draft_review_required:true},{}),'review');
  assert.equal(conversationStage(workspace,{}),'sources');
  assert.equal(conversationStage({...workspace,draft:{}},{}),'draft');
});
test('상태 판정은 저장된 조건이나 자료를 변경하지 않는다',()=>{
  const workspace={sources:[],constraints:{required_terms:['청년'],date_from:'2023-11-19'}};
  const before=JSON.stringify(workspace);
  conversationStage(workspace,{checks:{missing_counts:{statistics:1}}});
  assert.equal(JSON.stringify(workspace),before);
});
test('키워드는 기획 입력에서만 제안하고 자동 실행하거나 임의 출처를 만들지 않는다',()=>{
  const words=suggestedKeywords('전기차 충전소 접근성을 개선하고 싶어요','전기차 프로젝트');
  assert.ok(words.includes('전기차'));assert.ok(words.includes('충전소'));assert.ok(words.length<=4);
  assert.equal(words.includes('프로젝트'),false);assert.equal(words.includes('싶어요'),false);
});
test('복원된 대화의 지역·기간·자료 우선순위 질문도 선택지 안내로 연결한다',()=>{
  assert.deepEqual(clarificationKinds('검색 지역/공간을 명시해 주세요. 최근3년 자료인지 기간을 정해 주세요. 자료 유형 우선순위를 알려주세요.'),['region','period','types']);
  assert.deepEqual(clarificationKinds('조회한 논문은 지역 교통시설에 관한 연구입니다.'),[]);
  assert.deepEqual(clarificationKinds('지역 서비스의 효과는 추가 검증이 필요합니다. 아이디어 선택 제안: I01. 자료 기간 2026년.'),[]);
  assert.deepEqual(clarificationKinds('지역 서비스 분석입니다. 사용할 자료 기간을 알려주세요.'),['period']);
});
test('자연어 조건 해석 실패는 자료 없음과 구분해 명시 조건 경로를 안내한다',()=>{
  assert.equal(conversationStage({sources:[]},{errors:[{code:'REQUEST_ANALYSIS_FORMAT'}]}),'analysis_error');
  assert.equal(conversationStage({sources:[]},{execution_budget:{stop_reason:'analysis_error'}}),'analysis_error');
});

test('버튼 선택과 안내를 실제 대화 사이에 순서대로 표시한다',()=>{
  const turns=[{run_id:'R1',user:'자료 찾아줘',assistant:'자료를 찾았어요'},{run_id:'R2',user:'초안 요청',assistant:'초안 결과'}];
  const choices=[{afterRun:'R1',label:'이 자료로 기획 초안 만들기',reply:'초안을 요청할게요.'}];
  const timeline=conversationTimeline(turns,choices);
  assert.deepEqual(timeline.map(x=>x.text),['자료 찾아줘','자료를 찾았어요','이 자료로 기획 초안 만들기','초안을 요청할게요.','초안 요청','초안 결과']);
  assert.equal(timeline[2].selection,true);assert.equal(timeline[4].selection,undefined);
});
test('처음 선택·다른 프로젝트·잘못된 표시 내역을 구분하고 원문을 바꾸지 않는다',()=>{
  const turns=[{run_id:'R1',user:'원문',assistant:'답변'}],choices=[{afterRun:null,label:'가볍게 탐색',reply:'선택 안내'},{afterRun:'other-project',label:'다른 기획',reply:'제외'},null,{label:42}];
  const original=JSON.stringify({turns,choices});const timeline=conversationTimeline(turns,choices);
  assert.equal(timeline[0].text,'가볍게 탐색');assert.ok(!timeline.some(x=>x.text==='다른 기획'));
  assert.equal(JSON.stringify({turns,choices}),original);
});
