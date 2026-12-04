// Browser recording with explicit start/stop, mono PCM 16 kHz.
export async function startRecording(){
 const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
 try {
  const recorder=new MediaRecorder(stream), chunks=[];
  recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
  recorder.start();
  return {stop:()=>new Promise((resolve,reject)=>{
    recorder.onerror=()=>{stream.getTracks().forEach(t=>t.stop());reject(new Error('Enregistrement impossible'))};
    recorder.onstop=async()=>{stream.getTracks().forEach(t=>t.stop());try{resolve(await toWav(new Blob(chunks,{type:recorder.mimeType})))}catch(e){reject(e)}};
    recorder.stop();
  }),close:()=>{if(recorder.state!=='inactive')recorder.stop();stream.getTracks().forEach(t=>t.stop())}};
 }catch(e){stream.getTracks().forEach(t=>t.stop());throw e}
}
export async function toWav(blob, {trimStart=0}={}){
 const ctx=new AudioContext();
 try{
  const buffer=await ctx.decodeAudioData(await blob.arrayBuffer());
  const offset=Math.min(Math.max(0,trimStart),Math.max(0,buffer.duration-.4));
  const offline=new OfflineAudioContext(1,Math.max(1,Math.ceil((buffer.duration-offset)*16000)),16000);
  const source=offline.createBufferSource();source.buffer=buffer;source.connect(offline.destination);source.start(0,offset);
  const samples=(await offline.startRendering()).getChannelData(0), bytes=new ArrayBuffer(44+samples.length*2), v=new DataView(bytes);
  const str=(at,s)=>[...s].forEach((c,i)=>v.setUint8(at+i,c.charCodeAt(0)));
  str(0,'RIFF');v.setUint32(4,36+samples.length*2,true);str(8,'WAVE');str(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,16000,true);v.setUint32(28,32000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);str(36,'data');v.setUint32(40,samples.length*2,true);
  samples.forEach((s,i)=>{s=Math.max(-1,Math.min(1,s));v.setInt16(44+i*2,s<0?s*32768:s*32767,true)});
  return new Blob([bytes],{type:'audio/wav'});
 }finally{await ctx.close()}
}
