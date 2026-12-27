// Camera ownership is independent of the optional hand-tracking model.
export const isDeskView = device => /desk[\s-]*view|데스크\s*뷰/i.test(device?.label || '');
export const isIPhone = device => !isDeskView(device) && /iphone|continuity|아이폰|연속성/i.test(device?.label || '');
export function phoneCandidates(devices){
  return devices.filter(d=>d.deviceId && isIPhone(d));
}
export function describeInventory(devices,permission){
  const phones=phoneCandidates(devices);
  if(permission==='denied')return ['카메라 접근 차단','사이트 권한과 Mac 시스템 설정 → 개인정보 보호 및 보안 → 카메라를 확인하세요.'];
  if(phones.length>1)return ['iPhone 후보 여러 대','입력 장치에서 원하는 카메라를 직접 선택하세요.'];
  if(phones.length)return ['iPhone 카메라 발견','iPhone 연결을 누르면 해당 카메라로 전환합니다.'];
  if(!devices.length)return ['카메라 목록이 비어 있음','사이트 카메라 권한과 Mac에서 인식하는 장치를 확인하세요.'];
  if(devices.some(d=>!d.label||!d.deviceId))return ['장치 정보 제한','iPhone 연결을 누르고 카메라 권한을 허용하세요. 확인 중 기본 카메라가 잠시 켜질 수 있습니다.'];
  if(devices.some(d=>isDeskView(d)&&/iphone|아이폰|continuity|연속성/i.test(d.label)))return ['iPhone 데스크뷰만 발견','일반 iPhone 카메라가 아직 목록에 없습니다. 데스크뷰는 수동으로 선택할 수 있습니다.'];
  return ['브라우저에서 iPhone 미확인','FaceTime 영상 메뉴에 iPhone이 보이면 FaceTime을 종료하고 이 탭에서 다시 검색하세요. 장치 이름이 다르면 직접 선택하세요.'];
}
const fail=(name)=>Object.assign(Error(name),{name});
export async function discoverPhone({refresh,permission,probe,active,progress,delay=ms=>new Promise(r=>setTimeout(r,ms)),tries=13}){
  let prompted=false;
  for(let i=0;i<tries&&active();i++){
    const devices=await refresh();
    if(!active())return null;
    const candidates=phoneCandidates(devices);
    if(candidates.length>1)throw fail('MultiplePhones');
    if(candidates.length===1)return candidates[0];
    if(!prompted&&probe&&(!devices.length||devices.some(d=>!d.label||!d.deviceId))){
      if(await permission()==='denied')throw fail('NotAllowedError');
      if(!active())return null;
      prompted=true;progress('권한 확인 중 · 기본 카메라가 잠시 켜질 수 있습니다.');
      await probe();continue;
    }
    progress(`iPhone 검색 중 · ${i+1}/${tries}`);
    if(i+1<tries)await delay(1000);
  }
  return null;
}
export function cameraError(error) {
  return ({MultiplePhones:'iPhone이 여러 대입니다. 입력 장치 목록에서 직접 선택하세요.',
    DeviceMismatch:'요청한 카메라와 받은 장치가 다릅니다. 장치를 다시 찾아주세요.',
    ListTimeout:'브라우저 장치 목록 응답 지연 · 현재 탭을 활성화하고 다시 시도하세요.',
    AbortError:'장치 열기가 중단됐습니다. 연결 상태를 확인하고 다시 시도하세요.',
    SecurityError:'브라우저 보안 설정에서 카메라 사용이 차단됐습니다.',
    NotAllowedError:'카메라 권한이 거부되었습니다. 주소창의 카메라 권한을 허용한 뒤 다시 연결하세요.',
    NotFoundError:'사용 가능한 카메라가 없습니다. iPhone 연속성 카메라 연결을 확인한 뒤 장치를 다시 찾아주세요.',
    NotReadableError:'카메라를 열 수 없습니다. 다른 앱에서 카메라를 사용 중인지 확인하고 다시 연결하세요.',
    OverconstrainedError:'선택한 카메라가 더 이상 사용 가능하지 않습니다. 장치를 다시 찾아 선택하세요.',
    TimeoutError:'카메라 응답을 기다리다 중단했습니다. 권한과 iPhone 연결을 확인한 뒤 다시 연결하세요.'})[error?.name] || error?.message || '카메라 연결에 실패했습니다.';
}
export class CameraSession {
  constructor(mediaDevices, onChange=()=>{}, timeoutMs=20000) {
    this.mediaDevices=mediaDevices;this.onChange=onChange;this.timeoutMs=timeoutMs;
    this.stream=null;this.generation=0;this.phase='idle';this.listVersion=0;this.devices=[];this.lastError=null;
  }
  notify(){this.onChange({phase:this.phase,stream:this.stream,error:this.lastError});}
  async refresh(){
    if(!this.mediaDevices?.enumerateDevices)throw Error('이 브라우저는 카메라 장치 목록을 지원하지 않습니다. localhost에서 Chrome 또는 Safari로 열어주세요.');
    const version=++this.listVersion;
    let timer;
    try{
      const deadline=new Promise((_,reject)=>{timer=setTimeout(()=>reject(fail('ListTimeout')),4000);});
      const list=await Promise.race([this.mediaDevices.enumerateDevices(),deadline]);
      if(version===this.listVersion)this.devices=list.filter(d=>d.kind==='videoinput');
      return this.devices;
    }finally{clearTimeout(timer);}
  }
  stop(){
    this.generation++;const old=this.stream;this.stream=null;
    old?.getTracks().forEach(t=>t.stop());this.phase='idle';this.lastError=null;this.notify();
  }
  async connect(deviceId=''){
    // Preserve the live stream until the requested replacement actually opens.
    const previous=this.stream,generation=++this.generation;
    this.phase='opening';this.lastError=null;this.notify();
    let acquired=null,timer;
    try{
      if(!this.mediaDevices?.getUserMedia)throw Error('카메라 API가 없습니다. localhost에서 카메라 지원 브라우저로 열어주세요.');
      const pending=this.mediaDevices.getUserMedia({video:{...(deviceId?{deviceId:{exact:deviceId}}:{}),width:{ideal:1920},height:{ideal:1080}},audio:false});
      // A cancelled/timed-out permission request may resolve late. Release its tracks.
      pending.then(s=>{if(generation!==this.generation)s.getTracks().forEach(t=>t.stop());},()=>{});
      const timeout=new Promise((_,reject)=>{timer=setTimeout(()=>reject(Object.assign(Error('Camera timeout'),{name:'TimeoutError'})),this.timeoutMs);});
      acquired=await Promise.race([pending,timeout]);
      if(generation!==this.generation)return null;

      const track=acquired.getVideoTracks()[0];
      if(!track||track.readyState==='ended')throw Error('카메라가 영상 트랙을 제공하지 않았습니다.');
      const actual=track.getSettings?.().deviceId;
      if(deviceId&&actual&&deviceId!==actual)throw fail('DeviceMismatch');
      this.stream=acquired;this.phase='streaming';this.lastError=null;
      if(previous!==acquired)previous?.getTracks().forEach(t=>t.stop());
      track.addEventListener('ended',()=>{
        if(this.stream!==acquired)return;
        this.stop();this.phase='ended';this.lastError=Error('카메라 연결이 종료되었습니다. iPhone 연결을 확인한 뒤 다시 연결하세요.');this.notify();
      });
      this.notify();return acquired;
    }catch(error){
      if(generation!==this.generation)return null;
      this.generation++;if(acquired!==previous)acquired?.getTracks().forEach(t=>t.stop());this.stream=previous;
      this.phase=previous?'streaming':'error';this.lastError=error;this.notify();throw error;
    }finally{clearTimeout(timer);}
  }
}

// Camera coordinates are normalized BEFORE the preview is flipped or letterboxed.
function cameraPoint(x,y,{mx,my,rotate}){
  if (mx) x=1-x;
  if (my) y=1-y;
  return rotate?{x:y,y:1-x}:{x,y};
}

export function palmPoint(points, view={}) {
  if (!points?.length) return null;
  let x=0,y=0;
  for (const i of [0,5,9,13,17]) {
    const p=points[i];
    const u=p?.x??p?.[0], v=p?.y??p?.[1];
    if (!(u>=0 && u<=1 && v>=0 && v<=1)) return null;
    x+=u/5; y+=v/5;
  }
  return cameraPoint(x,y,view);
}

export function previewPoint(video,event,view){
  const r=video.getBoundingClientRect();
  const [w,h]=view.rotate?[video.videoHeight,video.videoWidth]:[video.videoWidth,video.videoHeight];
  const scale=Math.min(r.width/w,r.height/h);
  const x=.5+(event.clientX-r.left-r.width/2)/(w*scale);
  const y=.5+(event.clientY-r.top-r.height/2)/(h*scale);
  if (!(x>=0 && x<=1 && y>=0 && y<=1)) return null;
  return cameraPoint(x,y,view);
}

export class HandFocus {
  constructor(track, notify, supported={}) {
    this.track=track;
    this.notify=notify;
    this.next=0;
    this.busy=false;
    this.manual=false;
    let caps={},settings={};
    try {caps=track.getCapabilities?.()||{}; settings=track.getSettings?.()||{};} catch {}
    const modes=caps.focusMode||[];
    const available=typeof track.applyConstraints==='function';
    this.auto=['continuous','single-shot'].find(m=>modes.includes(m));
    // Browser-wide support alone does not establish hardware support.
    this.point=available && (caps.pointsOfInterest??('pointsOfInterest' in settings || supported.pointsOfInterest===true))
      && (!!this.auto || !modes.length);
    const d=caps.focusDistance;
    this.range=available && modes.includes('manual') && d?.max>d?.min ? d : null;
    this.initial=settings.focusDistance??d?.min;
    this.help=this.point?'손 초점 대기 · 흐리면 영상 속 손등을 눌러 주세요.'
      :this.range?'위치 지정 미지원 · 아래에서 초점 거리를 조절하세요.'
      :'기기 기본 초점 · 브라우저에서 손 위치를 지정할 수 없어요. 거치대가 렌즈에 보이지 않게 조정해 주세요.';
    this.notify(this.help);
  }
  observe(point, now=performance.now()){
    if (!this.point || this.manual || this.busy) return;
    if (!point) {
      if (this.last && now-this.last>700) this.target=null;
      this.sample=null;
      return;
    }
    this.last=now;
    const distance=p=>Math.hypot(p.x-point.x,p.y-point.y);
    if (!this.sample || distance(this.sample)>.06) {
      this.sample=point; this.since=now;
      return;
    }
    if (now<this.next || now-this.since<160 || (this.target && distance(this.target)<.10)) return;
    return this.aim(point,now);
  }
  aim(point,now=performance.now(),click=false){
    if (!this.point || !point || this.manual || this.busy) return;
    this.target=point;
    this.next=now+(click?3000:1200);
    const options={pointsOfInterest:[point]};
    if (this.auto) options.focusMode=this.auto;
    return this.apply(options,click?'선택 위치':'손등');
  }
  async apply(options,label){
    if (this.track.readyState==='ended') return;
    if (this.busy) {
      if (!options.pointsOfInterest) this.pending=options;
      return;
    }
    this.busy=true;
    try {
      const prior=this.track.getConstraints?.()||{};
      await this.track.applyConstraints({...prior,advanced:[...(prior.advanced||[]).filter(c=>
        !('pointsOfInterest' in c || 'focusMode' in c || 'focusDistance' in c)),options]});
      const state=this.track.getSettings?.()||{};
      const requested=options.pointsOfInterest?.[0], actual=state.pointsOfInterest?.[0];
      if (requested) {
        const verified=actual && Math.hypot(actual.x-requested.x,actual.y-requested.y)<.04;
        this.notify(label+(verified?' · 초점 위치 설정됨':' · 초점 요청 전송, 기기 적용 미확인'));
      } else if (options.focusMode==='manual') {
        this.manual=true; // Don't let auto requests race a user-selected distance.
        const locked=state.focusMode==='manual' && Number.isFinite(state.focusDistance)
          && Math.abs(state.focusDistance-options.focusDistance)<=Math.max(.001,(this.range.step||0)/2);
        this.notify(locked?'수동 초점 거리 고정됨':'수동 초점 적용 미확인 · 영상에서 확인하세요.');
      } else {
        this.manual=false; this.target=null; this.next=0;
        this.notify(this.help);
      }
    } catch {
      if (options.pointsOfInterest) this.point=false;
      this.notify('초점 변경을 거부한 카메라예요. 기존 영상으로 계속 진행합니다.');
    } finally {
      this.busy=false;
      const next=this.pending;
      this.pending=null;
      if(next) await this.apply(next);
    }
  }
}

export function bindHandFocus(video,stage,flips) {
  const box=document.getElementById('focusBox');
  const msg=document.getElementById('focusStatus');
  const slider=document.getElementById('focusDistance');
  const reset=document.getElementById('focusAuto');
  let control;
  stage.addEventListener('click',event=>{
    if (control?.point && !control.manual)
      control.aim(previewPoint(video,event,flips()),performance.now(),true);
  });
  slider.onchange=()=>control?.apply({focusMode:'manual',focusDistance:+slider.value});
  reset.onclick=()=>{if(control?.auto) control.apply({focusMode:control.auto});};
  return {
    stream(stream){
      const track=stream?.getVideoTracks()[0];
      if (control?.track===track) return;
      control=null;
      box.hidden=!track;
      if (!track) return;
      const focus=new HandFocus(track,text=>{
        if (video.srcObject===stream) msg.textContent=text;
      },navigator.mediaDevices?.getSupportedConstraints?.()||{});
      control=focus;
      slider.parentElement.hidden=!focus.range;
      reset.hidden=!focus.range || !focus.auto;
      if (focus.range && !focus.auto) msg.textContent+=' 자동 복귀는 카메라를 다시 연결하세요.';
      if (focus.range) {
        const {min,max,step}=focus.range;
        Object.assign(slider,{min,max,step:step||'any',value:focus.initial});
      }
    },
    observe(points,view){
      if (control?.point) control.observe(palmPoint(points,view));
    }
  };
}
