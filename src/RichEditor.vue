<script setup lang="ts">
import { ref, onMounted } from "vue";
import {
  Bold,
  Italic,
  Underline,
  List,
  ListOrdered,
  Link,
  RemoveFormatting,
} from "lucide-vue-next";
import { safeMail } from "./rich";

const props = defineProps<{ label: string; limit: number }>();
const body = defineModel<string>("body");
const html = defineModel<string>("html");
const editor = ref<HTMLElement>();
const link = ref("");
const linking = ref(false);
const error = ref("");
let selection: Range | undefined;
const tools = [
  ["bold", "加粗", Bold],
  ["italic", "斜体", Italic],
  ["underline", "下划线", Underline],
  ["insertUnorderedList", "项目列表", List],
  ["insertOrderedList", "编号列表", ListOrdered],
  ["createLink", "插入链接", Link],
  ["removeFormat", "清除格式", RemoveFormatting],
] as const;
onMounted(() => {
  if (html.value) editor.value!.innerHTML = safeMail(html.value);
  else editor.value!.innerText = body.value || "";
});
function paste(e: ClipboardEvent) {
  document.execCommand(
    "insertText",
    false,
    e.clipboardData?.getData("text/plain") || "",
  );
}
function sync() {
  const el = editor.value!;
  html.value = el.innerHTML;
  body.value = el.innerText;
  error.value =
    body.value.length > props.limit
      ? "正文超过 " + props.limit + " 字，请精简后保存"
      : "";
}
function format(action: string) {
  const el = editor.value!;
  el.focus();
  if (action === "createLink") {
    const sel = window.getSelection();
    selection =
      sel?.rangeCount && el.contains(sel.getRangeAt(0).commonAncestorContainer)
        ? sel.getRangeAt(0).cloneRange()
        : undefined;
    linking.value = true;
    return;
  }
  document.execCommand(action);
  if (action === "removeFormat") document.execCommand("unlink");
  sync();
}
function insert() {
  let url: URL;
  try {
    url = new URL(link.value);
    if (!["https:", "http:"].includes(url.protocol)) throw Error();
  } catch {
    error.value = "请输入完整的 https:// 或 http:// 地址";
    return;
  }
  const sel = window.getSelection()!;
  editor.value!.focus();
  if (selection) {
    sel.removeAllRanges();
    sel.addRange(selection);
  }
  if (sel.isCollapsed) {
    const a = document.createElement("a");
    a.href = url.href;
    a.textContent = url.href;
    document.execCommand("insertHTML", false, a.outerHTML);
  } else document.execCommand("createLink", false, url.href);
  linking.value = false;
  link.value = "";
  sync();
}
</script>
<template>
  <section class="rich">
    <strong>{{ label }}</strong>
    <div class="editbox">
      <div role="toolbar" aria-label="正文格式">
        <button
          v-for="[action, title, icon] in tools"
          :key="action"
          type="button"
          :title="title"
          :aria-label="title"
          @mousedown.prevent
          @click="format(action)"
        >
          <component :is="icon" :size="17" />
        </button>
      </div>
      <div v-if="linking" class="url">
        <input
          aria-label="链接地址"
          placeholder="https://"
          v-model.trim="link"
          @keydown.enter.prevent="insert"
        />
        <button type="button" @click="insert">插入</button>
        <button
          type="button"
          @click="
            linking = false;
            error = '';
          "
        >
          取消
        </button>
      </div>
      <div
        contenteditable="true"
        role="textbox"
        aria-multiline="true"
        :aria-label="label"
        ref="editor"
        @input="sync"
        @drop.prevent
        @paste.prevent="paste"
      ></div>
    </div>
    <small v-if="error" role="alert">{{ error }}</small>
  </section>
</template>
<style scoped>
.rich {
  margin: 18px 0;
  font-size: 14px;
}
.editbox {
  border: 1px solid #8b9dbb66;
  border-radius: 10px;
  overflow: hidden;
  margin-top: 8px;
}
.editbox:focus-within {
  border-color: #4585f5;
}
[role="toolbar"],
.url {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  padding: 6px;
  background: #819bce12;
  border-bottom: 1px solid #8b9dbb44;
}
button {
  padding: 7px;
  border-radius: 6px;
  color: inherit;
  min-height: 30px;
}
button:hover {
  background: #639aff33;
}
.url input {
  flex: 1;
  min-width: 120px;
  margin: 0;
}
[contenteditable] {
  min-height: 130px;
  max-height: 35vh;
  overflow: auto;
  outline: 0;
  padding: 12px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 15px;
  line-height: 1.6;
}
small {
  color: #c64732;
}
</style>
