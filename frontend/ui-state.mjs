export const views=['work','document','schedule','plans','logs'];
export function readStored(storage,key,fallback=null){try{return JSON.parse(storage.getItem(key))??fallback;}catch{return fallback;}}
export function writeStored(storage,key,value){try{storage.setItem(key,JSON.stringify(value));return true;}catch{return false;}}
// 제출용 데이터 교체 시 앱의 이전 선택·임시 입력만 한 번 비운다.
export function synchronizeDatasetRevision(storages,revision){
  if(typeof revision!=='string'||!revision.trim())return false;
  let changed=false;
  for(const storage of storages){try{
    if(storage.getItem('gihoek.datasetRevision')===revision)continue;
    const keys=Array.from({length:storage.length},(_,i)=>storage.key(i));
    keys.filter(key=>typeof key==='string'&&key.startsWith('gihoek.')).forEach(key=>storage.removeItem(key));
    storage.setItem('gihoek.datasetRevision',revision);changed=true;
  }catch{/* 저장소 접근이 제한된 브라우저에서도 서버 데이터는 사용할 수 있다. */}}
  return changed;
}
export function restoreScreen(value,projects){
  if(!value||value.mode==='landing')return {mode:'landing'};
  if(!projects.some(project=>project.project_id===value.projectId))return {mode:'landing'};
  return {mode:'project',projectId:value.projectId,view:views.includes(value.view)?value.view:'work',
    planId:typeof value.planId==='string'?value.planId:null,
    scrollY:Number.isFinite(value.scrollY)?Math.max(0,value.scrollY):0};
}
