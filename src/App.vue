<script setup lang="ts">
import RichEditor from "./RichEditor.vue";
import { safeMail } from "./rich";
import Attachments from "./Attachments.vue";
import Mailbox from "./Mailbox.vue";
import { ref, computed, onMounted, nextTick } from "vue";
import {
  PanelLeftOpen,
  PanelLeftClose,
  Moon,
  Sun,
  Inbox,
  Workflow,
  History,
  Settings2,
  Plus,
  LogOut,
  X,
  RefreshCw,
  Pencil,
  Trash2,
  FlaskConical,
  ShieldCheck,
  ChevronRight,
  Mail,
  Download,
  ArrowRight,
  Cloud,
  Search,
} from "lucide-vue-next";
const standalone = Boolean((window as any).__MAILFLOW_LOCAL__);
const independent = ref(false);
const native = (window as any).__TAURI_INTERNALS__;
const desktop = Boolean((window as any).__MAILFLOW_DESKTOP__);
const expanded = ref(false);
try { expanded.value = localStorage.getItem("mailflow.sidebar") === "wide"; } catch {}
function toggleSidebar() {
  expanded.value = !expanded.value;
  try { localStorage.setItem("mailflow.sidebar", expanded.value ? "wide" : "compact"); } catch {}
}
const night = ref(false);
function theme(dark: boolean) {
  night.value = dark;
  document.documentElement.classList.toggle("night", dark);
  try { localStorage.setItem("mailflow.desktop.theme", dark ? "dark" : "light"); } catch {}
}
if (desktop) {
  try { night.value = localStorage.getItem("mailflow.desktop.theme") === "dark"; } catch {}
}
const authFeedback = ref("");
// Embedded webviews may silently dismiss window.confirm.
const question = ref<{
  title: string;
  detail: string;
  action: string;
  answer: (accepted: boolean) => void;
} | null>(null);
const cancelButton = ref<HTMLButtonElement>();
const acceptButton = ref<HTMLButtonElement>();
function ask(title: string, detail: string, action: string) {
  const previous = document.activeElement as HTMLElement | null;
  return new Promise<boolean>((resolve) => {
    question.value = {
      title, detail, action,
      answer(accepted) {
        question.value = null;
        resolve(accepted);
        nextTick(() => previous?.focus({ preventScroll: true }));
      },
    };
    nextTick(() => cancelButton.value?.focus());
  });
}
function confirmRule(rule) {
  const scope = rule.target.startsWith("@") ? rule.target + " 的所有发件人" : rule.target;
  const sender = box(rule.aid)?.email;
  const files = rule.files?.length ? "\n每封回复将附带 " + rule.files.map(file => file.name).join("、") : "";
  return ask(
    "启用自动回复？",
    `${sender} 将由${standalone ? "本机" : "服务器"}自动回复来自 ${scope} 的新邮件。` +
      (rule.keyword ? "仅匹配主题包含「" + rule.keyword + "」的邮件。" : "不限主题。") +
      (rule.useSignature ? "将附带此邮箱的签名。" : "") + files + "\n请确认回复内容和附件适合这些收件人，并停用其他平台上的重复规则。",
    "确认启用",
  );
}
async function removeRule(rule) {
  if (await ask("删除规则？", "将删除「" + rule.name + "」和它的附件。", "确认删除"))
    await save(rule.aid + "/remove/" + rule.id, {}, "已删除");
}
async function disconnect(account) {
  if (await ask("解除邮箱绑定？", account.email + " 在 MailFlow 中的规则、索引和回复记录将被删除。原邮箱不受影响。", "确认解绑"))
    await save(account.id + "/disconnect", {}, "已解绑");
}
const pages = ["收件箱", "自动回复", "回复记录", "我的邮箱"],
  icons = [Inbox, Workflow, History, Settings2];
const state = ref<any>(),
  page = ref(0),
  selections = ref(pages.map(() => 0)),
  modal = ref(""),
  f = ref<any>({}),
  msg = ref(""),
  busy = ref(false),
  filter = ref(""),
  result = ref(""),
  ready = ref(false);
const user = ref(""),
  pwd = ref(""),
  remember = ref(true),
  consent = ref(false);
const names = {
  imap: "自定义邮箱",
  corp: "企业邮箱",
  company: "企业邮箱",
  qq: "QQ 邮箱",
  "163": "网易 163",
  outlook: "Outlook",
};
const accounts = computed(() => state.value?.accounts || []);
const counts = ref<Record<number, number | null>>({});
const checked = new Map<number, number>();
const pending = new Set<number>();
const recount = new Set<number>();
async function updateCounts(force = false, only = 0) {
  for (const { id } of accounts.value) {
    if (only && only !== id) continue;
    if (only && pending.has(id)) recount.add(id);
    if (
      pending.has(id) ||
      (!force && Date.now() - (checked.get(id) || 0) < 60000)
    )
      continue;
    pending.add(id);
    try {
      counts.value[id] = await api(id + "/unread", {});
    } catch {
      counts.value[id] = null;
    } finally {
      checked.set(id, Date.now());
      pending.delete(id);
      if (recount.delete(id)) updateCounts(true, id);
    }
  }
  if (
    desktop && state.value && !pending.size &&
    accounts.value.every((a) => counts.value[a.id] != null)
  ) {
    const total = accounts.value.reduce((n, a) => n + counts.value[a.id]!, 0);
    document.title = `MailFlow · ${total} 封未读`;
  }
}
const marking = new Map<string, Promise<void>>();
function markRead(m, folder) {
  const key = folder + ":" + m.uid;
  if (!marking.has(key)) {
    marking.set(
      key,
      api(m.aid + "/seen", { folder, key: m.id })
        .then(() => {
          if (folder === "inbox") {
            if (counts.value[m.aid] > 0) counts.value[m.aid]--;
            updateCounts(true, m.aid);
          }
        })
        .finally(() => marking.delete(key)),
    );
  }
  return marking.get(key);
}
function reconnect(id) {
  if (standalone) {
    open("添加邮箱", {provider:"outlook", expected:box(id).email});
    return;
  }
  act(async () => {
    const url = await api("microsoft?reconnect=" + id, {});
    if (url) location.assign(url);
  });
}
const box = (id: number) => accounts.value.find((a) => a.id === id);
// Separate keys keep a change in one tab from overwriting other page filters.
const pageKeys = ["inbox", "rules", "history", "accounts"];
function selectionKey(index: number) {
  if (standalone) return "mailflow.local." + pageKeys[index];
  if (independent.value && state.value) return "mailflow.user." + state.value.owner + "." + pageKeys[index];
  const owner = accounts.value.find((a) => a.kind === "corp");
  return owner ? "mailflow.mailbox." + owner.id + "." + pageKeys[index] : "";
}
function choose(index: number, id: number) {
  selections.value[index] = id;
  const key = selectionKey(index);
  if (!key) return;
  try {
    if (id) localStorage.setItem(key, String(id));
    else localStorage.removeItem(key);
  } catch {
    // The in-memory choices still work if site storage is disabled.
  }
}
const select = computed({
  get: () => selections.value[page.value],
  set: (id: number) => choose(page.value, id),
});
function restoreSelections(firstLoad: boolean) {
  for (const index of pageKeys.keys()) {
    const key = selectionKey(index);
    if (firstLoad && key && !selections.value[index]) {
      try {
        selections.value[index] = Number(localStorage.getItem(key));
      } catch {
        selections.value[index] = 0;
      }
    }
    const id = selections.value[index];
    if (id !== 0 && !box(id)) choose(index, 0);
  }
}
const local = (n: number) =>
  n
    ? new Date(n * 1000).toLocaleString("zh-CN", { hour12: false })
    : "等待同步";
const rows = computed(() => {
  let list = [
    state.value.messages,
    accounts.value
      .flatMap((a) => a.rules.map((r) => ({ ...r, aid: a.id })))
      .sort((a, b) => a.priority - b.priority || a.id - b.id),
    state.value.events,
    accounts.value,
  ][page.value];
  return list.filter(
    (v) =>
      (!select.value || (page.value === 3 ? v.id : v.aid) === select.value) &&
      [v.sender, v.name, v.subject, v.target, v.keyword, v.email]
        .join(" ")
        .toLowerCase()
        .includes(filter.value.toLowerCase()),
  );
});
function notice(s) {
  msg.value = s;
  setTimeout(() => {
    if (msg.value === s) msg.value = "";
  }, 5000);
}
async function api(path, data?: any) {
  if (standalone) {
    const result = await native.invoke("local_api", {path, data:data ?? {}})
      .catch((e) => {throw Error(String(e))});
    if (result.error) throw Object.assign(Error(result.error), {status:result.status});
    if (data?.attachment != null) {
      const bytes=Uint8Array.from(atob(result.value), ch=>ch.charCodeAt(0));
      return new Blob([bytes], {type:"application/octet-stream"});
    }
    return result.value;
  }
  const r = await fetch("/api/" + path, {
    method: data ? "POST" : "GET",
    headers: { "X-Hub": "1", "Content-Type": "application/json" },
    body: JSON.stringify(data),
    cache: "no-store",
  });
  if (r.status === 413) throw Error("服务器上传限制过低，请减小附件或联系管理员");
  if (r.status === 401) {
    question.value?.answer(false);
    selections.value = pages.map(() => 0);
    state.value = null;
    if (desktop) document.title = "MailFlow · 0 封未读";
    document.documentElement.classList.remove("night");
    modal.value = "";
    f.value = {};
    if (path !== "state") throw Error("请重新登录");
    return;
  }
  if (r.ok && data?.attachment != null) return r.blob();
  const v = await r.json().catch(() => ({}));
  if (!r.ok)
    throw Object.assign(Error(v.detail || "请求失败，请稍后再试"), {
      status: r.status,
    });
  return v;
}
async function load() {
  const data = await api("state");
  if (data) {
    if (state.value && data.owner !== state.value.owner) {
      location.reload();
      return;
    }
    const firstLoad = !state.value;
    state.value = data;
    if (firstLoad && desktop) document.documentElement.classList.toggle("night", night.value);
    restoreSelections(firstLoad);
    if (firstLoad && (standalone || independent.value) && !data.accounts.length) {
      change(3);
      open("添加邮箱");
    } else if (firstLoad && standalone && (window as any).__MAILFLOW_WRITE__) {
      open("写邮件");
    } else if (firstLoad && desktop && location.hash === "#compose") {
      history.replaceState(null, "", "/");
      open("写邮件");
    }
    updateCounts();
  }
  ready.value = true;
}
async function act(fn) {
  if (busy.value) return;
  busy.value = true;
  try {
    await fn();
  } catch (e) {
    notice(e.message);
  } finally {
    busy.value = false;
  }
}
const current = computed(() =>
  page.value === 0 ? box(select.value) : undefined,
);
const initial = ref("inbox");
function enter(id: number, folder = "inbox") {
  initial.value = folder;
  choose(0, id);
  change(0);
}
function change(n: number) {
  if (n !== 0) initial.value = "inbox";
  page.value = n;
  filter.value = "";
}
function open(name, data: any = {}) {
  if((standalone || independent.value) && !accounts.value.length) name="添加邮箱";
  result.value = "";
  modal.value = name;
  f.value = {
    aid: select.value || accounts.value[0]?.id,
    provider: standalone || state.value?.customImapEnabled ? "imap" : state.value?.companyEnabled ? "company" : "qq",
    port: 465,
    priority: 10,
    enabled: false,
    unlimited: true,
    useSignature: name === "写邮件",
    body: "",
    keyword: "",
    subject: "",
    ...data,
    files: [...(data.files || [])],
  };
}
function close() {
  modal.value = "";
  f.value = {};
}
async function save(path, d = {}, text = "已保存") {
  await api(path, d);
  close();
  await load();
  notice(text);
}
async function submit() {
  if (f.value.picking) return;
  const a = f.value,
    i = a.aid;
  if (modal.value === "邮件签名") {
    if (a.body.length > 3000) throw Error("签名过长，请缩短到 3000 字以内");
    await save(i + "/signature", {html:a.html || ""}, "签名已保存");
    return;
  }
  if (modal.value === "写邮件" || modal.value.includes("规则")) {
    if (a.body.length > (modal.value === "写邮件" ? 30000 : 5000)) throw Error("正文过长，请精简后提交");
    if (!a.body?.trim() && !(modal.value === "写邮件" && (a.files.length || a.quote))) throw Error("请填写正文");
    if (!box(i)?.signature) a.useSignature = false;
  }
  if (modal.value === "添加邮箱") {
    if(standalone){
      await save("bind",a,"已连接本地邮箱");
      change(0);
      return;
    }
    if (a.provider === "outlook") {
      let u = await api("microsoft", {});
      if (u) location.assign(u);
      return;
    }
    if (!["imap", "company"].includes(a.provider) && !a.email.toLowerCase().endsWith("@" + a.provider + ".com"))
      throw Error("邮箱地址与所选类型不符");
    await save("bind", a, "已连接邮箱");
    change(3);
  } else if (modal.value === "试运行") {
    let hit = await api(i + "/preview", a);
    result.value = hit
      ? "匹配「" + hit.name + "」\n" + hit.body
      : "当前没有匹配的已启用规则";
  } else if (modal.value === "写邮件") {
    await save(i + "/send", a, "已提交发送");
  } else {
    if (a.enabled && !(await confirmRule(a))) return;
    await save(i + "/rule", {
      ...a,
      start: a.from ? Date.parse(a.from) / 1000 : 0,
      end: a.unlimited ? null : Date.parse(a.until) / 1000,
    });
  }
}
const dt = (n) =>
  n
    ? new Date(n * 1000 - new Date(n * 1000).getTimezoneOffset() * 60000)
        .toISOString()
        .slice(0, 16)
    : "";
function edit(r) {
  open("编辑规则", {
    ...r,
    from: dt(r.start),
    unlimited: r.end === null,
    until: dt(r.end),
  });
}
async function login() {
  await api("login", { email: user.value, password: pwd.value, remember: remember.value });
  pwd.value = "";
  await load();
}
async function toggle(r) {
  if (!r.enabled && !(await confirmRule(r))) return;
  await save(r.aid + "/rule", { ...r, enabled: !r.enabled });
}
async function logout() {
  if(standalone){
    try {await native.invoke("lock_local")} catch(e){notice(String(e))}
    return;
  }
  await api("logout", {});
  location.replace("/");
}
async function initialize() {
  if (!standalone) {
    const mode = await api("auth-mode").catch(e => {
      if (e.status === 404) return {accounts:false};
      throw e;
    });
    independent.value = !!mode?.accounts;
  }
  await load();
}
onMounted(() => {
  if (desktop) {
    window.addEventListener("mailflow:saved", () => notice("附件已保存到下载文件夹"));
    window.addEventListener("mailflow:failed", () => notice("下载失败，请检查下载目录或改用网页版"));
  }
  const legacy = /^#mail\/(\d+)$/.exec(location.hash);
  if (legacy) {
    history.replaceState(null, "", location.pathname + location.search);
    enter(Number(legacy[1]));
  }
  act(initialize);
  setInterval(() => {
    if (busy.value || !state.value) return;
    if (!document.hidden) load().catch(() => {});
    else if (desktop) updateCounts();
  }, 12000);
  const params = new URLSearchParams(location.search);
  const status = params.get("auth");
  if (status) {
    const messages = new Map([
      ["ok", "Outlook 已连接，微软已授予邮件读写权限。"],
      ["mismatch", "账号不匹配，请在微软账号列表选择要重新授权的邮箱。"],
      ["missing", "微软没有授予邮件读写权限，原有连接已保留。"],
      ["invalid_grant", "微软未接受登录凭据或授权码，请重新登录目标账号。"],
      ["access_denied", "微软未批准本次授权，请核对账号和权限。"],
      ["invalid_scope", "微软未接受所请求的权限，请联系管理员。"],
      ["invalid_client", "微软未接受应用凭据，请联系管理员。"],
    ]);
    const code = params.get("code") || "";
    authFeedback.value =
      (messages.get(status) || "Outlook 授权未完成，请检查邮箱连接。") +
      (/^[0-9]{4,10}$/.test(code) ? " AADSTS" + code : "");
    history.replaceState(null, "", "/");
  }
});
</script>
<template>
  <div class="toast" role="status" v-if="authFeedback && !msg">
    {{ authFeedback }}
    <button @click="authFeedback = ''" aria-label="关闭授权提示"><X /></button>
  </div>
  <div class="toast" role="status" v-if="msg">{{ msg }}</div>
  <main v-if="standalone && !state" class="login"><div class="auth">
      <strong class="brand"><img src="/icon192.png" />MailFlow</strong>
      <h1>本地独立模式</h1><p>正在打开本机邮箱…</p>
      <button v-if="!busy" @click="act(load)">重试</button>
    </div></main>
  <main v-else-if="!ready && !state" class="login">
    <div class="auth">
      <strong class="brand"><img src="/icon192.png" />MailFlow</strong>
      <p>{{busy ? "正在连接服务器…" : "未能连接服务器，请检查网络与站点配置。"}}</p>
      <button v-if="!busy" class="primary" @click="act(initialize)">重新连接</button>
    </div>
  </main>
  <main v-else-if="!state" class="login">
    <div class="auth">
      <strong class="brand"><img src="/icon192.png" />MailFlow</strong>
      <h1>登录邮箱中心</h1>
      <p>{{ independent ? "使用管理员创建的 MailFlow 账号登录，登录后添加邮箱。" : "使用自己的企业邮箱登录，管理多个收件箱。" }}</p>
      <form @submit.prevent="act(login)">
        <label
          >{{ independent ? "MailFlow 用户名" : "企业邮箱" }}<input
            :type="independent ? 'text' : 'email'"
            autocomplete="username"
            v-model.trim="user"
            required
            :placeholder="independent ? '请输入用户名' : '请输入完整邮箱地址'"
        /></label>
        <label
          >{{ independent ? "MailFlow 密码" : "邮箱密码" }}<input
            type="password"
            :autocomplete="remember ? 'current-password' : 'off'"
            v-model="pwd"
            required
            :placeholder="independent ? '请输入账号密码' : '请输入企业邮箱密码'"
        /></label>
        <label class="inline">
          <input type="checkbox" v-model="remember" />
          {{ independent ? "记住密码，下次自动登录" : "记住密码（12 小时内）" }}
        </label>
        <label class="inline"
          ><input
            type="checkbox"
            v-model="consent"
            required
          />我同意服务器加密保存邮箱凭据，在退出后继续同步邮件并执行我启用的规则。</label
        >
        <button class="primary big" :disabled="busy">
          {{ busy ? "正在连接…" : "登录" }} <ArrowRight />
        </button>
      </form>
      <p class="foot"><ShieldCheck /> 个人独立空间 · 加密连接</p>
    </div>
    <section class="art">
      <div class="orbit"></div>
      <div class="orbit inner"></div>
      <div class="plane"><img src="/icon512.png" /></div>
      <span
        v-for="(n, j) in ['企业邮箱', 'QQ 邮箱', '网易 163', 'Outlook']"
        :class="'chip c' + j"
        ><Mail />{{ n }}</span
      >
      <footer>
        <b>一个收件箱，多种回复方式</b>
        <p>按发件人、域名或主题设置规则，让邮件在你离线时也能得到回复。</p>
      </footer>
    </section>
  </main>
  <div v-else class="shell" :inert="question ? true : undefined">
    <nav class="dock" :class="{ expanded }" aria-label="主导航">
      <div class="dockBrand"><img src="/icon192.png" alt="MailFlow" /><strong>MailFlow</strong></div>
      <button class="dockSwitch" :aria-expanded="expanded" :aria-label="expanded?'收起侧边栏':'展开侧边栏'"
        :title="expanded?'收起侧边栏':'展开侧边栏'" @click="toggleSidebar">
        <PanelLeftClose v-if="expanded"/><PanelLeftOpen v-else/><span>收起侧边栏</span>
      </button>
      <button
        v-for="(p, j) in pages"
        :title="p"
        :aria-label="p" :aria-current="page===j ? 'page' : undefined"
        :class="{ active: page === j }"
        @click="change(j)"
      >
        <component :is="icons[j]" /><span>{{ p }}</span>
      </button>
      <button v-if="desktop" :title="night ? '浅色模式' : '深色模式'"
        aria-label="深色模式" :aria-pressed="night" @click="theme(!night)">
        <Sun v-if="night" /><Moon v-else /><span>{{night ? '浅色模式':'深色模式'}}</span>
      </button>
      <a v-if="!desktop && !standalone" class="downloadApp"
        href="https://github.com/Alvis-gh/MailFlow/releases/latest"
        target="_blank" rel="noopener noreferrer" title="下载桌面版" aria-label="下载桌面版">
        <Download /><span>下载桌面版</span>
      </a>
      <button :title="standalone ? '锁定本机并暂停自动回复' : '退出登录'" @click="act(logout)"><LogOut /><span>{{standalone?'锁定本机':'退出登录'}}</span></button>
    </nav>
    <aside v-if="page !== 0">
      <strong class="brand"><img src="/icon192.png" />MailFlow</strong>
      <button class="primary write" @click="open('写邮件')">
        <Pencil />写邮件
      </button>
      <strong class="sectionTitle">{{ pages[page] }}</strong>
      <div class="side">
        <small>已连接邮箱</small
        ><button
          v-for="a in accounts"
          :key="a.id"
          :class="{ on: select === a.id }"
          :title="a.email"
          :aria-pressed="select === a.id"
          @click="select = a.id"
        >
          <i :class="{ ok: a.status === '正常' }"></i><span>{{ a.email }}</span
          ><b v-if="counts[a.id] != null" style="color: #2879ef"
            >({{ counts[a.id] }})</b
          >
        </button>
        <button @click="open('添加邮箱')"><Plus />添加邮箱</button>
      </div>
      <div class="bottom">
        <small>{{ state.owner }}</small>
      </div>
    </aside>
    <Mailbox
      v-if="page === 0"
      :key="select"
      :initial="initial"
      :counts="counts"
      :mark-read="markRead"
      @reconnect="reconnect"
      @refresh="updateCounts(true)"
      :account="current"
      :accounts="accounts"
      :api="api"
      @switch="enter"
      @write="open('写邮件', $event)"
      @add="open('添加邮箱')"
    />
    <article v-else>
      <header>
        <h1>{{ pages[page] }}</h1>
        <div class="flex">
          <button v-if="page === 1" @click="open('试运行')">
            <FlaskConical />试运行
          </button>
          <button
            v-if="page !== 2"
            class="primary"
            @click="open(['写邮件', '新建规则', '', '添加邮箱'][page])"
          >
            <Plus />{{ ["写邮件", "新建规则", "", "添加邮箱"][page] }}
          </button>
        </div>
      </header>
      <div class="banner" v-if="page === 1">
        <Cloud />
        <div>
          <b>{{ standalone ? "本机自动回复 · 仅在应用运行、解锁且联网时执行" : "服务器自动回复" }}</b>
          <p>
            优先级数字越小越先执行。每封来信只匹配一条规则，同一邮箱对同一发件人
            24 小时内最多回复一次。
          </p>
          <p v-if="standalone && state?.coordinated">
            双模式防重复已开启。同一邮箱由先取得发送权的一端回复。服务器未登录或无法连接时，本机继续收信，自动回复等待校验，最多保留 24 小时。
          </p>
        </div>
      </div>
      <div class="toolbar">
        <select v-model="select" aria-label="筛选邮箱">
          <option :value="0">全部邮箱</option>
          <option v-for="a in accounts" :value="a.id">{{ a.email }}</option>
        </select>
        <div class="search">
          <Search /><input placeholder="搜索当前列表" v-model="filter" />
        </div>
      </div>
      <section class="list">
        <div class="empty" v-if="!rows.length">
          <component :is="icons[page]" />
          <h2>
            {{
              filter
                ? "没有匹配结果"
                : [
                    "暂时没有邮件",
                    "还没有自动回复规则",
                    "暂无回复记录",
                    "暂无邮箱",
                  ][page]
            }}
          </h2>
          <p v-if="page === 1 && !filter">
            填写一个邮箱地址或域名，再写下要回复的内容。
          </p>
          <button v-if="page === 1" @click="open('新建规则')">
            <Plus />新建规则
          </button>
        </div>
        <div class="row" v-for="r in rows" :key="r.id">
          <template v-if="page === 1"
            ><div class="badge">{{ r.priority }}</div>
            <div class="grow">
              <b>{{ r.name }}</b>
              <small v-if="r.end === null"> · 不限时长</small>
              <p>
                {{ box(r.aid)?.email }} · 来自 {{ r.target }}
                {{ r.keyword ? " · 主题含「" + r.keyword + "」" : "" }}
              </p>
              <small>{{ r.body.slice(0, 80) }}</small>
              <p v-if="r.files?.length">
                附件 · {{ r.files.map((file) => file.name).join("、") }}
              </p>
            </div>
            <div class="flex">
              <button
                class="toggle"
                :class="{ active: r.enabled }"
                @click="act(() => toggle(r))"
              >
                {{ r.enabled ? "已启用" : "已停用" }}
              </button>
              <button title="编辑" @click="edit(r)"><Pencil /></button
              ><button
                title="删除"
                @click="act(() => removeRule(r))"
              >
                <Trash2 />
              </button></div
          ></template>
          <template v-else-if="page === 2"
            ><div class="grow">
              <b>{{ r.name }} · {{ r.result }}</b>
              <p>{{ box(r.aid)?.email }} → {{ r.sender }}</p>
            </div>
            <small>{{ local(r.ts) }}</small></template
          >
          <template v-else
            ><div class="grow">
              <button class="openbox" @click="select = r.id">
                {{ r.email }}
              </button>
              <p>
                {{ names[r.kind] }} · {{ r.status }} · {{ local(r.checked) }}
              </p>
            </div>
            <button @click="open('邮件签名', {aid:r.id, locked:true, html:r.signature})">邮件签名</button>
            <button @click="enter(r.id)">打开收件箱<ChevronRight /></button>
            <button
              v-if="r.kind === 'outlook'"
              :disabled="busy"
              @click="reconnect(r.id)"
            >
              重新授权
            </button>
            <button @click="act(() => save(r.id + '/sync', {}, '等待同步'))">
              <RefreshCw />同步
            </button>
            <button
              v-if="r.kind !== 'corp'"
              @click="act(() => disconnect(r))"
            >
              解绑
            </button></template
          >
        </div>
      </section>
      <p class="hint">
        {{
          [
            "点击邮件后自动同步已读状态。",
            "每个邮箱每天最多自动回复 50 封。请先停用其他平台上的重复规则。",
            "保留最近 30 天，最多显示 150 条。已提交表示发信服务已接受请求。",
            independent || standalone ? "邮箱密码或授权码变更时，请重新添加同一邮箱。Outlook 请点重新授权。" : "正常情况下约每分钟同步一次。更换密码后请重新登录，授权码变更时重新添加对应邮箱。",
          ][page]
        }}
      </p>
    </article>
    <div v-if="modal" class="overlay">
      <form class="dialog" :class="{compose:modal==='写邮件'}" @submit.prevent="act(submit)">
        <header>
          <h2>{{ modal }}</h2>
          <button
            type="button"
            title="关闭"
            :disabled="busy || f.picking"
            @click="close"
          >
            <X />
          </button>
        </header>
        <template v-if="modal === '添加邮箱'"
          ><label
            >邮箱服务<select
              v-model="f.provider" :disabled="!!f.expected"
              @change="
                f.password = '';
                f.email = '';
              "
            >
              <option v-if="standalone || state.customImapEnabled" value="imap">企业邮箱 / 自定义 IMAP</option>
              <option v-if="state.companyEnabled" value="company">企业邮箱（管理员预设）</option>
              <option value="qq">QQ 邮箱</option>
              <option value="163">网易 163</option>
              <option value="outlook">Outlook 个人版 / Microsoft 365</option>
            </select></label
          >
          <template v-if="f.provider !== 'outlook'"
            ><label
              >邮箱地址<input
                v-model.trim="f.email"
                type="email"
                required /></label
            ><label
              >{{['imap','company'].includes(f.provider) ? '邮箱密码或授权码' : '客户端授权码'}}<input
                v-model="f.password"
                type="password"
                required
                autocomplete="new-password"
            /></label>
            <template v-if="f.provider==='imap'">
              <label>IMAP 服务器 · TLS 993<input required v-model.trim="f.imap" placeholder="imap.example.com"></label>
              <label>SMTP 服务器<input required v-model.trim="f.smtp" placeholder="smtp.example.com"></label>
              <label>发送加密方式<select v-model.number="f.port"><option :value="465">TLS · 465</option><option :value="587">STARTTLS · 587</option></select></label>
              <p>请填写服务商提供的可信域名。收发均使用完整邮箱地址和同一密码。{{ standalone ? "凭据加密保存在本机。" : "仅支持公网服务器，凭据加密保存在 MailFlow 服务器。" }}</p>
            </template>
            <p v-else-if="f.provider === 'company'">请输入完整的企业邮箱地址和邮箱密码或授权码。服务器会验证收发连接并加密保存凭据。</p>
            <p v-else-if="standalone">请先在邮箱设置中开启 IMAP 和 SMTP，输入客户端授权码。凭据仅加密保存在本机。</p>
            <p v-else>
              在原邮箱设置中启用
              IMAP/SMTP，生成授权码。连接后平台会加密保存授权码并在后台同步。
            </p></template
          >
          <template v-else-if="standalone">
            <label>微软应用的客户端 ID<input required v-model.trim="f.clientId" placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"></label>
            <p>需已配置 http://localhost 回调的桌面公共客户端。点击连接后在系统浏览器授权{{f.expected||"目标邮箱"}}，不要填写应用密钥。</p>
          </template>
          <p v-else>
            {{
              state.ms
                ? "将前往微软登录，授权读取、标记已读和发送邮件。支持 Outlook.com、Hotmail 个人邮箱。"
                : "微软应用尚未配置。配置完成后，可使用个人 Outlook.com 或 Hotmail 登录。"
            }}
          </p></template
        >
        <template v-else>
          <label
            >使用邮箱<select
              v-model="f.aid"
              :disabled="!!f.id || !!f.locked || !!current"
            >
              <option v-for="a in accounts" :value="a.id">{{ a.email }}</option>
            </select></label
          >
          <template v-if="modal === '邮件签名'">
            <RichEditor label="签名内容" v-model:body="f.body" v-model:html="f.html" :limit="3000"/>
            <p>新邮件、回复和转发默认附带此签名。自动回复需在规则中勾选。清空后保存即可删除。</p>
          </template>
          <template v-else-if="modal.includes('规则')">
            <div class="pair">
              <label
                >规则名称<input
                  v-model.trim="f.name"
                  required
                  maxlength="60"
                  placeholder="例如 售后咨询" /></label
              ><label
                >优先级<input
                  v-model.number="f.priority"
                  type="number"
                  min="1"
                  max="999"
                  required
              /></label>
            </div>
            <label
              >发件人地址或完整后缀<input
                v-model.trim="f.target"
                required
                placeholder="alice@example.com 或 @example.com"
            /></label>
            <label
              >主题包含（可选）<input
                v-model.trim="f.keyword"
                placeholder="留空则不限制主题"
            /></label>
            <RichEditor label="固定回复正文" v-model:body="f.body" v-model:html="f.html" :limit="5000"/>
            <div class="pair">
              <label
                >开始时间（可选）<input type="datetime-local" v-model="f.from"
              /></label>
              <label v-if="!f.unlimited"
                >结束时间<input
                  type="datetime-local"
                  v-model="f.until"
                  required
                  :min="f.from || undefined"
              /></label>
            </div>
            <label class="inline"
              ><input
                type="checkbox"
                v-model="f.unlimited"
              />不限时长，启用后持续生效，直到手动停用</label
            >
            <label class="inline"
              ><input
                type="checkbox"
                v-model="f.enabled"
              />启用规则，仅处理保存后的新来信</label
            ></template
          >
          <template v-else
            ><label
              >{{ modal === "写邮件" ? "收件人" : "模拟发件人" }}
              <input :type="modal === '写邮件' ? 'text' : 'email'" required v-model.trim="f.to" placeholder="name@example.com" /></label>
            <template v-if="modal === '写邮件'">
              <div class="pair">
                <label>抄送<input v-model.trim="f.cc" placeholder="可选" /></label>
                <label>密送<input v-model.trim="f.bcc" placeholder="其他收件人不可见" /></label>
              </div>
              <small>多个地址用逗号、分号或空格分隔，去重后最多 50 人。</small>
            </template>
            <label>主题<input v-model="f.subject" maxlength="300" /></label>
            <RichEditor v-if="modal === '写邮件'" label="正文" v-model:body="f.body" v-model:html="f.html" :limit="30000"/>
            <p v-else>仅检查启用中的规则和优先级，不发信，不计入去重与限额。</p>
            <pre v-if="result">{{ result }}</pre>
          </template>
          <template v-if="modal === '写邮件' || modal.includes('规则')">
            <template v-if="box(f.aid)?.signature">
              <label class="inline"><input type="checkbox" v-model="f.useSignature"/>附带此邮箱的签名</label>
              <div v-if="f.useSignature" class="signature" v-html="safeMail(box(f.aid).signature)"></div>
            </template>
            <small v-else>可在「我的邮箱」中设置邮件签名。</small>
            <details v-if="f.quote"><summary>引用原邮件</summary><textarea rows="5" v-model="f.quote"></textarea></details>
          </template>
          <Attachments
            v-if="modal === '写邮件' || modal.includes('规则')"
            :mode="modal === '写邮件' ? 'send' : 'rule'"
            :files="f.files"
            :disabled="busy"
            @change="
              (files, picking) => {
                f.files = files;
                f.picking = picking;
              }
            "
          />
        </template>
        <button
          class="primary big"
          :disabled="
            busy || f.picking || (f.provider === 'outlook' && !state.ms)
          "
        >
          {{
            busy
              ? "处理中…"
              : modal === "添加邮箱"
                ? "连接邮箱"
                : modal === "写邮件"
                  ? "发送邮件"
                  : modal === "试运行"
                    ? "检查匹配"
                    : modal === "邮件签名" ? "保存签名" : "保存规则"
          }}
        </button>
      </form>
    </div>
  </div>
  <div v-if="question" class="overlay confirm-layer"
    @keydown.esc.prevent="question.answer(false)"
    @keydown.tab.prevent="($event.target === cancelButton ? acceptButton : cancelButton)?.focus()">
    <section class="dialog" role="alertdialog" aria-modal="true"
      aria-labelledby="confirm-title" aria-describedby="confirm-detail">
      <h2 id="confirm-title">{{ question.title }}</h2>
      <p id="confirm-detail">{{ question.detail }}</p>
      <div class="flex">
        <button ref="cancelButton" type="button" @click="question.answer(false)">取消</button>
        <button ref="acceptButton" type="button" class="primary" @click="question.answer(true)">
          {{ question.action }}
        </button>
      </div>
    </section>
  </div>
</template>
