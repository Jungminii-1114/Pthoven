// Main-thread toBlob() waits for idle time and starves while hand tracking runs.
self.onmessage=async({data:{id,frame}})=>{
  try{
    const canvas=new OffscreenCanvas(frame.displayWidth,frame.displayHeight);
    // willReadFrequently keeps this off the GPU; GPU readback here blocks the tracker.
    canvas.getContext('2d',{willReadFrequently:true}).drawImage(frame,0,0);
    self.postMessage({id,blob:await canvas.convertToBlob({type:'image/jpeg',quality:.9})});
  }catch(error){self.postMessage({id,error:error.message});}
  finally{frame.close();}
};
