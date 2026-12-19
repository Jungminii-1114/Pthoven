import {VideoClock} from './video-clock.mjs';
import {CALIBRATION_CAPTURE,FINGERS,PythonTapClient,RawCalibrationCapture,tapAPI} from './python-tap-client.mjs';
import {RECORDING_PROTOCOL,recordingCue,trialPlan,selectedCount} from './tap-recording-protocol.mjs';
import {loadTapMode,saveTapMode,TAP_MODE_LABELS} from './tap-mode-settings.mjs';
import {CameraSession,isIPhone,cameraError,describeInventory,discoverPhone,phoneCandidates} from './camera-session.mjs';
import {SkinObserver} from './skin-observer.mjs';
import {JpegEncoder,RgbRecorder,rgbAPI} from './rgb-recorder.mjs';
import {LiveTapTrace,formatSignals,formatThresholds,selectHandInput,formatTraceHealth} from './tap-live-diagnostics.mjs';
const $=id=>document.getElementById(id);
$('calibrationTiming').textContent =
  `준비 ${CALIBRATION_CAPTURE.prepareMs / 1000}초 · 수집 ${CALIBRATION_CAPTURE.durationMs / 1000}초 이상 · 최소 ${CALIBRATION_CAPTURE.minFrames}프레임`;
const video=$('video'),canvas=$('preview'),ctx=canvas.getContext('2d');
let activeMode=loadTapMode();$('tapMode').value=activeMode;
function showTapMode(){$('modeStatus').textContent=`선택한 판정 방식: ${TAP_MODE_LABELS[activeMode]}`;}
showTapMode();
let gameLocked=false,lastHand=-Infinity;
let stream=null,tracker=null,raf=0,videoClock=null,busy=false,connecting=false;
let connectionRequest=0,trackerRequest=0,trackerLoading=false,trackerError=null,lastFrameAt=0,frameCount=0,statsAt=0,statsCount=0,previewFps=0;
let models={},restFrames=[],capture=null,trial=null,trials=[],total=0,calibrationEpoch=0;
let calibrationAttempts=[],lastCaptureUI=0;
let rgbSaving=false,rgb=null,rgbUnsaved=null,rgbEncoder=null;
let lastStatusRender=-Infinity,lastTrackerRender=-Infinity;
const liveTrace=new LiveTapTrace();let lastSignalRender=-Infinity;
const names={thumb:'엄지',index:'검지',middle:'중지',ring:'약지',pinky:'소지'};
const pythonClient=new PythonTapClient({onStatus:text=>{$('pythonState').textContent=text;},
  onError:error=>{$('pythonState').textContent=`Python 연결 문제: ${error.message}`;if(trial)trial.processing_errors.push({t_ms:performance.now()-trial.started_ms,error:error.message});message(`Python 판정 보류: ${error.message}`);},
  onFrame:(observed,target,transport)=>{
    if(capture||busy)return;
    liveTrace.add(transport.input_frame,observed);
    if(performance.now()-lastSignalRender>=200||observed.events.length){lastSignalRender=performance.now();$('signals').textContent=formatSignals(observed.signals,names);$('windowCount').textContent=liveTrace.candidateCount;$('traceHealth').textContent=formatTraceHealth(liveTrace.summary);drawTapTrend();}
    const events=observed.events.map(e=>({...e,decision_frame_ms:e.emitted_ms,received_ms:transport.received_ms,latency_ms:transport.received_ms-e.t_ms}));
    if(events.length){
      if(document.dispatchEvent)document.dispatchEvent(new CustomEvent("tap-events",{detail:events}));
      total+=events.length;$('count').textContent=total;$('lastEvent').textContent=events.map(e=>`${names[e.finger]} · TIP 복귀 + 관절 · 출력 ${e.latency_ms.toFixed(0)}ms`).join(' · ');}
    if(target&&target===trial&&observed.t_ms>=target.started_ms&&observed.t_ms<=target.started_ms+(target.duration_ms??Infinity)){
      const thresholds=observed.signals[target.selected_finger]?.decision?.thresholds;
      if(thresholds)target.test_settings.thresholds??=structuredClone(thresholds);
      target.predictions.push(...events.map(e=>({...e,t_ms:e.t_ms-target.started_ms,emitted_ms:e.emitted_ms-target.started_ms,received_ms:e.received_ms-target.started_ms})));
    }
  }});
const cameraSession=new CameraSession(navigator.mediaDevices,onCameraChange);
let skinHistory=[];
const skinObserver=new SkinObserver({
  send:async payload=>{
    const response=await fetch('/api/skin/observe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(3000)});
    const result=await response.json();if(!response.ok)throw Error(result.error||`HTTP ${response.status}`);return result;
  },
  onStatus:text=>{$('skinSignals').textContent=text;},
  onResult:(result,target,pair)=>{
    const emitted=performance.now();
    $('skinPreview').src=pair.patch;$('skinPreview').hidden=false;
    $('skinSignals').textContent=result.valid?
      `국소 움직임  ${result.local_flow_px.toFixed(4)} px/쌍\n겉보기 변형  ${result.apparent_strain.toFixed(4)}\n밝기 변화    ${result.brightness_shift.toFixed(2)}\n프레임 간격  ${result.dt_ms.toFixed(0)} ms · 응답 ${(emitted-result.t_ms).toFixed(0)} ms`:
      `분석 보류: ${result.reason==='insufficient_texture'?'패치의 질감이 부족합니다.':result.reason}`;
    skinHistory.push(result.valid?result.local_flow_px:null);skinHistory=skinHistory.slice(-80);drawSkinTrend();
    if(target&&trial===target&&result.previous_t_ms>=target.started_ms){
      target.skin_observations.push({...result,previous_t_ms:result.previous_t_ms-target.started_ms,t_ms:result.t_ms-target.started_ms,emitted_ms:emitted-target.started_ms,
        ...(target.capture_skin?{previous_patch:pair.previous_patch,patch:pair.patch}:{})});
    }
  }
});
function drawSkinTrend(){
  const c=$('skinTrend'),k=c.getContext('2d');k.clearRect(0,0,c.width,c.height);k.fillStyle='#090d15';k.fillRect(0,0,c.width,c.height);
  const max=Math.max(.05,...skinHistory.filter(x=>x!==null));k.fillStyle='#aab7cb';k.font='12px system-ui';k.fillText(`0 – ${max.toFixed(3)} px/쌍`,8,16);
  k.strokeStyle='#a4e2d0';k.lineWidth=2;k.beginPath();let connected=false;
  skinHistory.forEach((v,i)=>{if(v===null){connected=false;return;}const x=8+i*(c.width-16)/79,y=c.height-8-v/max*(c.height-30);if(connected)k.lineTo(x,y);else k.moveTo(x,y);connected=true;});k.stroke();
}
function setStatusText(id,text){
  const value=['activeCamera','videoState','trackerState'].includes(id)?text.replace(/^(현재 장치|영상 수신|손 추적):\s*/,''):text;
  const el=$(id);if(el.textContent===value)return;el.textContent=value;el.title=value;
}
function message(text){setStatusText('status',text);}
async function resetPython(calibration={}){const requestedMode=$('tapMode').value;liveTrace.clear();lastSignalRender=-Infinity;$('signals').textContent='Python 판정 대기';$('windowCount').textContent='0';$('traceHealth').textContent=formatTraceHealth(liveTrace.summary);drawTapTrend();const ready=await pythonClient.reset(calibration,{mode:requestedMode});if(ready&&requestedMode===$('tapMode').value){activeMode=requestedMode;saveTapMode(activeMode);showTapMode();}return ready;}
function restartDetector(){return resetPython(models);}
function reset(){lastHand=-Infinity;calibrationEpoch++;if(rgb&&!trial)void stopRgb();skinObserver.reset();if(capture||(busy&&!rgbSaving))cancelCapture();if(trial)void stopTrial();models={};void resetPython();restFrames=[];total=0;$('count').textContent='0';$('calibrated').textContent='보정된 손가락: 없음';$('calibrationProgress').textContent='기준 자세부터 저장하세요.';}
function clearPreview(){if(gameLocked)document.dispatchEvent(new Event("play-camera-ended"));if(rgb&&!trial)void stopRgb();skinObserver.reset();videoClock?.stop();cancelAnimationFrame(raf);video.srcObject=null;ctx.clearRect(0,0,canvas.width,canvas.height);if(capture||(busy&&!rgbSaving))cancelCapture();if(trial)void stopTrial();$('cameraPlaceholder').hidden=false;}
let scan=null,inventoryJob=null,cameraLocked=false,scanTimer;
const probeSession=new CameraSession(navigator.mediaDevices);
const scanText=text=>setStatusText('cameraScan',text);
function cancelSearch(){
  if(!scan)return;
  scan=null;probeSession.stop();$('useIPhone').textContent='iPhone 연결';scanText('');
}
function cameraControls(){
  const locked=cameraLocked||connecting;
  for(const id of ['camera','connect','useIPhone'])$(id).disabled=locked;
}
async function permission(){
  try{return (await navigator.permissions.query({name:'camera'})).state;}catch{return 'unknown';}
}
function onCameraChange(state){
  stream=state.stream;
  cameraControls();
  if(!stream)clearPreview();
  setStatusText('cameraState',state.phase==='streaming'?'카메라 열림 · 영상 확인 중':state.phase==='opening'?'카메라 권한·장치 응답 대기':'카메라 미연결');
  if(!stream){setStatusText('activeCamera','없음');setStatusText('videoState','대기');setStatusText('trackerState','대기');$('cameraStatus').dataset.state='waiting';}
  if(state.error){
    const text=cameraError(state.error)+(stream?' 기존 카메라를 유지합니다.':'');
    if(!stream)setStatusText('cameraState','카메라 연결 문제');
    scanText(text);message(text);
  }
}
function stopCamera(){
  cancelSearch();connectionRequest++;connecting=false;cameraControls();cameraSession.stop();
}
function refreshCameraList(){
  if(!inventoryJob)inventoryJob=readInventory().finally(()=>{inventoryJob=null;});
  return inventoryJob;
}
async function readInventory(){
  try{
    const [cameras,grant]=await Promise.all([cameraSession.refresh(),permission()]);
    const select=$('camera'),active=stream?.getVideoTracks()[0]?.getSettings().deviceId;
    const previous=active||select.value;
    const options=cameras.map((c,i)=>new Option(c.label?`${isIPhone(c)?'📱 ':''}${c.label}`:`권한 전 카메라 ${i+1}`,c.deviceId));
    select.replaceChildren(new Option('기본 카메라',''),...options);
    select.value=cameras.some(c=>c.deviceId===previous)?previous:'';
    const [title,help]=describeInventory(cameras,grant);
    if(!scan&&phoneCandidates(cameras).length&&$('cameraScan').textContent.startsWith('검색 종료'))scanText('');
    setStatusText('cameraInventory',title);
    setStatusText('cameraHelp',help);
    const permissionText={granted:'허용',denied:'차단',prompt:'요청 전',unknown:'상태 조회 미지원'}[grant];
    setStatusText('cameraFacts',`브라우저 권한 ${permissionText} · 영상 장치 ${cameras.length}개 · ${cameras.map(d=>d.label||'이름 비공개').join(' / ')}`);
    return cameras;
  }catch(error){
    setStatusText('cameraInventory','카메라 목록 조회 실패');
    setStatusText('cameraHelp',cameraError(error));throw error;
  }
}
const updateInventory=()=>refreshCameraList().catch(()=>null);
async function connect(deviceId=$('camera').value){
  if(connecting||cameraLocked)return;
  cancelSearch();scanText('');
  const request=++connectionRequest;connecting=true;cameraControls();
  try{
    message('카메라 권한을 허용해주세요. 영상과 손 추적 상태는 아래에서 각각 확인할 수 있습니다.');
    const acquired=await cameraSession.connect(deviceId);
    if(!acquired||request!==connectionRequest)return;
    // Only a successful device change invalidates calibration and the preview loop.
    videoClock?.stop();cancelAnimationFrame(raf);reset();
    video.srcObject=acquired;video.muted=true;
    // Display native video immediately, even if model loading or inference fails.
    video.play().catch(error=>{if(request===connectionRequest){video.controls=true;message(`영상 재생 버튼을 눌러주세요: ${error.message}`);}});
    lastFrameAt=performance.now();frameCount=0;statsAt=performance.now();statsCount=0;previewFps=0;lastStatusRender=-Infinity;lastTrackerRender=-Infinity;
    const track=acquired.getVideoTracks()[0];
    setStatusText('activeCamera',`${isIPhone(track)?'📱 ':''}${track.label||'이름 없는 카메라'}`);
    message(`카메라 연결: ${track.label||'이름 없는 카메라'} · 영상 수신을 확인하고 있습니다.`);
    videoClock=new VideoClock(video,track.getSettings().frameRate,processFrame);
    videoClock.start();loop();void loadTracker();void updateInventory();
    return acquired;
  }catch(error){
    if(request===connectionRequest){void updateInventory();return error;}
  }finally{if(request===connectionRequest){connecting=false;cameraControls();}}
}
async function connectIPhone(){
  if(connecting||cameraLocked)return;
  if(scan){cancelSearch();return;}
  const token=scan={};$('useIPhone').textContent='검색 취소';
  const active=()=>scan===token&&!cameraLocked;
  const current=stream?.getVideoTracks()[0];
  if(isIPhone(current)&&!current.muted&&frameCount&&performance.now()-lastFrameAt<2500){
    cancelSearch();scanText('이미 iPhone 영상을 받고 있습니다.');return;
  }
  try{
    if(await permission()==='denied')throw Object.assign(Error(),{name:'NotAllowedError'});
    const phone=await discoverPhone({
      active,permission,refresh:refreshCameraList,progress:scanText,
      probe:stream?null:async()=>{
        // Some browsers hide labels as soon as the permission stream is closed.
        // cancelSearch releases this temporary stream on success, failure or cancel.
        await probeSession.connect();
      }
    });
    if(!active())return;
    cancelSearch();
    if(!phone){scanText('검색 종료 · 연결 상태를 확인하고 iPhone 연결을 다시 눌러주세요.');return;}
    if(document.hidden){scanText('탭을 다시 열고 iPhone 연결을 눌러주세요.');return;}
    const result=await connect(phone.deviceId);
    if(result&&['NotFoundError','OverconstrainedError'].includes(result.name)&&!cameraLocked){
      const request=connectionRequest;
      const next=phoneCandidates(await refreshCameraList());
      if(request===connectionRequest&&!scan&&next.length===1&&next[0].deviceId!==phone.deviceId)
        await connect(next[0].deviceId);
    }
  }catch(error){
    if(active()){cancelSearch();scanText(cameraError(error));}
  }
}
function scheduleInventory(){
  clearTimeout(scanTimer);
  scanTimer=setTimeout(()=>{if(!document.hidden)void updateInventory();},250);
}
async function loadTracker(){
  if(tracker||trackerLoading)return;
  const request=++trackerRequest;trackerLoading=true;trackerError=null;$('retryTracker').disabled=true;
  setStatusText('trackerState','모델 로딩 중 · 영상은 계속 표시됩니다.');
  let timer;
  const job=(async()=>{
      const {FilesetResolver,HandLandmarker}=await import('https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/+esm');
      const vision=await FilesetResolver.forVisionTasks('https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm');
      const options={baseOptions:{modelAssetPath:'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task',delegate:'GPU'},runningMode:'VIDEO',numHands:2};
      try{return await HandLandmarker.createFromOptions(vision,options);}
      catch{options.baseOptions.delegate='CPU';return await HandLandmarker.createFromOptions(vision,options);}
  })();
  job.then(value=>{if(request!==trackerRequest)value.close();},()=>{});
  try{
    tracker=await Promise.race([job,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('모델 로딩 시간 초과')),25000);})]);
    setStatusText('trackerState','준비 완료 · 손을 보여주세요.');
  }catch(error){trackerRequest++;trackerError=error;tracker=null;setStatusText('trackerState',`사용 불가 (${error.message}) · 영상 연결은 유지됩니다.`);}
  finally{clearTimeout(timer);trackerLoading=false;$('retryTracker').disabled=false;}
}
function updateVideoStatus(t){
  // Refresh text at 2 Hz, independently of camera/inference frame rate.
  if(t-lastStatusRender<500)return;lastStatusRender=t;
  if(t-statsAt>=500){previewFps=(frameCount-statsCount)*1000/(t-statsAt);statsAt=t;statsCount=frameCount;}
  const track=stream?.getVideoTracks()[0];
  const live=frameCount>0&&!track?.muted&&t-lastFrameAt<2500;
  $('cameraStatus').dataset.state=live?'live':'waiting';
  setStatusText('cameraState',live?'● 영상 수신 중':document.hidden?'백그라운드 · 영상 상태 확인 대기':track?.muted?'카메라 신호 일시 중단 · iPhone 잠금 확인':frameCount?'영상 정지 · 다시 연결하세요':'카메라 열림 · 첫 영상 대기');
  setStatusText('videoState',frameCount?`${video.videoWidth}×${video.videoHeight} · ${previewFps.toFixed(0)} FPS · 누적 ${frameCount.toLocaleString('ko-KR')}프레임${live?'':' · 영상이 멈췄다면 iPhone을 확인해주세요.'}`:'대기 · 검은 화면이 계속되면 iPhone과 다른 카메라 사용 앱을 확인해주세요.');
}
function applyOrientation(){
  const transform=`scale(${$('mirror').checked?-1:1},${$('flip').checked?-1:1})`;
  video.style.transform=transform;canvas.style.transform=transform;
  for(const [input,button,label] of [['mirror','mirrorToggle','↔ 좌우 반전'],['flip','flipToggle','↕ 상하 반전']]){
    $(button).setAttribute('aria-pressed',String($(input).checked));
    $(button).textContent=`${label} · ${$(input).checked?'켜짐':'꺼짐'}`;
  }
}
function collect(kind){
  if(!stream)return message('먼저 카메라를 연결하세요.');
  if(!tracker)return message('영상은 연결되어 있습니다. 손 추적이 준비된 후 보정하세요. 필요하면 손 추적 다시 시도를 눌러주세요.');
  if(connecting||busy||trial)return message('연결이나 기록이 끝난 뒤 보정하세요.');
  if(kind==='lift'&&!restFrames.length)return message('기준 자세부터 저장하세요.');
  busy=true;calibrationEpoch++;capture=new RawCalibrationCapture({kind,finger:$('finger').value,start:performance.now()});
  capture.hand_side=$('handSide').value;lockCapture(true);lastCaptureUI=0;
  message(kind==='rest'?'준비 시간에 손가락을 편하게 내려놓으세요. 수집이 시작되면 자세를 유지하세요.':'준비 시간에 선택 손가락만 들어 올리세요. 반복 탭하지 말고 들린 자세를 유지하세요.');
  updateCapture(performance.now());
}
function lockCapture(locked){cameraLocked=locked;if(locked)cancelSearch();cameraControls();for(const id of ['rest','lift','handSide','finger','reset','record','recordQuick','rgbRecord','paired','person','session','setup','scenario','movingFinger','plannedActions','mirrorToggle','flipToggle','liveSkin','skin','tapMode','importCaptureModel'])$(id).disabled=locked;$('cancelCalibration').disabled=!locked;}
function cancelCapture(){calibrationEpoch++;capture=null;busy=false;lockCapture(false);$('calibrationProgress').textContent='보정을 취소했습니다. 기존에 저장한 기준·보정은 유지됩니다.';}
function updateCapture(t){
  if(!capture)return;const s=capture.status(t);
  if(s.phase==='complete'||s.phase==='timeout'){void finishCapture(s);return;}
  if(t-lastCaptureUI<100)return;lastCaptureUI=t;
  $('calibrationProgress').dataset.state='waiting';
  $('calibrationProgress').textContent=s.phase==='preparing'?`준비 ${(s.prepare_remaining_ms/1000).toFixed(1)}초 · ${capture.kind==='rest'?'손가락을 내려놓기':names[capture.finger]+'만 들고 유지하기'}`:
    `수집 중 · ${s.frames}프레임 (최소 ${s.min_frames}) · 유지 ${(Math.min(s.span_ms,s.duration_ms)/1000).toFixed(1)}/${s.duration_ms/1000}초 · 추적 누락 ${s.rejected}회`;
}
async function finishCapture(state){
  const c=capture;if(!c)return;capture=null;const token=calibrationEpoch;
  const attempt={kind:c.kind,finger:c.finger,hand_side:c.hand_side,created_at:new Date().toISOString(),capture:state,frames:c.frames,rest_frames:c.kind==='lift'?restFrames:undefined};
  try{
    if(state.phase==='timeout')throw Error(`연속 관측 부족 · ${state.frames}프레임. 선택한 손을 화면에 유지하세요.`);
    $('calibrationProgress').textContent='Python에서 길이·TIP·관절 특징을 검사 중입니다.';
    const result=c.kind==='rest'?await tapAPI('reference',{frames:c.frames,finger:c.finger}):await tapAPI('calibrate',{rest_frames:restFrames,lift_frames:c.frames,finger:c.finger});
    if(token!==calibrationEpoch)return;
    attempt.diagnostics=result.diagnostics;attempt.diagnostic_text=result.diagnostic_text;
    if(!result.ok){const e=Error(result.error);e.code=result.code;throw e;}
    if(c.kind==='rest'){
      models={};await resetPython();if(token!==calibrationEpoch)return;restFrames=c.frames;total=0;$('count').textContent='0';$('calibrated').textContent='보정된 손가락: 없음';
      message('Python 기준 저장 완료. 자연스러운 연주 자세에서 선택 손가락을 들어 유지하세요.');
    }else{
      const next={...models,[c.finger]:result.model};if(!await resetPython(next)||token!==calibrationEpoch)return;models=next;
      $('calibrated').textContent=`보정된 손가락: ${Object.keys(models).map(f=>names[f]).join(', ')}`;
      message('Python 보정 완료. TIP의 들림·복귀와 관절 변화가 함께 관측되면 후보를 표시합니다.');
    }
    attempt.success=true;$('calibrationProgress').textContent=c.kind==='rest'?'Python 기준 저장 완료':'Python TIP + 관절 보정 완료';$('calibrationProgress').dataset.state='live';
  }catch(error){
    if(token!==calibrationEpoch)return;attempt.success=false;attempt.error={code:error.code||'python_calibration_error',message:error.message};
    message(`보정 보류: ${error.message}`);$('calibrationProgress').textContent=`보정 보류 · ${error.message}`;$('calibrationProgress').dataset.state='waiting';$('calibrationDetails').open=true;
  }finally{if(token===calibrationEpoch){busy=false;lockCapture(false);}}
  if(token!==calibrationEpoch)return;
  $('calibrationDiagnostics').textContent=`${attempt.success?'저장 완료':attempt.error.code+' · '+attempt.error.message}\n${attempt.diagnostic_text||''}\n수집 ${state.frames}프레임 · 추적 누락 ${state.rejected}회`;
  calibrationAttempts.push(attempt);calibrationAttempts=calibrationAttempts.slice(-10);
}
function dorsalPatch(points){
  // Palm-anchored affine crop removes planar translation/rotation/scale only.
  if([0,5,17].some(i=>!points[i]||points[i].x<.02||points[i].x>.98||points[i].y<.02||points[i].y>.98))return null;
  const p=[points[0],points[5],points[17]].map(q=>[q.x*video.videoWidth,q.y*video.videoHeight]);
  const [o,a,b]=p,ux=a[0]-o[0],uy=a[1]-o[1],vx=b[0]-o[0],vy=b[1]-o[1],det=ux*vy-vx*uy;
  if(Math.abs(det)<20)return null;
  const c=document.createElement('canvas');c.width=c.height=48;const k=c.getContext('2d');
  const m00=(-16*vy-16*uy)/det,m01=(16*vx+16*ux)/det;
  const m10=(-36*vy+36*uy)/det,m11=(36*vx-36*ux)/det;
  k.setTransform(m00,m10,m01,m11,24-m00*o[0]-m01*o[1],44-m10*o[0]-m11*o[1]);
  k.drawImage(video,0,0);return c.toDataURL('image/jpeg',.8);
}
function processFrame(t,source){
    if(!stream)return;
    lastFrameAt=t;frameCount++;$('cameraPlaceholder').hidden=true;
    if(canvas.width!==video.videoWidth||canvas.height!==video.videoHeight){canvas.width=video.videoWidth;canvas.height=video.videoHeight;}
    ctx.clearRect(0,0,canvas.width,canvas.height);
    let snapshot=null;
    try{
      // 추적과 저장이 같은 프레임을 쓰도록 먼저 고정한다.
      if(rgb){
        try{snapshot=new VideoFrame(video);}
        catch(error){if(!trial)throw error;trial.processing_errors.push({t_ms:t-trial.started_ms,error:error.message});}
      }
      let result={handedness:[],worldLandmarks:[],landmarks:[]};
      if(tracker){
        try{result=tracker.detectForVideo(snapshot??video,t);}
        catch(error){const failed=tracker;tracker=null;trackerError=error;try{failed.close();}catch{}setStatusText('trackerState',`처리 실패 (${error.message}) · 영상은 유지됩니다. 다시 시도하세요.`);}
      }
      const {world,points,tracking}=selectHandInput(result,$('handSide').value,{ready:!!tracker,error:trackerError});
      if(points)lastHand=t;
      if(!capture&&!busy&&!trial?.stopping)pythonClient.offer({t_ms:t,world_landmarks:world,landmarks:points,tracking},trial&&!trial.stopping?trial:null);
      if(points)skinObserver.offer(()=>dorsalPatch(points),t,trial&&!trial.stopping?trial:null);
      else if(skinObserver.enabled){skinObserver.reset();$('skinSignals').textContent='선택한 손이 보이지 않습니다. 손등을 보여주세요.';}
      if(points)for(const ids of Object.values(FINGERS)){
        ctx.beginPath();ids.forEach((id,j)=>{const q=points[id];j?ctx.lineTo(q.x*canvas.width,q.y*canvas.height):ctx.moveTo(q.x*canvas.width,q.y*canvas.height);});
        ctx.strokeStyle='#a4e2d0';ctx.lineWidth=3;ctx.stroke();
      }
      if(points){
        const finger=capture?.finger||$('finger').value,p=points[FINGERS[finger][3]],x=p.x*canvas.width,y=p.y*canvas.height;
        ctx.beginPath();ctx.arc(x,y,9,0,Math.PI*2);ctx.strokeStyle='#ffd097';ctx.lineWidth=4;ctx.stroke();
      }
      if(tracker&&t-lastTrackerRender>=250){lastTrackerRender=t;setStatusText('trackerState',points?`${$('handSide').value==='Right'?'오른손':'왼손'} 감지 · ${result.landmarks.length}개 손 관측`:
        `준비 완료 · ${$('handSide').value==='Right'?'오른손':'왼손'}이 보이지 않습니다. 반대 손이면 추적할 손을 바꾸세요.`);}
      const rgbRow=rgb?recordRgb(t,source,snapshot,world,points,tracking):null;
      if(capture)capture.observe(t,world,points);
      if(capture)$('signals').textContent='Python 보정 입력 수집 중';
      if(trial&&!trial.stopping){
        const relative=t-trial.started_ms;
        trial.frames.push({...source,frame_id:rgbRow?.frame_id,t_ms:relative,world_landmarks:world,landmarks:points,tracking,cue_phase:recordingCue(relative).phase,skin_patch:trial.capture_skin&&points?dorsalPatch(points):null});
        message(`${recordingCue(relative).text} · ${names[trial.selected_finger]} 후보 ${selectedCount(trial)}회`);
        if(relative>=RECORDING_PROTOCOL.total_ms)stopTrial();
      }
    }catch(error){if(trial){trial.processing_errors.push({t_ms:t-trial.started_ms,error:error.message});trial.frames.push({t_ms:t-trial.started_ms,world_landmarks:null,skin_patch:null});}message(`프레임 처리 보류: ${error.message}`);}
    finally{snapshot?.close();}
}
function loop(){
  if(!stream)return;
  const t=performance.now();
  videoClock.poll(t);
  // Preparation/progress and timeout also advance if video frames stop.
  updateCapture(t);
  if(trial&&t-trial.started_ms>=RECORDING_PROTOCOL.total_ms+500)stopTrial();
  if(rgb&&!trial&&t-rgb.startedMs>=RECORDING_PROTOCOL.total_ms)void stopRgb();
  updateVideoStatus(t);
  raf=requestAnimationFrame(loop);
}
function recordRgb(t,sourceFrame,snapshot,world,points,tracking){
  const {frame_width,frame_height}=rgb.meta;
  const valid=snapshot&&snapshot.displayWidth===frame_width&&snapshot.displayHeight===frame_height;
  const row=rgb.add(t,{...sourceFrame,landmarks:points,world_landmarks:world,tracking},
    ()=>valid?rgbEncoder.encode(snapshot):Promise.reject(Error('영상 프레임 누락 또는 해상도 변경')));
  if(!trial)message(`RGB 수집 · ${recordingCue(t-rgb.startedMs).text} · ${rgb.rows.length}프레임`);
  return row;
}
function readTrialSettings(recording){
  const track=stream.getVideoTracks()[0],settings=track.getSettings();
  const plan=trialPlan($('scenario').value,$('finger').value,$('movingFinger').value,
    $('actionsField').hidden?null:$('plannedActions').valueAsNumber);
  return {schema_version:1,...plan,recording,hand_side:$('handSide').value,
    calibrated_fingers:Object.keys(models),detector_mode:activeMode,engine_revision:pythonClient.engineRevision,
    preview_mirror:$('mirror').checked,preview_flip:$('flip').checked,
    camera:track.label,width:video.videoWidth,height:video.videoHeight,
    camera_fps:settings.frameRate??null,preview_fps_at_start:previewFps,
    skin_patch:$('skin').checked,live_skin:skinObserver.enabled};
}
function validSettings(){
  if(!$('actionsField').hidden&&(!$('plannedActions').value||!$('plannedActions').checkValidity())){
    message('계획 동작 수를 1~999 사이의 정수로 입력하세요.');return false;
  }
  return true;
}
function makeRgb(trial_id,startedMs,testSettings=readTrialSettings('rgb_only')){
    const recorder=new RgbRecorder({trialId:trial_id,startedMs,meta:{test_settings:testSettings,created_at:new Date().toISOString(),person_id:$('person').value,session_id:$('session').value,setup_id:$('setup').value,
      clock_id:`browser-${performance.timeOrigin}`,scenario:$('scenario').value,selected_finger:$('finger').value,hand_side:$('handSide').value,
      frame_width:video.videoWidth,frame_height:video.videoHeight,camera:stream.getVideoTracks()[0]?.label??null,tracker:'mediapipe-tasks-vision@0.10.14 hand_landmarker/float16/1',
      collector:'rgb-recorder-v2',frame_clock:videoClock.native?'video_callback':'playback_fallback',recording_protocol:{...RECORDING_PROTOCOL},calibration:structuredClone(models),detector_mode:activeMode}});
    rgbEncoder=new JpegEncoder();return recorder;
}
async function startRgb(){
  if(connecting||busy||trial||rgb)return message('현재 보정·기록이 끝난 뒤 수집하세요.');
  if(rgbUnsaved)return saveRgb(rgbUnsaved);
  if(!validSettings())return;
  if(!stream||!tracker||!video.videoWidth)return message('카메라와 손 추적을 먼저 준비하세요.');
  busy=true;lockCapture(true);$('cancelCalibration').disabled=true;const source=stream;
  try{
    const {trial_id}=await rgbAPI('',{});
    if(stream!==source)throw Error('카메라 연결이 바뀌었습니다.');
    const startedMs=performance.now();
    rgb=makeRgb(trial_id,startedMs);$('rgbStop').disabled=false;$('rgbState').textContent='수집 중';
  }catch(error){busy=false;lockCapture(false);message(`RGB 수집을 시작하지 못했습니다: ${error.message}`);}
}
async function stopRgb(){
  if(trial)return stopTrial();
  const active=rgb;if(!active)return;rgb=null;busy=true;lockCapture(true);$('cancelCalibration').disabled=true;$('rgbStop').disabled=true;
  await saveRgb(active);
}
async function saveRgb(active){
  const paired=!!active.meta.rule_result;
  const status=text=>{
    $('rgbState').textContent=text;
    if(paired)$('pairedState').textContent=text;
  };
  if(!active.rows.length){rgbUnsaved=null;rgbEncoder?.close();busy=false;lockCapture(false);status('수집한 프레임이 없습니다. 영상 상태를 확인하고 다시 시작하세요.');return;}
  busy=true;lockCapture(true);$('cancelCalibration').disabled=true;$('pairedRetry').hidden=true;
  rgbSaving=true;status('저장 중 · 페이지를 닫지 마세요.');
  try{
    const r=await active.save();rgbUnsaved=null;
    const gaps=active.rows.slice(1).map((row,i)=>row.t_ms-active.rows[i].t_ms);
    const skipped=active.rows.slice(1).reduce((n,row)=>n+row.presentation_gap,0);
    status(`${r.missing_images?'부분 저장':'저장 완료'} ${r.trial_id} · 영상 콜백 공백 ${active.meta.frame_clock==='video_callback'?skipped:'측정 불가'} · 재전송 ${active.retries}회 · ${r.frames}프레임 · 이미지 누락 ${r.missing_images} · 좌표 누락 ${r.missing_landmarks} · ${(1000*gaps.length/(active.rows.at(-1).t_ms-active.rows[0].t_ms||1)).toFixed(0)}FPS · 최대 간격 ${Math.max(0,...gaps).toFixed(0)}ms`);
    if(paired){
      const rule=active.meta.rule_result;
      message(`${r.missing_images?"이미지 누락 · 부분 저장":"동시 저장 완료"} · Python 전송 제외 ${rule.dropped_transport_frames}프레임 · 처리 오류 ${rule.processing_errors.length}건`);
    }else message(r.missing_images?'일부 이미지가 누락됐습니다. 저장 상태를 확인하세요.':'RGB와 좌표를 저장했습니다. 라벨링 화면에서 엄지·약지 구간을 표시하세요.');
  }catch(error){rgbUnsaved=active;$('pairedRetry').hidden=!paired;status(`저장 실패 · 페이지를 닫지 말고 저장을 재시도하세요. ${error.message}`);}
  finally{rgbSaving=false;rgbEncoder?.close();busy=false;lockCapture(false);}
}
async function startTrial(withRgb=false){
  if(!validSettings())return;
  if(withRgb&&rgbUnsaved)return message('수집 탭에서 이전 RGB 저장을 먼저 재시도하세요.');
  if(withRgb&&!models[$('finger').value])return message('동시 기록 전에 선택 손가락을 보정하세요.');
  if(withRgb&&(!globalThis.VideoFrame||!globalThis.Worker||!video.videoWidth))
    return message('영상 수신 및 VideoFrame을 지원하는 브라우저인지 확인하세요.');
  if(!stream||!tracker)return message('먼저 카메라를 연결하세요.');
  if(!models[$('finger').value]&&!skinObserver.enabled)return message('선택한 손가락을 보정하거나 손등 관찰을 켜세요.');
  if(connecting||busy||trial||capture||rgb)return;
  busy=true;lockCapture(true);$('cancelCalibration').disabled=true;const token=calibrationEpoch;
  try{if(!await restartDetector()||token!==calibrationEpoch)return;skinObserver.reset();
    const trialId=withRgb?(await rgbAPI('',{})).trial_id:undefined;
    if(token!==calibrationEpoch||!stream)return;
    const settings=readTrialSettings(withRgb?'paired':'tap_only');
    const start=performance.now();
    if(withRgb){
      rgb=makeRgb(trialId,start,settings);
      $('pairedState').textContent='동시 기록 중 · RGB와 좌표를 수집합니다.';
      $('pairedStop').hidden=false;
    }else $('pairedState').textContent='';
    trial={test_settings:settings,trial_id:trialId,setup_id:$('setup').value,person_id:$('person').value,session_id:$('session').value,scenario:$('scenario').value,selected_finger:$('finger').value,hand_side:$('handSide').value,
    started_ms:start,duration_ms:null,recording_protocol:{...RECORDING_PROTOCOL},practice_window_ms:{start:RECORDING_PROTOCOL.prepare_ms,end:RECORDING_PROTOCOL.prepare_ms+RECORDING_PROTOCOL.play_ms},capture_skin:$('skin').checked,live_skin:skinObserver.enabled,skin_observations:[],calibration:structuredClone(models),algorithm:'python_tip_angles_v1',engine_revision:pythonClient.engineRevision,detector_mode:$('tapMode').value,frames:[],predictions:[],processing_errors:[],truth:null};
  }catch(error){message(`Python 기록 준비 실패: ${error.message}`);}
  finally{if(token===calibrationEpoch){busy=false;lockCapture(!!trial);$('cancelCalibration').disabled=true;}}
}
async function stopTrial(){
  if(!trial||trial.stopping)return;const active=trial;active.stopping=true;active.duration_ms=performance.now()-active.started_ms;
  const paired=active.trial_id?rgb:null;
  if(paired){rgb=null;$('pairedStop').hidden=true;}
  try{await pythonClient.drain();}catch(error){active.processing_errors.push({error:error.message});}
  if(trial!==active)return;active.dropped_transport_frames=pythonClient.dropped;
  const {start,end}=active.practice_window_ms;
  active.selected_result={candidate_count:selectedCount(active),complete:active.duration_ms>=end,
    window_frames:active.frames.filter(f=>f.t_ms>=start&&f.t_ms<end).length};
  trials.push(active);
  if(document.dispatchEvent)document.dispatchEvent(new CustomEvent('tap-complete',{detail:active}));
  trial=null;lockCapture(false);$('trials').textContent=`저장한 시행: ${trials.length}`;
  message('연주 기록을 완료했습니다. 고정 기록 JSON을 내려받을 수 있습니다.');
  if(paired){
    // Store predictions separately from independent training labels.
    const {frames,calibration,skin_observations,...rule}=active;
    paired.meta.rule_result={...rule,contact_verified:false};
    await saveRgb(paired);
  }
}
async function exportData(){
  if(trial)return message('기록 완료 후 JSON을 저장하세요.');if(!trials.length)return message('저장할 시행이 없습니다.');
  const payload={schema_version:2,kind:'pthoven_python_tap_capture',evidence_type:'real_landmark_capture',created_at:new Date().toISOString(),engine:'python',algorithm:'python_tip_angles_v1',contact_verified:false,trials};
  const url=URL.createObjectURL(new Blob([JSON.stringify(payload)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download='pthoven-python-tap-capture.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function drawTapTrend(){
  const c=$('tapTrend'),k=c.getContext('2d'),rows=liveTrace.rows.slice(-240),finger=$('finger').value;
  k.clearRect(0,0,c.width,c.height);k.fillStyle='#090d15';k.fillRect(0,0,c.width,c.height);
  if(!rows.length)return;
  const y=v=>c.height-12-(Math.max(-.5,Math.min(1.5,v))+.5)*(c.height-28)/2;
  const last=rows.at(-1).observed.signals[finger],o=last?.decision?.thresholds;
  if(o)for(const [v,label] of [[o.lift,'TIP 들림'],[o.release,'복귀'],[o.angle_lift,'관절 들림']]){k.strokeStyle='#53617a';k.setLineDash([4,4]);k.beginPath();k.moveTo(0,y(v));k.lineTo(c.width,y(v));k.stroke();}
  k.setLineDash([]);if(o){k.fillStyle='#aab7cb';k.font='11px system-ui';k.fillText(formatThresholds(o),8,12);}
  for(const [group,color] of [['tip','#a4e2d0'],['angles','#ffd097']]){
    k.strokeStyle=color;k.lineWidth=2;k.beginPath();let connected=false;
    rows.forEach((r,i)=>{const signal=r.observed.signals[finger],v=signal?.relative_scores?.[group]??signal?.[group]?.score;if(!signal?.valid||!Number.isFinite(v)){connected=false;return;}const x=i*c.width/Math.max(1,rows.length-1);if(connected)k.lineTo(x,y(v));else k.moveTo(x,y(v));connected=true;});k.stroke();
  }
}
$('tapMode').onchange=async()=>{
  if(capture||busy||trial){$('tapMode').value=activeMode;return message('보정·기록 종료 후 판정 방식을 바꾸세요.');}
  try{if(!await restartDetector())return;message(`${TAP_MODE_LABELS[activeMode]}로 변경했습니다. 안정된 자세로 잠깐 기다린 후 들었다 내려보세요.`);}
  catch(error){$('tapMode').value=activeMode;showTapMode();message(error.message);}
};
$('importCaptureModel').onchange=async event=>{
  try{
    if(capture||busy||trial)throw Error('보정·기록 종료 후 불러오세요.');
    const file=event.target.files[0];if(!file)return;if(file.size>20_000_000)throw Error('20MB 이하 기록을 선택하세요.');
    const data=JSON.parse(await file.text()),source=data.trials?.find(t=>t.calibration&&Object.keys(t.calibration).length);
    if(!source)throw Error('보정 모델을 포함한 연주 기록이 아닙니다.');
    if(!await resetPython(source.calibration))return;
    calibrationEpoch++;models=source.calibration;restFrames=[];total=0;$('count').textContent='0';
    if(['Left','Right'].includes(source.hand_side))$('handSide').value=source.hand_side;
    if(source.selected_finger&&FINGERS[source.selected_finger])$('finger').value=source.selected_finger;
    $('calibrated').textContent=`보정된 손가락: ${Object.keys(models).map(f=>names[f]||f).join(', ')} · 저장 기록에서 복원`;
    message(`기록의 보정을 불러왔습니다. 현재 판정 방식: ${TAP_MODE_LABELS[activeMode]}. 촬영 배치가 달라졌으면 다시 보정하세요.`);
  }catch(error){message(`보정 불러오기 실패: ${error.message}`);}
};
$('exportRecent').onclick=async()=>{
  try{await pythonClient.drain();const payload=liveTrace.export(models);for(const row of payload.trials){row.displayed_cumulative_candidates=total;row.hand_side=$('handSide').value;row.selected_finger=$('finger').value;row.engine_revision=pythonClient.engineRevision;row.detector_mode=$('tapMode').value;row.dropped_transport_frames=pythonClient.dropped;}const url=URL.createObjectURL(new Blob([JSON.stringify(payload)],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download='pthoven-live-tap-diagnostics.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);message(payload.trials.length>1?'최근 구간과 마지막 손 관측 구간을 함께 저장했습니다. 각 구간은 JSON의 trials에 따로 들어 있습니다.':payload.trials[0].input_summary.landmark_frames?'최근 10초 원본 좌표·Python 판정을 저장했습니다.':'저장한 최근 10초에 손 좌표가 없습니다. 추적 상태를 확인하고 10초 고정 기록을 사용하세요.');}
  catch(error){message(error.message);}
};
$('connect').onclick=()=>connect();$('disconnect').onclick=()=>{stopCamera();message('카메라 연결을 종료했습니다.');};
$('camera').onchange=()=>connect();$('refreshCameras').onclick=()=>{if(!scan)scanText('');return updateInventory();};$('useIPhone').onclick=connectIPhone;$('retryTracker').onclick=()=>loadTracker();
$('mirror').onchange=applyOrientation;$('flip').onchange=applyOrientation;
$('mirrorToggle').onclick=()=>{$('mirror').checked=!$('mirror').checked;applyOrientation();};
$('flipToggle').onclick=()=>{$('flip').checked=!$('flip').checked;applyOrientation();};
$('rest').onclick=()=>collect('rest');$('lift').onclick=()=>collect('lift');$('reset').onclick=reset;
$('cancelCalibration').onclick=()=>{cancelCapture();message('보정을 취소했습니다.');};
$('exportCalibration').onclick=()=>{
  if(!calibrationAttempts.length)return message('먼저 보정을 시도하세요. 성공·실패 진단을 저장할 수 있습니다.');
  const payload={schema_version:1,kind:'pthoven_calibration_diagnostics',created_at:new Date().toISOString(),algorithm:'python_tip_angles_v1',contact_verified:false,attempts:calibrationAttempts};
  const url=URL.createObjectURL(new Blob([JSON.stringify(payload)],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download='pthoven-calibration-diagnostics.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
$('importCalibration').onchange=async event=>{
  try{
    if(capture||trial)throw Error('보정·기록 종료 후 진단 파일을 다시 분석하세요.');
    const file=event.target.files[0];if(!file)return;if(file.size>20_000_000)throw Error('20MB 이하 진단 JSON을 선택하세요.');
    const data=JSON.parse(await file.text());
    if(data.kind!=='pthoven_calibration_diagnostics'||!Array.isArray(data.attempts))throw Error('보정 진단 JSON이 아닙니다.');
    const source=[...data.attempts].reverse().find(a=>FINGERS[a.finger]&&Array.isArray(a.rest_frames)&&Array.isArray(a.frames)&&a.rest_frames.length>=5&&a.frames.length>=5);
    if(!source)throw Error('기준·들림 랜드마크가 함께 있는 보정 기록이 없습니다.');
    const attempt={kind:'offline_reanalysis',finger:source.finger,source_algorithm:data.algorithm,created_at:new Date().toISOString(),frames:source.frames,rest_frames:source.rest_frames};
    const result=await tapAPI('calibrate',{rest_frames:source.rest_frames,lift_frames:source.frames,finger:source.finger});
    attempt.success=result.ok;attempt.diagnostics=result.diagnostics;attempt.diagnostic_text=result.diagnostic_text;
    if(!result.ok)attempt.error={code:result.code,message:result.error};
    calibrationAttempts.push(attempt);calibrationAttempts=calibrationAttempts.slice(-10);
    $('calibrationDetails').open=true;$('calibrationDiagnostics').textContent=`저장 기록 재분석 · ${attempt.success?'Python 품질 조건 통과':attempt.error.code+' · '+attempt.error.message}\n${attempt.diagnostic_text||''}\n현재 카메라의 보정은 변경하지 않았습니다.`;
    message('저장한 기록을 Python에서 재분석했습니다. 현재 카메라의 보정은 변경하지 않았습니다.');
  }catch(error){message(`진단 재분석 보류: ${error.message}`);}
};
$('rgbRecord').onclick=startRgb;$('rgbStop').onclick=stopRgb;
$('paired').onclick=()=>startTrial(true);
$('pairedStop').onclick=stopTrial;
$('pairedRetry').onclick=()=>{if(rgbUnsaved&&!busy&&!trial)void saveRgb(rgbUnsaved);};
$('recordQuick').onclick=()=>startTrial();$('exportTrial').onclick=exportData;
$('handSide').onchange=reset;$('record').onclick=()=>startTrial();$('stop').onclick=stopTrial;$('export').onclick=exportData;
$('liveSkin').onchange=()=>{if(trial)stopTrial();skinObserver.enable($('liveSkin').checked);skinHistory=[];drawSkinTrend();$('skinPreview').hidden=true;$('skinSignals').textContent=skinObserver.enabled?'선택한 손의 손등을 카메라에 보여주세요.':'관찰 꺼짐';};
window.addEventListener('beforeunload',stopCamera);
navigator.mediaDevices?.addEventListener?.('devicechange',scheduleInventory);
document.addEventListener?.('visibilitychange',scheduleInventory);
window.addEventListener('focus',scheduleInventory);
window.addEventListener('pageshow',scheduleInventory);
applyOrientation();void updateInventory();
drawSkinTrend();
if(new URLSearchParams(location.search).get('mode')==='skin'){$('liveSkin').checked=true;$('liveSkin').onchange();$('skinCard').scrollIntoView({block:'start'});}

void tapAPI('status').then(d=>{$('pythonState').textContent=`Python 엔진 준비 · ${d.engine_revision??d.algorithm}`;}).catch(e=>{$('pythonState').textContent=`Python 엔진 연결 필요: ${e.message}`;});

// A game borrows the live Python detector. It never records an RGB training trial.
export const playInput={
  status(){
    if(!stream)return '먼저 카메라를 연결하세요.';
    if(!tracker)return '손 추적이 준비될 때까지 기다려 주세요.';
    if(!Object.keys(models).length)return '손 보정에서 기준 자세와 들림을 저장하세요.';
    if(!pythonClient.session)return 'Python 판정 연결을 확인하세요.';
    if(performance.now()-lastHand>650)return '선택한 손을 카메라에 보여 주세요.';
    return '';
  },
  acquire(camera){
    if(gameLocked||busy||trial||capture||rgb||connecting||cameraLocked)return '진행 중인 기록이나 연결이 끝난 후 시작하세요.';
    const error=camera&&this.status();
    if(error)return error;
    gameLocked=true;lockCapture(true);$('cancelCalibration').disabled=true;return '';
  },
  release(){if(gameLocked){gameLocked=false;lockCapture(false);}},
  calibrated(){return Object.keys(models).map(k=>names[k]).join(' · ');}
};
