import test from 'node:test';
import assert from 'node:assert/strict';
import {workflowState,resolveView} from '../frontend/workflow.mjs';

const researched={sources:[{source_id:'S1'}],checks:{passed:true}};
const drafted={...researched,draft:{document:{},selection:null}};

test('신규 기획은 대상, 대상 선택 후에는 조사 조건으로 이어진다',()=>{
  assert.equal(workflowState().id,'persona');
  const chosen={personas:{selection:{persona:{persona_id:'P01'}}},sources:[]};
  assert.equal(workflowState({workspace:chosen}).target,'conversation-settings');
  assert.equal(workflowState({workspace:{...researched,persona_selection_required:true}}).id,'persona');
});
test('조사→초안→아이디어 검토→일정→저장 전 미리보기→저장본을 구분한다',()=>{
  assert.equal(workflowState({workspace:researched}).target,'generate-draft');
  assert.equal(workflowState({workspace:drafted}).id,'idea');
  const selected={...drafted,draft:{...drafted.draft,selection:{selected_idea_id:'I01'}}};
  assert.equal(workflowState({workspace:selected}).view,'schedule');
  assert.equal(workflowState({workspace:selected,pending:{title:'미리보기'}}).id,'preview');
  assert.equal(workflowState({workspace:selected,currentPlan:{plan_id:'P1'}}).view,'plans');
});
test('대상/아이디어 변경 후에는 이전 일정 대신 초안 재작성을 안내한다',()=>{
  const workspace={...drafted,draft_review_required:true};
  assert.equal(workflowState({workspace,pending:{title:'이전 일정'}}).target,'generate-draft');
  const route=resolveView('schedule',workspace);
  assert.equal(route.view,'document');assert.equal(route.target,'generate-draft');
  assert.match(route.reason,/다시 작성/);
});
test('자료 조건이 미충족이면 초안과 무관하게 조사 화면으로 안내한다',()=>{
  const workspace={...drafted,draft_review_required:true,checks:{passed:false}};
  assert.equal(workflowState({workspace}).target,'conversation-settings');
  assert.equal(resolveView('schedule',workspace).view,'work');
});
test('빈 문서·일정으로 이동하는 대신 필요한 준비 단계와 이유를 알려준다',()=>{
  assert.equal(resolveView('document',{}).view,'work');
  assert.equal(resolveView('document',{}).target,'conversation-actions');
  assert.equal(resolveView('document',{persona_selection_required:true}).target,'conversation-actions');
  assert.equal(resolveView('schedule',researched).target,'generate-draft');
  assert.equal(resolveView('schedule',drafted).view,'schedule'); // 기존 수동 검토 경로 유지
});
test('저장본과 실행 기록은 현재 자료가 없어도 열어볼 수 있다',()=>{
  assert.equal(resolveView('plans',{}).view,'plans');
  assert.equal(resolveView('logs',{persona_selection_required:true}).view,'logs');
  assert.equal(workflowState({workspace:{draft_review_required:true},currentPlan:{plan_id:'P1'}}).id,'saved');
  assert.equal(resolveView('unknown',{}).view,'work');
});
test('안내 계산은 선택·자료 조건·미저장 결과를 변경하지 않는다',()=>{
  const input={workspace:{...drafted,constraints:{required_terms:['청년']}},pending:{title:'아직 저장 전'}};
  const before=structuredClone(input);workflowState(input);resolveView('schedule',input.workspace);
  assert.deepEqual(input,before);
});
