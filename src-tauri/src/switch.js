// Installed by the desktop shell only in the two main windows, including
// self-hosted sites running an older version of the web client.
(() => {
  if (window !== window.top || !window.__MAILFLOW_DESKTOP__) return;
  const local = !!window.__MAILFLOW_LOCAL__;
  const label = local ? "切到服务器" : "切到本地";
  const button = document.createElement("button");
  button.type = "button";
  button.title = label + (local ? "模式" : "独立模式");
  button.setAttribute("aria-label", button.title);
  button.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7h18l-4-4M21 17H3l4 4"/></svg><span></span>';
  button.lastChild.textContent = label;
  button.addEventListener("click", event => {
    if (event.isTrusted) location.assign("https://switch.mailflow.invalid/");
  });
  function mount() {
    if (button.isConnected) return;
    const dock = document.querySelector("nav.dock");
    if (dock?.lastElementChild) dock.insertBefore(button, dock.lastElementChild);
  }
  new MutationObserver(mount).observe(document, {childList:true, subtree:true});
  mount();
})();
