import {LABEL_FINGERS,LABELS,addInterval} from './label-intervals.mjs';
import {rgbAPI} from './rgb-recorder.mjs';
import {FINGERS} from './python-tap-client.mjs';
const $=id=>document.getElementById(id),view=$('view'),ctx=view.getContext('2d');
const COLORS={tap_attempt:'#a4e2d0',non_tap:'#7f95b8',unknown:'#e0a05c'},KEYS={t:'tap_attempt',n:'non_tap',u:'unknown'};
let trial=null,reviewer='',revision=0,intervals=[],marks={},active='thumb',dirty=false,playing=false;
let current=0,target=0,shown=null;const images=new Map(),ui={};
const message=text=>{$('message').textContent=text;};
function setDirty(value){dirty=value;$('save').disabled=!trial||!value;}

for(const [finger,name] of Object.entries(LABEL_FINGERS)){
  const card=document.createElement('section');card.className='card finger';
  const row=document.createElement('div');row.className='row';
  const title=document.createElement('h2'),start=document.createElement('button');title.textContent=name;
  start.onclick=()=>{activate(finger);mark();};row.append(title,start);
  for(const [label,text] of Object.entries(LABELS)){
    const b=document.createElement('button');b.textContent=text;b.setAttribute('aria-label',`${name} ${text}`);b.onclick=()=>{activate(finger);assign(label);};row.append(b);
  }
  const track=document.createElement('canvas');track.className='track';track.width=1200;track.height=34;track.setAttribute('role','img');track.setAttribute('aria-label',`${name} 라벨 구간 (아래 목록과 같음)`);
  track.onclick=e=>{if(trial){activate(finger);go(Math.floor(e.offsetX/track.clientWidth*trial.frames.length));}};
  const list=document.createElement('ul');card.append(row,track,list);$('fingers').append(card);ui[finger]={card,start,track,list};
}
function activate(finger){active=finger;renderLabels();}
function mark(){if(!trial)return;marks[active]=marks[active]===current?undefined:current;renderLabels();}
function assign(label){
  if(!trial)return;
  // 화면에 아직 나오지 않은 프레임에는 라벨을 붙이지 않는다.
  if(target!==current)return message('프레임을 불러오는 중입니다.');
  try{
    const from=marks[active]??current;
    if(label==='tap_attempt'&&!(shown&&trial.frames[from].image_saved))throw Error('RGB 이미지가 없는 프레임은 타건 시도로 표시할 수 없습니다.');
    intervals=addInterval(intervals,{finger:active,label,from,to:current});delete marks[active];setDirty(true);message('');renderLabels();
  }catch(error){message(error.message);}
}
function renderLabels(){
  const n=trial?.frames.length??1;
  for(const [finger,{card,start,track,list}] of Object.entries(ui)){
    card.dataset.active=String(finger===active);
    start.textContent=marks[finger]===undefined?'구간 시작':`시작 ${marks[finger]} (해제)`;
    const k=track.getContext('2d'),x=i=>i/n*track.width;k.fillStyle='#090d15';k.fillRect(0,0,track.width,track.height);
    k.fillStyle='#4a2630';trial?.frames.forEach((r,i)=>{if(!r.image_saved)k.fillRect(x(i),28,Math.max(1,x(1)),6);});
    const own=intervals.filter(i=>i.finger===finger);
    for(const i of own){k.fillStyle=COLORS[i.label];k.fillRect(x(i.first_frame_id),2,Math.max(3,x(i.last_frame_id-i.first_frame_id+1)),24);}
    if(marks[finger]!==undefined){k.fillStyle='#ffd097';k.fillRect(x(marks[finger]),0,2,34);}
    k.fillStyle='#fff';k.fillRect(x(current),0,2,34);
    list.replaceChildren(...own.map(i=>{
      const li=document.createElement('li'),jump=document.createElement('button'),del=document.createElement('button');
      jump.textContent=`${LABELS[i.label]} ${i.first_frame_id}–${i.last_frame_id}`;jump.style.borderColor=COLORS[i.label];jump.onclick=()=>go(i.first_frame_id);
      del.textContent='삭제';del.setAttribute('aria-label',`${LABEL_FINGERS[finger]} ${jump.textContent} 삭제`);del.onclick=()=>{intervals=intervals.filter(j=>j!==i);setDirty(true);renderLabels();};
      li.append(jump,del);return li;
    }));
  }
}
function image(i){
  if(!trial?.frames[i]?.image_saved)return Promise.resolve(null);
  if(!images.has(i)){
    const img=new Image();img.src=`/api/rgb/trials/${trial.trial_id}/frames/${i}`;
    images.set(i,img.decode().then(()=>img,()=>null));
    if(images.size>16)images.delete(images.keys().next().value);
  }
  return images.get(i);
}
async function go(i){
  if(!trial)return;
  const source=trial;target=Math.max(0,Math.min(trial.frames.length-1,i));const wanted=target;
  const img=await image(wanted);
  if(source!==trial||wanted!==target)return;
  current=wanted;shown=img;draw();for(let j=1;j<=6;j++)void image(current+j);
}
function draw(){
  if(!trial)return;
  const row=trial.frames[current];view.width=trial.frame_width;view.height=trial.frame_height;
  if(shown)ctx.drawImage(shown,0,0);
  else{ctx.fillStyle='#e0a05c';ctx.font=`${Math.round(view.height/16)}px system-ui`;ctx.fillText('RGB 이미지 없음',view.width*.06,view.height*.5);}
  if($('overlay').checked&&row.landmarks)for(const ids of Object.values(FINGERS)){
    ctx.beginPath();ids.forEach((id,j)=>{const p=row.landmarks[id];ctx[j?'lineTo':'moveTo'](p.x*view.width,p.y*view.height);});
    ctx.strokeStyle='#a4e2d0';ctx.lineWidth=view.width/400;ctx.stroke();
  }
  $('seek').value=current;
  $('info').textContent=`프레임 ID ${current} / ${trial.frames.length-1} · ${row.t_ms.toFixed(1)}ms · RGB ${shown?'있음':'없음'} · 좌표 ${row.landmarks?'있음':`없음 (${row.tracking?.reason??'이유 미기록'})`}`;
  renderLabels();
}
async function play(){
  if(!trial||playing)return;playing=true;$('play').textContent='정지';const source=trial;
  while(playing&&trial===source&&current<trial.frames.length-1){
    const began=performance.now(),from=current;await go(from+1);
    if(current!==from+1)break;
    const wait=(trial.frames[current].t_ms-trial.frames[from].t_ms)/Number($('speed').value)-(performance.now()-began);
    await new Promise(r=>setTimeout(r,Math.max(0,wait)));
  }
  pause();
}
function pause(){playing=false;$('play').textContent='재생';}
const step=n=>{pause();void go(target+n);};
async function refresh(){
  try{
    const {trials}=await rgbAPI(''),selected=$('trial').value;
    $('trial').replaceChildren(...trials.map(t=>new Option(`${t.trial_id} · ${t.person_id}/${t.session_id}/${t.setup_id} · ${t.scenario} · ${t.frames}프레임${t.missing_images?` · 이미지 누락 ${t.missing_images}`:''}`,t.trial_id)));
    if(trials.some(t=>t.trial_id===selected))$('trial').value=selected;
    message(trials.length?'':'저장한 RGB 시행이 없습니다. Tap Lab에서 먼저 수집하세요.');
  }catch(error){message(`목록을 불러오지 못했습니다: ${error.message}`);}
}
async function load(){
  const id=$('trial').value,who=$('reviewer').value.trim();if(!id)return;
  if(dirty&&!confirm('저장하지 않은 라벨이 있습니다. 버리고 불러올까요?'))return;
  pause();$('load').disabled=true;
  try{
    const [data,saved]=await Promise.all([rgbAPI(`/${id}`),rgbAPI(`/${id}/labels?reviewer=${encodeURIComponent(who)}`)]);
    trial=data;reviewer=who;revision=saved.revision;intervals=saved.intervals;marks={};images.clear();shown=null;current=0;
    $('seek').max=trial.frames.length-1;setDirty(false);message(`${who} · 저장된 구간 ${intervals.length}개`);await go(0);
  }catch(error){message(`불러오지 못했습니다: ${error.message}`);}
  finally{$('load').disabled=false;}
}
async function save(){
  if(!trial)return;const sent=intervals,source=trial;$('save').disabled=true;
  try{
    const saved=await rgbAPI(`/${trial.trial_id}/labels`,{reviewer,base_revision:revision,intervals:sent});
    if(source!==trial)return;
    revision=saved.revision;setDirty(intervals!==sent);message(`저장 완료 · ${reviewer} · ${revision}번째 저장 · 구간 ${saved.intervals.length}개`);
  }catch(error){setDirty(dirty);message(`저장하지 못했습니다: ${error.message}`);}
}
$('load').onclick=load;$('refresh').onclick=refresh;$('save').onclick=save;$('prev').onclick=()=>step(-1);$('next').onclick=()=>step(1);
$('play').onclick=()=>playing?pause():play();$('seek').oninput=()=>{pause();void go(Number($('seek').value));};$('overlay').onchange=draw;
window.addEventListener('beforeunload',e=>{if(dirty)e.preventDefault();});
document.addEventListener('keydown',e=>{
  const type=e.target.tagName,range=e.target.type==='range';
  if(e.metaKey||e.ctrlKey||e.altKey||type==='SELECT'||(type==='INPUT'&&!range&&e.target.type!=='checkbox'))return;
  const key=e.key.toLowerCase();
  if(key==='arrowleft'||key==='arrowright'){e.preventDefault();step((key==='arrowleft'?-1:1)*(e.shiftKey?10:1));}
  else if(key===' '&&type!=='BUTTON'&&e.target.type!=='checkbox'){e.preventDefault();$('play').click();}
  else if(/^[1-5]$/.test(key))activate(Object.keys(LABEL_FINGERS)[key-1]);
  else if(key==='s')mark();else if(KEYS[key])assign(KEYS[key]);
});
renderLabels();void refresh();
