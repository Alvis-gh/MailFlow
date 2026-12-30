<script setup lang="ts">
import Mailbox from "./Mailbox.vue";
import { ref, computed, onMounted } from "vue";
import {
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
const confirm = window.confirm.bind(window);
const pages = ["收件箱", "自动回复", "回复记录", "我的邮箱"],
  icons = [Inbox, Workflow, History, Settings2];
const state = ref<any>(),
  page = ref(1),
  select = ref(0),
  modal = ref(""),
  f = ref<any>({}),
  msg = ref(""),
  busy = ref(false),
  filter = ref(""),
  result = ref(""),
  install = ref<any>(),
  ready = ref(false);
const user = ref(""),
  pwd = ref(""),
  consent = ref(false);
const names = {
  corp: "企业邮箱",
  qq: "QQ 邮箱",
  "163": "网易 163",
  outlook: "Outlook",
};
const accounts = computed(() => state.value?.accounts || []);
const box = (id: number) => accounts.value.find((a) => a.id === id);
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
      (!select.value || v.aid === select.value || page.value === 3) &&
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
  const r = await fetch("/api/" + path, {
    method: data ? "POST" : "GET",
    headers: { "X-Hub": "1", "Content-Type": "application/json" },
    body: JSON.stringify(data),
    cache: "no-store",
  });
  if (r.status === 401) {
    state.value = null;
    modal.value = "";
    f.value = {};
    if (path !== "state") throw Error("请重新登录");
    return;
  }
  const v = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(v.detail || "请求失败，请稍后再试");
  return v;
}
async function load() {
  const data = await api("state");
  if (data) {
    if (state.value && data.owner !== state.value.owner) {
      location.reload();
      return;
    }
    state.value = data;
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
const route = ref(location.hash);
const current = computed(() =>
  box(Number(/^#mail\/(\d+)$/.exec(route.value)?.[1])),
);
window.addEventListener("hashchange", () => {
  route.value = location.hash;
  close();
});
function enter(id) {
  location.hash = "mail/" + id;
}
function leave(n) {
  const id = current.value?.id;
  history.replaceState(null, "", location.pathname);
  route.value = "";
  change(n);
  if (n === 1 || n === 2) select.value = id || 0;
}
function change(n) {
  page.value = n;
  select.value = 0;
  filter.value = "";
}
function open(name, data: any = {}) {
  result.value = "";
  modal.value = name;
  f.value = {
    aid: select.value || accounts.value[0]?.id,
    provider: "qq",
    priority: 10,
    enabled: false,
    keyword: "",
    subject: "",
    ...data,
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
  const a = f.value,
    i = a.aid;
  if (modal.value === "添加邮箱") {
    if (a.provider === "outlook") {
      let u = await api("microsoft", {});
      if (u) location.assign(u);
      return;
    }
    if (!a.email.toLowerCase().endsWith("@" + a.provider + ".com"))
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
    if (
      a.enabled &&
      !confirm("启用后，符合条件的新邮件会自动收到此回复。确认启用？")
    )
      return;
    await save(i + "/rule", {
      ...a,
      start: a.from ? Date.parse(a.from) / 1000 : 0,
      end: a.until ? Date.parse(a.until) / 1000 : 4102444800,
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
    until: r.end === 4102444800 ? "" : dt(r.end),
  });
}
async function login() {
  await api("login", { email: user.value, password: pwd.value });
  pwd.value = "";
  await load();
}
async function toggle(r) {
  if (
    !r.enabled &&
    !confirm(
      "自动回复将由服务器发送。请确认原邮箱没有重复规则，且正文不含敏感信息。",
    )
  )
    return;
  await save(r.aid + "/rule", { ...r, enabled: !r.enabled });
}
async function read(r) {
  let body = await api(r.aid + "/read/" + r.id);
  if (state.value) open("查看邮件", { ...r, body });
}
async function logout() {
  await api("logout", {});
  location.replace("/");
}
onMounted(() => {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    install.value = e;
  });
  act(load);
  setInterval(() => {
    if (!busy.value && state.value && !document.hidden) load().catch(() => {});
  }, 12000);
  if (location.search) {
    notice(
      location.search === "?auth=ok"
        ? "已连接 Outlook"
        : "授权未完成，请重新连接",
    );
    history.replaceState(null, "", "/");
  }
});
</script>
<template>
  <div class="toast" role="status" v-if="msg">{{ msg }}</div>
  <main v-if="!state" class="login">
    <div class="auth">
      <strong class="brand"><img src="/icon192.png" />MailFlow</strong>
      <h1>登录邮箱中心</h1>
      <p>使用自己的企业邮箱登录，管理多个收件箱。</p>
      <form @submit.prevent="act(login)">
        <label
          >企业邮箱<input
            type="email"
            autocomplete="username"
            v-model.trim="user"
            required
            placeholder="请输入完整邮箱地址"
        /></label>
        <label
          >邮箱密码<input
            type="password"
            autocomplete="current-password"
            v-model="pwd"
            required
            placeholder="请输入企业邮箱密码"
        /></label>
        <label class="inline"
          ><input
            type="checkbox"
            v-model="consent"
            required
          />我同意服务器加密保存登录凭据，在退出后继续同步邮件并执行我启用的规则。</label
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
  <div v-else :class="current ? 'workspace' : 'shell'">
    <Mailbox
      v-if="current"
      :key="current.id"
      :account="current"
      :accounts="accounts"
      :api="api"
      @switch="enter"
      @leave="leave"
      @write="open('写邮件', { aid: current.id, ...$event })"
      @logout="act(logout)"
    />
    <template v-else>
      <aside>
        <strong class="brand"><img src="/icon192.png" />MailFlow</strong>
        <button class="primary write" @click="open('写邮件')">
          <Pencil />写邮件
        </button>
        <nav>
          <button
            v-for="(p, j) in pages"
            :class="{ on: page === j }"
            @click="change(j)"
          >
            <component :is="icons[j]" />{{ p }}
          </button>
        </nav>
        <div class="side">
          <small>已连接邮箱</small
          ><button v-for="a in accounts" @click="enter(a.id)">
            <i :class="{ ok: a.status === '正常' }"></i
            ><span>{{ a.email }}</span>
          </button>
          <button @click="open('添加邮箱')"><Plus />添加邮箱</button>
        </div>
        <div class="bottom">
          <button v-if="install" @click="install.prompt()">
            <Download />安装到桌面</button
          ><button title="退出登录" @click="act(logout)">
            <LogOut /><span>{{ state.owner }}</span>
          </button>
        </div>
      </aside>
      <article>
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
            <button class="mobile" title="退出" @click="act(logout)">
              <LogOut />
            </button>
          </div>
        </header>
        <div class="banner" v-if="page === 1">
          <Cloud />
          <div>
            <b>服务器自动回复</b>
            <p>
              优先级数字越小越先执行。每封来信只匹配一条规则，同一邮箱对同一发件人
              24 小时内最多回复一次。
            </p>
          </div>
        </div>
        <div class="toolbar">
          <select
            v-if="page !== 3"
            v-model="select"
            @change="page === 0 && select && enter(select)"
          >
            <option :value="0">全部邮箱</option>
            <option v-for="a in accounts" :value="a.id">{{ a.email }}</option>
          </select>
          <div class="search">
            <Search /><input placeholder="搜索当前列表" v-model="filter" />
          </div>
          <button
            v-if="page === 0"
            :disabled="busy"
            @click="
              act(async () => {
                for (const a of accounts)
                  if (!select || a.id === select) await api(a.id + '/sync', {});
                notice('已请求同步，列表会自动刷新');
              })
            "
          >
            <RefreshCw />同步
          </button>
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
                <p>
                  {{ box(r.aid)?.email }} · 来自 {{ r.target }}
                  {{ r.keyword ? " · 主题含「" + r.keyword + "」" : "" }}
                </p>
                <small>{{ r.body.slice(0, 80) }}</small>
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
                  @click="
                    confirm('删除这条规则？') &&
                    act(() => save(r.aid + '/remove/' + r.id, {}, '已删除'))
                  "
                >
                  <Trash2 />
                </button></div
            ></template>
            <template v-else-if="page === 0"
              ><button class="letter" @click="act(() => read(r))">
                <div class="grow">
                  <b>{{ r.subject || "无主题" }}</b>
                  <p>{{ r.sender }} → {{ box(r.aid)?.email }}</p>
                </div>
                <small>{{ local(r.received) }}</small><ChevronRight /></button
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
                <button class="openbox" @click="enter(r.id)">
                  {{ r.email }} <ChevronRight />
                </button>
                <p>
                  {{ names[r.kind] }} · {{ r.status }} · {{ local(r.checked) }}
                </p>
              </div>
              <button @click="act(() => save(r.id + '/sync', {}, '等待同步'))">
                <RefreshCw />同步
              </button>
              <button
                v-if="r.kind !== 'corp'"
                @click="
                  confirm(
                    '解除绑定会删除平台内此邮箱的规则、索引和回复记录，原邮箱不受影响。确认解绑？',
                  ) && act(() => save(r.id + '/disconnect', {}, '已解绑'))
                "
              >
                解绑
              </button></template
            >
          </div>
        </section>
        <p class="hint">
          {{
            [
              "最多显示最近 150 封，打开邮件不会标记已读。",
              "每个邮箱每天最多自动回复 50 封。请先停用其他平台上的重复规则。",
              "保留最近 30 天，最多显示 150 条。已提交表示发信服务已接受请求。",
              "正常情况下约每分钟同步一次。更换密码后请重新登录，授权码变更时重新添加对应邮箱。",
            ][page]
          }}
        </p>
      </article>
    </template>
    <div v-if="modal" class="overlay">
      <form class="dialog" @submit.prevent="act(submit)">
        <header>
          <h2>{{ modal }}</h2>
          <button type="button" title="关闭" :disabled="busy" @click="close">
            <X />
          </button>
        </header>
        <template v-if="modal === '添加邮箱'"
          ><label
            >邮箱服务<select
              v-model="f.provider"
              @change="
                f.password = '';
                f.email = '';
              "
            >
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
              >客户端授权码<input
                v-model="f.password"
                type="password"
                required
                autocomplete="new-password"
            /></label>
            <p>
              在原邮箱设置中启用
              IMAP/SMTP，生成授权码。连接后平台会加密保存授权码并在后台同步。
            </p></template
          >
          <p v-else>
            {{
              state.ms
                ? "将前往微软登录，授权读取和发送邮件。支持 Outlook.com、Hotmail 个人邮箱。"
                : "微软应用尚未配置。配置完成后，可使用个人 Outlook.com 或 Hotmail 登录。"
            }}
          </p></template
        >
        <template v-else-if="modal === '查看邮件'"
          ><h3>{{ f.subject }}</h3>
          <small>{{ f.sender }} · {{ local(f.received) }}</small>
          <pre>{{ f.body }}</pre>
          <button
            type="button"
            class="primary"
            @click="
              open('写邮件', {
                aid: f.aid,
                to: f.sender,
                subject: 'Re: ' + f.subject,
              })
            "
          >
            回复
          </button></template
        >
        <template v-else>
          <label
            >使用邮箱<select v-model="f.aid" :disabled="!!f.id || !!current">
              <option v-for="a in accounts" :value="a.id">{{ a.email }}</option>
            </select></label
          >
          <template v-if="modal.includes('规则')">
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
            <label
              >固定回复正文<textarea
                v-model.trim="f.body"
                maxlength="5000"
                required
                rows="5"
              ></textarea>
            </label>
            <div class="pair">
              <label
                >开始时间（可选）<input
                  type="datetime-local"
                  v-model="f.from" /></label
              ><label
                >结束时间（可选）<input type="datetime-local" v-model="f.until"
              /></label>
            </div>
            <label class="inline"
              ><input
                type="checkbox"
                v-model="f.enabled"
              />启用规则，仅处理保存后的新来信</label
            ></template
          >
          <template v-else
            ><label
              >{{ modal === "写邮件" ? "收件人" : "模拟发件人"
              }}<input type="email" required v-model.trim="f.to" /></label
            ><label>主题<input v-model="f.subject" maxlength="300" /></label>
            <label v-if="modal === '写邮件'"
              >正文<textarea required v-model="f.body" rows="9"></textarea>
            </label>
            <p v-else>仅检查启用中的规则和优先级，不发信，不计入去重与限额。</p>
            <pre v-if="result">{{ result }}</pre>
          </template></template
        >
        <button
          v-if="modal !== '查看邮件'"
          class="primary big"
          :disabled="busy || (f.provider === 'outlook' && !state.ms)"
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
                    : "保存规则"
          }}
        </button>
      </form>
    </div>
  </div>
</template>
