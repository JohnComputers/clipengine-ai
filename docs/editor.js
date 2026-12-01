"use strict";
const el = id => document.getElementById(id);
const v = el("source"), status = el("status"), controls = el("controls");
let fileURL, resultURL, selected, conversion, cancelled=false, previewing=false, busy=false;
function message(t){status.textContent=t}
function load(src){
  if(busy)return;
  v.pause(); previewing=false; controls.disabled=true; el("save").hidden=true;
  if(fileURL)URL.revokeObjectURL(fileURL);
  selected=src; fileURL=typeof src==="string"?null:URL.createObjectURL(src);
  v.src=fileURL||src; v.load(); message("Reading video…");
}
el("sample").onclick=()=>load("./sample.mp4");
el("file").onchange=e=>{if(e.target.files[0])load(e.target.files[0]);e.target.value=""};
v.onloadeddata=()=>{
  if(!Number.isFinite(v.duration)||!v.videoWidth){message("Choose a video with a readable duration.");return}
  el("poster").hidden=true;controls.disabled=false;
  el("end").max=el("start").max=v.duration;
  el("end").value=Math.min(60,Math.floor(v.duration*100)/100);
  el("start").value=0;message("Ready · "+v.duration.toFixed(1)+" seconds of footage.");
};
function selection(){
  const a=el("start").valueAsNumber,b=el("end").valueAsNumber;
  if(!(a>=0&&b>a&&b<=v.duration+.001))throw Error("Choose an end time after the start and within the video.");
  return [a,b];
}
function framing(){
  v.style.objectFit=el("fit").value; v.style.objectPosition=el("pan").value+"% center";
  el("panRow").hidden=el("fit").value!=="cover";
}
el("fit").onchange=el("pan").oninput=framing;
async function seek(t){
  if(Math.abs(v.currentTime-t)<.002 && !v.seeking)return;
  await new Promise((resolve,reject)=>{
    function finish(err){clearTimeout(timer);v.removeEventListener("seeked",done);err?reject(err):resolve()}
    function done(){finish()}
    const timer=setTimeout(()=>finish(Error("Seeking timed out. Try another video.")),15000);
    v.addEventListener("seeked",done);v.currentTime=t;
  });
}
el("start").onchange=()=>{if(!busy&&Number.isFinite(el("start").valueAsNumber))v.currentTime=Math.max(0,Math.min(v.duration,el("start").valueAsNumber))};
el("play").onclick=async()=>{
  try{if(previewing){v.pause();return}const [a]=selection();await seek(a);previewing=true;
    await v.play();el("play").textContent="Pause"}
  catch(e){previewing=false;message(e.message)}
};
v.onpause=()=>{previewing=false;el("play").textContent="Preview"};
v.ontimeupdate=()=>{if(previewing&&v.currentTime>=el("end").valueAsNumber)v.pause()};
function locked(on){
  busy=on; controls.disabled=on;el("file").disabled=on;el("sample").disabled=on;el("cancel").hidden=!on;
}
el("cancel").onclick=async()=>{
  cancelled=true;
  if(conversion?.state==="executing") await conversion.cancel();
};
v.onerror=()=>{controls.disabled=true;message("This video could not be decoded. Try MP4 or WebM.")};
el("render").onclick=async()=>{
  let input;
  try{
    const [start,end]=selection(); locked(true);v.pause();cancelled=false;el("save").hidden=true;
    message("Preparing the encoder…");
    const m=await import("./mediabunny.mjs");
    const blob=selected instanceof File?selected:await (await fetch("./sample.mp4")).blob();
    input=new m.Input({source:new m.BlobSource(blob),formats:m.ALL_FORMATS});
    const audio=await input.getPrimaryAudioTrack();
    const video=await input.getPrimaryVideoTrack();
    if(!video)throw Error("No video track could be read.");
    const mp4=await m.canEncodeVideo("avc",{width:1080,height:1920}) && (!audio || await m.canEncodeAudio("aac"));
    const format=mp4?new m.Mp4OutputFormat():new m.WebMOutputFormat();
    const opts={width:1080,height:1920,frameRate:30,fit:el("fit").value,codec:mp4?"avc":"vp9",bitrate:8000000,allowTransformationMetadata:false};
    if(opts.fit==="cover"){
      const w=v.videoWidth,h=v.videoHeight,cw=Math.min(w,Math.round(h*9/16)),ch=Math.min(h,Math.round(w*16/9));
      opts.crop={left:Math.round((w-cw)*Number(el("pan").value)/100),top:Math.round((h-ch)/2),width:cw,height:ch};
    }
    const output=new m.Output({format,target:new m.BufferTarget()});
    conversion=await m.Conversion.init({input,output,tracks:"primary",video:opts,audio:{codec:mp4?"aac":"opus",forceTranscode:true,bitrate:192000},trim:{start,end},showWarnings:false});
    if(!conversion.isValid || !conversion.utilizedTracks.includes(video) || (audio&&!conversion.utilizedTracks.includes(audio)))
      throw Error("This browser could not encode the video and its audio. Try current Chrome or Edge, or download the Windows studio.");
    if(cancelled){message("Export cancelled.");return}
    conversion.onProgress=p=>message("Exporting "+Math.round(p*100)+"%");
    await conversion.execute();
    if(resultURL)URL.revokeObjectURL(resultURL);
    resultURL=URL.createObjectURL(new Blob([output.target.buffer],{type:mp4?"video/mp4":"video/webm"}));
    const save=el("save");save.href=resultURL;save.download="clipengine-vertical."+(mp4?"mp4":"webm");save.hidden=false;
    message("Export ready · 1080 × 1920");
  }catch(e){message(cancelled?"Export cancelled.":e.message)}
  finally{input?.dispose();conversion=null;locked(false)}
};
