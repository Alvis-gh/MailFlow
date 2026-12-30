const el = id => document.getElementById(id);
const invoke = window.__TAURI_INTERNALS__.invoke;
const form = document.querySelector("form");
const note = document.querySelector("[role=status]");
let mode="", info={}, busy=false;
function select(next) {
  if(busy) return;
  mode=next;
  note.textContent="";
  const local=mode==="local";
  for (const id of ["local","server"]) el(id).setAttribute("aria-pressed",String(mode===id));
  el("remote").hidden=mode!=="server";
  el("device").hidden=!local;
  el("origin").required=mode==="server";
  el("passLabel").textContent=info.exists?"解锁本地邮箱":"设置本地密码";
  el("passLabel").hidden=el("password").hidden=!!info.running;
  el("again").hidden=info.running||info.exists;
  el("password").required=local&&!info.running;
  el("again").required=local&&!info.running&&!info.exists;
  el("hint").textContent=info.running?"本机邮箱已解锁。切换前请保存草稿。":info.exists?"请输入本机密码，无需提供邮箱密码。":"用于加密邮箱凭据和规则。忘记后无法找回。";
  el("go").disabled=!mode;
  el("go").textContent=!mode?"请选择模式":local?(info.running?"返回本地邮箱":info.exists?"解锁并进入":"创建本地邮箱空间"):"连接服务器";
  if (!local) clearSecrets();
}
function clearSecrets(){el("password").value=el("again").value="";}
async function refresh(){
  if(busy)return;
  info=await invoke("mode_info");
  el("origin").value=await invoke("saved_site");
  select(info.local?"local":el("origin").value?"server":"");
}
el("local").onclick=()=>select("local");
el("server").onclick=()=>select("server");
window.addEventListener("mailflow:setup",refresh);
window.addEventListener("pagehide",clearSecrets);
form.addEventListener("submit",async event=>{
  event.preventDefault();
  if(!mode||busy)return;
  if(el("again").required && el("password").value!==el("again").value){
    note.textContent="两次输入的密码不一致";return;
  }
  busy=true;
  el("go").disabled=true;
  note.textContent=mode==="local"?"正在准备本机邮箱…":"正在连接…";
  try{
    if(mode==="local")await invoke("start_local",{password:el("password").value,create:!info.exists});
    else await invoke("connect",{site:el("origin").value.trim()});
    clearSecrets();note.textContent="";
  }catch(e){note.textContent=String(e);}
  finally{busy=false;el("go").disabled=false;}
});
refresh();
