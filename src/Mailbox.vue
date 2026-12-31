<script setup lang="ts">
import { safeMail } from "./rich";
import Attachments from "./Attachments.vue";
import { previewType, rasterType } from "./preview.mjs";
import { messageParts } from "./links.mjs";
import { mergePages } from "./merge.mjs";
import { nextTick, ref, computed, onMounted, onUnmounted, watch } from "vue";
import {
  Inbox,
  Send,
  FilePenLine,
  Flame,
  Trash2,
  Folder,
  SquarePen,
  Mail,
  Search,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
  Reply,
  Forward,
  Info,
  ArrowLeft,
  Plus,
  Filter,
  Menu,
  MailOpen,
  MailSearch,
  Copy,
  Check,
  ArrowDownWideNarrow,
} from "lucide-vue-next";
const props = defineProps([
  "account",
  "accounts",
  "api",
  "initial",
  "counts",
  "markRead",
]);
const emit = defineEmits(["switch", "write", "add", "refresh", "reconnect"]);
const folders = [
  ["inbox", "收件箱", Inbox],
  ["drafts", "草稿箱", FilePenLine],
  ["sentitems", "已发送邮件", Send],
  ["junkemail", "垃圾邮件", Flame],
  ["deleteditems", "已删除邮件", Trash2],
  ["templates", "Templates", Folder],
];
const folder = ref(props.initial || "inbox"),
  num = ref(0),
  query = ref(""),
  items = ref<any[]>([]),
  more = ref(false),
  picked = ref<any>(),
  markup = ref(""),
  showRich = ref(true),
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
const parts = computed(() =>
  messageParts(body.value || "（无可显示的纯文本正文）"),
);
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
const seenError = ref("");
const needAuth = ref(false);
const marking = ref(false);
const confirmed = new Set<string>();
async function syncSeen(m) {
  const path = folder.value;
  const id = preview;
  seenError.value = "";
  needAuth.value = false;
  marking.value = true;
  try {
    await props.markRead(m, path);
    if (path !== folder.value) return;
    confirmed.add(m.uid);
    m.unread = false;
    const current = items.value.find((x) => x.uid === m.uid);
    if (current) current.unread = false;
  } catch (e) {
    if (id === preview) {
      seenError.value = e.message || "同步已读失败";
      needAuth.value = e.status === 409;
    }
  } finally {
    if (id === preview) marking.value = false;
  }
}
const attachments = ref([]);
const fileWarning = ref("");
const downloading = ref(false);
const viewer = ref<HTMLDialogElement>();
const canvas = ref<HTMLCanvasElement>();
const viewedName = ref("");
const viewedText = ref<string | null>(null);
function clearViewer() {
  viewedName.value = "";
  viewedText.value = null;
  if (canvas.value) canvas.value.width = 0;
}
async function download(file, viewing = false) {
  const id = preview;
  downloading.value = true;
  try {
    const blob = await props.api(picked.value.aid + "/folder", {
      folder: folder.value,
      key: picked.value.id,
      attachment: file.id,
    });
    if (id !== preview) return;
    if (viewing) {
      const kind = previewType(file.name, blob.size);
      if (kind === "text") {
        const text = await blob.text();
        if (id !== preview) return;
        viewedText.value = text;
      } else if (kind === "image") {
        const type = rasterType(new Uint8Array(await blob.slice(0, 12).arrayBuffer()));
        const image = await createImageBitmap(blob.slice(0, blob.size, type));
        try {
          if (id !== preview || !canvas.value) return;
          const scale = Math.min(1, 1920 / Math.max(image.width, image.height));
          const el = canvas.value;
          el.width = Math.max(1, Math.round(image.width * scale));
          el.height = Math.max(1, Math.round(image.height * scale));
          el.getContext("2d")!.drawImage(image, 0, 0, el.width, el.height);
          viewedText.value = null;
        } finally { image.close(); }
      } else throw Error();
      viewedName.value = file.name;
      viewer.value?.showModal();
      return;
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = file.name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch {
    if (id === preview)
      fileWarning.value = viewing ? "无法预览，请下载后查看" : "附件下载失败，请重试或到原邮箱下载";
  } finally {
    downloading.value = false;
  }
}
function clear() {
  viewer.value?.close();
  clearViewer();
  attachments.value = [];
  fileWarning.value = "";
  seenError.value = "";
  marking.value = needAuth.value = false;
  preview++;
  picked.value = null;
  markup.value = "";
  showRich.value = true;
  body.value = "";
  details.value = false;
  problem.value = "";
  reading.value = false;
  copied.value = false;
}
const label = (m) =>
  outgoing.value ? m.to || "未填收件人" : m.name || m.sender || "未知发件人";
const color = (m) =>
  ["#9177ee", "#369bbb", "#bb396e", "#427add", "#288c7c", "#c57420"][
    label(m).charCodeAt(0) % 6
  ];
const combined = computed(() => !props.account);
const expanded = ref(true);
const quick = [
  ["inbox", "所有收件箱", Inbox],
  ["drafts", "所有草稿箱", FilePenLine],
  ["sentitems", "所有已发送", Send],
];
function shortcut(key) {
  if (props.account) emit("switch", 0, key);
  else go(key);
}
const failures = ref("");
async function show(m, focus = true) {
  clear();
  const id = preview;
  picked.value = m;
  reading.value = true;
  if (focus) pane.value = "read";
  try {
    const data = await props.api(m.aid + "/folder", {
      folder: folder.value,
      key: m.id,
      detail: true,
    });
    if (id === preview) {
      const text = typeof data === "string" ? data : data.body;
      attachments.value = data.files || [];
      fileWarning.value = data.warning || "";
      markup.value = safeMail(data.html);
      body.value = text;
      m.snippet = text.slice(0, 120);
      if (focus && m.unread) syncSeen(m);
    }
  } catch (e) {
    if (id === preview) problem.value = e.message;
  } finally {
    if (id === preview) reading.value = false;
  }
}
const streams = new Map();
const nextBoxes = ref<number[]>([]);
const listEl = ref<HTMLElement>();
const appending = ref(false);
const infinite = computed(() => combined.value && folder.value === "inbox");
const total = computed(() =>
  props.accounts.every((a) => props.counts[a.id] != null)
    ? props.accounts.reduce((sum, a) => sum + props.counts[a.id], 0)
    : null,
);
function nearEnd() {
  const el = listEl.value;
  if (
    el &&
    el.clientHeight &&
    el.scrollHeight - el.scrollTop - el.clientHeight < 240 &&
    infinite.value &&
    nextBoxes.value.length &&
    !appending.value &&
    !loading.value &&
    !failures.value &&
    !error.value
  )
    fetchList(false, true);
}
async function fetchList(quiet = false, append = false) {
  const id = ++sequence;
  appending.value = append;
  loading.value = !quiet && !append;
  error.value = "";
  const previouslySeen = new Set(confirmed);
  const failed = [];
  const path = folder.value;
  const boxes = props.account ? [props.account] : props.accounts;
  const active = new Set(boxes.map((a) => a.id));
  for (const key of streams.keys()) if (!active.has(key)) streams.delete(key);
  try {
    for (const a of boxes) {
      if (id !== sequence) return;
      if (append && !nextBoxes.value.includes(a.id)) continue;
      const old = streams.get(a.id);
      const page = append ? old.page + 1 : num.value;
      try {
        const data = await props.api(a.id + "/folder", { folder: path, page });
        if (id !== sequence) return;
        const rows = new Map<string, any>();
        for (const m of data.items) {
          const uid = a.id + ":" + m.id;
          if (previouslySeen.has(uid)) confirmed.delete(uid);
          else if (confirmed.has(uid)) m.unread = false;
          rows.set(m.id, {
            ...m,
            aid: a.id,
            mailbox: a.email,
            uid: a.id + ":" + m.id,
          });
        }
        // Keep older pages during background refresh, even when new mail shifts offsets.
        if (infinite.value && old && (append || (quiet && old.page > 0))) {
          for (const [key, row] of old.rows)
            if (!rows.has(key)) rows.set(key, row);
        }
        if (quiet && old?.page > 0 && infinite.value)
          streams.set(a.id, { ...old, rows });
        else
          streams.set(a.id, {
            rows,
            page,
            more: infinite.value && data.more,
            edge: data.items.at(-1)?.received ?? Infinity,
          });
        if (!combined.value) more.value = data.more;
      } catch (e) {
        if (!combined.value) throw e;
        failed.push(a.email);
      }
    }
    if (id !== sequence) return;
    failures.value = failed.length ? "未能读取 " + failed.join("、") : "";
    const merged = mergePages(streams);
    items.value = merged.items;
    nextBoxes.value = merged.next;
    if (picked.value && !visible.value.some((m) => m.uid === picked.value.uid))
      clear();
    if (!picked.value && visible.value.length && window.innerWidth > 940)
      show(visible.value[0], false);
  } catch (e) {
    if (id === sequence) error.value = e.message;
  } finally {
    if (id === sequence) {
      appending.value = loading.value = false;
      if (!query.value && !unread.value && !reverse.value) nextTick(nearEnd);
    }
  }
}
function refresh() {
  emit("refresh");
  fetchList(true);
}
function go(f, n = 0) {
  confirmed.clear();
  streams.clear();
  nextBoxes.value = [];
  failures.value = "";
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
  if (!visible.value.some((m) => m.uid === picked.value?.uid)) clear();
});
function write(forward = false) {
  const m = picked.value;
  emit("write", {
    aid: m.aid,
    locked: true,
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
    quote:
      "----- 原始邮件 -----\n" +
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
      !appending.value &&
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
    <div class="folders">
      <button class="compact" @click="pane = 'list'">
        <ArrowLeft />返回邮件列表
      </button>
      <div class="bar tools">
        <button title="写邮件" @click="emit('write', {})"><SquarePen /></button
        ><button title="刷新" :disabled="loading || appending" @click="refresh">
          <RefreshCw :class="{ spin: loading }" />
        </button>
      </div>
      <div class="find">
        <Search /><input
          type="search"
          placeholder="搜索当前列表邮件"
          aria-label="搜索邮件"
          v-model="query"
          @keydown.enter="pane = 'list'"
        />
      </div>
      <div class="tree">
        <small>快捷文件夹</small>
        <button
          v-for="f in quick"
          :key="f[0]"
          :class="{ sel: combined && folder === f[0] }"
          @click="shortcut(f[0])"
        >
          <component :is="f[2]" />{{ f[1]
          }}<b class="badge" v-if="f[0] === 'inbox' && total != null"
            >({{ total }})</b
          >
        </button>
        <small
          >邮箱<button title="添加邮箱" @click="emit('add')"><Plus /></button
        ></small>
        <template v-for="a in accounts" :key="a.id">
          <button
            class="address"
            :class="{ chosen: a.id === account?.id }"
            :title="a.email"
            @click="
              a.id === account?.id
                ? (expanded = !expanded)
                : emit('switch', a.id)
            "
          >
            <ChevronRight
              :class="{ down: a.id === account?.id && expanded }"
            /><em :class="a.kind">{{
              { imap: "邮", corp: "企", company: "企", outlook: "O", qq: "Q", "163": "163" }[a.kind]
            }}</em
            ><span>{{ a.email }}</span
            ><b class="badge" title="收件箱未读">{{
              counts[a.id] == null
                ? counts[a.id] === null
                  ? "—"
                  : "…"
                : "(" + counts[a.id] + ")"
            }}</b>
          </button>
          <div v-if="a.id === account?.id && expanded" class="branch">
            <button
              v-for="f in folders.filter(
                (v) => v[0] !== 'templates' || a.kind === 'corp',
              )"
              :key="f[0]"
              :class="{ sel: folder === f[0] }"
              @click="go(f[0])"
            >
              <component :is="f[2]" />{{ f[1] }}
            </button>
          </div>
        </template>
      </div>
      <div class="sync" v-if="account">
        <i :class="{ good: account.status === '正常' }" />{{ account.status }} ·
        {{ stamp(account.checked) }}
      </div>
      <div v-else class="sync">
        {{
          infinite
            ? "合并查看 · 向下滚动加载更多"
            : "合并查看 · 每个邮箱最近 30 封"
        }}
      </div>
    </div>
    <div class="letters">
      <div class="bar">
        <button class="compact" @click="pane = 'folders'">
          <Menu />文件夹
        </button>
        <button
          title="仅显示当前列表未读"
          :aria-pressed="unread"
          :class="{ lit: unread }"
          @click="unread = !unread"
        >
          <Filter />
        </button>
        <strong class="listTitle"
          >{{ combined ? quick.find((q) => q[0] === folder)?.[1] : title
          }}{{ unread ? " · 未读" : "" }}</strong
        >
        <button
          :title="reverse ? '最早在前' : '最新在前'"
          :class="{ lit: reverse }"
          @click="reverse = !reverse"
        >
          <ArrowDownWideNarrow />
        </button>
        <button class="compact" @click="emit('write', {})">
          <SquarePen />写信
        </button>
      </div>
      <div class="warn" v-if="failures">
        {{ failures }}<button @click="refresh">重试</button>
      </div>
      <div class="scroll" ref="listEl" @scroll="nearEnd" :key="folder + num">
        <div v-if="error" class="note">
          {{ error }}<button @click="fetchList()">重试</button>
        </div>
        <div v-else-if="!visible.length" class="note">
          <MailSearch />{{
            loading
              ? "正在读取邮件…"
              : query || unread
                ? "当前列表没有匹配邮件"
                : "此文件夹暂无邮件"
          }}
        </div>
        <button
          v-for="m in visible"
          :key="m.uid"
          class="line"
          :class="{ sel: picked?.uid === m.uid, fresh: m.unread }"
          @click="show(m)"
        >
          <div class="initial" :style="{ backgroundColor: color(m) }">
            {{ label(m).slice(0, 1).toUpperCase() }}
          </div>
          <div class="summary">
            <strong>{{ label(m) }}</strong><b>{{
              m.subject || "（无主题）"
            }}</b>
            <div>
              <span>{{
                combined ? m.mailbox : m.snippet || m.sender || m.mailbox
              }}</span><time>{{ stamp(m.received) }}</time>
            </div>
          </div>
        </button>
      </div>
      <div class="pager" v-if="infinite">
        <span aria-live="polite">已显示 {{ visible.length }} 封</span>
        <button
          v-if="nextBoxes.length"
          :disabled="appending || loading"
          @click="fetchList(false, true)"
        >
          {{ appending ? "加载中…" : "加载更多" }}
        </button>
        <span v-else-if="!loading && !failures && items.length"
          >已全部加载</span
        >
      </div>
      <div class="pager" v-else-if="!combined">
        <span>第 {{ num + 1 }} 页 · 当前列表 {{ visible.length }} 封</span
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
      <div class="scroll paper" v-if="picked" :key="picked.uid">
        <div class="headline">
          <h2>{{ picked.subject || "（无主题）" }}</h2>
          <span>{{ picked.mailbox }}</span>
        </div>
        <div class="sheet">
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
            }}<br />邮箱　{{ picked.mailbox }} / {{ title }}
          </div>
          <div class="warn" v-if="seenError">
            {{ seenError }}
            <button v-if="needAuth" @click="emit('reconnect', picked.aid)">
              重新授权 Outlook
            </button>
            <button v-else @click="syncSeen(picked)">重试</button>
          </div>
          <small v-if="marking" role="status">正在同步已读状态…</small>
          <Attachments
            mode="receive"
            :files="attachments"
            :disabled="downloading"
            @download="download"
            @preview="download($event, true)"
          />
          <dialog ref="viewer" class="viewer" @close="clearViewer" aria-label="附件预览">
            <header><strong>{{ viewedName }}</strong><button type="button" @click="viewer?.close()">关闭</button></header>
            <pre v-if="viewedText !== null">{{ viewedText }}</pre>
            <canvas v-show="viewedText === null" ref="canvas"></canvas>
          </dialog>
          <div v-if="fileWarning" class="warn">{{ fileWarning }}</div>
          <p v-if="reading">正在读取正文…</p>
          <p v-else-if="problem">
            {{ problem }}<button @click="show(picked)">重试</button>
          </p>
          <template v-else>
          <button v-if="markup" @click="showRich=!showRich">{{showRich ? "查看纯文本" : "查看富文本"}}</button>
          <div v-if="markup && showRich" class="formatted" v-html="markup"></div>
          <pre v-else
          ><template v-for="(part,index) in parts" :key="index"><a v-if="part.href" class="bodyLink" :href="part.href" :title="part.href" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">{{part.text}}<bdi v-if="part.named">{{part.host}}</bdi></a><template v-else>{{part.text}}</template></template></pre></template>
        </div>
      </div>
      <div v-else class="note"><MailOpen />选择一封邮件阅读</div>
    </div>
  </div>
</template>
<style scoped>
.viewer { width: min(90vw, 900px); max-height: 85vh; padding: 0 20px 20px; border: none; border-radius: 14px; }
.viewer::backdrop { background: #091d3a80; }
.viewer header { position: sticky; top: 0; background: Canvas; padding: 12px 0; overflow-wrap: anywhere; }
.viewer canvas { display: block; max-width: 100%; margin: auto; }
.viewer button { flex: none; }

.desk {
  --border: 1px solid #d9e0e4;
  --blue: #2156e6;
  display: grid;
  grid-template-columns:
    clamp(200px, 16vw, 310px) clamp(286px, 26vw, 510px)
    minmax(0, 1fr);
  flex: 1;
  min-width: 0;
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
.bar button {
  flex-direction: column;
  gap: 4px;
  min-height: 60px;
  font-size: 12px;
  flex: none;
}
.bar svg {
  width: 20px;
  height: 20px;
  stroke-width: 2.2;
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
.bodyLink {
  color: #145ec5;
  text-decoration: underline;
  text-underline-offset: 3px;
  text-decoration-color: #98bcec;
  overflow-wrap: anywhere;
  unicode-bidi: isolate;
}
.bodyLink:hover,
.bodyLink:focus-visible {
  color: #003e97;
  text-decoration-color: currentColor;
}
.bodyLink bdi {
  margin: 0 0.4em;
  font-size: 0.8em;
  color: #526881;
  background: #eff4fa;
  border-radius: 4px;
  padding: 2px 5px;
  direction: ltr;
  display: inline-block;
  max-width: 100%;
  vertical-align: baseline;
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
@media (max-width: 1130px) {
  .desk {
    grid-template-columns: 172px 239px minmax(0, 1fr);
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
    height: calc(100dvh - 64px - env(safe-area-inset-bottom));
  }
}
@media (max-width: 940px) {
  .desk {
    grid-template-columns: minmax(0, 1fr);
  }
  .desk .compact {
    display: flex;
  }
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
<style scoped>

.desk {
  --border: 1px solid #e0e3e8;
  --blue: #2478ed;
  color: #30363e;
}
.folders,
.reader,
.reader .bar,
.tools {
  background: #f5f6f8;
}
.tree {
  overflow: auto;
  flex: 1;
  min-height: 0;
}
.tree small {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 17px 18px 6px;
  color: #838b94;
  height: 24px;
}
.tree small button {
  padding: 0;
  color: #6f7b87;
}
.tree > button,
.branch button {
  padding: 8px 18px;
  justify-content: flex-start;
  width: 100%;
  gap: 8px;
  font-size: 13px;
}
.tree .badge {
  margin-left: auto;
  color: #2879ef;
  flex: none;
}
.tree .address {
  padding-left: 10px;
  gap: 6px;
}
.address span,
.summary strong,
.summary b,
.summary span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.address svg {
  width: 14px;
}
.down {
  transform: rotate(90deg);
}
.address em {
  font: 700 11px/18px Arial;
  border-radius: 5px;
  text-align: center;
  color: white;
  background: #5286ed;
  min-width: 18px;
}
.address .qq {
  background: #10a59d;
}
.address .outlook {
  background: #0677cd;
}
.address [class="163"] {
  background: #ee5454;
  min-width: 24px;
}
.tree .chosen {
  background: #e4e7eb;
  font-weight: 600;
}
.branch button {
  padding-left: 36px;
}
.tree .sel {
  color: #1269df;
  background: #e5efff;
}
.tree svg {
  width: 16px;
  stroke-width: 1.7;
}
.bar {
  height: 55px;
  justify-content: flex-start;
  border: 0;
  padding: 0 14px;
  gap: 10px;
}
.bar button {
  min-width: 32px;
  height: 32px;
  background: white;
  flex-direction: row;
  gap: 5px;
  border-radius: 18px;
  padding: 0 10px;
  color: #455265;
}
.bar svg {
  width: 17px;
  height: 17px;
  stroke-width: 1.7;
}
.tools button,
.letters .bar button:not(.compact) {
  padding: 0;
}
.letters .bar {
  background: white;
  padding: 0 12px;
  gap: 4px;
}
.listTitle {
  font-size: 13px;
  margin-right: auto;
}
.find {
  height: 32px;
  margin: 8px 14px 10px;
  background: white;
  border: var(--border);
  border-radius: 18px;
}
.find input {
  font-size: 13px;
}
.find svg {
  width: 15px;
}
.letters .line {
  display: flex;
  gap: 11px;
  padding: 14px 14px;
  justify-content: flex-start;
  width: 100%;
  text-align: left;
  align-items: flex-start;
}
.initial,
.avatar {
  width: 33px;
  height: 33px;
  display: grid;
  place-items: center;
  font-size: 16px;
  flex: none;
  border-radius: 50%;
  color: white;
  background: #94a0af;
}
.summary {
  flex: 1;
  min-width: 0;
}
.summary strong,
.summary b {
  display: block;
  font-weight: 500;
}
.summary strong {
  font-size: 16px;
  margin-bottom: 4px;
}
.summary b {
  font-size: 13px;
}
.summary div {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  color: #858c94;
  font-size: 12px;
  line-height: 1.65;
}
.summary time {
  flex: none;
}
.fresh strong,
.fresh b {
  font-weight: 700;
}
.fresh strong:before {
  content: "";
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #2478ed;
  margin-right: 6px;
  vertical-align: 2px;
}
.letters button.line.sel,
.letters button.line.sel:hover {
  background: #2379ee;
  color: #fff;
}
.sel .summary div {
  color: #d2e6ff;
}
.sel .summary strong:before {
  background: white;
}
.headline {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin: 3px 5px 14px;
  flex-wrap: wrap;
}
.headline span {
  font-size: 12px;
  color: #7c848e;
}
.headline h2 {
  letter-spacing: 0;
  font-size: 19px;
}
.paper {
  padding: 14px 18px;
}
.sheet {
  border: var(--border);
  border-radius: 6px;
  background: white;
  padding: 0 16px 18px;
  min-height: 165px;
}
.meta {
  border-bottom: 1px dashed #dee3ea;
  padding: 14px 0;
  margin: 0 0 16px;
  line-height: 1.6;
}
.paper pre {
  margin: 0;
  font-size: 15px;
}
.warn {
  font-size: 12px;
  color: #914700;
  padding: 8px 12px;
  overflow-wrap: anywhere;
  background: #fff6e6;
}
@media (min-width: 941px) {
  .desk {
    grid-template-columns:
      clamp(210px, 16vw, 306px) clamp(284px, 24vw, 465px)
      minmax(0, 1fr);
  }
}
@media (max-width: 940px) {
  .bar {
    gap: 5px;
    padding: 0 6px;
  }
  .bar button {
    font-size: 11px;
    padding: 0 7px;
  }
  .reader .bar {
    justify-content: space-evenly;
  }
  .paper {
    padding: 10px;
  }
  .tools {
    justify-content: center;
  }
  .find {
    margin: 6px 12px;
  }
  .listTitle {
    font-size: 12px;
  }
  .folders > .compact {
    align-self: flex-start;
  }
}
@media (max-width: 400px) {
  .reader .bar button {
    flex-direction: column;
    background: none;
    gap: 2px;
    padding: 0 3px;
    min-width: 38px;
  }
}
</style>
<style scoped>
@media (min-width:941px) and (max-width:1160px) {
  :global(.dock.expanded + .desk) {
    grid-template-columns: 182px 242px minmax(0,1fr);
  }
  .reader .bar {flex-wrap:wrap;height:auto;min-height:54px;gap:4px;padding:6px;}
}
</style>
