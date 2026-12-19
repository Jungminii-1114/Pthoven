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
