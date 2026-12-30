const form = document.querySelector("form");
const input = document.querySelector("#origin");
const button = document.querySelector("button");
const note = document.querySelector("[role=status]");
const invoke = window.__TAURI_INTERNALS__.invoke;
invoke("saved_site").then(site => { input.value = site; });
form.addEventListener("submit", async event => {
  event.preventDefault();
  note.textContent = "";
  button.disabled = true;
  try {
    await invoke("connect", { site: input.value.trim() });
  } catch (e) {
    note.textContent = String(e);
  } finally {
    button.disabled = false;
  }
});
