import {CameraSession, cameraError} from './camera-session.mjs';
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
const controls = ['song','tempo','mx','my','top','switch','device','refresh'];
let config, sid, game, audio, busy=false, ready=false, pending=false, last=-1, received=0;
const chart = () => config.charts[$('song').selectedIndex];
const view = () => ({mx:$('mx').checked, my:$('my').checked, top:+$('top').value/100});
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

function sync(){
  play.textContent = game?'연습 중단':sid?'연습 시작':'카메라 연결';
  play.disabled = !!(pending || (!game && sid && !ready));
  controls.forEach(id=>$(id).disabled = pending || !!game);
  $('intro').hidden=!!sid;
  $('guide').hidden=!game;
  if (!game) keys.forEach(k=>k.classList.remove('target'));
}
function fit(){
  const {mx,my,top}=view();
  video.style.transform='scale('+(mx?-1:1)+','+(my?-1:1)+')';
  $('keys').style.top=top*100+'%';
  if (!video.videoWidth) return;
  const parent = stage.parentElement;
  const scale = Math.min(parent.clientWidth/video.videoWidth,parent.clientHeight/video.videoHeight);
  stage.style.width=video.videoWidth*scale+'px';
  stage.style.height=video.videoHeight*scale+'px';
}
new ResizeObserver(fit).observe(stage.parentElement);
video.onresize=fit;
for (const id of ['top','mx','my']) $(id).oninput=()=>{ready=false; fit();sync();};

function disconnect(){
  if (sid) navigator.sendBeacon('/api/v2/close',new Blob([JSON.stringify({sid})],{type:'application/json'}));
  sid=game=null; ready=false; last=-1;
  camera.stop();video.srcObject=null;
  stage.classList.remove('live');
  stage.style.width=stage.style.height='';
  $('tips').replaceChildren();
  coach.clear();sync();status('카메라 대기 중');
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
  video.srcObject=stream;
  await video.play();
  await refresh();
  sid=(await api('/connect',{})).sid;
  received=performance.now();
  stage.classList.add('live');
  panel(false);fit();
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
$('switch').onclick=()=>act(true);
play.onclick=()=>act();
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
  const id=sid;
  busy=true;last=video.currentTime;
  try {
    canvas.width=Math.min(800,video.videoWidth);
    canvas.height=Math.round(canvas.width*video.videoHeight/video.videoWidth);
    ctx.drawImage(video,0,0,canvas.width,canvas.height);
    const r=await api('/frame',{time:performance.now(),image:canvas.toDataURL('image/jpeg',.83),...view()});
    if (id!==sid) return;
    if (r.loading) {status('손 추적 모델 준비 중…');return;}
    received=performance.now();
    if (ready!==r.ready) {ready=r.ready;sync();}
    const tips=$('tips');
    if (!r.points.length) tips.replaceChildren();
    else [4,8,12,16,20].forEach((j,i)=>{
      const dot=tips.children[i] || tips.appendChild(document.createElement('i'));
      dot.style.left=r.points[j][0]*100+'%';dot.style.top=r.points[j][1]*100+'%';
    });
    status(!r.points.length?'오른손 전체를 보여 주세요':!ready?'손을 잠시 편하게 놓아 주세요':game?'초록 건반에 맞춰 연주하세요':'준비 완료 · 자유롭게 건반을 쳐 보세요');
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
  config.keys.forEach(({key,left,width,height},i)=>{
    const el=document.createElement('div');
    el.className='key'+(height<1?' black':'');
    Object.assign(el.style,{left:left*100+'%',width:width*100+'%',height:height*100+'%'});
    el.textContent=names[i]||'';
    el.appendChild(document.createElement('small')).textContent=key;
    keys.set(key,el);$('keys').append(el);
  });
  config.charts.forEach(c=>$('song').add(new Option(c.title_ko,c.id)));
  config.tempos.forEach(b=>$('tempo').add(new Option(b+' BPM',b)));
  $('tempo').value='60';
  $('song').onchange=()=>{coach.clear();$('credit').textContent=chart().attribution+' · 영상 기반 타건 추정 · 실제 접촉 미확인';};
  $('song').onchange();sync();refresh();requestAnimationFrame(loop);
}
init().catch(e=>status(e.message));
