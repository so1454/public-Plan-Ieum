import test from 'node:test';
import assert from 'node:assert/strict';
import {safeURL,kst,localKST,slotISO,wbsCSV,documentMarkdown,readableError} from '../frontend/helpers.mjs';

test('출처 링크의 프로토콜과 인증정보를 검사한다',()=>{
  assert.equal(safeURL('javascript:alert(1)'),null);
  assert.equal(safeURL('/relative'),null);
  assert.equal(safeURL('https://user:pass@example.com'),null);
  assert.equal(safeURL('https://kosis.kr/table'),'https://kosis.kr/table');
});
test('호스트 시간대와 무관하게 KST를 표시한다',()=>{
  assert.equal(localKST('2026-11-20T02:00:00Z'),'2026-11-20T11:00');
  assert.match(kst('2026-11-20T02:00:00Z'),/11:00/);
  assert.equal(slotISO('2026-11-20','13:30'),'2026-11-20T13:30:00+09:00');
  assert.throws(()=>slotISO('2026-02-30','11:00'));
  assert.throws(()=>slotISO('2026-11-20','25:00'));
});
test('CSV는 BOM·인용부호·개행을 유지하고 Excel 수식을 비활성화한다',()=>{
  const value=wbsCSV([{task_id:'W1',phase:'검토',task_name:' =HYPERLINK("bad")',start_at:'2026-11-20T02:00:00Z',end_at:'2026-11-20T02:30:00Z',estimated_minutes:30,dependency:[],deliverable:'줄1\n줄2',status:'예정'}]);
  assert.equal(value.charCodeAt(0),0xFEFF);
  assert.ok(value.includes('"\' =HYPERLINK(""bad"")"'));
  assert.ok(value.includes('2026-11-20 11:00'));
  assert.ok(value.includes('\r\n'));
  assert.ok(value.includes('"줄1\n줄2"'));
});
test('직접 수정한 문서를 내려받을 때 그대로 사용한다',()=>{
  assert.equal(documentMarkdown({title:'초안',edited_markdown:'# 직접 수정'}),'# 직접 수정');
  assert.match(documentMarkdown({title:'초안',ideas:[],requirements:[],follow_up:[]}),/교육용 부분 초안/);
});
test('422 오류에서 입력값 대신 필드와 메시지를 표시한다',()=>{
  assert.equal(readableError([{loc:['body','schedule','available_slots',0,'start_at'],msg:'Value error, 시각 확인',input:'비밀'}]),'시작 시각: 시각 확인');
});
