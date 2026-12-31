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
  el("rememberRow").hidden=el("rememberHelp").hidden=!!info.running;
  if(info.running && info.remembered) el("hint").textContent="已开启自动解锁。点击邮箱侧栏的「锁定本机」可取消。";
  el("again").hidden=info.running||info.exists;
  el("password").required=local&&!info.running;
  el("again").required=local&&!info.running&&!info.exists;
  if(!info.running || !info.remembered) el("hint").textContent=info.running?"本机邮箱已解锁，切换后会继续在后台运行。":info.exists?"请输入本机密码，无需提供邮箱密码。":"用于加密邮箱凭据和规则。忘记后无法找回。";
  el("go").disabled=!mode;
  el("go").textContent=!mode?"请选择模式":local?(info.running?"返回本地邮箱":info.exists?"解锁并进入":"创建本地邮箱空间"):"连接服务器";
  if (!local) clearSecrets();
}
function clearSecrets(){el("password").value=el("again").value="";}
let request=0;
async function refresh(target){
  const id=++request;
  if(busy)return;
  const state=await invoke("mode_info");
  const site=await invoke("saved_site");
  if(id!==request)return;
  info=state;
  el("remember").checked=!!info.remembered;
  el("version").textContent="MailFlow "+info.version;
  el("origin").value=site;
  select(target || (info.local?"local":site?"server":""));
}
el("local").onclick=()=>select("local");
el("server").onclick=()=>select("server");
window.addEventListener("mailflow:setup",()=>{clearSecrets();refresh();});
window.addEventListener("mailflow:choose",e=>{clearSecrets();refresh(e.detail);});
window.addEventListener("mailflow:forget-error",()=>{note.textContent="无法完全清除自动解锁设置，请检查系统凭据库。";});
window.addEventListener("pagehide",clearSecrets);
form.addEventListener("submit",async event=>{
  event.preventDefault();
  if(!mode||busy)return;
  if(el("again").required && el("password").value!==el("again").value){
    note.textContent="两次输入的密码不一致";return;
  }
  await enter(false);
});
async function enter(automatic,background=false){
  busy=true;
  el("go").disabled=true;
  note.textContent=mode==="local"?"正在准备本机邮箱…":"正在连接…";
  try{
    if(background||mode==="local")await invoke("start_local",{
      password:automatic?"":el("password").value,create:!info.exists,
      remember:el("remember").checked,automatic,background
    });
    else await invoke("connect",{site:el("origin").value.trim()});
    clearSecrets();note.textContent="";
  }catch(e){
    clearSecrets();
    if(mode==="local" && !info.exists){
      info=await invoke("mode_info");
      busy=false;
      select("local");
    }
    note.textContent=String(e);
  }
  finally{busy=false;el("go").disabled=false;}
}
refresh().then(()=>{
  if(info.exists && info.remembered && !info.running && !busy) return enter(true,!info.local && !!el("origin").value);
});
let checking=false, installing=false, available="";
async function check(manual=false){
  if(checking||installing||el("release").open)return;
  checking=true; el("check").disabled=true;
  if(manual) el("updateStatus").textContent="正在检查更新…";
  try{
    const next=await invoke("check_version");
    el("updateStatus").textContent="";
    if(next){
      available=next.version;
      el("headline").textContent="发现 MailFlow "+available;
      el("notes").textContent=next.notes.slice(0,2000);
      el("progress").textContent="";
      el("release").showModal();
    }else if(manual)el("updateStatus").textContent="已是最新版本";
  }catch(e){if(manual)el("updateStatus").textContent=String(e);}
  finally{checking=false; el("check").disabled=false;}
}
el("later").onclick=()=>el("release").close();
el("release").oncancel=e=>{if(installing)e.preventDefault();};
el("upgrade").onclick=async()=>{
  if(!available||installing)return;
  installing=el("later").disabled=el("upgrade").disabled=true;
  el("progress").textContent="正在下载并验证签名，请勿退出…";
  try{await invoke("install_version",{version:available});}
  catch(e){el("progress").textContent=String(e);}
  finally{installing=el("later").disabled=el("upgrade").disabled=false;}
};
el("check").onclick=()=>check(true);
window.addEventListener("mailflow:update",()=>check(true));
check();
setInterval(()=>check(),86400000);
