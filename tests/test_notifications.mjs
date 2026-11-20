import test from 'node:test';
import assert from 'node:assert/strict';
import {createNoticeController} from '../frontend/notifications.mjs';

function fixture(){
  const pending=new Map(),view={visible:false},delays=[];let id=0;
  const control=createNoticeController({show:(message,kind)=>Object.assign(view,{visible:true,message,kind}),hide:()=>{view.visible=false;},schedule:(callback,delay)=>{pending.set(++id,callback);delays.push(delay);return id;},cancel:key=>pending.delete(key)});
  return {control,pending,view,delays};
}
test('성공·경고·실패 알림은 유한 시간 뒤 닫힌다',()=>{
  for(const kind of ['success','warning','error','']){const {control,pending,view,delays}=fixture();control.notify('결과',kind);assert.equal(view.visible,true);assert.ok(delays[0]>=3500&&delays[0]<=6000);[...pending.values()][0]();assert.equal(view.visible,false);}
});
test('새 결과가 뜨면 이전 타이머가 새 알림을 닫지 않는다',()=>{
  const {control,pending,view}=fixture();control.notify('이전 실패','error');const stale=[...pending.values()][0];control.notify('새 성공','success');stale();assert.equal(view.visible,true);assert.equal(view.message,'새 성공');assert.equal(pending.size,1);
});
test('읽는 동안 멈추고 떠나면 다시 자동 닫기를 예약한다',()=>{
  const {control,pending,view}=fixture();control.notify('설명');const queued=[...pending.values()][0];control.pause();assert.equal(pending.size,0);queued();assert.equal(view.visible,true);control.resume();assert.equal(pending.size,1);[...pending.values()][0]();assert.equal(view.visible,false);
});
test('직접 닫기와 빈 알림은 타이머를 정리한다',()=>{
  const {control,pending,view}=fixture();control.notify('성공');control.dismiss();assert.equal(pending.size,0);control.resume();assert.equal(pending.size,0);control.notify('다시');control.notify('');assert.equal(view.visible,false);assert.equal(pending.size,0);
});
