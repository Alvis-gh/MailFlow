import { createApp } from "vue";
import App from "./App.vue";
import "./style.css";
import "./desktop.css";
createApp(App).mount("#app");
if (!(window as any).__MAILFLOW_LOCAL__ && "serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
