<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from "vue";
import {
  Inbox,
  Send,
  FilePenLine,
  Flame,
  Trash2,
  Folder,
  SquarePen,
  Mail,
  Workflow,
  History,
  Settings,
  LogOut,
  Search,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
  Reply,
  Forward,
  Info,
  ArrowLeft,
  ChevronDown,
  Menu,
  MailOpen,
  MailSearch,
  Copy,
  Check,
  ArrowDownWideNarrow,
} from "lucide-vue-next";
const props = defineProps(["account", "accounts", "api"]);
const emit = defineEmits(["switch", "leave", "write", "logout"]);
const folders = [
  ["inbox", "收件箱", Inbox],
  ["drafts", "草稿箱", FilePenLine],
  ["sentitems", "已发送邮件", Send],
  ["junkemail", "垃圾邮件", Flame],
  ["deleteditems", "已删除邮件", Trash2],
  ["templates", "Templates", Folder],
];
const folder = ref("inbox"),
  num = ref(0),
  query = ref(""),
  items = ref<any[]>([]),
  more = ref(false),
  picked = ref<any>(),
  body = ref(""),
  error = ref(""),
  problem = ref(""),
  loading = ref(false),
  reading = ref(false),
  details = ref(false),
  pane = ref("list"),
  unread = ref(false),
  reverse = ref(false),
  copied = ref(false);
const outgoing = computed(() => ["sentitems", "drafts"].includes(folder.value));
const title = computed(() => folders.find((x) => x[0] === folder.value)?.[1]);
const visible = computed(() => {
  const list = items.value.filter(
    (m) =>
      (!unread.value || m.unread) &&
      [m.name, m.sender, m.to, m.subject]
        .join(" ")
        .toLowerCase()
        .includes(query.value.trim().toLowerCase()),
  );
  return reverse.value ? list.reverse() : list;
});
const stamp = (ts, full = false) => {
  if (!ts) return "";
  const d = new Date(ts * 1000),
    clock = d.toLocaleTimeString("zh-CN", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  return (
    (full
      ? d.toLocaleDateString("zh-CN") + " "
      : d.toDateString() === new Date().toDateString()
        ? "今天 "
        : d.getMonth() + 1 + "/" + d.getDate() + " ") + clock
  );
};
let sequence = 0,
  preview = 0,
  timer;
function clear() {
  preview++;
  picked.value = null;
  body.value = "";
  details.value = false;
  problem.value = "";
  reading.value = false;
  copied.value = false;
}
const request = (data) =>
  props.api(props.account.id + "/folder", { folder: folder.value, ...data });
async function show(m, focus = true) {
  clear();
  const id = preview;
  picked.value = m;
  reading.value = true;
  if (focus) pane.value = "read";
  try {
    const text = await request({ key: m.id });
    if (id === preview) body.value = text;
  } catch (e) {
    if (id === preview) problem.value = e.message;
  } finally {
    if (id === preview) reading.value = false;
  }
}
async function fetchList(quiet = false) {
  const id = ++sequence;
  if (!quiet) loading.value = true;
  error.value = "";
  try {
    const data = await request({ page: num.value });
    if (id !== sequence) return;
    items.value = data.items;
    more.value = data.more;
    if (picked.value && !visible.value.some((x) => x.id === picked.value.id))
      clear();
    if (!picked.value && visible.value.length && window.innerWidth > 800)
      show(visible.value[0], false);
  } catch (e) {
    if (id === sequence) error.value = e.message;
  } finally {
    if (id === sequence) loading.value = false;
  }
}
function go(f, n = 0) {
  folder.value = f;
  num.value = n;
  items.value = [];
  more.value = false;
  query.value = "";
  unread.value = false;
  reverse.value = false;
  pane.value = "list";
  clear();
  fetchList();
}
watch([query, unread], () => {
  if (!visible.value.some((m) => m.id === picked.value?.id)) clear();
});
function write(forward = false) {
  const m = picked.value;
  emit("write", {
    to: forward ? "" : m.sender,
    subject: (
      (forward ? "Fwd: " : "Re: ") +
      m.subject.replace(
        forward
          ? /^(?:(?:fw|fwd|转发)[:：]\s*)+/i
          : /^(?:(?:re|回复)[:：]\s*)+/i,
        "",
      )
    ).slice(0, 300),
    body:
      "\n\n----- 原始邮件 -----\n" +
      m.sender +
      " · " +
      stamp(m.received, true) +
      "\n" +
      body.value,
  });
}
async function copy() {
  try {
    await navigator.clipboard.writeText(body.value);
    copied.value = true;
    setTimeout(() => (copied.value = false), 1800);
  } catch {
    details.value = true;
  }
}
onMounted(() => {
  fetchList();
  timer = setInterval(() => {
    if (
      !document.hidden &&
      !loading.value &&
      !num.value &&
      folder.value === "inbox"
    )
      fetchList(true);
  }, 60000);
});
onUnmounted(() => {
  clearInterval(timer);
  sequence++;
  preview++;
});
</script>
<template>
  <div class="desk" :data-pane="pane">
    <div class="rail">
      <button title="返回 MailFlow" @click="emit('leave', 3)">
        <img src="/icon192.png" alt="MailFlow" />
      </button>
      <button class="new" @click="emit('write', {})">
        <SquarePen />写邮件
      </button>
      <button class="active" @click="pane = 'folders'"><Mail />邮件</button>
      <button @click="emit('leave', 1)"><Workflow />自动回复</button>
      <button @click="emit('leave', 2)"><History />回复记录</button>
      <button @click="emit('leave', 3)"><Settings />我的邮箱</button>
      <button class="logout" @click="emit('logout')"><LogOut />退出</button>
    </div>
    <div class="folders">
      <div class="bar account">
        <select
          aria-label="切换邮箱"
          :value="account.id"
          @change="emit('switch', Number($event.target.value))"
        >
          <option v-for="a in accounts" :value="a.id">
            {{ a.email }}
          </option></select
        ><ChevronDown />
      </div>
      <button
        v-for="f in folders.filter(
          (v) => v[0] !== 'templates' || account.kind === 'corp',
        )"
        :key="f[0]"
        :class="{ sel: folder === f[0] }"
        @click="go(f[0])"
      >
        <component :is="f[2]" />{{ f[1] }}
      </button>
      <div class="sync">
        <i :class="{ good: account.status === '正常' }"></i
        >{{ account.status === "正常" ? "同步正常" : account.status }} ·
        {{ stamp(account.checked) }}
      </div>
    </div>
    <div class="letters">
      <div class="bar">
        <button class="compact" @click="pane = 'folders'"><Menu />文件夹</button
        ><strong class="compact">{{ title }}</strong>
        <button :class="{ lit: unread }" @click="unread = !unread">
          <Mail />{{ unread ? "显示全部" : "仅未读" }}
        </button>
        <button @click="reverse = !reverse">
          <ArrowDownWideNarrow />{{ reverse ? "最早在前" : "最新在前" }}
        </button>
        <button :disabled="loading" @click="fetchList()">
          <RefreshCw :class="{ spin: loading }" />刷新
        </button>
        <button class="compact" @click="emit('write', {})">
          <SquarePen />写信
        </button>
      </div>
      <div class="find">
        <Search /><input
          v-model="query"
          type="search"
          placeholder="搜索本页主题或地址"
          aria-label="搜索本页邮件"
        />
      </div>
      <div class="scroll" :key="folder + num">
        <div v-if="error" class="note">
          {{ error }}<button @click="fetchList()">重试</button>
        </div>
        <div v-else-if="!visible.length" class="note">
          <MailSearch />{{
            loading
              ? "正在读取邮件…"
              : query || unread
                ? "本页没有匹配邮件"
                : "此文件夹暂无邮件"
          }}
        </div>
        <button
          v-for="m in visible"
          :key="m.id"
          class="line"
          :class="{ sel: picked?.id === m.id, fresh: m.unread }"
          @click="show(m)"
        >
          <span
            ><span>{{
              outgoing
                ? m.to || "未填收件人"
                : m.name || m.sender || "未知发件人"
            }}</span
            ><time>{{ stamp(m.received) }}</time></span
          >
          <b>{{ m.subject || "（无主题）" }}</b>
        </button>
      </div>
      <div class="pager">
        <span>第 {{ num + 1 }} 页 · 本页 {{ visible.length }} 封</span
        ><button
          title="上一页"
          :disabled="!num || loading"
          @click="go(folder, num - 1)"
        >
          <ChevronLeft /></button
        ><button
          title="下一页"
          :disabled="!more || loading"
          @click="go(folder, num + 1)"
        >
          <ChevronRight />
        </button>
      </div>
    </div>
    <div class="reader">
      <div class="bar">
        <button class="compact" @click="pane = 'list'">
          <ArrowLeft />返回
        </button>
        <button
          :disabled="!picked?.sender || reading || !!problem || outgoing"
          @click="write()"
        >
          <Reply />回复
        </button>
        <button
          :disabled="!picked || reading || !!problem"
          @click="write(true)"
        >
          <Forward />转发
        </button>
        <button :disabled="!picked" @click="details = !details">
          <Info />详情
        </button>
        <button :disabled="!body" @click="copy">
          <Check v-if="copied" /><Copy v-else />{{
            copied ? "已复制" : "复制正文"
          }}
        </button>
      </div>
      <div class="scroll paper" v-if="picked" :key="picked.id">
        <h2>{{ picked.subject || "（无主题）" }}</h2>
        <div class="meta">
          <div class="avatar">
            {{
              (picked.name || picked.sender || "?").slice(0, 1).toUpperCase()
            }}
          </div>
          <div>
            <b>{{ picked.name || picked.sender }}</b>
            <span v-if="picked.name">{{ picked.sender }}</span>
            <div>
              {{ stamp(picked.received, true) }} ·
              <button @click="details = !details">
                {{ details ? "收起详情" : "邮件详情" }}
              </button>
            </div>
          </div>
        </div>
        <div v-if="details" class="info">
          发件人　{{ picked.sender }}<br />收件人　{{ picked.to || "未提供"
          }}<br />邮箱　{{ account.email }} / {{ title }}
        </div>
        <p v-if="reading">正在读取正文…</p>
        <p v-else-if="problem">
          {{ problem }}<button @click="show(picked)">重试</button>
        </p>
        <pre v-else>{{ body || "（无可显示的纯文本正文）" }}</pre>
      </div>
      <div v-else class="note"><MailOpen />选择一封邮件阅读</div>
    </div>
  </div>
</template>
<style scoped>
.desk {
  --border: 1px solid #d9e0e4;
  --blue: #007eaf;
  display: grid;
  grid-template-columns:
    76px clamp(220px, 20vw, 340px) clamp(304px, 29vw, 510px)
    minmax(0, 1fr);
  height: 100dvh;
  overflow: hidden;
  background: white;
  color: #29383f;
  line-height: 1.45;
}
.desk > div {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  border-right: var(--border);
}
.desk button {
  background: none;
  border: none;
  border-radius: 0;
  color: inherit;
  padding: 9px;
  font-size: 14px;
}
.desk button:hover:not(:disabled),
.desk .lit {
  background: #f0f8fb;
  color: var(--blue);
}
.desk button:disabled {
  opacity: 0.38;
  cursor: default;
}
.rail {
  background: #2d3b41;
  color: white;
}
.rail img {
  width: 39px;
  border-radius: 10px;
}
.rail button,
.bar button {
  flex-direction: column;
  gap: 4px;
  min-height: 60px;
  font-size: 12px;
  flex: none;
}
.rail svg,
.bar svg {
  width: 20px;
  height: 20px;
  stroke-width: 2.2;
}
.rail .new {
  color: #4bc6ff;
}
.rail .active,
.rail button:hover:not(:disabled) {
  background: #42555e;
  color: white;
}
.rail .logout {
  margin-top: auto;
  color: #ffaca8;
}
.bar,
.pager,
.sync,
.find {
  display: flex;
  align-items: center;
  flex: none;
}
.bar {
  height: 60px;
  justify-content: center;
  gap: 6px;
  background: #f5f6f7;
  border-bottom: var(--border);
}
.bar button {
  min-width: 55px;
  min-height: 0;
  height: 100%;
  padding: 4px 8px;
}
.account {
  padding: 0 12px;
  position: relative;
}
.account select {
  background: none;
  appearance: none;
  border: 0;
  font-weight: 650;
  text-align: center;
  font-size: 14px;
  text-overflow: ellipsis;
  cursor: pointer;
  padding: 10px 22px 10px 0;
}
.account svg {
  position: absolute;
  right: 10px;
  pointer-events: none;
  width: 16px;
}
.folders > button {
  justify-content: flex-start;
  gap: 10px;
  padding: 10px 17px;
  border-bottom: 1px solid #edf0f2;
  font-size: 15px;
}
.desk .sel {
  background: #e9f8ff;
}
.sync,
.pager {
  margin-top: auto;
  min-height: 42px;
  padding: 0 12px;
  border-top: var(--border);
  font-size: 12px;
  color: #697980;
}
.sync i {
  width: 7px;
  height: 7px;
  background: #da9629;
  border-radius: 50%;
  margin-right: 7px;
}
.sync .good {
  background: #19a876;
}
.find {
  padding: 0 12px;
  height: 39px;
  background: #fafafa;
  color: #6b787e;
  border-bottom: var(--border);
}
.find input {
  padding: 6px 9px;
  background: none;
  border: none;
  outline: none;
}
.find:focus-within {
  box-shadow: inset 0 -2px #49b8ea;
}
.scroll {
  overflow: auto;
  flex: 1;
  min-height: 0;
}
.line {
  display: block;
  width: 100%;
  text-align: left;
  position: relative;
}
.letters .line {
  border-bottom: 1px solid #edf0f2;
  padding: 7px 14px 9px 24px;
}
.line.sel {
  box-shadow: inset 3px 0 #80d5ff;
}
.line > span {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  color: #69747a;
  font-size: 13px;
  margin-bottom: 6px;
}
.line time {
  flex: none;
  font-size: 12px;
}
.line span span,
.line b {
  display: block;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.line b {
  font-weight: 400;
}
.fresh b {
  font-weight: 650;
}
.fresh:before {
  content: "";
  position: absolute;
  left: 11px;
  bottom: 16px;
  background: #009eda;
  width: 5px;
  height: 5px;
  border-radius: 50%;
}
.pager span {
  margin-right: auto;
}
.paper {
  padding: 18px 23px;
  overflow-wrap: anywhere;
}
.paper h2 {
  font-size: 22px;
  letter-spacing: 0;
}
.meta {
  margin: 15px 0 23px;
  display: flex;
  gap: 12px;
  align-items: center;
  font-size: 13px;
  color: #607079;
  line-height: 1.8;
}
.meta b {
  margin-right: 7px;
  color: #22343e;
  font-size: 14px;
}
.meta button {
  color: var(--blue);
  padding: 0;
  display: inline;
  font-size: 13px;
}
.avatar {
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: #ecf1f4;
  color: #617884;
  width: 46px;
  height: 46px;
  flex: none;
  font-size: 20px;
}
.info {
  padding: 12px;
  background: #f5f8f9;
  margin-bottom: 15px;
  line-height: 1.9;
  font-size: 13px;
}
.paper pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-family: inherit;
  font-size: 15px;
  line-height: 1.75;
  max-height: none;
  background: none;
  padding: 0;
  color: #263439;
}
.note {
  display: flex;
  flex-direction: column;
  gap: 12px;
  align-items: center;
  justify-content: center;
  color: #708189;
  min-height: 220px;
  flex: 1;
}
.note svg {
  width: 36px;
  height: 36px;
  color: #b6c9d2;
}
.desk .compact {
  display: none;
}
.spin {
  animation: rotate 1s linear infinite;
}
@keyframes rotate {
  to {
    transform: rotate(360deg);
  }
}
@media (max-width: 1050px) {
  .desk {
    grid-template-columns: 68px 196px 273px minmax(0, 1fr);
  }
  .bar {
    gap: 0;
  }
  .paper {
    padding: 14px;
  }
  .account select {
    font-size: 12px;
  }
}
@media (max-width: 800px) {
  .desk {
    grid-template-columns: 72px minmax(0, 1fr);
  }
  .desk .compact {
    display: flex;
  }
  .desk:not([data-pane="folders"]) .rail,
  .desk:not([data-pane="folders"]) .folders,
  .desk:not([data-pane="list"]) .letters,
  .desk:not([data-pane="read"]) .reader {
    display: none;
  }
  .letters,
  .reader {
    grid-column: 1/-1;
  }
  .bar {
    justify-content: space-evenly;
  }
  .account select {
    font-size: 14px;
  }
  .rail,
  .folders {
    overflow: auto;
  }
  .bar button {
    font-size: 11px;
    min-width: 46px;
    padding: 3px;
  }
  .bar strong {
    font-size: 12px;
  }
  .letters .bar strong {
    max-width: 54px;
    overflow: hidden;
  }
  .letters .bar strong {
    white-space: nowrap;
  }
}
</style>
