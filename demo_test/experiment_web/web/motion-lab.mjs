import {CameraSession, cameraError, bindHandFocus} from './camera-session.mjs';
import {selectHandInput} from './tap-live-diagnostics.mjs';

const $ = id => document.getElementById(id);
const video = document.querySelector('video');
const overlay = $('overlay'), pen = overlay.getContext('2d');
const input = document.createElement('canvas'), ctx = input.getContext('2d');
const small = document.createElement('canvas'), out = small.getContext('2d');
let model, session, running=false, trained=false, visible=false, epoch=0, busy=false;
let starting=false, activeTest=false, allVisible=false;
const profiles = new Map(), flashes = new Map();
const names = Object.fromEntries([...$('finger').options].map(o=>[o.value,o.text]));
const currentKey=()=>$('hand').value+'-'+$('finger').value;
const label=key=>{const [hand,f]=key.split('-');return (hand==='Left'?'왼손 ':'오른손 ')+names[f];};
const many=()=>!pair.enabled && $('multi').checked;
const hint=$('hint').textContent;
const closeSession=id=>{if(id) request({action:'close',id}).catch(()=>{});};
let drill, coach, guidedRun=false;
function clearGuide(){
  $('beats').replaceChildren();
  coach?.clear();
  guidedRun=false;
}
function guideBeat(remaining){
  const elapsed=10000-remaining-drill.lead, period=60000/Number($('tempo').value);
  const step=Math.max(0,Math.floor((elapsed-230)/period)+1);
  if(!$('beats').children.length){
    for(const label of drill.pattern){
      const item=document.createElement('span');
      item.textContent=stepNames[label];
      $('beats').append(item);
    }
  }
  const left=step*period-elapsed;
  for(const [i,node] of Array.from($('beats').children).entries())
    node.className=i===step?(left<=0?'hit':'next'):'';
  const label=stepNames[drill.pattern[step]];
  message(!label?'손을 편하게 내려놓으세요':label+(left<=0?' · 지금':` · ${(left/1000).toFixed(1)}초`),
    `코치 연습 · ${$('tempo').value} BPM · 민트색에 맞춰 내리세요`,100-remaining/100);
}
$('guided').onchange=()=>{clearGuide();pairUI();};
fetch('/api/health').then(r=>r.json()).then(async data=>{
  $('multiBox').hidden=!data.multi;
  $('engine').hidden=!data.pair;
  const mode=new URLSearchParams(location.search).get('mode');
  if(data.pair && mode==='pair')switchMode(true);
  else if(data.multi && mode==='multi'){
    $('multi').checked=true;
    $('multi').onchange();
    message('카메라를 연결하세요','왼손과 오른손을 함께 화면에 넣어 주세요.');
  }
  if(data.drill){
    await import('/practice-command.js');
    await import('/live-coach.js');
    drill=data.drill;
    coach=globalThis.PthovenCoach($('coach'),$('tempo'),()=>video.currentTime*1000);
    const {versions}=await import('/versions.mjs');
    versions($('songs'),1);
    $('tempo').replaceChildren(...drill.tempos.map(n=>new Option(n+' BPM',n)));
    $('tempo').value='60';
    $('guided').checked=true;
    if(pair.enabled)pairUI();
  }
  if(!data.diagnostics)$('saveHelp').textContent='이 서버는 진단 JSON을 지원하지 않아요. 최신 버전으로 실행해 주세요.';
}).catch(()=>{ $('camera').textContent='통합 기능을 불러오지 못했어요. 서버 주소를 확인하고 새로고침하세요.'; });

const pair={enabled:false,id:null,step:'index',examples:{},lastHand:null};
const stepNames={index:'검지',middle:'중지',both:'함께'};
const stepButtons=[...document.querySelectorAll('#pairSteps button')];
const pairReady=()=>Object.keys(pair.examples).length===3;

function clearPair(){
  clearGuide();
  if(pair.id)closeSession(pair.id);
  pair.id=null;pair.step='index';pair.examples={};
}
function pairUI(){
  $('drill').hidden=!pair.enabled || !drill;
  for(const button of stepButtons){
    const key=button.dataset.step;
    button.classList.toggle('done',Boolean(pair.examples[key]));
    button.setAttribute('aria-pressed',String(key===pair.step));
    button.textContent=(pair.examples[key]?'✓ ':({index:'① ',middle:'② ',both:'③ '})[key])+stepNames[key];
  }
  $('learn').textContent=stepNames[pair.step]+(pair.examples[pair.step]?' 다시 학습':' 시범 학습')+' · 6.5초';
  $('test').textContent=pairReady()?($('guided').checked?'코치 연습 시작 · 10초':'타건 테스트 · 10초'):'타건 테스트 · '+Object.keys(pair.examples).length+'/3 학습';
  $('hint').textContent='노란 원이 표시된 손가락만 5회 두드리세요. 다른 손가락은 편하게 두세요. 손과 카메라를 바꾸면 다시 학습해요.';
}
function selectStep(step){
  pair.step=step;
  pairUI();
  $('mode').textContent='시계열　/　시범 학습';
  message(step==='both'?'두 손가락 함께':stepNames[step]+'만 준비하세요','손을 가볍게 내려놓고 시범 학습을 누르세요.');
}
function switchMode(enabled){
  if(running || enabled===pair.enabled)return;
  epoch++;
  clearGuide();
  $('drill').hidden=true;
  pair.enabled=enabled;
  $('legacy').setAttribute('aria-pressed',String(!enabled));
  $('sequence').setAttribute('aria-pressed',String(enabled));
  $('pairSteps').hidden=!enabled;
  $('finger').hidden=enabled;
  $('multiBox').hidden=enabled;
  $('profiles').hidden=enabled;
  $('breakdown').replaceChildren();$('count').textContent='0';
  visible=allVisible=false;
  flashes.clear();
  if(enabled){
    pair.lastHand=$('hand').value;
    if(pair.id)$('hand').value=pair.hand;
    selectStep(pair.step);
    if(pairReady())message('세 가지 학습 완료','바로 타건 테스트를 시작하세요.');
    if(!video.srcObject)message('카메라를 연결하세요','손목과 두 손끝이 모두 보이도록 준비하세요.');
  }else{
    $('hand').value=pair.lastHand;
    $('learn').textContent='1　시범으로 학습 · 6.5초';
    $('test').textContent='2　타건 테스트 · 10초';
    $('hint').textContent=many()?'시범은 노란 원의 손가락만 두드리세요.':hint;
    $('mode').textContent='PALM MOTION';
    message('Palm Motion','기존 방식으로 시범 학습 또는 테스트를 진행하세요.');
  }
  buttons();
}
$('legacy').onclick=()=>switchMode(false);
$('sequence').onclick=()=>switchMode(true);
for(const b of stepButtons)b.onclick=()=>selectStep(b.dataset.step);

async function startPair(learn){
  if(running || !visible || (!learn && !pairReady()))return;
  const id=++epoch;
  running=starting=true;activeTest=!learn;buttons();
  flashes.clear();$('breakdown').replaceChildren();
  $('exportBox').hidden=true;$('count').textContent='0';
  $('mode').textContent=learn?'시계열　/　'+stepNames[pair.step]+' 시범':'시계열　/　타건 테스트';
  const hand=$('hand').value;
  pair.hand=hand;
  collecting=null;
  if(!learn){
    startRecording();
    Object.assign(collecting,{schema:'pthoven.pair-sequence.v1',mode:'pair',hand,
      fingers:[hand+'-index',hand+'-middle']});
  }
  try{
    const ack=learn?null:coach?.take();
    clearGuide();
    guidedRun=Boolean(!learn && drill && $('guided').checked);
    const reply=await request({guided:guidedRun,bpm:Number($('tempo').value),coach_ack:ack,action:pair.id?'pair_begin':'pair_new',id:pair.id,hand,step:learn?pair.step:'test'});
    if(id!==epoch){if(reply.id)closeSession(reply.id);return;}
    if(reply.id)pair.id=reply.id;
    starting=false;
  }catch(e){if(id===epoch)pairFail(e);}
}
function pairFail(e){
  clearGuide();
  if(e.message.includes('만료')){clearPair();pairUI();}
  fail(e);
}
function renderPair(r,data){
  const sec=(r.remaining/1000).toFixed(1)+'초';
  if(activeTest && collecting){
    const {time,aspect,points}=data;
    collecting.frames.push({time,aspect,points,label:r.label,phase:r.phase,scores:r.scores});
  }
  if(r.state==='missing')return message('손을 보여 주세요','선택한 손의 검지와 중지가 모두 보여야 해요.');
  if(r.state==='rest')return message('잠시 멈춰 주세요','손을 편하게 내려놓으세요. '+sec,100-r.remaining/8.5);
  if(r.state==='learn'){
    const cue=pair.step==='both'?'검지와 중지 함께':stepNames[pair.step]+'만';
    return message(cue+' 두드리세요','총 5회 · 한 번씩 들었다가 제자리로 돌아오세요. '+sec,100-r.remaining/56.5);
  }
  if(r.state==='trained'){
    const last=pair.step;
    pair.examples=r.examples;
    pair.step=Object.keys(stepNames).find(k=>!pair.examples[k])??last;
    pairUI();running=false;buttons();
    const next=pair.step==='both'?'두 손가락을 함께':stepNames[pair.step]+'만';
    message(r.ready?'세 가지 학습 완료':stepNames[last]+' 학습 완료',r.ready?
      '검지 단독, 중지 단독, 함께 치기를 섞어서 테스트해 보세요.':
      '시범 '+pair.examples[last]+'개를 배웠어요. 다음은 '+next+' 두드려 주세요.',100);
    return;
  }
  const {index,middle,both}=r.counts;
  const sum=index+middle+2*both;
  const done=r.state==='done', usable=!done||r.coverage>=.8;
  $('count').textContent=usable?sum:'—';
  if(r.label && r.label!=='rest'){
    for(const finger of ['index','middle'])if(r.label===finger || r.label==='both')
      flashes.set($('hand').value+'-'+finger,performance.now()+170);
  }
  if(!$('breakdown').childElementCount){
    for(const k of Object.keys(stepNames)){
      const badge=document.createElement('span');badge.id='pair-'+k;$('breakdown').append(badge);
    }
  }
  for(const [k,value] of Object.entries(r.counts)){
    const badge=$('pair-'+k);
    const txt=stepNames[k]+(k==='both'?' ':'만 ')+(usable?value+'회':'보류');
    if(badge.textContent!==txt)badge.textContent=txt;
  }
  if(!done){
    if(guidedRun && r.phase==='unknown')$('beats').replaceChildren();
    if(guidedRun && r.phase!=='unknown')return guideBeat(r.remaining);
    message('지금 두드리세요　'+sec,r.phase==='unknown'?'관측 보류 · 손 전체를 보여 주세요.':
      '검지 합계 '+(index+both)+'회 · 중지 합계 '+(middle+both)+'회',100-r.remaining/100);
    return;
  }
  $('beats').replaceChildren();
  if(r.score){
    coach.show(r.score);
    collecting.score=r.score;
    collecting.guide={...drill,bpm:r.score.bpm};
  }
  Object.assign(collecting,{engine:r.engine,calibration:r.calibration,threshold:r.threshold,
    coverage:r.coverage,usable,counts:r.counts,count:sum,missing:r.missing,events:r.events,test_duration_ms:10000});
  completed=collecting;collecting=null;
  $('actual').value='';
  $('fileInfo').textContent='시계열 테스트 · '+new Date(completed.started_at).toLocaleTimeString('ko-KR')+' · 손 좌표와 학습 특징 포함';
  $('exportBox').hidden=false;
  activeTest=running=false;buttons();
  message(usable?'테스트 완료':'관측 부족 · 결과 보류',usable?
    '검지 합계 '+(index+both)+'회 · 중지 합계 '+(middle+both)+'회 · 함께 치면 2회로 합산해요.':
    '관측률 '+Math.round(r.coverage*100)+'% · 손을 보여 주고 다시 시도하세요.',100);
}

async function pairFrame(hands,stamp,id){
  const side=$('hand').value;
  const hand=hands[side];
  const visibleNow=Boolean(hand);
  if(visibleNow!==visible){visible=visibleNow;buttons();}
  pen.clearRect(0,0,overlay.width,overlay.height);
  if(hand){
    for(const [finger,n] of [['index',8],['middle',12]]){
      const active=activeTest || pair.step===finger || pair.step==='both';
      const hit=performance.now()<flashes.get(side+'-'+finger);
      const tip=hand.points[n];
      pen.beginPath();pen.arc(tip.x*input.width,tip.y*input.height,input.width*(hit ? .018 : .012),0,Math.PI*2);
      pen.lineWidth=input.width*.003;
      pen.strokeStyle=hit?'#78ffbd':active?'#ffce72':'#9caebc';pen.stroke();
    }
  }
  const status=!hand?'선택한 손을 보여 주세요.':hand.points[0].y<0 || hand.points[0].y>1?
    '손목도 보이도록 손을 중앙으로 옮겨 주세요.':'검지와 중지 추적 중';
  if($('tracking').textContent!==status)$('tracking').textContent=status;
  if(!running || starting || !pair.id)return;
  const data={action:'frame',id:pair.id,time:stamp,aspect:input.width/input.height,points:hand?.points.map(xyz)??null};
  try{
    const reply=await request(data);
    if(id===epoch && running)renderPair(reply,data);
  }catch(e){if(id===epoch)pairFail(e);}
}


function listProfiles(){
  $('profiles').replaceChildren();
  if(!many())return;
  for(const [key,id] of profiles){
    const b=document.createElement('button');
    b.textContent=label(key)+' ×';
    b.title=label(key)+' 학습 삭제';
    b.onclick=()=>{
      if(running)return;
      profiles.delete(key);closeSession(id);
      if(session===id)session=null;
      choose();
    };
    $('profiles').append(b);
  }
}
function choose(){
  if(!many()){reset();return;}
  epoch++;
  releaseTemp();
  activeTest=false;
  visible=allVisible=false;
  session=profiles.get(currentKey());
  $('count').textContent='0';
  $('breakdown').replaceChildren();
  $('mode').textContent='PALM MOTION　/　MULTI';
  listProfiles();
  message(profiles.size+'개 학습 완료',profiles.size>=2?'등록한 손가락을 모두 보여 주고 테스트하세요. 다른 손가락을 더 학습할 수도 있어요.':'손가락을 바꿔 가며 한 개씩 시범을 학습하세요.');
  buttons();
}
function releaseTemp(){
  if(session && !Array.from(profiles.values()).includes(session))closeSession(session);
  session=null;
}
$('multi').onchange=()=>{
  if(many()){
    if(trained && session)profiles.set(currentKey(),session);
    trained=false;
    $('hint').textContent='시범은 노란 원의 손가락만 두드리세요. 나머지는 편하게 두세요. 민트색은 학습된 손끝이에요. ×로 삭제하고, 단일 모드로 돌아가면 선택한 손가락만 남아요.';
    choose();
  }else{
    const keep=profiles.get(currentKey());
    releaseTemp();
    for(const id of profiles.values())if(id!==keep)closeSession(id);
    profiles.clear();
    listProfiles();$('breakdown').replaceChildren();
    $('hint').textContent=hint;
    session=keep;trained=Boolean(keep);
    message('한 손가락 테스트',trained?'선택한 손가락의 학습값을 유지했어요.':'선택한 손가락을 학습하세요.');
    buttons();
  }
};
let frameAt=0, lastStamp=-1, lastTime=-1, flash=0;

function message(title, detail, pct=0) {
  $('title').textContent=title;
  $('detail').textContent=detail;
  $('progress').style.width=Math.max(0,Math.min(100,pct))+'%';
}
function buttons(){
  $('handHelp').hidden=!pair.enabled && !many();
  $('handHelp').textContent=pair.enabled
    ? '선택한 한 손의 검지와 중지를 연습해요. 양손은 Palm Motion에서 선택하세요.'
    : '양손 테스트는 오른손 검지 시범 후 왼손으로 바꿔 검지 시범을 진행하세요. 두 손을 함께 보여 주면 테스트가 열려요.';
  $('tempo').disabled=$('guided').disabled=running;
  $('legacy').disabled=$('sequence').disabled=running;
  for(const b of stepButtons)b.disabled=running;
  $('learn').disabled=running || !visible;
  $('test').disabled=running || (many()?profiles.size<2 || !allVisible:!trained || !visible);
  $('multi').disabled=running;
  for(const b of $('profiles').children)b.disabled=running;
  for(const id of ['hand','finger','device','connect']) $(id).disabled=running;
  if(pair.enabled)$('test').disabled=running || !pairReady() || !visible;
}
async function request(payload) {
  const response=await fetch('/motion',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(payload),signal:AbortSignal.timeout(5000)});
  const data=await response.json();
  if(!response.ok) throw Error(data.error || '로컬 서버를 확인하세요.');
  return data;
}
function reset(){
  clearPair();
  if(pair.enabled)pairUI();
  epoch++;
  releaseTemp();
  for(const id of profiles.values())closeSession(id);
  profiles.clear();flashes.clear();listProfiles();$('breakdown').replaceChildren();
  activeTest=allVisible=false;
  collecting=null;
  $('exportBox').hidden=!completed;
  session=null; starting=running=trained=visible=false;
  $('count').textContent='0';
  $('mode').textContent=pair.enabled?'시계열　/　검지 시범':'PALM MOTION　/　01';
  message('시범을 준비하세요','노란 원이 목표 손끝에 있는지 확인한 뒤 시범으로 학습을 눌러 주세요.');
  buttons();
}
const handFocus=bindHandFocus(video,$('stage'),()=>({
  mx:$('mirror').ariaPressed==='true',my:$('flip').ariaPressed==='true'
}));
const camera=new CameraSession(navigator.mediaDevices,({phase,error})=>{
  if(phase==='ended' || error) {
    $('camera').textContent=cameraError(error);
    if(phase==='ended') stop();
  }
});
async function refresh(){
  try{
    const list=await camera.refresh();
    const current=camera.stream?.getVideoTracks()[0]?.getSettings().deviceId || $('device').value;
    $('device').replaceChildren(new Option('기본 카메라',''),...list.map((d,i)=>new Option(d.label||'카메라 '+(i+1),d.deviceId)));
    if(list.some(d=>d.deviceId===current)) $('device').value=current;
  } catch(e){$('camera').textContent=e.message;}
}
async function load(){
  const {FilesetResolver,HandLandmarker}=await import('https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/+esm');
  const wasm=await FilesetResolver.forVisionTasks('https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm');
  const options={baseOptions:{modelAssetPath:'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task',delegate:'GPU'},runningMode:'VIDEO',numHands:2};
  try{return await HandLandmarker.createFromOptions(wasm,options);}
  catch{options.baseOptions.delegate='CPU';return HandLandmarker.createFromOptions(wasm,options);}
}
async function connect(){
  reset();
  const id=epoch;
  $('connect').disabled=true;
  $('camera').textContent='카메라와 손 추적 모델을 준비하고 있어요.';
  try{
    const stream=await camera.connect($('device').value);
    if(!stream || id!==epoch) return;
    video.srcObject=stream; handFocus.stream(stream);
    await video.play();
    await refresh();
    model ??= await load();
    if(id!==epoch) return;
    lastTime=-1;
    $('camera').textContent=stream.getVideoTracks()[0].label;
  } catch(e){
    if(id===epoch) message('연결을 확인하세요',e.message+' · 최초 손 추적 모델 로드에는 인터넷 연결이 필요해요.');
  } finally{ buttons(); }
}
function stop(){
  camera.stop();handFocus.stream(null);video.srcObject=null;reset();
  pen.clearRect(0,0,overlay.width,overlay.height);
  $('camera').textContent='연결 종료';$('tracking').textContent='대기 중';
  message('카메라를 연결하세요','손과 책상이 함께 보이도록 준비하세요.');
}
function fail(e){
  activeTest=running=starting=false; collecting=null;
  $('exportBox').hidden=!completed;
  buttons();message('이번 시도는 보류했어요',e.message);
}
// Only the latest completed test is available. Never retain the request body
// (it contains a camera JPEG and server session token).
let collecting=null, completed=null;
function startRecording(){
  const settings=video.srcObject.getVideoTracks()[0].getSettings();
  const keys=many()?[...profiles.keys()]:[currentKey()];
  collecting={schema:'pthoven.palm-motion.v1',started_at:new Date().toISOString(),
    mode:many()?'multi':'single',fingers:keys,contact_verified:false,
    camera:{source_px:[video.videoWidth,video.videoHeight],analysis_px:[small.width,small.height],
      reported_fps:settings.frameRate??null,zoom:settings.zoom??null,
      mirror:$('mirror').ariaPressed==='true',flip:$('flip').ariaPressed==='true'},
    tracker:'mediapipe-hand-landmarker-float16-1',frames:[]};
}
const xyz=({x,y,z})=>[x,y,z];
function captureFrame(time,hands,result,reply){
  const trial=collecting;
  if(!trial || reply.state==='missing')return;
  const byFinger=reply.members??{[trial.fingers[0]]:reply};
  if(reply.state==='done'){
    const data=Object.values(byFinger)[0];
    if(data.diagnostics!==trial.schema){collecting=null;return;}
    trial.engine=data.version;
    trial.max_gap_ms=data.max_gap_ms;
    trial.results=byFinger;
    trial.count=reply.count;
    trial.test_duration_ms=10000;
    trial.time_origin='t_ms=0 starts scoring, negative values are rest';
    trial.usable=Object.values(byFinger).every(r=>r.coverage>=.8);
    completed=trial;
    collecting=null;
    $('actual').value='';
    $('fileInfo').textContent='최근 테스트 · '+new Date(trial.started_at).toLocaleTimeString('ko-KR')+' · '+trial.fingers.map(label).join(', ');
    $('exportBox').hidden=false;
    return;
  }
  if(!trial.frames.length)trial.origin_media_ms=time+850;
  const frame={t_ms:time-trial.origin_media_ms,media_ms:time,hands:{},fingers:byFinger};
  for(const side of new Set(trial.fingers.map(key=>key.split('-')[0]))){
    const hand=hands[side];
    if(!hand){frame.hands[side]=null;continue;}
    const [a,b]=[hand.points[5],hand.points[17]];
    frame.hands[side]={points:hand.points.map(xyz),world:hand.world.map(xyz),
      palm_px:Math.hypot((a.x-b.x)*small.width,(a.y-b.y)*small.height),
      side_score:result.handedness?.find(group=>group[0]?.categoryName===side)?.[0]?.score??null};
  }
  trial.frames.push(frame);
}
$('download').onclick=()=>{
  if(!completed)return;
  const report={...completed,user_note:$('actual').value.trim()};
  const url=URL.createObjectURL(new Blob([JSON.stringify(report)],{type:'application/json'}));
  const link=document.createElement('a');
  link.href=url;
  link.download='pthoven-palm-'+report.mode+'-'+report.started_at.replace(/[:.]/g,'-')+'.json';
  document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
};

async function start(learn){
  if(pair.enabled)return startPair(learn);
  if(running || (learn ? !visible : $('test').disabled)) return;
  activeTest=!learn;
  collecting=null;
  $('exportBox').hidden=true;
  if(!learn)startRecording();
  if(many()){
    releaseTemp();
    flashes.clear();
    $('breakdown').replaceChildren();
  } else if(learn){closeSession(session);session=null;}
  const id=++epoch;
  if(learn) trained=false;
  $('count').textContent='0';
  $('mode').textContent=learn?'01　/　시범 학습':'02　/　타건 테스트';
  starting=running=true;buttons();
  try{
    const data=await request(learn?{action:'new',hand:$('hand').value,finger:$('finger').value}:many()?{action:'multi',ids:[...profiles.values()]}:{action:'test',id:session});
    if(id===epoch){starting=false;if(data.id)session=data.id;}else closeSession(data.id);
  } catch(e){if(id===epoch) fail(e);}
}
const states={ready:'타건 대기',up:'들림',wait:'기준 자세 확인 중',unknown:'관측 보류',duplicate:'중복 프레임'};
function displayMembers(r){
  const done=r.state==='done';
  let incomplete=false;
  for(const [key,value] of Object.entries(r.members)){
    let badge=$('result-'+key);
    if(!badge){
      badge=document.createElement('span');
      badge.id='result-'+key;
      $('breakdown').append(badge);
    }
    if(value.event)flashes.set(key,performance.now()+180);
    const low=done?value.coverage<.8:value.state==='unknown';
    if(low)incomplete=true;
    badge.className=low?'low':!done && flashes.get(key)>performance.now()?'hit':'';
    badge.textContent=label(key)+' '+(low?'보류':value.count+'회');
    if(done && value.filtered)badge.textContent+=' · 간섭 보류 '+value.filtered+'회';
    if(done)badge.title='관측 '+Math.round(value.coverage*100)+'%';
  }
  if(done){
    activeTest=running=false;
    if(incomplete)$('count').textContent='—';
    const filtered=Object.values(r.members).some(value=>value.filtered);
    const detail=filtered?'다른 손가락을 따라 움직였을 수 있는 후보는 합계에서 제외했어요.':'동시에 두 손가락을 치면 각각 1회, 총 2회로 표시해요.';
    message(incomplete?'일부 관측 부족':'테스트 완료',incomplete?'관측률 80% 미만인 손가락의 결과와 총합은 보류했어요.':detail,100);
    releaseTemp();
  }else if(r.state==='playing'){
    message('지금 두드리세요　'+(r.remaining/1000).toFixed(1)+'초',incomplete?'일부 손가락 추적이 끊겼어요.':'번갈아 치거나 함께 쳐 보세요.',100-r.remaining/100);
  }
}
function render(r){
  $('count').textContent=r.count;
  const sec=(r.remaining/1000).toFixed(1)+'초';
  if(r.members){
    displayMembers(r);
    if(r.state!=='rest'){buttons();return;}
  }
  if(r.event) flash=performance.now()+150;
  switch(r.state){
    case 'missing': message('손을 보여 주세요','선택한 손이 보이면 자동으로 시작해요.'); break;
    case 'rest': message('그대로 멈춰 주세요','손을 책상에 가볍게 놓으세요. '+sec,100-r.remaining/8.5);break;
    case 'learn': message('평소처럼 5~6번 두드리세요','선택한 손가락만 들었다 내려 주세요. '+sec,100-r.remaining/56.5);break;
    case 'trained':
      running=false;
      if(many()){
        const key=currentKey();
        closeSession(profiles.get(key));
        profiles.set(key,session);
        choose();
        break;
      }
      trained=true;
      message('학습 완료','손을 다시 내려놓고 타건 테스트를 시작하세요. 개인별 들림 기준 '+r.threshold.toFixed(2),100);break;
    case 'done':
      activeTest=running=false;
      const pct=Math.round(r.coverage*100);
      if(r.coverage<.8){
        $('count').textContent='—';
        message('판정 보류 · 관측 부족','10초 중 '+pct+'%만 관측했어요. 손이 가려지지 않게 다시 시도하세요.',100);
      } else {
        message('테스트 완료','관측 구간 '+pct+'% · 추적 누락 '+r.missing+'프레임 · 실제 접촉은 확인되지 않아요.',100);
      }break;
    default: message('지금 두드리세요　'+sec,(states[r.state]||'')+' · 동작 점수 '+(r.score??'—')+' · 접촉 미확인',100-r.remaining/100);
  }
  buttons();
}
async function frame(stamp, mediaTime){
  if(!model || camera.phase==='opening' || !video.srcObject || video.readyState<2 || busy || mediaTime===lastTime) return;
  lastTime=mediaTime;frameAt=performance.now();
  const id=epoch;
  busy=true;
  try{
    if(video.videoWidth!==input.width || video.videoHeight!==input.height){
      overlay.width=input.width=video.videoWidth;overlay.height=input.height=video.videoHeight;
      small.width=480;small.height=Math.round(480*input.height/input.width);
    }
    ctx.drawImage(video,0,0);
    lastStamp=Math.max(stamp,lastStamp+1);
    const result=model.detectForVideo(input,lastStamp);
    const hands={};
    for(const side of ['Left','Right']){
      const {points,world}=selectHandInput(result,side);
      if(points && world)hands[side]={points,world};
    }
    // Never aim between hands, where the mount may be visible.
    const preferred=hands[$('hand').value];
    handFocus.observe((preferred || (many() && (hands.Right||hands.Left)))?.points);
    if(pair.enabled)return await pairFrame(hands,mediaTime*1000,id);
    const selected=hands[$('hand').value];
    const seen=Boolean(selected);
    const complete=many() && profiles.size>0 && [...profiles.keys()].every(key=>hands[key.split('-')[0]]);
    if(visible!==seen || complete!==allVisible){
      visible=seen;allVisible=complete;buttons();
    }
    pen.clearRect(0,0,overlay.width,overlay.height);
    const group=many() && activeTest;
    const keys=new Set(many() ? profiles.keys() : []);
    if(!group)keys.add(currentKey());
    for(const key of keys){
      const [side,finger]=key.split('-');
      const tip=hands[side]?.points[4*(Object.keys(names).indexOf(finger)+1)];
      if(!tip)continue;
      const target=!group && key===currentKey();
      const hit=performance.now()<(many()?flashes.get(key):flash);
      pen.beginPath();pen.arc(tip.x*input.width,tip.y*input.height,input.width*(hit ? .017 : .012),0,Math.PI*2);
      pen.strokeStyle=hit?'#62ffd0':target?'#ffce72':'#83ebcb';
      pen.lineWidth=input.width*.003;pen.stroke();
    }
    const status=many() && profiles.size>=2 && !allVisible?'등록한 손을 모두 보여 주세요.':
      group?'여러 손가락 추적 중':visible?'시범 대상 · '+label(currentKey()):'선택한 손이 보이지 않아요. 손 설정을 확인하세요.';
    if($('tracking').textContent!==status)$('tracking').textContent=status;
    if(!running || starting || !session) return;
    const data={action:'frame',id:session,time:mediaTime*1000};
    if(group)data.hands=hands;
    if(group?Object.keys(hands).length:visible){
      out.drawImage(input,0,0,small.width,small.height);
      data.image=small.toDataURL('image/jpeg',.86).split(',')[1];
      if(!group)Object.assign(data,selected);
    }
    const reply=await request(data);
    if(id===epoch && running){
      if(activeTest)captureFrame(data.time,hands,result,reply);
      render(reply);
    }
  } catch(e){if(id===epoch) fail(e);}
  finally{busy=false;}
}
function tick(t,meta){
  if(video.requestVideoFrameCallback)video.requestVideoFrameCallback(tick);
  else requestAnimationFrame(tick);
  frame(t,meta?.mediaTime??video.currentTime);
}
setInterval(()=>{
  if((visible || running || allVisible) && video.srcObject && performance.now()-frameAt>1500){
    visible=allVisible=false;buttons();$('tracking').textContent='영상 정지 · 다시 연결하세요.';
    if(running)fail(Error('프레임이 중단됐어요. 카메라를 다시 연결하세요.'));
  }
},500);
for(const key of ['mirror','flip'])$(key).onclick=()=>{
  $(key).ariaPressed=String($(key).ariaPressed!=='true');
  $('stage').style.transform='scale('+['mirror','flip'].map(k=>$(k).ariaPressed==='true'?-1:1).join(',')+')';
};
$('finger').onchange=choose;
$('hand').onchange=()=>{
  if(!pair.enabled)return choose();
  clearPair();visible=false;buttons();$('breakdown').replaceChildren();$('count').textContent='0';
  selectStep('index');
};
$('learn').onclick=()=>start(true);$('test').onclick=()=>start(false);
$('refresh').onclick=refresh;$('connect').onclick=connect;$('stop').onclick=stop;
$('device').onchange=()=>{if(video.srcObject)connect();};
navigator.mediaDevices?.addEventListener('devicechange',refresh);
window.addEventListener('pagehide',stop);
refresh();tick(0);
