import test from 'node:test';
import assert from 'node:assert/strict';
import {parseDay,shiftMonth,monthDays,chooseRange,rangeDays,buildAvailability} from '../frontend/calendar.mjs';
import {restoreScreen,readStored,writeStored,synchronizeDatasetRevision} from '../frontend/ui-state.mjs';

test('달력은 윤년·연도 경계와 실제 날짜만 처리한다',()=>{
  assert.equal(monthDays('2024-02').length,29);assert.equal(monthDays('2026-02').length,28);
  assert.equal(shiftMonth('2026-12',1),'2027-01');assert.equal(shiftMonth('2026-01',-1),'2025-12');
  assert.throws(()=>parseDay('2026-02-29'));assert.throws(()=>parseDay('2026-13-01'));
});
test('시작·종료를 역순으로 눌러도 정렬하고 세 번째 클릭은 새 기간을 시작한다',()=>{
  const first=chooseRange({},'2026-11-25'),second=chooseRange(first,'2026-11-23');
  assert.deepEqual(second,{start:'2026-11-23',end:'2026-11-25'});
  assert.deepEqual(chooseRange(second,'2026-12-01'),{start:'2026-12-01',end:null});
  assert.deepEqual(rangeDays(second.start,second.end),['2026-11-23','2026-11-24','2026-11-25']);
  assert.equal(rangeDays('2026-11-23','2026-11-23').length,1);
});
test('3일 범위의 오전·오후 시간은 점심을 포함하지 않고6개 슬롯으로 만든다',()=>{
  const built=buildAvailability('2026-11-23','2026-11-25',[{start:'11:00',end:'12:20'},{start:'13:30',end:'14:40'}]);
  assert.equal(built.slots.length,6);assert.equal(built.dailyMinutes,150);
  assert.deepEqual(built.slots.slice(0,2),[{day:'2026-11-23',start:'11:00',end:'12:20'},{day:'2026-11-23',start:'13:30',end:'14:40'}]);
});
test('잘못된 시간·겹침·뒤집힌 범위·서버 슬롯 상한을 넘으면 적용하지 않는다',()=>{
  assert.throws(()=>buildAvailability('2026-11-23','2026-11-24',[{start:'14:00',end:'13:00'}]));
  assert.throws(()=>buildAvailability('2026-11-23','2026-11-24',[{start:'25:00',end:'26:00'}]));
  assert.throws(()=>buildAvailability('2026-11-23','2026-11-24',[{start:'11:00',end:'12:20'},{start:'12:00',end:'13:30'}]));
  assert.throws(()=>rangeDays('2026-11-25','2026-11-23'));
  assert.throws(()=>buildAvailability('2026-11-01','2026-12-10',[{start:'11:00',end:'12:20'},{start:'13:30',end:'14:40'}]));
});
test('새로고침 대상은 같은 프로젝트의 메뉴·열린 계획·스크롤 위치다',()=>{
  const value={mode:'project',projectId:'P1',view:'plans',planId:'A1',scrollY:455};
  assert.deepEqual(restoreScreen(value,[{project_id:'P1'}]),value);
  assert.deepEqual(restoreScreen({...value,view:'unknown',scrollY:-50},[{project_id:'P1'}]),{...value,view:'work',scrollY:0});
});
test('프로젝트 삭제·처음 화면 선택·손상된 저장값은 안전하게 처리한다',()=>{
  assert.deepEqual(restoreScreen({projectId:'deleted'},[{project_id:'P1'}]),{mode:'landing'});
  assert.deepEqual(restoreScreen({mode:'landing'},[{project_id:'P1'}]),{mode:'landing'});
  assert.equal(readStored({getItem:()=>'{broken'},'screen'),null);
  assert.equal(writeStored({setItem(){throw Error('quota');}},'screen',{}),false);
});

test('데이터 교체는 앱의 이전 임시값만 비우고 같은 버전의 새 작업은 유지한다',()=>{
  const data=new Map([['gihoek.form.old','old'],['gihoek.selectedProject','old'],['other.app','keep']]);
  const storage={get length(){return data.size;},key:i=>[...data.keys()][i],getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)};
  assert.equal(synchronizeDatasetRevision([storage],'demo-v1'),true);
  assert.equal(data.get('other.app'),'keep');assert.equal(data.has('gihoek.form.old'),false);
  storage.setItem('gihoek.form.new','new');
  assert.equal(synchronizeDatasetRevision([storage],'demo-v1'),false);
  assert.equal(data.get('gihoek.form.new'),'new');
  assert.equal(synchronizeDatasetRevision([storage],null),false);
  assert.equal(synchronizeDatasetRevision([undefined],'demo-v1'),false);
});
