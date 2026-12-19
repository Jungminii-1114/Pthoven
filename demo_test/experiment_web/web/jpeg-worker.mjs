// Serialize canvas reuse. Release the raw VideoFrame before waiting for JPEG encoding.
let canvas,ctx,ready=Promise.resolve();
self.onmessage=({data:{id,frame}})=>{
  ready=ready.then(async()=>{
    try{
      try{
        if(!canvas||canvas.width!==frame.displayWidth||canvas.height!==frame.displayHeight){
          canvas=new OffscreenCanvas(frame.displayWidth,frame.displayHeight);
          ctx=canvas.getContext('2d',{willReadFrequently:true,alpha:false});
        }
        ctx.drawImage(frame,0,0);
      }finally{frame.close();}
      const blob=await canvas.convertToBlob({type:'image/jpeg',quality:.9});
      self.postMessage({id,blob});
    }catch(error){self.postMessage({id,error:error.message});}
  });
};
