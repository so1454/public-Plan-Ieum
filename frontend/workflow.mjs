// 화면 안내만 계산한다. 자료 조건 변경·모델 호출·계획 저장은 하지 않는다.
export const workflowSteps = ['기획 대상', '자료 조사', '초안 검토', '일정 배치', '계획 저장'];

export function workflowState({workspace = {}, pending = null, currentPlan = null} = {}) {
  const sources = workspace?.sources || [];
  const draft = workspace?.draft;
  const make = (id, step, title, description, view, target, label) =>
    ({id, step, title, description, view, target, label});
  // 저장본은 현재 작업 조건과 별개인 스냅샷이므로 언제든 열어 볼 수 있다.
  if (currentPlan)
    return make('saved', 4, '저장한 계획을 확인해 주세요', '문서와 작업 시간을 수정하거나 저장본을 내려받을 수 있어요.', 'plans', 'plan-editor', '저장한 결과 보기');
  if (workspace?.persona_selection_required || (!workspace?.personas && !sources.length && !draft))
    return make('persona', 0, '누구를 위한 기획인지 정해볼까요?', '대상 후보를 제안받고 카드에서 하나를 골라주세요.', 'work', 'conversation-actions', '대상 후보 살펴보기');
  if (workspace?.draft_review_required) {
    const canDraft = sources.length && workspace?.checks?.passed !== false;
    return make('review', canDraft ? 2 : 1, '바뀐 조건과 방향을 초안에 반영해 주세요', '대상·아이디어·자료 조건이 달라졌어요. 기존 저장 계획은 보관되며, 현재 초안을 다시 확인해야 일정을 만들 수 있어요.', canDraft ? 'document' : 'work', canDraft ? 'generate-draft' : 'conversation-settings', canDraft ? '초안 다시 작성하기로 이동' : '자료 조건 확인하기');
  }
  if (!sources.length || workspace?.checks?.passed === false)
    return make('research', 1, sources.length ? '부족한 자료 조건을 함께 확인해요' : '기획을 뒷받침할 자료를 찾아볼까요?', '조사 깊이와 기간을 버튼으로 골라주세요. 자료가 부족하면 검색어나 조건을 직접 선택해 바꿀 수 있어요.', 'work', 'conversation-settings', '조사 조건 고르기');
  if (pending)
    return make('preview', 4, '일정을 확인하고 계획을 저장해 주세요', '아래 미리보기는 아직 저장 전이에요. 문서와 일정은 저장 버튼을 눌러 함께 보관해요.', 'schedule', 'schedule-result', '일정 미리보기 확인하기');
  if (!draft)
    return make('draft', 2, '확인한 자료를 기획 초안으로 이어가요', '초안 만들기를 누르면 자료의 출처를 연결해 아이디어와 요구사항을 제안해요.', 'document', 'generate-draft', '초안 만들기로 이동');
  if (!draft.selection)
    return make('idea', 2, '아이디어를 고르고 초안을 검토해 주세요', '세 가지 제안 중 방향을 골라주세요. 다른 안을 선택하면 그 방향으로 초안을 다시 작성해요.', 'document', 'draft-content', '아이디어와 문서 살펴보기');
  return make('schedule', 3, '검토한 기획을 작업 일정으로 이어가요', '가용 시간 버튼을 이용해 점심·휴식을 제외한 시간을 넣고 일정을 계산해 보세요.', 'schedule', 'schedule-form', '작업 시간 정하기');
}

export function resolveView(requested, workspace = {}) {
  if (!['work', 'document', 'schedule', 'plans', 'logs'].includes(requested)) return {view: 'work'};
  if (!['document', 'schedule'].includes(requested)) return {view: requested};
  if (!workspace?.personas && !workspace?.sources?.length && !workspace?.draft)
    return {view: 'work', target: 'conversation-actions', reason: '먼저 대상 후보를 제안받거나 필요한 자료를 찾아 기획을 시작해 주세요.'};
  if (workspace?.persona_selection_required)
    return {view: 'work', target: 'conversation-actions', reason: '대상을 먼저 골라주세요. 선택한 대상을 바탕으로 자료와 기획을 이어갈게요.'};
  if (!workspace?.sources?.length)
    return {view: 'work', target: 'conversation-settings', reason: '초안에 연결할 자료가 아직 없어요. 조사 조건을 골라 자료부터 찾아볼까요?'};
  if (requested === 'schedule' && (!workspace?.draft || workspace?.draft_review_required || workspace?.checks?.passed === false)) {
    const retryResearch = workspace?.checks?.passed === false;
    return {view: retryResearch ? 'work' : 'document', target: retryResearch ? 'conversation-settings' : 'generate-draft', reason: retryResearch ? '현재 자료 조건이 아직 충족되지 않았어요. 부족한 자료를 확인한 뒤 일정을 만들 수 있어요.' : workspace?.draft_review_required ? '선택한 방향으로 초안을 다시 작성한 뒤 일정을 만들 수 있어요.' : '자료가 준비됐어요. 기획 초안을 먼저 만들어 주세요.'};
  }
  return {view: requested};
}
