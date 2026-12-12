"use strict";
const el=id=>document.getElementById(id);
const screen=el("screen"), img=el("video"), mode=el("mode");
let ws=null, enabled=false, mods=0, keys=new Map(), buttons=0, timer=null;
let xy=[16384,16384], dx=0,dy=0, pending=false;
img.src="http://"+location.hostname+":8080/stream";
const mod={ControlLeft:1,ShiftLeft:2,AltLeft:4,MetaLeft:8,ControlRight:16,ShiftRight:32,AltRight:64,MetaRight:128};
const map={Enter:40,Escape:41,Backspace:42,Tab:43,Space:44,Minus:45,Equal:46,BracketLeft:47,BracketRight:48,Backslash:49,Semicolon:51,Quote:52,Backquote:53,Comma:54,Period:55,Slash:56,CapsLock:57,PrintScreen:70,ScrollLock:71,Pause:72,Insert:73,Home:74,PageUp:75,Delete:76,End:77,PageDown:78,ArrowRight:79,ArrowLeft:80,ArrowDown:81,ArrowUp:82,NumLock:83,NumpadDivide:84,NumpadMultiply:85,NumpadSubtract:86,NumpadAdd:87,NumpadEnter:88,NumpadDecimal:99,IntlBackslash:100,ContextMenu:101};
for(let i=0;i<26;i++)map["Key"+String.fromCharCode(65+i)]=4+i;
for(let i=1;i<=9;i++){map["Digit"+i]=29+i;map["Numpad"+i]=88+i;}
map.Digit0=39;map.Numpad0=98;
for(let i=1;i<=12;i++)map["F"+i]=57+i;
function send(type,data){
 if(!enabled||!ws||ws.readyState!==WebSocket.OPEN)return;
 if(ws.bufferedAmount>16384){stop();return;}
 ws.send(JSON.stringify({type,data}));
}
function keyboard(){let r=[mods,0,...Array.from(keys.values()).slice(0,6)];while(r.length<8)r.push(0);send("keyboard",r);}
function release(){
 mods=0;keys.clear();buttons=0;dx=dy=0;
 send("release");
}
function ui(on){enabled=on;el("connection").textContent=on?"HID активний":"Керування вимкнено";el("connect").disabled=on||ws!==null;for(const id of ["disconnect","cad","release"])el(id).disabled=!on;}
function stop(){
 if(enabled)release();
 const old=ws;ws=null;enabled=false;
 clearInterval(timer);timer=null;
 if(old)old.close();
 if(document.pointerLockElement===img)document.exitPointerLock();
 ui(false);
}
el("connect").onclick=()=>{
 if(ws)return;
 const sock=new WebSocket("ws://"+location.host+"/hid");ws=sock;ui(false);
 sock.onmessage=e=>{if(ws!==sock)return;const m=JSON.parse(e.data);if(m.type==="ready"){ui(true);screen.focus();timer=setInterval(()=>send("ping"),750);}};
 sock.onclose=()=>{if(ws===sock)stop();};
 sock.onerror=()=>{if(ws===sock)stop();};
};
el("disconnect").onclick=stop;el("release").onclick=release;
el("fullscreen").onclick=()=>{if(document.fullscreenElement)document.exitFullscreen();else screen.requestFullscreen();};
window.addEventListener("blur",()=>{if(enabled)stop();});
document.addEventListener("visibilitychange",()=>{if(document.hidden&&enabled)stop();});
document.addEventListener("pointerlockchange",()=>{if(enabled&&mode.value==="relative"&&document.pointerLockElement!==img)stop();});
mode.onchange=()=>{release();if(document.pointerLockElement===img)document.exitPointerLock();};
function key(e,down){
 if(!enabled)return;
 if(e.code==="Escape"&&down){e.preventDefault();stop();return;}
 if(document.activeElement!==screen)return;
 if(!(e.code in mod)&&!(e.code in map))return;
 e.preventDefault();
 if(e.code in mod){if(down)mods|=mod[e.code];else mods&=~mod[e.code];}
 else if(down){if(!keys.has(e.code)&&keys.size<6)keys.set(e.code,map[e.code]);}
 else keys.delete(e.code);
 keyboard();
}
window.addEventListener("keydown",e=>key(e,true));
window.addEventListener("keyup",e=>key(e,false));
el("cad").onclick=()=>{if(!enabled)return;release();send("keyboard",[5,0,76,0,0,0,0,0]);setTimeout(()=>send("keyboard",[0,0,0,0,0,0,0,0]),120);screen.focus();};
const clamp=(v,a,b)=>Math.min(b,Math.max(a,v));
function coords(e){
 const r=img.getBoundingClientRect();
 const w=img.naturalWidth||1920,h=img.naturalHeight||1080;
 const scale=Math.min(r.width/w,r.height/h),aw=w*scale,ah=h*scale;
 return [Math.round(clamp((e.clientX-r.left-(r.width-aw)/2)/aw,0,1)*32767),Math.round(clamp((e.clientY-r.top-(r.height-ah)/2)/ah,0,1)*32767)];
}
function absolute(wheel=0){send("absolute",[buttons,...xy,wheel]);}
function relative(wheel=0){send("relative",[buttons,0,0,wheel]);}
function flush(){
 pending=false;
 if(!enabled||mode.value!=="relative"||document.pointerLockElement!==img){dx=dy=0;return;}
 let count=0;
 while((dx||dy)&&count++<8){const x=clamp(Math.trunc(dx),-127,127),y=clamp(Math.trunc(dy),-127,127);dx-=x;dy-=y;send("relative",[buttons,x,y,0]);}
 if(dx||dy){pending=true;requestAnimationFrame(flush);}
}
img.addEventListener("mousemove",e=>{
 if(!enabled)return;
 if(mode.value==="absolute"){xy=coords(e);absolute();}
 else if(document.pointerLockElement===img){dx+=Math.trunc(e.movementX);dy+=Math.trunc(e.movementY);if(!pending){pending=true;requestAnimationFrame(flush);}}
});
function mask(e){return (e.buttons&1)|((e.buttons&2)?2:0)|((e.buttons&4)?4:0);}
img.addEventListener("mousedown",e=>{
 if(!enabled)return;
 e.preventDefault();screen.focus();
 if(mode.value==="relative"&&document.pointerLockElement!==img){img.requestPointerLock();return;}
 buttons=mask(e);
 if(mode.value==="absolute"){xy=coords(e);absolute();}else relative();
});
window.addEventListener("mouseup",e=>{
 if(!enabled||!buttons)return;
 buttons=mask(e);
 if(mode.value==="absolute"){absolute();}else relative();
});
img.addEventListener("wheel",e=>{
 if(!enabled||!e.deltaY)return;
 e.preventDefault();
 const step=e.deltaY<0?1:-1;
 if(mode.value==="absolute"){xy=coords(e);absolute(step);}else if(document.pointerLockElement===img)relative(step);
},{passive:false});
img.addEventListener("contextmenu",e=>e.preventDefault());
img.addEventListener("auxclick",e=>e.preventDefault());
async function status(){
 try{
  const r=await fetch("/status",{cache:"no-store"}),s=await r.json();
  const v=s.video.source||{},st=s.video.stream||{};
  el("fps").textContent=v.online?((v.resolution?.width||"?")+"×"+(v.resolution?.height||"?")+" / "+(st.queued_fps??"?")+" FPS"):"offline";
  el("usb").textContent=s.udc+" / "+s.speed;
  el("temp").textContent=s.temperature===null?"—":s.temperature.toFixed(1)+" °C";
  const m=s.memory_kib;el("ram").textContent=m.MemTotal?Math.round((m.MemTotal-m.MemAvailable)/1024)+" MiB":"—";
  el("load").textContent=s.load.join(" / ");
  if(enabled&&!s.ready)stop();
 }catch(e){el("usb").textContent="status unavailable";}
}
status();setInterval(status,2000);
