<script setup lang="ts">
import { ref, computed } from "vue";
import { X, FileDown, ShieldCheck } from "lucide-vue-next";
import { api, type Project, type Change } from "./types";
import { causes } from "./causes";
type Edit = Change & { key: string; cause: string; revision: number };
type Status = {
  revision: number;
  token: number;
  history: {
    revision: number;
    by: string;
    time: number;
    action: string;
    note: string;
  }[];
  by: string;
  time: number | null;
  previous: number | null;
  authorized: boolean;
  result: "accept" | "pending" | "reject";
  designs: number[];
  design: number | null;
  initial: number | null;
  initialVersion: string | null;
  installed: number;
  total: number;
  photos: number;
  group: string;
  note: string;
  blockers: string[];
  events: Edit[];
  labels: Record<string, string>;
};
const emit = defineEmits<{ decision: [state: string] }>();
const props = defineProps<{ project: Project; admin: boolean }>();
const dialog = ref<HTMLDialogElement>(),
  state = ref<Status>(),
  error = ref(""),
  notice = ref(""),
  busy = ref(false);
const design = ref<number>(),
  note = ref(""),
  group = ref(""),
  consent = ref(false),
  labels = ref<Record<string, string>>({});
const eventNames: Record<string, string> = {
  accept: "验收通过",
  reject: "标记返工",
  authorize: "确认训练授权",
  withdraw: "撤回授权",
};
const actions = { pending: "待验收", reject: "需返工", accept: "验收通过" };
const edited = computed(
  () =>
    state.value?.result === "accept" &&
    (state.value.design !== design.value || state.value.note !== note.value),
);
const missing = computed(
  () =>
    state.value?.events.filter(
      (e) => (labels.value[e.key] || e.cause) === "未分类",
    ).length || 0,
);
const path = () => "projects/" + props.project.id + "/capture";
function bind(v: Status) {
  if (v.revision !== props.project.revision)
    throw Error("项目已有新版，请重新打开项目。");
  state.value = v;
  emit("decision", v.result);
  design.value = v.design ?? v.designs[0];
  note.value = v.note;
  consent.value = false;
  group.value = v.group;
  labels.value = Object.fromEntries(
    v.events.map((x) => [x.key, v.labels[x.key] || x.cause]),
  );
}
async function work(f: () => Promise<void>) {
  if (busy.value) return;
  dialog.value?.scrollTo(0, 0);
  error.value = "";
  notice.value = "";
  busy.value = true;
  try {
    await f();
  } catch (e: any) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
function open() {
  state.value = undefined;
  dialog.value?.showModal();
  work(async () => bind(await api(path())));
}
defineExpose({ open });
function act(action: string) {
  const v = state.value!;
  if (
    action === "withdraw" &&
    !confirm("撤回本版本的训练授权？已下载文件需单独清理。")
  )
    return;
  if (
    v.authorized &&
    ["accept", "reject"].includes(action) &&
    !confirm("更改验收结果会同时取消当前训练授权。确定继续？")
  )
    return;
  work(async () => {
    const data = { action, token: v.token, revision: v.revision };
    if (action === "export") {
      const r = await fetch("/api/" + path(), {
        method: "POST",
        headers: { "X-Studio": "1", "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (!r.ok) throw Error((await r.json()).detail || "导出失败");
      const link = document.createElement("a");
      link.href = URL.createObjectURL(await r.blob());
      link.download =
        "placement-" +
        props.project.id.slice(0, 8) +
        "-R" +
        v.revision +
        ".jsonl";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 10000);
      notice.value = "已请求下载本地样本，请核对浏览器下载记录。";
      return;
    }
    const extra =
      action === "authorize"
        ? { group: group.value, consent: consent.value, labels: labels.value }
        : action === "withdraw"
          ? {}
          : { note: note.value, design: design.value };
    bind(await api(path(), "POST", { ...data, ...extra }));
    notice.value =
      action === "withdraw"
        ? "已撤回训练授权"
        : action === "authorize"
          ? "当前版本已授权，可导出本地样本。"
          : "验收结果已保存。";
  });
}
</script>
<template>
  <dialog
    ref="dialog"
    aria-label="项目验收"
    @cancel="busy && $event.preventDefault()"
  >
    <div class="row">
      <h2>项目验收 · R{{ project.revision }}</h2>
      <button aria-label="关闭验收" :disabled="busy" @click="dialog?.close()">
        <X />
      </button>
    </div>
    <p v-if="busy" role="status">正在核对版本…</p>
    <p v-if="error" role="alert" class="danger">{{ error }}</p>
    <p v-if="notice" role="status" class="success">{{ notice }}</p>
    <section v-if="state" :inert="busy">
      <div class="summary">
        <div class="row">
          <strong>{{ actions[state.result] }}</strong><span>{{
            state.authorized ? "已授权导出" : "未授权训练"
          }}</span>
        </div>
        <small v-if="state.time"
          >{{ state.by }} ·
          {{ new Date(state.time * 1000).toLocaleString() }}</small
        >
        <small v-else-if="state.previous"
          >R{{ state.previous }} 有审核记录，新版本需重新验收。</small
        >
        <div class="counts">
          <div>
            <b>{{ state.initial ?? "—" }}</b>原始初排
          </div>
          <div>
            <b>{{ state.installed }} / {{ state.total }}</b
            >已安装
          </div>
          <div>
            <b>{{ state.photos }}</b>现场照片
          </div>
        </div>
        <small v-if="state.initialVersion"
          >初排来自工作台 v{{ state.initialVersion }}</small
        >
      </div>
      <details v-if="state.history.length">
        <summary>最近审核记录 · {{ state.history.length }}</summary>
        <div class="edits">
          <div v-for="e in state.history" class="entry">
            <b>R{{ e.revision }} · {{ eventNames[e.action] }}</b
            ><small
              >{{ e.by }} ·
              {{ new Date(e.time * 1000).toLocaleString() }}</small
            >
            <p v-if="e.note">{{ e.note }}</p>
          </div>
        </div>
      </details>
      <h3>现场结论</h3>
      <label
        >已确认设计<select v-model="design">
          <option v-for="n in state.designs" :value="n">R{{ n }}</option>
        </select></label
      >
      <p v-if="!state.designs.length">
        请在版本记录中确认较早的设计，并另存现场版。
      </p>
      <label
        >验收意见<input
          placeholder="记录核对结果或返工原因"
          maxlength="320"
          v-model.trim="note"
      /></label>
      <div class="row">
        <button class="lineBtn" :disabled="!note" @click="act('reject')">
          标记返工
        </button>
        <button
          class="primary"
          :disabled="
            !note || !design || !state.total || state.installed !== state.total
          "
          @click="act('accept')"
        >
          通过验收
        </button>
      </div>
      <p v-if="edited" class="warn">
        设计版本或验收意见已修改，请重新提交验收结果。
      </p>
      <h3>点位变更 · {{ state.events.length }} 条</h3>
      <details v-if="state.events.length" :open="state.events.length <= 5">
        <summary>按保存版本复核原因 · {{ missing }} 条待分类</summary>
        <div class="edits">
          <div v-for="e in state.events" :key="e.key" class="edit">
            <div>
              <b>R{{ e.revision }} · {{ e.id }}</b
              ><small
                >{{ e.flags.join("、") }}
                {{ e.meters === null ? "" : e.meters + " m" }}</small
              >
            </div>
            <select
              v-if="admin && !state.authorized && state.result === 'accept'"
              :aria-label="e.key + ' 变更原因'"
              v-model="labels[e.key]"
            >
              <option v-for="x in causes">{{ x }}</option>
            </select>
            <span v-else>{{ labels[e.key] }}</span>
          </div>
        </div>
      </details>
      <p v-else>本次没有已保存的增删、移位、类型或楼层调整。</p>
      <h3><ShieldCheck /> 训练资料授权</h3>
      <p>
        验收和训练授权分开记录。原因修订随授权保存。导出含相对位置和场景几何，请仅在受控环境使用。原图、照片、设备编号和文字备注不导出。
      </p>
      <template v-if="state.authorized">
        <p>站点分组 · {{ state.group }}</p>
        <div class="row">
          <button class="danger" @click="act('withdraw')">撤回授权</button>
          <button
            v-if="admin"
            class="primary"
            :disabled="edited"
            @click="act('export')"
          >
            <FileDown />导出 JSONL
          </button>
        </div>
      </template>
      <template v-else>
        <p v-for="msg in state.blockers" class="warn">{{ msg }}</p>
        <p v-if="state.result !== 'accept'">需先完成现场验收。</p>
        <p v-else-if="!admin">请由管理员确认授权。</p>
        <template v-else-if="!state.blockers.length">
          <label
            >站点分组代号<input
              v-model.trim="group"
              maxlength="48"
              placeholder="同一站点固定使用同一代号"
          /></label>
          <label class="check"
            ><input
              type="checkbox"
              v-model="consent"
            />我已核对变更原因，并确认获得本项目用于内部训练的授权。</label
          >
          <button
            class="primary wide"
            :disabled="edited || !consent || group.length < 3 || !!missing"
            @click="act('authorize')"
          >
            仅授权 R{{ state.revision }}
          </button>
        </template></template
      >
    </section>
  </dialog>
</template>
<style scoped>
dialog {
  width: min(540px, 95vw);
  max-height: 90dvh;
  overflow: auto;
}
.summary {
  padding: 16px;
  background: #eef7f5;
  border-radius: 12px;
  color: #116356;
}
.summary strong {
  font-size: 16px;
}
.summary .row {
  margin-bottom: 5px;
}
.counts {
  display: grid;
  grid-template-columns: 1fr 1.35fr 1fr;
  text-align: center;
  margin: 14px 0 9px;
  font-size: 12px;
}
.counts b {
  font-size: 20px;
  display: block;
  color: #15354c;
}
small {
  display: block;
  line-height: 1.6;
}
h3 {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 23px;
}
select {
  border: 1px solid #d3e0e5;
  padding: 8px;
  border-radius: 8px;
  background: white;
  color: #143246;
  min-height: 38px;
}
label select {
  display: block;
  width: 100%;
  margin-top: 5px;
}
.edits {
  max-height: 255px;
  overflow: auto;
}
.edit {
  display: flex;
  align-items: center;
  gap: 8px;
  justify-content: space-between;
  border-bottom: 1px solid #e4ecef;
  padding: 10px 0;
  overflow-wrap: anywhere;
}
.warn {
  color: #915300;
}
.check {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  line-height: 1.6;
}
.check input {
  width: 18px;
  flex: none;
  accent-color: #006f64;
}
.success {
  color: #006e5f;
}
.lineBtn {
  width: auto;
  margin: 0;
}
@media (max-width: 480px) {
  dialog {
    padding: 16px;
  }
  .counts b {
    font-size: 17px;
  }
}
.entry {
  padding: 10px 0;
  overflow-wrap: anywhere;
  border-bottom: 1px solid #d9e7ea;
}
</style>
