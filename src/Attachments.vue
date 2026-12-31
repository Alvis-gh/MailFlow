<script setup lang="ts">
import { ref } from "vue";
import { previewType } from "./preview.mjs";
import { Paperclip, X, Download } from "lucide-vue-next";
const props = defineProps(["files", "mode", "disabled"]);
const emit = defineEmits(["change", "download", "preview"]);
const error = ref("");
const picking = ref(false);
const size = (n) =>
  n < 1024
    ? n + " B"
    : n < 1048576
      ? Math.ceil(n / 1024) + " KB"
      : (n / 1048576).toFixed(2) + " MiB";
const dragging = ref(false);
async function pick(e) {
  dragging.value = false;
  if (props.disabled || picking.value) return;
  const added = Array.from<File>(e.dataTransfer?.files ?? e.target.files);
  if (!e.dataTransfer) e.target.value = "";
  error.value = "";
  if (!added.length) return;
  if (
    added.some((f) => !f.size) ||
    props.files.length + added.length > 10 ||
    [...props.files, ...added].reduce((sum, f) => sum + f.size, 0) > 20971520
  ) {
    error.value = "请选择非空文件，最多 10 个，合计不超过 20 MiB。";
    return;
  }
  picking.value = true;
  emit("change", props.files, true);
  try {
    const files = await Promise.all(
      added.map(
        (f) =>
          new Promise((resolve, reject) => {
            const r = new FileReader();
            r.onload = () =>
              resolve({
                name: f.name,
                size: f.size,
                data: String(r.result).split(",")[1],
              });
            r.onerror = reject;
            r.readAsDataURL(f);
          }),
      ),
    );
    emit("change", [...props.files, ...files], false);
  } catch {
    error.value = "文件读取失败，请重新选择";
    emit("change", props.files, false);
  } finally {
    picking.value = false;
  }
}
</script>
<template>
  <section class="files" v-if="mode !== 'receive' || files.length">
    <template v-if="mode !== 'receive'">
      <label class="pick" :class="{dragging}"
        @dragover.prevent="dragging = true"
        @dragleave="dragging = false"
        @drop.prevent="pick"
        ><Paperclip />{{ picking ? "读取中…" : "添加附件或拖到这里"
        }}<input
          type="file"
          multiple
          :disabled="disabled || picking"
          @change="pick"
      /></label>
      <small
        >最多 10 个，合计 20 MiB，邮箱服务商可能另有限制。{{
          mode === "rule" ? "每封命中此规则的回复都会附带所选文件。" : ""
        }}</small
      >
    </template>
    <strong v-else>附件 · {{ files.length }}</strong>
    <div v-for="(file, i) in files" :key="i">
      <Paperclip /><span>{{ file.name }}</span
      ><small>{{ size(file.size) }}</small>
      <button
        v-if="mode === 'receive' && previewType(file.name, file.size)"
        type="button" :disabled="disabled" @click="emit('preview', file)"
      >预览</button>
      <button
        v-if="mode === 'receive'"
        type="button"
        :disabled="disabled || file.size > 26214400"
        @click="emit('download', file)"
      >
        <Download />{{ file.size > 26214400 ? "请在原邮箱下载" : "下载" }}
      </button>
      <button
        v-else
        type="button"
        :disabled="disabled || picking"
        :aria-label="'移除 ' + file.name"
        @click="
          emit(
            'change',
            files.filter((_, j) => j !== i),
            false,
          )
        "
      >
        <X />
      </button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>
<style scoped>
.files {
  display: grid;
  gap: 8px;
  margin: 12px 0;
  min-width: 0;
  font-size: 13px;
}
.files div,
.pick {
  display: flex;
  align-items: center;
  gap: 8px;
  background: #f4f7fc;
  border-radius: 8px;
  padding: 8px 10px;
}
.files span {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.files small {
  color: #576c87;
}
.files button,
.pick {
  color: #175ab1;
  min-height: 32px;
  padding: 5px 10px;
}
.pick {
  width: fit-content;
  position: relative;
  cursor: pointer;
}
.pick:focus-within {
  outline: 2px solid #2156e6;
}
.pick input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}
.files p {
  color: #a43724;
}
.pick.dragging {
  outline: 2px dashed #2454df;
  background: #e2edff;
}
</style>
