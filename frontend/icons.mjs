const shapes={
  message:[['path',{d:'M21 11.5a8.5 8.5 0 0 1-8.5 8.5H4l-2 2V11.5A8.5 8.5 0 0 1 10.5 3h2a8.5 8.5 0 0 1 8.5 8.5Z'}],['path',{d:'M7 10h10M7 14h6'}]],
  document:[['path',{d:'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z'}],['path',{d:'M14 2v6h6M8 12h8M8 16h6'}]],
  calendar:[['rect',{x:3,y:5,width:18,height:16,rx:3}],['path',{d:'M16 3v4M8 3v4M3 11h18M8 15h2M14 15h2'}]],
  folder:[['path',{d:'M3 7a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z'}]],
  history:[['path',{d:'M3 11a9 9 0 1 1 2.6 7M3 4v7h7M12 7v5l3 2'}]],
  checklist:[['rect',{x:3,y:3,width:18,height:18,rx:4}],['path',{d:'m7 8 1 1 2-2M13 8h4m-10 7 1 1 2-2M13 15h4'}]],
  up:[['path',{d:'m6 15 6-6 6 6'}]],
  down:[['path',{d:'m6 9 6 6 6-6'}]],
  left:[['path',{d:'m14 6-6 6 6 6'}]],
  right:[['path',{d:'m10 6 6 6-6 6'}]],
  menu:[['rect',{x:3,y:3,width:18,height:18,rx:4}],['path',{d:'M9 3v18M13 8h4M13 12h4M13 16h4'}]],
  close:[['path',{d:'m6 6 12 12M18 6 6 18'}]],
  plus:[['path',{d:'M12 5v14M5 12h14'}]],
};
export function icon(name){
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
  for(const [key,value] of Object.entries({viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':'1.7','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true',focusable:'false',class:'ui-icon'}))svg.setAttribute(key,value);
  for(const [tag,attrs] of shapes[name]||shapes.document){const part=document.createElementNS(ns,tag);for(const [key,value] of Object.entries(attrs))part.setAttribute(key,value);svg.append(part);}
  return svg;
}
