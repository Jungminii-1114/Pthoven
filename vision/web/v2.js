import {CameraSession, cameraError, bindHandFocus, palmPoint, previewPoint} from './camera-session.mjs';
import {versions} from './versions.mjs';
const $ = id => document.getElementById(id);
const video = $('video'), stage = $('stage'), play = $('play');
const status = msg => $('status').textContent = msg;
const coach = PthovenCoach($('report'), $('tempo'), () => performance.now());
const camera = new CameraSession(navigator.mediaDevices, ({phase,error}) => {
  if (error) status(cameraError(error));
  if (phase === 'ended') disconnect();
});
const canvas = document.createElement('canvas');
const ctx = canvas.getContext('2d');
const keys = new Map();
const names = ['도','레','미','파','솔','라','시','높은 도'];
let vertical=location.pathname==='/v3.html';
let manualRotation=false;
const geometry=['top','width','inset','rotate','mx','my'];
const controls = ['method','centerKeys','recalibrate','song','tempo',...geometry,'switch','device','refresh'];
let config, sid, game, audio, busy=false, ready=false, pending=false, last=-1, received=0;
const chart = () => config.charts[$('song').selectedIndex];
const view = () => ({
  mx:$('mx').checked, my:$('my').checked, top:+$('top').value/100, vertical,
  width:+$('width').value/100, inset:+$('inset').value/100, rotate:vertical && $('rotate').checked
});
const handFocus=bindHandFocus(video,stage,view);
async function api(action, data) {
  const response = await fetch('/api/v2'+action, data && {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({sid,...data})
  });
  const result = await response.json();
  if (!response.ok) throw Error(result.detail || result.message || '카메라 서버 응답 오류');
  return result;
}
function panel(open) {
  $('panel').hidden = !open;
  $('settings').setAttribute('aria-expanded',String(open));
  if (sid && !game) {ready=false;revision++;sync();}
}
$('settings').onclick = () => panel($('panel').hidden);
async function refresh() {
  try {
    const list = await camera.refresh();
    const current = camera.stream?.getVideoTracks()[0]?.getSettings().deviceId || $('device').value;
    $('device').replaceChildren(new Option('기본 카메라',''), ...list.map((d,i)=>new Option(d.label||'카메라 '+(i+1),d.deviceId)));
    if (list.some(d=>d.deviceId===current)) $('device').value=current;
  } catch(e) {status(e.message);}
}
$('refresh').onclick=refresh;
navigator.mediaDevices?.addEventListener('devicechange',refresh);

const fingerNames=['엄지','검지','중지','약지','소지'];
const issue={
  unstable:'손끝 위치가 바뀌고 있어요. 다섯 손가락을 편하게 놓아 주세요.',
  geometry:'손 모양을 추정하기 어려워요. 손목까지 화면 안에 들어오게 해 주세요.',
  neighbor:'다른 손가락은 편하게 두고 표시된 손가락만 다시 쳐 주세요.',
  still:'표시된 손끝이 움직이는 게 보이도록 살짝 들어 주세요.',
  brief:'너무 짧게 보였어요. 조금 더 천천히 다시 쳐 주세요.',
  timeout:'손을 내려놓고 같은 손가락으로 다시 시도하세요.'
};
let revision=0, inspectedPoint=null;
const promptPhases=['lift','hold','return','confirm','learn'];
function training(c,name){
  const final=c.completed===5;
  const next=final?'연주':name;
  const title={lost:'오른손 전체를 보여 주세요',prepare:next+' 준비',rest:next+' · 손을 편하게 놓기',
    learn:name+' · 평소처럼 4~5회 치기'}[c.phase];
  const hint=c.reason || (c.phase==='lost'?'손목과 손끝을 보여 주세요. 배운 손가락은 유지돼요.':
    c.phase==='learn' && c.completed===0?'엄지를 편한 높이로 작게 들었다가 같은 자리에 톡톡 놓으세요.':
    c.phase==='learn'?'높이 들지 않아도 돼요. 한 번씩 제자리로 돌아오세요.':
    final?'건반 위에서 손을 잠시 멈추면 연주를 시작할 수 있어요.':
    '손을 잠시 멈추세요. 노란 표시가 뜨면 두드리세요.');
  if($('calTitle').textContent!==title) $('calTitle').textContent=title;
  $('calCount').textContent=c.completed+' / 5'+(c.phase==='learn'?' · '+(c.remaining/1000).toFixed(1)+'초':'');
  $('restProgress').hidden=!['rest','learn'].includes(c.phase);
  $('restProgress').value=c.progress;
  $('calHint').textContent=hint;
}
function calibration(c){
  const box=$('calibration');
  box.hidden=!!game || c.phase==='ready' || (c.phase==='lost' && c.completed===5 && c.mode!=='palm');
  stage.classList.toggle('calibrating',!box.hidden);
  $('tips').classList.toggle('resting',!box.hidden && ['rest','settle'].includes(c.phase));
  if(box.hidden) return;
  const name=fingerNames[c.completed];
  Array.from($('calSteps').children).forEach((node,i)=>{
    node.className=i<c.completed?'passed':i===c.completed && promptPhases.includes(c.phase)?'current':'';
  });
  if(c.mode==='palm') return training(c,name);
  const title={lost:'오른손을 보여 주세요',rest:'손을 편하게 놓아 주세요',
    settle:name+' 준비 · 손을 편하게 놓으세요',lift:name+' 들어 올리기',
    hold:name+' 잠깐 유지',return:name+' 내려놓기',confirm:name+' 복귀 확인 중'}[c.phase];
  if($('calTitle').textContent!==title) $('calTitle').textContent=title;
  $('calCount').textContent=c.completed+' / 5';
  $('restProgress').hidden=!['rest','settle'].includes(c.phase);
  $('restProgress').value=c.progress;
  const hint=c.phase==='lost'?'손목과 다섯 손끝이 모두 보여야 해요.':
    c.phase==='settle'?(['unstable','geometry'].includes(c.reason)?issue[c.reason]:'지금 위치에서 잠시 멈추세요. 노란 표시가 뜨면 들어 주세요.'):
    c.phase==='hold'?'내려놓기 안내가 뜰 때까지 유지하세요.':
    c.phase==='return'?'같은 자리에 내려놓고 잠시 멈춰 주세요.':
    c.phase==='confirm'?'손을 그대로 두세요. 복귀를 확인하고 있어요.':
    issue[c.reason] || (c.phase==='rest'?'손을 움직이지 않고 기준 자세를 잡아요.':'노란 손가락만 들고, 내려놓기 안내를 기다리세요.');
  $('calHint').textContent=hint;
}
$('recalibrate').onclick=async()=>{
  if (!sid || game || pending) return;
  revision++; pending=true;ready=false;sync();
  try {
    const result=await api('/recalibrate',{});
    coach.clear();panel(false);calibration(result);
  } catch(e) { status(e.message); }
  finally {pending=false;sync();}
};
$('centerKeys').onclick=()=>{
  $('inset').value=Math.round((100-Number($('width').value))/2);
  $('inset').dispatchEvent(new Event('input'));
};
$('inspect').onchange=()=>{
  $('inspection').hidden=!$('inspect').checked;
  inspectedPoint=null;
};
stage.addEventListener('click',e=>{
  if($('inspect').checked && !$('panel').hidden)
    inspectedPoint=previewPoint(video,e,view());
});
function inspect(points,v){
  if($('panel').hidden || !$('inspect').checked) return;
  const src=inspectedPoint || palmPoint(points,v);
  const {x,y}=src||{x:.5,y:.5};
  const detail=$('detail'), draw=detail.getContext('2d');
  const scale=Math.max(2,1600/video.videoWidth);
  draw.save();
  draw.translate(detail.width/2,detail.height/2);
  draw.scale(v.mx?-scale:scale,v.my?-scale:scale);
  if(v.rotate) draw.rotate(Math.PI/2);
  draw.fillStyle='#0a111b';
  draw.fillRect(-480,-480,960,960);
  draw.drawImage(video,-x*video.videoWidth,-y*video.videoHeight);
  draw.restore();
  $('inspectHint').textContent=(inspectedPoint?'선택 위치':src?'손등':'영상 중앙')+' 확대 · 영상을 누르면 확인 위치가 바뀌어요.';
}
function sync(){
  play.textContent = game?'연습 중단':sid?'연습 시작':'카메라 연결';
  play.disabled = !!(pending || (!game && sid && !ready));
  controls.forEach(id=>$(id).disabled = pending || !!game);
  $('recalibrate').hidden=!sid;
  $('method').disabled=!!sid || pending;
  if (sid) $('methodHint').textContent='방식을 바꾸려면 카메라를 끄고 다시 연결하세요.';
  if(sid && !game && !ready) play.textContent=$('panel').hidden?'보정 중':'설정 완료';
  if(sid && !game && !$('panel').hidden && !pending) play.disabled=false;
  $('intro').hidden=!!sid;
  if(!sid || game){
    $('calibration').hidden=true;
    stage.classList.remove('calibrating');
  }
  $('guide').hidden=!game;
  if (!game) keys.forEach(k=>k.classList.remove('target'));
}
function fit(){
  const {mx,my,top,width,inset,rotate}=view();
  $('widthText').value=$('width').value+'%';
  $('insetText').value=$('inset').value+'%';
  const pct=n=>(n*100)+'%';
  Object.assign($('keys').style,vertical
    ? {left:'auto',right:pct(inset),top:'4%',width:pct(width),height:'92%'}
    : {left:'4%',right:'auto',top:pct(top),width:'92%',height:'41%'});
  if (!video.videoWidth || !video.srcObject) return;
  const parent=stage.parentElement;
  const w=video.videoWidth, h=video.videoHeight;
  const scale=Math.min(parent.clientWidth/(rotate?h:w),parent.clientHeight/(rotate?w:h));
  stage.style.width=(rotate?h:w)*scale+'px';
  stage.style.height=(rotate?w:h)*scale+'px';
  Object.assign(video.style,{
    width:w*scale+'px',height:h*scale+'px',left:'50%',top:'50%',margin:'0',
    transform:'translate(-50%,-50%) scale('+(mx?-1:1)+','+(my?-1:1)+') rotate('+(rotate?90:0)+'deg)'
  });
}
function autoRotate(){
  if (!manualRotation && !game && video.videoWidth) {
    $('rotate').checked=matchMedia('(orientation: portrait)').matches && video.videoWidth>video.videoHeight;
  }
  fit();
}
new ResizeObserver(fit).observe(stage.parentElement);
video.onresize=autoRotate;
matchMedia('(orientation: portrait)').addEventListener('change',autoRotate);
for (const id of geometry) $(id).oninput=()=>{
  if(id==='rotate') manualRotation=true;
  ready=false;fit();sync();
};
function layout(number){
  if(game || pending){
    status('연습을 중단하거나 연결이 끝나면 전환할 수 있어요.');
    return false;
  }
  vertical=number===3;
  document.body.classList.toggle('vertical',vertical);
  document.title=vertical?'Pthoven · 오른손 세로 연습실':'Pthoven · 오른손 연습실';
  $('version').textContent='VER '+number;
  $('verticalOptions').hidden=!vertical;
  $('horizontalOptions').hidden=vertical;
  $('eyebrow').textContent=vertical?'RIGHT HAND   /   VERTICAL':'RIGHT HAND   /   HORIZONTAL';
  $('instruction').textContent=vertical?'오른쪽 건반에서 아래쪽 도부터 위쪽 높은 도까지 연주해요.':'카메라에 오른손을 보여주고 건반 위에 가볍게 놓아 주세요.';
  for (const {key,left,width,height} of config.keys){
    const el=keys.get(key);
    Object.assign(el.style,vertical
      ? {left:'0',right:'auto',top:(1-left-width)*100+'%',width:height*100+'%',height:width*100+'%'}
      : {left:left*100+'%',right:'auto',top:'0',width:width*100+'%',height:height*100+'%'});
  }
  $('tips').replaceChildren();
  ready=false; autoRotate();sync();
  return true;
}

function disconnect(){
  if (sid) navigator.sendBeacon('/api/v2/close',new Blob([JSON.stringify({sid})],{type:'application/json'}));
  revision++; inspectedPoint=null; $('inspect').checked=false; $('inspection').hidden=true;
  sid=game=null; ready=false; last=-1;
  camera.stop();handFocus.stream(null);video.srcObject=null;
  stage.classList.remove('live');
  stage.style.width=stage.style.height='';
  $('tips').replaceChildren();
  coach.clear();sync();$('method').onchange();status('카메라 대기 중');
}
window.addEventListener('pagehide',disconnect);
$('close').onclick=disconnect;
async function connect(){
  const device=$('device').value;
  disconnect();
  if (window.AudioContext) {audio ??= new AudioContext(); audio.resume().catch(()=>{});}
  status('카메라와 손 추적 모델을 준비하고 있어요.');
  const stream=await camera.connect(device);
  if (!stream) return;
  video.srcObject=stream; handFocus.stream(stream);
  await video.play();
  await refresh();
  const session=await api('/connect',{mode:$('method').value});
  sid=session.sid;
  if (session.mode!==$('method').value && $('method').value==='palm'){
    disconnect();
    throw new Error('이 서버는 기존 보정 전용이에요. 빠른 보정을 선택하세요.');
  }
  received=performance.now();
  stage.classList.add('live');
  panel(false);autoRotate();
}
function sound(key){
  const i=config.keys.find(k=>k.key===key);
  if (!audio || !i) return;
  const note = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'].indexOf(key.slice(0,-1));
  const osc=audio.createOscillator(), gain=audio.createGain(), t=audio.currentTime;
  osc.frequency.value=261.626*2**((note+(key==='C5'?12:0))/12);
  gain.gain.setValueAtTime(.001,t);
  gain.gain.exponentialRampToValueAtTime(.16,t+.008);
  gain.gain.exponentialRampToValueAtTime(.001,t+.45);
  osc.connect(gain).connect(audio.destination);osc.start();osc.stop(t+.5);
}
async function act(reconnect=false){
  pending=true;sync();
  try {
    if (!sid || reconnect) await connect();
    else if(game){ await api('/cancel',{}); game=null; }
    else {
      panel(false);
      if (window.AudioContext) {audio ??= new AudioContext(); await audio.resume();}
      const bpm=+$('tempo').value, song=chart();
      const data=await api('/start',{time:performance.now(),song:song.id,bpm,ack:coach.take()});
      coach.clear();
      game={...data,notes:song.notes.map(n=>({...n,at:data.start+60000*n.onset_quarter/bpm}))};
    }
  } catch(e) {if (!sid) disconnect(); status(e.message);panel(true);}
  finally {pending=false;sync();}
}
$('method').onchange=()=>{
  $('methodHint').textContent=$('method').value==='palm'?
    '손가락마다 약 6초 동안 여러 번 두드려요. 실패한 손가락만 다시 학습해요.':
    '손가락마다 한 번 들고 안내에 맞춰 내려놓아요.';

};
$('switch').onclick=()=>act(true);
play.onclick=()=>sid && !game && !$('panel').hidden ? panel(false) : act();
function guide(t){
  if (!game) return;
  const n=game.notes.findIndex(note=>note.at+250>=t);
  const current=game.notes[n];
  const label=t<game.start?Math.ceil((game.start-t)/1000):current?(n+1)+' / '+game.notes.length:'마무리';
  $('now').textContent=label+(current?'  ·  '+current.key:'');
  $('queue').textContent=current?game.notes.slice(n+1,n+5).map(note=>note.key).join('  ›  '):'';
  const ms=current ? current.at-t : 0;
  $('beat').style.transform='scaleX('+Math.min(1,Math.max(0,1-ms/900))+')';
  $('guide').classList.toggle('onbeat',!!current && Math.abs(ms)<110);
  keys.forEach((k,key)=>k.classList.toggle('target',key===current?.key));
}
async function loop(t){
  requestAnimationFrame(loop);
  if (!sid || pending) return;
  guide(t);
  if (t-received>2200) {
    ready=false;sync();status('영상 응답이 늦어요. 입력 설정에서 다시 연결할 수 있어요.');
  }
  if (busy || video.readyState<2 || last===video.currentTime) return;
  const id=sid, generation=revision;
  busy=true;last=video.currentTime;
  try {
    canvas.width=Math.min(800,video.videoWidth);
    canvas.height=Math.round(canvas.width*video.videoHeight/video.videoWidth);
    ctx.drawImage(video,0,0,canvas.width,canvas.height);
    const frameView=view();
    const r=await api('/frame',{time:performance.now(),image:canvas.toDataURL('image/jpeg',.83),preview:!$('panel').hidden && !game,...frameView});
    if (generation!==revision || id!==sid || frameView.vertical!==vertical || frameView.rotate!==view().rotate) return;
    if (r.loading) {status('손 추적 모델 준비 중…');return;}
    received=performance.now();
    if (ready!==r.ready) {ready=r.ready;sync();}
    calibration(r.calibration);
    inspect(r.points,frameView);
    handFocus.observe(r.points,frameView);
    const tips=$('tips');
    if (!r.points.length) tips.replaceChildren();
    else [4,8,12,16,20].forEach((j,i)=>{
      const dot=tips.children[i] || tips.appendChild(document.createElement('i'));
      dot.classList.toggle('prompt',!game && i===r.calibration.completed && promptPhases.includes(r.calibration.phase));
      dot.style.left=r.points[j][0]*100+'%';dot.style.top=r.points[j][1]*100+'%';
    });
    if(!game && !$('panel').hidden) status('설정 완료를 누르면 보정을 이어가요.');
    else status(!r.points.length?'오른손 전체를 보여 주세요':!ready?(game?'추적 복구 중 · 손을 편하게 놓아 주세요':'오른손 보정 중 · '+r.calibration.completed+'/5'):game?'초록 건반에 맞춰 연주하세요':'준비 완료 · 자유롭게 건반을 쳐 보세요');
    if(r.key){
      const key=keys.get(r.key);
      key.classList.add('hit');setTimeout(()=>key.classList.remove('hit'),160);sound(r.key);
    }
    if(r.score){game=null;sync();coach.show(r.score);}
  } catch(e){if(id===sid){disconnect();status(e.message);panel(true);}}
  finally{busy=false;}
}
async function init(){
  config=await api('');
  if (!config.modes?.includes('palm')) {
    $('method').value='quick';
    $('method').querySelector('[value=palm]').disabled=true;
  }
  $('method').onchange();
  config.keys.forEach(({key,height},i)=>{
    const el=document.createElement('div');
    el.className='key'+(height<1?' black':'');
    el.textContent=names[i]||'';
    el.appendChild(document.createElement('small')).textContent=key;
    keys.set(key,el);$('keys').append(el);
  });
  layout(vertical?3:2);
  versions($('versions'),vertical?3:2,layout);
  config.charts.forEach(c=>$('song').add(new Option(c.title_ko,c.id)));
  config.tempos.forEach(b=>$('tempo').add(new Option(b+' BPM',b)));
  $('tempo').value='60';
  $('song').onchange=()=>{coach.clear();$('credit').textContent=chart().attribution+' · 영상 기반 타건 추정 · 실제 접촉 미확인';};
  $('song').onchange();sync();refresh();requestAnimationFrame(loop);
}
init().catch(e=>status(e.message));
