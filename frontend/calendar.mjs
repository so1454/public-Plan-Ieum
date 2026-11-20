import {icon} from './icons.mjs';
export function dateKey(value){return value.toISOString().slice(0,10);}
export function parseDay(value){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(value||''))throw new Error('날짜를 확인해 주세요.');
  const result=new Date(value+'T00:00:00Z');if(!Number.isFinite(+result)||dateKey(result)!==value)throw new Error('날짜를 확인해 주세요.');return result;
}
export function shiftMonth(month,offset){const day=parseDay(month+'-01');day.setUTCMonth(day.getUTCMonth()+offset);return dateKey(day).slice(0,7);}
export function monthDays(month){const start=parseDay(month+'-01'),end=parseDay(shiftMonth(month,1)+'-01');return Array.from({length:(end-start)/86400000},(_,i)=>dateKey(new Date(+start+i*86400000)));}
export function chooseRange(range,day){
  parseDay(day);
  if(!range.start||range.end)return {start:day,end:null};
  return day<range.start?{start:day,end:range.start}:{start:range.start,end:day};
}
export function rangeDays(start,end,limit=36600){
  const first=parseDay(start),last=parseDay(end),count=(last-first)/86400000+1;
  if(count<1)throw new Error('종료일은 시작일보다 빠를 수 없어요.');
  if(count>limit)throw new Error('선택한 기간이 너무 길어요. 더 짧은 기간을 골라주세요.');
  return Array.from({length:count},(_,i)=>dateKey(new Date(+first+i*86400000)));
}
export function buildAvailability(start,end,blocks){
  const minutes=value=>{if(!/^\d{2}:\d{2}$/.test(value))throw new Error('작업 시간을 확인해 주세요.');const [h,m]=value.split(':').map(Number);if(h>23||m>59)throw new Error('작업 시간을 확인해 주세요.');return h*60+m;};
  if(!blocks.length)throw new Error('작업할 시간대를 골라주세요.');
  const sorted=blocks.map(block=>({...block,a:minutes(block.start),b:minutes(block.end)})).sort((a,b)=>a.a-b.a);
  sorted.forEach((block,i)=>{if(block.a>=block.b)throw new Error('종료 시간은 시작 시간보다 늦게 골라주세요.');if(i&&block.a<sorted[i-1].b)throw new Error('작업 시간대가 서로 겹쳐요. 시간을 조정해 주세요.');});
  const days=rangeDays(start,end,Math.floor(62/blocks.length));
  return {slots:days.flatMap(day=>sorted.map(block=>({day,start:block.start,end:block.end}))),dailyMinutes:sorted.reduce((sum,block)=>sum+block.b-block.a,0)};
}
export function rangeLabel(start,end){return start&&end?start.replaceAll('-','.')+' – '+end.replaceAll('-','.'):start?start.replaceAll('-','.')+'부터':'기간 제한 없음';}

export function mountRangeCalendar({onResearch,onSchedule}){
  const $=selector=>document.querySelector(selector),dialog=$('#date-range-dialog');
  let mode='research',range={start:null,end:null},month='',active='';
  const make=(tag,text,className='')=>{const el=document.createElement(tag);if(text!==null)el.textContent=text;if(className)el.className=className;return el;};
  function blocks(){return [{start:$('#range-time-start').value,end:$('#range-time-end').value},...($('#range-afternoon').checked?[{start:$('#range-time-start-2').value,end:$('#range-time-end-2').value}]:[])];}
  function update(){
    $('#range-preview').textContent=range.start?(range.end?rangeLabel(range.start,range.end):range.start+' · 종료일을 골라주세요.'):'시작일과 종료일을 차례로 골라주세요.';
    $('#range-error').textContent='';$('#range-apply').disabled=!range.end;
    $('#range-time-second').hidden=!$('#range-afternoon').checked;
    if(mode==='schedule'&&range.end){try{const built=buildAvailability(range.start,range.end,blocks());$('#range-error').textContent='매일 '+built.dailyMinutes+'분 · 총 '+built.slots.length+'개 시간대. 현재 시간대를 이 설정으로 바꿉니다.';}catch(error){$('#range-error').textContent=error.message;$('#range-apply').disabled=true;}}
  }
  function render(){
    const wrap=$('#range-months');wrap.replaceChildren();
    for(const offset of [0,1]){
      const ym=shiftMonth(month,offset),section=make('section',null,'calendar-month');const [year,mon]=ym.split('-');
      section.append(make('h3',year+'년 '+Number(mon)+'월'));
      const grid=make('div',null,'calendar-grid');grid.setAttribute('role','grid');grid.setAttribute('aria-label',year+'년 '+Number(mon)+'월');
      const header=make('div',null,'calendar-week');header.setAttribute('role','row');
      for(const name of ['일','월','화','수','목','금','토']){const item=make('span',name);item.setAttribute('role','columnheader');header.append(item);}grid.append(header);
      const dates=monthDays(ym),padding=parseDay(dates[0]).getUTCDay();let row;
      for(let i=0;i<Math.ceil((padding+dates.length)/7)*7;i++){
        if(i%7===0){row=make('div',null,'calendar-week');row.setAttribute('role','row');grid.append(row);}
        const cell=make('div',null,'calendar-cell');cell.setAttribute('role','gridcell');row.append(cell);
        const day=dates[i-padding];if(!day)continue;
        const pick=make('button',String(Number(day.slice(-2))),'calendar-day');pick.type='button';pick.dataset.date=day;pick.tabIndex=day===active?0:-1;
        pick.setAttribute('aria-label',day.replace('-','년 ').replace('-','월 ')+'일');cell.append(pick);
        const selected=day===range.start||day===range.end,within=range.start&&range.end&&day>=range.start&&day<=range.end;
        pick.classList.toggle('endpoint',selected);cell.classList.toggle('in-range',Boolean(within));cell.setAttribute('aria-selected',String(selected||Boolean(within)));
        pick.addEventListener('click',()=>{active=day;range=chooseRange(range,day);render();dialog.querySelector('[data-date="'+active+'"]').focus({preventScroll:true});});
      }
      section.append(grid);wrap.append(section);
    }
    update();
  }
  $('#range-prev').replaceChildren(icon('left'));$('#range-next').replaceChildren(icon('right'));
  $('#range-prev').addEventListener('click',()=>{month=shiftMonth(month,-1);active=month+'-01';render();});
  $('#range-next').addEventListener('click',()=>{month=shiftMonth(month,1);active=month+'-01';render();});
  $('#range-months').addEventListener('keydown',event=>{
    const button=event.target.closest('[data-date]');if(!button)return;const day=parseDay(button.dataset.date);
    const delta={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7,Home:-day.getUTCDay(),End:6-day.getUTCDay()}[event.key];
    if(delta===undefined)return;event.preventDefault();day.setUTCDate(day.getUTCDate()+delta);active=dateKey(day);
    if(active.slice(0,7)<month||active.slice(0,7)>shiftMonth(month,1)||(matchMedia('(max-width:580px)').matches&&active.slice(0,7)!==month))month=active.slice(0,7);
    render();dialog.querySelector('[data-date="'+active+'"]').focus();
  });
  $('#range-times').addEventListener('input',update);
  $('#range-cancel').addEventListener('click',()=>dialog.close());
  $('#range-clear').addEventListener('click',()=>{onResearch({start:null,end:null});dialog.close();});
  $('#range-apply').addEventListener('click',()=>{
    try{if(!range.end)return;if(mode==='research')onResearch({...range});else onSchedule({...range,...buildAvailability(range.start,range.end,blocks())});dialog.close();}catch(error){$('#range-error').textContent=error.message;}
  });
  return {open(nextMode,initial={}){
    mode=nextMode;range={start:initial.start||null,end:initial.end||null};
    const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul'}).format(new Date());
    active=range.start||today;month=active.slice(0,7);
    $('#date-range-title').textContent=mode==='research'?'어느 기간의 자료를 볼까요?':'언제 작업할 수 있나요?';
    $('#range-times').hidden=mode!=='schedule';$('#range-clear').hidden=mode!=='research';render();dialog.showModal();
    dialog.querySelector('[data-date="'+active+'"]').focus({preventScroll:true});
  }};
}
