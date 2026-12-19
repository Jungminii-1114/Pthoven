// Keep UI timeouts independent of video delivery. A display tick is not a camera frame.
export class VideoClock {
  constructor(video,fps,onFrame){
    this.video=video;this.onFrame=onFrame;this.fps=Number.isFinite(fps)&&fps>0?fps:30;
    this.native=typeof video.requestVideoFrameCallback==='function';
    this.lastTime=-Infinity;this.lastId=null;this.closed=false;this.handle=null;
    this.duplicates=0;this.skipped=0;
  }
  start(){
    if(!this.native||this.closed)return;
    this.handle=this.video.requestVideoFrameCallback((_,meta)=>{
      if(this.closed)return;
      this.start();
      this.accept(performance.now(),meta.presentedFrames,meta.mediaTime*1000,meta.captureTime);
    });
  }
  poll(now){
    if(this.native||this.closed)return;
    const count=this.video.getVideoPlaybackQuality?.().totalVideoFrames;
    const ms=this.video.currentTime*1000;
    // Older browsers may expose only continuously advancing playback time.
    const id=count>0?count:Math.floor(ms*this.fps/1000);
    if(now-this.lastTime<800/this.fps)return;
    this.accept(now,id,ms);
  }
  accept(now,id,mediaMs,captureMs){
    if(this.closed||this.video.readyState<2||!this.video.videoWidth)return;
    if(id===this.lastId||now<=this.lastTime||
       (Number.isFinite(captureMs)&&captureMs===this.lastCapture)||
       (this.native&&mediaMs>0&&mediaMs===this.lastMedia)){
      this.duplicates++;return;
    }
    const skipped=this.native&&this.lastId!==null?Math.max(0,id-this.lastId-1):0;
    this.skipped+=skipped;
    this.lastId=id;this.lastTime=now;this.lastMedia=mediaMs;this.lastCapture=captureMs;
    this.onFrame(now,{source_frame:id,source_media_ms:mediaMs,source_capture_ms:captureMs??null,
      presentation_gap:skipped});
  }
  stop(){
    this.closed=true;
    if(this.handle!==null)this.video.cancelVideoFrameCallback?.(this.handle);
  }
}
