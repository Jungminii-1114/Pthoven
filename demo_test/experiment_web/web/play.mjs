import {songs} from './play-songs.mjs';
import {Round,keyAt} from './play-engine.mjs';
const $=id=>document.getElementById(id);
const labels=['도','레','미','파','솔'],letters='ASDFG';
const pitches=[261.63,293.66,329.63,349.23,392];
let ctx;
function audio(){
  if(!window.AudioContext)return;
  ctx??=new AudioContext();
  if(ctx.state==='suspended')void ctx.resume();
}
function tone(k,length=.55){
  if(!ctx||!$('playSound').checked)return;
  const t=ctx.currentTime;
  for(const [ratio,volume] of [[1,.19],[2,.057],[3,.021]]){
    const osc=ctx.createOscillator(),amp=ctx.createGain();
    osc.frequency.value=pitches[k]*ratio;
    amp.gain.setValueAtTime(.0001,t);
    amp.gain.exponentialRampToValueAtTime(volume,t+.009);
    amp.gain.exponentialRampToValueAtTime(.0001,t+length);
    osc.connect(amp).connect(ctx.destination);osc.start();osc.stop(t+length+.02);
  }
}

export function initPlay(input,panel){
  let round=null,paused=null,frame=0,visible=false,preview=[],noticeUntil=0,acceptAfter=0;
  const song=()=>songs[+$('song').value],camera=()=>$('playInput').value==='camera';
  const width=()=>+$('spanKeys').value/100,pan=()=>+$('panKeys').value/100;
  const keys=labels.map((name,k)=>{
    const key=document.createElement('button');
    key.innerHTML=name+'<small>'+letters[k]+'</small>';
    key.onclick=()=>{if(!camera())press(k,performance.now());};
    $('ivory').append(key);return key;
  });
  songs.forEach((s,i)=>$('song').add(new Option(s.title+' · '+s.notes.length+'음',i)));
  const config=['playInput','song','pace','tempo','playStart','listen','spanKeys','panKeys','keyY'];
  function place(){
    const v=$('video'),W=innerWidth,H=innerHeight;
    const scale=Math.min(W/(v.videoWidth||W),H/(v.videoHeight||H));
    const vw=camera()&&v.videoWidth?v.videoWidth*scale:W;
    const vh=camera()&&v.videoHeight?v.videoHeight*scale:H;
    const y=Math.min(H-94,Math.max(Math.min(210,H*.57),(H-vh)/2+vh*(+$('keyY').value/100)));
    Object.assign($('runway').style,{width:vw*width()+'px',left:(W-vw)/2+vw*(1-width())*pan()+'px',top:y+'px'});
  }
  function stopPreview(){
    preview.forEach(clearTimeout);preview=[];$('listen').textContent='♬ 미리 듣기';
  }
  function flash(k){
    keys[k].animate([{background:'#ffcf85',transform:'translateY(4px)'},{transform:'translateY(0)'}],{duration:240});
  }
  $('listen').onclick=()=>{
    if(preview.length)return stopPreview();
    audio();$('playSound').checked=true;
    const beat=60000/+$('tempo').value;
    $('listen').textContent='■ 듣기 중지';
    for(const [k,onset,len] of song().notes)preview.push(setTimeout(()=>{tone(k,Math.min(1.2,len*beat/1000));flash(k);},onset*beat));
    preview.push(setTimeout(stopPreview,(song().notes.at(-1)[1]+1)*beat));
  };
  function settings(){
    stopPreview();place();
    $('credit').textContent=song().attribution;
    $('tempoLabel').textContent=$('tempo').value+' BPM';
    $('tempoRow').hidden=$('pace').value==='wait';
    $('playHint').textContent=camera()?'보정한 손가락 하나로도 연주할 수 있어요. 손끝을 원하는 열로 옮겨 들었다 내려주세요. 보정 · '+(input.calibrated()||'없음'):'왼쪽부터 A S D F G 키를 누르거나 화면 건반을 터치하세요.';
    $('playStatus').textContent='';
    document.body.classList.toggle('noCameraPlay',visible&&!camera());
    $('playSong').textContent=song().title;
    $('playNext').textContent='첫 음 · '+labels[song().notes[0][0]];
    $('playScore').textContent=song().notes.length+'음';
  }
  for(const id of ['playInput','song','pace','tempo','spanKeys','panKeys','keyY'])$(id).addEventListener('input',settings);
  window.addEventListener('resize',place);$('video').addEventListener('resize',place);
  function notice(text){$('playMsg').textContent=text;noticeUntil=performance.now()+500;}
  function press(k,t){
    if(!round||paused!==null||!Number.isFinite(t)||t<acceptAfter)return;
    if(k<0){notice('건반 영역 안에서 연주하세요');return;}
    const judgement=round.press(k,t);
    if(!judgement)return;
    tone(k);flash(k);
    notice(({early:'조금 빨라요',wrong:labels[k]+' 입력 · '+labels[round.next]+'를 쳐 보세요',hit:'좋아요!',perfect:'정확해요!'})[judgement]);
    if(round.done)finish();
  }
  document.addEventListener('tap-events',({detail})=>{
    if(!round||!camera())return;
    for(const e of detail)press(keyAt(e.tip?.[0],$('mirror').checked,width(),pan()),e.t_ms);
  });
  document.addEventListener('keydown',e=>{
    if(!round||camera()||e.repeat||e.metaKey||e.ctrlKey||e.altKey)return;
    const k=['KeyA','KeyS','KeyD','KeyF','KeyG'].indexOf(e.code);
    if(k>=0){e.preventDefault();press(k,performance.now());}
  });
  function pause(text){
    if(!round||paused!==null)return;
    paused=performance.now();cancelAnimationFrame(frame);
    $('playPause').textContent='계속';$('playMsg').textContent=text;
  }
  $('playPause').onclick=()=>{
    if(!round)return;
    if(paused===null)return pause('일시정지');
    if(camera()&&input.status()){$('playMsg').textContent=input.status();return;}
    const now=performance.now();round.start+=now-paused;acceptAfter=now;paused=null;
    $('playPause').textContent='일시정지';noticeUntil=0;tick();
  };
  document.addEventListener('visibilitychange',()=>{if(document.hidden)pause('탭을 벗어나 일시정지했어요.');});
  document.addEventListener('play-camera-ended',()=>{
    if(round&&camera()){exit();$('playStatus').textContent='카메라 연결이 끊겼어요. 다시 연결하고 보정하세요.';}
  });
  function score(){
    $('playScore').textContent=round.hits+' / '+round.notes.length+'　'+round.combo+' 콤보';
    $('playProgress').firstChild.style.width=100*round.cursor/round.notes.length+'%';
  }
  function tick(){
    if(!round||paused!==null)return;
    const now=performance.now();
    if(camera()&&input.status())return pause(input.status());
    // Allow delayed Python events to arrive, but match on their original return time.
    if(round.expire(now-(camera()?200:0)))notice('놓쳤어요');
    if(round.done)return finish();
    const i=round.cursor,wait=round.mode==='wait';
    $('playNext').textContent=(i+1)+'번째 · '+labels[round.next];
    keys.forEach((k,j)=>k.classList.toggle('target',j===round.next));
    score();
    if(now>=noticeUntil)$('playMsg').textContent=now<round.start?String(Math.ceil((round.start-now)/1000)):
      wait?'다음 음  '+round.notes.slice(i,i+5).map(n=>labels[n[0]]).join('  ·  '):'';
    const height=Math.max(60,$('runway').offsetTop-(innerHeight<=600?120:203));
    for(const [j,tile] of [...$('falling').children].entries()){
      const distance=wait?(j-i)*54+Math.max(0,round.start-now)*height/2000:(round.due(j)-now)*height/2000;
      tile.hidden=j<i||distance>height;
      tile.classList.toggle('now',j===i);
      if(!tile.hidden)tile.style.transform='translateY('+(-Math.max(0,distance))+'px)';
    }
    frame=requestAnimationFrame(tick);
  }
  function start(){
    if(round)return;
    stopPreview();audio();
    const error=input.acquire(camera());
    if(error){if(!$('recap').hidden)exit();$('playStatus').textContent=error;$('playStatus').scrollIntoView({block:'nearest'});return;}
    for(const id of config)$(id).disabled=true;
    $('recap').hidden=true;$('playPause').hidden=false;$('playPause').textContent='일시정지';
    panel(false);$('toggle').hidden=true;document.body.classList.add('performing');
    place();noticeUntil=0;paused=null;acceptAfter=performance.now();
    round=new Round(song().notes,$('pace').value,+$('tempo').value,acceptAfter+2000);
    $('falling').replaceChildren(...round.notes.map(([k],i)=>{
      const tile=document.createElement('div');tile.style.left=k*20+'%';
      tile.textContent=(i+1)+' '+labels[k];return tile;
    }));
    tick();
  }
  function clearRound(){
    cancelAnimationFrame(frame);round=null;paused=null;input.release();
    keys.forEach(k=>k.classList.remove('target'));$('falling').replaceChildren();
    $('playMsg').textContent='';$('playPause').hidden=true;
    for(const id of config)$(id).disabled=false;
  }
  function finish(){
    score();
    $('summaryTitle').textContent=round.hits+' / '+round.notes.length+'음 성공';
    $('summaryStats').textContent='최고 '+round.best+' 콤보 · 다른 음 '+round.wrong+'회 · 놓침 '+round.missed+'회'+(round.mode==='beat'?' · 정확한 박자 '+round.perfect+'회':'');
    $('summaryHint').textContent=round.missed?'속도를 낮추거나 따라 치기 모드에서 다시 연습해 보세요.':round.wrong?'다른 음을 누른 부분을 천천히 반복해 보세요.':'다음 곡이나 더 빠른 박자에 도전해 보세요.';
    $('playNext').textContent='연주 완료';$('recap').hidden=false;
    clearRound();
  }
  function exit(){
    if(round)clearRound();
    $('recap').hidden=true;$('toggle').hidden=false;document.body.classList.remove('performing');
    $('playProgress').firstChild.style.width='0%';panel(true);settings();
  }
  $('playStart').onclick=start;$('again').onclick=start;$('playExit').onclick=exit;$('pickSong').onclick=exit;
  return {visible(on){
    visible=on;$('piano').hidden=!on;document.body.classList.toggle('playingView',on);
    if(on)settings();else{stopPreview();document.body.classList.remove('noCameraPlay');}
  },running:()=>!!round||!$('recap').hidden,exit};
}
