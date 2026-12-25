<script setup lang="ts">
import { ref, computed, onMounted, watch } from "vue";
import {
  Camera,
  Radar,
  Plus,
  UploadCloud,
  FolderOpen,
  Undo2,
  Redo2,
  MousePointer2,
  Trash2,
  Save,
  Sparkles,
  ChevronRight,
  ArrowLeft,
  Check,
  Ruler,
  Menu,
  X,
  FileDown,
  Radio,
  Info,
  LoaderCircle,
} from "lucide-vue-next";
import Field from "./Field.vue";
import ViewPanel from "./ViewPanel.vue";
import { compress, offlineViews, nearestSite, type View } from "./views";
import { exists, discard, readDraft, storeDraft, mapURL } from "./offline";
const localMode = ref(false),
  locked = ref(false),
  pin = ref(""),
  offlineDialog = ref<HTMLDialogElement>(),
  hasDraft = ref(false);
async function prepare() {
  if (dirty.value) throw Error("请先保存项目修改");
  if (!navigator.serviceWorker?.controller || !crypto.subtle)
    throw Error("请在本机或 HTTPS 下联网刷新，等待离线功能就绪");
  hasDraft.value = await exists();
  pin.value = "";
  offlineDialog.value?.showModal();
}
function patch(id: string, values: Partial<Site>) {
  const pt = p.value?.state.points.find((x) => x.id === id);
  if (!pt || !canEdit.value) return;
  checkpoint();
  Object.assign(pt, values);
  if (reason.value === "设计调整") reason.value = "现场核对";
}
async function localSave() {
  const project = p.value!;
  project.state.notes = notes.value;
  await storeDraft(
    { user: user.value!, project, reason: reason.value },
    pin.value,
  );
  dirty.value = false;
  notify("已加密保存到本机");
}
function unlock(fresh = false) {
  work(async () => {
    offlineDialog.value?.close();
    if (fresh) {
      if (await exists()) throw Error("已有副本，请先核对后清除");
      const base = await mapURL(route());
      if ((await api(route())).revision !== p.value!.revision)
        throw Error("请刷新后再下载");
      await storeDraft(
        {
          user: user.value!,
          project: {
            ...p.value!,
            base,
            state: { ...p.value!.state, views: await offlineViews(p.value!) },
          },
          reason: "现场核对",
        },
        pin.value,
      );
    }
    const d = await readDraft(pin.value);
    user.value = d.user;
    localMode.value = true;
    locked.value = false;
    projects.value = [];
    enter(d.project);
    reason.value = d.reason;
    notify("离线作业 · 修改后请点保存");
  });
}
async function sync() {
  await localSave();
  const u = await api("me");
  if (
    !user.value ||
    u.name !== user.value.name ||
    u.org !== user.value.org ||
    u.role !== user.value.role
  )
    throw Error("请用下载时的账号登录");
  const v = await api(route(), "PUT", {
    revision: p.value!.revision,
    ...p.value!.state,
    views: p.value!.state.views?.map((v) =>
      v.asset ? { ...v, image: undefined } : v,
    ),
    reason: reason.value,
  });
  await discard();
  localMode.value = false;
  pin.value = "";
  user.value = u;
  enter(v);
  await list();
  notify("已同步并清除本机副本");
}
async function clearDraft() {
  if (confirm("永久删除本机离线副本？未同步的内容将丢失。")) {
    await discard();
    hasDraft.value = false;
  }
}
function backup() {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([JSON.stringify({ project: p.value, reason: reason.value })], {
      type: "application/json",
    }),
  );
  link.download = "field-R" + p.value!.revision + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
import Team from "./Team.vue";
import Acceptance from "./Acceptance.vue";
import { causes } from "./causes";
const acceptPanel = ref<InstanceType<typeof Acceptance>>();
function acceptProject() {
  logDialog.value?.close();
  acceptPanel.value?.open();
}
import Board from "./Board.vue";
import {
  api,
  clone,
  type Change,
  type Project,
  type Site,
  type User,
  type Summary,
  type XY,
} from "./types";
type Stats = {
  samples: number;
  changes: Record<string, number>;
  stats: Record<
    string,
    { n: number; median: number | null; recommend: boolean }
  >;
  current: number | null;
};
const experience = ref<Stats>(),
  roadWidth = ref(6);
const canApply = computed(
  () =>
    !p.value?.info.estimate &&
    Object.values(experience.value?.stats || {}).some((x) => x.recommend),
);
async function loadStats() {
  const key = route();
  const value = await api(key + "/experience");
  if (key === route() && !localMode.value) experience.value = value;
}
function review(remove = false) {
  if (
    !confirm(
      remove
        ? "撤回本项目的经验记录？"
        : "确认现场已复核？只将统计结果加入本团队经验库。",
    )
  )
    return;
  work(async () => {
    experience.value = await api(
      route() +
        "/experience" +
        (remove
          ? ""
          : "?base=" + comparison.value + "&revision=" + p.value!.revision),
      remove ? "DELETE" : "POST",
    );
    notify(remove ? "已撤回经验" : "已记录审核结果");
  });
}
function addTrace() {
  if (
    marks.value.length !== 2 ||
    !(roadWidth.value >= 2.4 && roadWidth.value <= 35)
  )
    return;
  checkpoint();
  (intent.value.traces ??= []).push({
    width: roadWidth.value,
    ends: clone(marks.value),
  });
  marks.value = [];
  mode.value = "select";
}
const login = ref(false),
  teamDialog = ref<HTMLDialogElement>(),
  logDialog = ref<HTMLDialogElement>();
const revisions = ref<
  {
    number: number;
    reason: string;
    by: string;
    changed: number;
    total: number;
    approved: boolean;
  }[]
>([]);
const canPlan = computed(
  () =>
    !localMode.value &&
    ["design", "sales", "admin"].includes(user.value?.role || ""),
);
const canEdit = computed(() => user.value?.role !== "lead");
async function logout() {
  if (!safe()) return;
  await api("logout", "POST");
  dirty.value = false;
  location.reload();
}
const comparison = ref<number>(),
  changes = ref<Change[]>([]);
function compare(n: number) {
  logDialog.value?.close();
  work(async () => {
    const result = await api(
      route() + "/diff?base=" + n + "&revision=" + p.value!.revision,
    );
    changes.value = result;
    comparison.value = n;
    step.value = 3;
    sel.value = "";
    mode.value = "select";
  });
}
async function versions() {
  revisions.value = await api(route() + "/history");
  logDialog.value?.showModal();
}
async function revisionAction(n: number, act: string) {
  if (!safe()) return;
  try {
    const v = await api(
      route() + "/history/" + n + "/" + act + "?revision=" + p.value!.revision,
      "POST",
    );
    if (act === "restore") {
      enter(v);
      await list();
      logDialog.value?.close();
    } else await versions();
  } catch (e: any) {
    logDialog.value?.close();
    error.value = e.message;
  }
}
const user = ref<User>(),
  projects = ref<Summary[]>([]),
  p = ref<Project>(),
  busy = ref(false),
  error = ref(""),
  toast = ref("");
const mode = ref("select"),
  sel = ref(""),
  overlay = ref(false),
  sidebar = ref(false),
  step = ref(0);
const dirty = ref(false),
  history = ref<Project["state"][]>([]),
  future = ref<Project["state"][]>([]);
const file = ref<File>(),
  title = ref(""),
  page = ref(1),
  unit = ref(""),
  space = ref("Model"),
  upload = ref<HTMLDialogElement>();
const length = ref(0),
  marks = ref<XY[]>([]),
  notes = ref<string[]>([]),
  reason = ref("设计调整");
const item = computed(() =>
  p.value?.state.points.find((pt) => pt.id === sel.value),
);
const intent = computed(() => p.value!.state.intent);
const bl = computed(
  () => p.value?.state.points.filter((t) => t.kind === "BL").length || 0,
);
type Guide = {
  recommended: string;
  reason: string;
  action: string;
  message: string;
  ready: boolean;
  strong: number;
  pending: number;
};
const guidance = ref<Guide>();
const recommended = computed(() => guidance.value?.recommended);
const focused = ref("");
const focusedRow = computed(() =>
  p.value?.info.scene.道路.find((r) => r.编号 === focused.value),
);
const board = ref<InstanceType<typeof Board>>();
const viewMode = ref(false),
  viewId = ref(""),
  picker = ref<HTMLInputElement>();
const currentView = computed(() =>
  p.value?.state.views?.find((v) => v.id === viewId.value),
);
const concerns = computed(() =>
  (p.value?.state.views || []).filter((v) =>
    ["禁装", "遮挡"].includes(v.label),
  ),
);
let pendingPhoto: { project: Project; xy: XY } | undefined;
function showView(id = "", center = true) {
  viewMode.value = true;
  viewId.value = id;
  if (id && center) board.value?.revealView(id);
  sel.value = "";
  mode.value = id || !canEdit.value ? "select" : "photo";
  document.querySelector(".inspector")?.scrollTo(0, 0);
}
function exitViews() {
  viewMode.value = false;
  viewId.value = "";
  mode.value = "select";
}
function changeView(values: Partial<View>) {
  if (!currentView.value || !canEdit.value) return;
  checkpoint();
  Object.assign(currentView.value, values);
}
function removeView() {
  if (!currentView.value || !canEdit.value) return;
  checkpoint();
  p.value!.state.views = p.value!.state.views?.filter(
    (v) => v.id !== viewId.value,
  );
  showView(p.value!.state.views?.[0]?.id);
}
function askPhoto(xy: XY) {
  if (!canEdit.value || !p.value) return;
  pendingPhoto = { project: p.value, xy: [...xy] };
  picker.value?.click();
}
async function addPhoto(e: Event) {
  const input = e.target as HTMLInputElement,
    file = input.files?.[0],
    entry = pendingPhoto;
  input.value = "";
  if (!entry || !file || !canEdit.value) return;
  try {
    const image = await compress(file);
    const project = p.value;
    if (project !== entry.project) throw Error();
    project.state.views ??= [];
    const views = project.state.views;
    if (
      views.length >= 500 ||
      views.reduce(
        (n, v) => n + (!v.asset && v.image ? v.image.length : 0),
        image.length,
      ) > 24000000
    ) {
      error.value = "请分批保存照片或另建项目";
      return;
    }
    const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) =>
      n.toString(16).padStart(2, "0"),
    ).join("");
    checkpoint();
    views.push({
      id,
      image,
      xy: entry.xy,
      label: "现场",
      note: "",
      floor: project.info.floor || "全景",
    });
    showView(id, false);
    notify("照片已放到图上，点保存即可留档");
  } catch {
    error.value = "未能添加照片，请重新选择 JPG 或 PNG";
  }
}

function locate(id: string) {
  focused.value = id;
  overlay.value = true;
  board.value?.locate(id);
}
function toggleRoad(id: string) {
  if (!intent.value.roads.includes(id) && intent.value.widths)
    delete intent.value.widths[id];
  dirty.value = true;
  locate(id);
}
function setWidth(id: string, e: Event) {
  const input = e.target as HTMLInputElement;
  if (!input.checkValidity()) {
    input.reportValidity();
    input.value = String(intent.value.widths?.[id] ?? "");
    return;
  }
  const widths = (intent.value.widths ??= {});
  if (input.value) widths[id] = input.valueAsNumber;
  else delete widths[id];
  dirty.value = true;
}
const advising = ref(false);
let request = 0;
function suggest() {
  work(async () => {
    const project = p.value;
    const v: Guide | undefined = await api(
      route() + "/guide",
      "POST",
      intent.value,
    ).catch(() => undefined);
    if (project !== p.value) return;
    intent.value.method = v?.recommended || intent.value.method;
    step.value = 2;
    overlay.value = true;
    dirty.value = true;
  });
}
watch(
  () =>
    step.value === 2 && p.value && !localMode.value
      ? JSON.stringify([p.value.id, p.value.revision, intent.value])
      : "",
  (key, old, clean) => {
    const ticket = ++request;
    advising.value = !!key;
    if (!key) {
      guidance.value = undefined;
      return;
    }
    const t = setTimeout(async () => {
      try {
        const v = await api(route() + "/guide", "POST", intent.value);
        if (ticket === request) guidance.value = v;
      } catch (e: any) {
        if (ticket === request) {
          guidance.value = undefined;
          error.value = e.message;
        }
      } finally {
        if (ticket === request) advising.value = false;
      }
    }, 120);
    clean(() => clearTimeout(t));
  },
);
watch(step, () => {
  focused.value = "";
  document.querySelector(".inspector")?.scrollTo(0, 0);
});
const goals = [
  ["unknown", "不确定，帮我推荐", "根据图纸和预算给我建议"],
  ["zone", "知道人员在哪个区域", "厂区、楼栋和区域进出"],
  ["track", "查看移动轨迹", "道路巡检和日常调度"],
  ["precise", "重点区域精细定位", "设备区和危险边界复核"],
];
const budgets = [
  ["budget", "节省预算"],
  ["balanced", "综合平衡"],
  ["accuracy", "精度优先"],
];
const schemes = [
  ["BL", "蓝牙覆盖", "道路和常规区域，设备部署较简单"],
  ["MIX", "分区混合", "蓝牙覆盖道路，重点区域使用 UWB"],
  ["UWB", "UWB 精细定位", "需要实测候选站、安装高度和遮挡"],
];
const hint: Record<string, string> = {
  photo: "点击拍摄位置，上传现场照片",
  aim: "点选镜头朝向的位置",
  origin: "点击新的拍摄位置",
  trace: "请点击直路中心线两端，再填实测净宽",
  mark: "依次点击已知长度的两个端点",
  BL: "点击图纸添加蓝牙点",
  UWB: "点击图纸添加 UWB 点",
  area: "按顺序点击重点区域的各个拐角",
  sites: "点击真实可安装的候选站位置",
};
function locationReload() {
  if (safe()) {
    dirty.value = false;
    location.reload();
  }
}
function notify(s: string) {
  toast.value = s;
  setTimeout(() => (toast.value = ""), 3200);
}
async function work(fn: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await fn();
  } catch (e: any) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
function route() {
  return "projects/" + p.value!.id;
}
async function list() {
  projects.value = await api("projects");
}
function enter(v: Project) {
  exitViews();
  draftHint.value = "";
  regionCount.value = 0;
  regionIndex.value = 0;
  focused.value = "";
  comparison.value = undefined;
  changes.value = [];
  experience.value = undefined;
  p.value = v;
  unit.value = String(v.info.cad?.unit || "");
  space.value = v.info.cad?.space || "Model";
  v.state.cause ??= "未分类";
  if (!localMode.value) loadStats().catch(() => {});
  sel.value = "";
  mode.value = "select";
  overlay.value = false;
  sidebar.value = false;
  step.value = v.state.points.length || !canPlan.value ? 3 : 0;
  if (!v.info.cad && !v.state.points.length && !v.state.intent.roads.length)
    intent.value.roads = v.info.scene.道路
      .filter((x) => x.等级 === "较强")
      .map((r) => r.编号);
  dirty.value = false;
  history.value = [];
  future.value = [];
  marks.value = [];
  notes.value = v.state.notes || [];
  length.value = 0;
  reason.value = "设计调整";
}
function safe() {
  return !dirty.value || confirm("还有未保存的修改，确定离开？");
}
async function start() {
  try {
    user.value = await api("me");
    login.value = false;
  } catch (e) {
    if ((await api("mode")).team) {
      login.value = true;
      return;
    }
    throw e;
  }
  await list();
  if (projects.value.length)
    enter(await api("projects/" + projects.value[0].id));
}
onMounted(() =>
  work(async () => {
    try {
      await start();
    } catch (e) {
      if (e instanceof TypeError) {
        locked.value = true;
        return;
      }
      throw e;
    }
  }),
);
window.addEventListener("beforeunload", (e) => {
  if (dirty.value) {
    e.preventDefault();
    e.returnValue = true;
  }
});
function open(id: string) {
  if (safe()) work(async () => enter(await api("projects/" + id)));
}
function choose(f?: File) {
  file.value = f;
  title.value = f?.name.replace(/\.[^.]+$/, "") || "";
  page.value = 1;
  unit.value = "";
  space.value = "Model";
}
function newProject(f?: File) {
  if (!canPlan.value) return;
  if (!safe()) return;
  choose(f);
  sidebar.value = false;
  error.value = "";
  upload.value?.showModal();
}
function create(demo = false) {
  if (demo && !safe()) return;
  work(async () => {
    const data = new FormData();
    data.set("name", demo ? "临港示范园区" : title.value);
    data.set("demo", String(demo));
    if (!demo && file.value) data.set("file", file.value);
    data.set(
      "settings",
      JSON.stringify({
        page: page.value,
        unit: unit.value ? Number(unit.value) : null,
        space: space.value,
      }),
    );
    const v = await api("projects", "POST", data);
    upload.value?.close();
    enter(v);
    await list();
  });
}
function checkpoint() {
  history.value.push(clone(p.value!.state));
  if (
    history.value.length >
    (p.value!.state.views?.length ||
    p.value!.state.points.some((pt) => pt.photo)
      ? 5
      : 40)
  )
    history.value.shift();
  future.value = [];
  dirty.value = true;
}
function undo(back = true) {
  const a = back ? history.value : future.value,
    b = back ? future.value : history.value;
  if (!a.length) return;
  b.push(clone(p.value!.state));
  p.value!.state = a.pop()!;
  notes.value = p.value!.state.notes || [];
  if (viewMode.value && !currentView.value)
    showView(p.value!.state.views?.[0]?.id);
  dirty.value = true;
  sel.value = "";
}
function move(id: string, xy: XY) {
  if (!canEdit.value) return;
  checkpoint();
  p.value!.state.points.find((t) => t.id === id)!.xy = xy;
  sel.value = id;
}
function place(xy: XY) {
  const t = mode.value;
  if (t === "photo") {
    askPhoto(xy);
    return;
  }
  if (t === "origin" || t === "aim") {
    const v = currentView.value;
    if (!v) return;
    const q = t === "origin" ? v.target : v.xy;
    if (q && Math.hypot(q[0] - xy[0], q[1] - xy[1]) < 0.001) {
      notify("请选择另一个位置");
      return;
    }
    changeView(t === "origin" ? { xy } : { target: xy });
    mode.value = "select";
    return;
  }
  if (t === "select") {
    sel.value = "";
    return;
  }
  if (t === "mark" || t === "trace") {
    if (marks.value.length === 2) marks.value = [];
    marks.value.push(xy);
    return;
  }
  checkpoint();
  if (t === "sites" || t === "area") {
    intent.value[t].push(xy);
    return;
  }
  const pts = p.value!.state.points;
  let i =
    Math.max(
      pts.length,
      ...pts
        .filter((v) => v.id.startsWith(t + "-"))
        .map((v) =>
          /^\d{1,8}$/.test(v.id.slice(t.length + 1))
            ? Number(v.id.slice(t.length + 1))
            : 0,
        ),
    ) + 1;
  while (pts.some((v) => v.id === t + "-" + String(i).padStart(3, "0"))) i++;
  sel.value = t + "-" + String(i).padStart(3, "0");
  pts.push({
    id: sel.value,
    kind: t as Site["kind"],
    xy,
    floor: p.value!.info.floor || "全景",
    note: "",
  });
}
function remove() {
  if (!item.value) return;
  checkpoint();
  p.value!.state.points = p.value!.state.points.filter(
    (v) => v.id !== sel.value,
  );
  sel.value = "";
}
const cadDialog = ref<HTMLDialogElement>();
const canMark = computed(
  () =>
    !!(
      p.value?.info.cad?.space.toLowerCase() === "model" &&
      p.value.info.metric &&
      p.value.state.points.length &&
      !dirty.value
    ),
);
function rawPosition(pt: XY) {
  const [x, y, k] = p.value!.info.frame;
  const scale = k * (p.value!.info.cad?.unit || 1);
  return [(pt[0] - x) / scale, (y - pt[1]) / scale]
    .map((n) => n.toFixed(4))
    .join(" , ");
}
function cadAction(action: string) {
  if (!p.value || busy.value) return;
  const doc = p.value;
  cadDialog.value?.close();
  work(async () => {
    const url =
      route() + "/drawing?revision=" + doc.revision + "&action=" + action;
    if (action !== "download") {
      await api(url, "POST");
      notify("已请求 AutoCAD 打开本机副本");
      return;
    }
    const res = await fetch("/api/" + url, {
      method: "POST",
      headers: { "X-Studio": "1" },
    });
    if (!res.ok) throw Error((await res.json()).detail);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await res.blob());
    a.download = "marked-R" + doc.revision + doc.ext;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  });
}
async function beforeScale() {
  const project = p.value!;
  if (!dirty.value) return;
  const saved = await api(route(), "PUT", {
    ...project.state,
    revision: project.revision,
    reason: "标定前保存现场记录",
    notes: notes.value,
  });
  if (project !== p.value) throw Error("项目已切换");
  project.revision = saved.revision;
  project.state = saved.state;
  dirty.value = false;
  history.value = [];
  future.value = [];
}
function calibrate() {
  if (
    mode.value === "mark" &&
    (marks.value.length !== 2 || !(length.value > 0))
  ) {
    error.value = "请选两个端点并填入实际长度";
    return;
  }

  work(async () => {
    await beforeScale();
    const v = await api(
      route() + "/scale?revision=" + p.value!.revision,
      "POST",
      {
        page: p.value!.info.page,
        unit: unit.value ? +unit.value : null,
        space: space.value,
        mark:
          mode.value === "mark" && marks.value.length === 2
            ? [...marks.value.flat(), length.value]
            : null,
      },
    );
    enter(v);
    await list();
  });
}
const draftHint = ref(""),
  regionCount = ref(0),
  regionIndex = ref(0);
watch(notes, (values) => {
  const match = values[0]?.match(
    /检测到 (\d+) 组相似图面，本次仅试排第 (\d+) 组/,
  );
  regionCount.value = Number(match?.[1] || 0);
  regionIndex.value = Number(match?.[2] || 1) - 1;
});
const canUseUnit = computed(
  () =>
    p.value?.info.cad?.suggested &&
    !p.value.info.metric &&
    !p.value.state.points.length &&
    space.value === p.value.info.cad.space &&
    mode.value !== "mark" &&
    !unit.value,
);
function manual(message = "") {
  draftHint.value = message;
  mode.value = "select";
  marks.value = [];
  sel.value = "";
  step.value = 3;
  overlay.value = false;
  exitViews();
}
function plan(quick = false, region?: number) {
  const before = p.value!;
  if (before.state.points.some((x) => x.installed || x.device || x.photo)) {
    manual("已有现场记录，保留现有点位，可继续补点或拍照。");
    return;
  }
  if (
    before.state.points.length &&
    !confirm("用新初排替换当前点列？保存前可撤销。")
  )
    return;
  work(async () => {
    if (quick && canUseUnit.value) {
      await beforeScale();
      const v = await api(
        route() + "/scale?revision=" + before.revision,
        "POST",
        {
          unit: before.info.cad!.suggested,
          space: space.value,
          page: before.info.page,
        },
      );
      enter(v);
      await list();
    }
    const project = p.value!;
    if (!project.info.metric) {
      manual(
        "比例待核，可直接点上方蓝牙、UWB 或现场照片。补比例后可自动排点。",
      );
      return;
    }
    const choice = clone(intent.value);
    if (quick) choice.method = "BL";
    if (!canApply.value) choice.useExperience = false;
    if (region !== undefined) {
      choice.roads = [];
      choice.widths = {};
    }
    const auto = quick && !choice.roads.length && !choice.traces?.length;
    const data = await api(
      route() +
        "/draft?revision=" +
        project.revision +
        "&auto=" +
        auto +
        "&region=" +
        (region || 0),
      "POST",
      choice,
    ).catch((e: Error) => ({ points: [], notes: [e.message] }));
    if (p.value !== project) return;
    if (data.regions) {
      regionCount.value = data.regions;
      if (data.points.length || !project.state.points.length)
        regionIndex.value = region || 0;
    }
    if (!data.points.length) {
      manual(
        data.notes.slice(0, 3).join("。") +
          "。已保留现有内容，可直接手动布点或拍照。",
      );
      return;
    }
    checkpoint();
    project.state.points = data.points;
    project.state.run = data.run;
    project.state.intent = data.intent;
    project.state.cause = "未分类";
    project.state.notes = notes.value = data.notes;
    manual();
    if (project.info.cad) board.value?.fitPoints();
    if (data.skipped.length)
      notify("已出草稿，另有 " + data.skipped.length + " 项待补");
  });
}
function save() {
  work(async () => {
    if (localMode.value) return localSave();
    const v = await api(route(), "PUT", {
      revision: p.value!.revision,
      ...p.value!.state,
      reason: reason.value,
      notes: notes.value,
    });
    enter(v);
    await list();
    notify("已保存至项目中心");
  });
}
watch(dirty, (v) => {
  if (v) {
    comparison.value = undefined;
    changes.value = [];
  }
});
watch(sel, (v) => {
  if (v) {
    exitViews();
    step.value = 3;
    mode.value = "select";
  }
});
</script>
<template>
  <div class="loginPage" v-if="login">
    <div>
      <div class="eyebrow">BEACON STUDIO</div>
      <Team @login="work(start)" />
    </div>
  </div>
  <div v-else-if="locked" class="loginPage">
    <div>
      <h2>离线作业</h2>
      <p>服务未连接，请解锁本机副本或联网重试。</p>
      <input type="password" placeholder="离线口令" v-model="pin" /><button
        class="primary wide"
        :disabled="busy"
        @click="unlock()"
      >
        解锁副本
      </button>
      <p class="danger">{{ error }}</p>
      <button @click="locationReload">重新连接</button>
    </div>
  </div>
  <div
    v-else
    class="shell"
    :inert="busy"
    @dragover.prevent
    @drop.prevent="newProject($event.dataTransfer?.files[0])"
  >
    <div v-if="sidebar" class="shade" @click="sidebar = false"></div>
    <aside :class="{ show: sidebar }">
      <div class="brand">
        <Radar /> Beacon Studio
        <button class="mobile" @click="sidebar = false"><X /></button>
      </div>
      <button class="new" v-if="canPlan" @click="newProject()">
        <Plus />新建项目
      </button>
      <h5>
        项目中心 <span>{{ projects.length }}</span>
      </h5>
      <nav>
        <button
          v-for="j in projects"
          :class="{ chosen: p?.id === j.id }"
          @click="open(j.id)"
        >
          <FolderOpen /><span
            >{{ j.name
            }}<small>{{
              dirty && p?.id === j.id
                ? p.state.points.length + " 个点位 · 草稿"
                : j.total + " 个点位 · R" + j.revision
            }}</small></span
          >
        </button>
      </nav>
      <button class="new" v-if="!localMode" @click="work(prepare)">
        离线作业
      </button>
      <template v-else
        ><button class="new" @click="locationReload">退出离线作业</button
        ><button class="new" @click="backup">导出明文备份</button></template
      >
      <footer>
        <template v-if="user?.team && !localMode"
          ><button
            v-if="user.role === 'admin'"
            @click="teamDialog?.showModal()"
          >
            成员</button
          ><button @click="logout">退出</button></template
        ><small
          >{{ user?.name }} ·
          {{ user?.role === "admin" ? "管理员" : user?.role }}</small
        ><small>v{{ user?.version }}</small>
      </footer>
    </aside>
    <main>
      <header>
        <button class="mobile" @click="sidebar = true"><Menu /></button
        ><strong>{{ p?.name || "规划工作台" }}</strong
        ><span v-if="p" class="tag"
          >{{
            p.info.demo
              ? "示范项目"
              : dirty
                ? "编辑中"
                : p.acceptance === "accept"
                  ? "已验收"
                  : p.acceptance === "reject"
                    ? "需返工"
                    : "待核"
          }}
          · R{{ p.revision }}</span
        >
        <div class="fill"></div>
        <small v-if="p" class="desktop">{{
          dirty ? "有未保存修改" : "已保存"
        }}</small>
        <button v-if="localMode" @click="work(sync)">联网同步</button
        ><a
          v-if="p && !localMode"
          :href="'/api/' + route() + '/source'"
          title="下载原图"
          ><FileDown
        /></a>
        <button
          v-if="p && !localMode && canPlan && ['.dwg', '.dxf'].includes(p.ext)"
          @click="cadDialog?.showModal()"
        >
          CAD
        </button>
        <button v-if="p && !localMode" @click="work(versions)">版本</button
        ><button
          v-if="p && canEdit"
          class="primary"
          :disabled="busy || !dirty"
          @click="save"
        >
          <Save />{{ localMode ? "存本机" : "保存" }}
        </button>
      </header>
      <section v-if="!p" class="welcome">
        <div v-if="!canPlan" class="intro">从项目中心选择项目</div>
        <div v-else class="intro">
          <div class="eyebrow"><i></i> 定位规划助手</div>
          <h1>从一张平面图开始</h1>
          <p>我会先识别道路与建筑，再帮你选择定位方式。</p>
          <button class="drop" @click="newProject()">
            <UploadCloud /><strong>拖入图纸，或点击选择文件</strong
            ><small>DWG · DXF · PDF · JPG · PNG　最多 128 MB</small>
          </button>
          <button class="demo" @click="create(true)">
            <Radio />用示范园区走一遍流程 <ChevronRight />
          </button>
        </div>
      </section>
      <template v-else>
        <div class="tools" v-if="canEdit">
          <button @click="exitViews()" :class="{ active: mode === 'select' }">
            <MousePointer2 />选择
          </button>
          <button
            v-for="t in ['BL', 'UWB']"
            :class="{ active: mode === t }"
            @click="
              exitViews();
              mode = t;
            "
          >
            <Plus /><i class="dot" :class="{ orange: t === 'UWB' }"></i
            >{{ t === "BL" ? "蓝牙" : t }}
          </button>
          <button
            :class="{ active: viewMode }"
            @click="viewMode ? exitViews() : showView()"
            title="点图上传照片"
          >
            <Camera />现场照片{{ p.state.views?.length || "" }}
          </button>
          <input
            ref="picker"
            hidden
            type="file"
            accept="image/*"
            aria-label="上传现场照片"
            @change="addPhoto"
          />
          <span class="vr"></span
          ><button title="撤销" :disabled="!history.length" @click="undo()">
            <Undo2 /></button
          ><button title="重做" :disabled="!future.length" @click="undo(false)">
            <Redo2 />
          </button>
          <div class="fill"></div>
          <small class="desktop"
            >{{ p.info.floor || "全景" }}　{{
              p.info.metric
                ? (p.info.estimate ? "估算 " : "") +
                  p.info.frame[2].toFixed(2) +
                  " px/m"
                : "比例待核"
            }}</small
          >
        </div>
        <div class="workspace">
          <div class="drawing">
            <Board
              ref="board"
              :focused="focused"
              :changes="changes"
              :readonly="!canEdit"
              :p="p"
              :mode="mode"
              :selected="sel"
              :active-view="viewId"
              @photo="showView"
              :marks="marks"
              :show-scene="overlay"
              @hint="
                (value) => {
                  if (p?.info.cad) {
                    p.info.cad.suggested = value[0];
                    p.info.cad.evidence = value[1];
                  }
                }
              "
              @overlay="overlay = !overlay"
              @pick="sel = $event"
              @place="place"
              @move="move"
            />
            <div class="status">
              <span>{{ hint[mode] || "拖动点位调整位置" }}</span><b
                >BL {{ bl }}　UWB {{ p.state.points.length - bl }}</b
              >
            </div>
          </div>
          <section class="inspector">
            <ViewPanel
              v-if="viewMode"
              :p="p"
              :current="currentView"
              :mode="mode"
              :editable="canEdit"
              @close="exitViews"
              @mode="mode = $event"
              @more="currentView && askPhoto(currentView.xy)"
              @pick="showView"
              @set="changeView"
              @remove="removeView"
            />
            <template v-else>
              <div class="panelTop">
                <Sparkles /><b>{{ localMode ? "离线作业" : "规划助手" }}</b
                ><span class="fill"></span
                ><small>{{
                  step === 3 ? "复核" : "0" + (step + 1) + " / 03"
                }}</small>
              </div>
              <div class="progress">
                <i :style="{ width: ((step + 1) / 3) * 100 + '%' }"></i>
              </div>
              <section v-if="step === 0 && canPlan">
                <h2>从这里开始</h2>
                <button
                  v-if="p.info.metric || canUseUnit"
                  class="primary wide"
                  :disabled="busy"
                  @click="plan(true)"
                >
                  {{
                    canUseUnit
                      ? "按 " + p.info.cad?.suggested + " 米/单位一键初排"
                      : "一键初排"
                  }}
                  <ChevronRight />
                </button>
                <button
                  :class="
                    p.info.metric || canUseUnit ? 'lineBtn' : 'primary wide'
                  "
                  @click="manual()"
                >
                  直接看图和手动布点
                </button>
                <button
                  class="lineBtn"
                  @click="
                    step = 1;
                    mode = 'select';
                  "
                >
                  选择定位目标 <ChevronRight />
                </button>
                <p v-if="canUseUnit && dirty">
                  将先保存现场记录，重新识图会重置道路选择。
                </p>
                <p v-if="p.info.metric || canUseUnit">
                  {{
                    canUseUnit ? p.info.cad?.evidence + "。" : ""
                  }}快速试排蓝牙道路，保存前可调整。照片可随时添加。
                </p>
                <details>
                  <summary>
                    识别结果 · 道路 {{ p.info.scene.道路.length }} 段，建筑
                    {{ p.info.scene.建筑.length }} 处
                  </summary>
                  <p>
                    {{
                      p.info.demo ? "这是一张合成示范图。" : "已完成本地识图。"
                    }}{{
                      p.info.pages > 1
                        ? "第 " + p.info.page + " / " + p.info.pages + " 页。"
                        : ""
                    }}点击识别图层查看候选。
                  </p>
                  <p
                    v-if="
                      p.info.scene.道路.some((r) => r.证据?.includes('含弧'))
                    "
                    class="advice"
                  >
                    发现带圆弧的折线，已提取直段。请在道路范围中定位核对，转弯部分需另查。
                  </p>
                  <div class="stats">
                    <div v-for="k in ['道路', '建筑', '墙线', '楼梯']">
                      <b>{{ p.info.scene[k].length }}</b><small>{{ k }}</small>
                    </div>
                  </div>
                </details>
                <details
                  :open="!p.info.metric && !p.info.demo && !canUseUnit"
                  v-if="
                    !p.info.demo && (!p.state.points.length || !p.info.metric)
                  "
                >
                  <summary>
                    <Ruler />{{ p.info.metric ? "重新标定" : "补充比例" }}
                  </summary>
                  <template v-if="['.dwg', '.dxf'].includes(p.ext)"
                    ><p v-if="p.info.cad" class="advice">
                      {{
                        p.ext === ".dwg"
                          ? "本机 AutoCAD 已转换 DWG"
                          : "已读取 DXF"
                      }}
                      · {{ p.info.cad.space }}<br />
                      {{
                        p.info.cad.evidence +
                        (p.info.cad.suggested
                          ? "，建议 " +
                            p.info.cad.suggested +
                            " 米/单位，请核实模型尺寸。"
                          : "")
                      }}
                    </p>
                    <button
                      v-if="p.info.cad?.suggested"
                      @click="
                        unit = String(p.info.cad.suggested);
                        mode = 'select';
                        marks = [];
                        space = p.info.cad.space;
                        calibrate();
                      "
                    >
                      {{
                        dirty
                          ? "保存修改并采用建议单位"
                          : "采用建议单位并重新识图"
                      }}
                    </button>
                    <label
                      >空间<input
                        v-model="space"
                        list="cad-spaces"
                        @input="
                          marks = [];
                          mode = 'select';
                        "
                    /></label>
                    <datalist id="cad-spaces">
                      <option
                        v-for="s in p.info.cad?.spaces"
                        :value="s"
                      /></datalist
                    ><label
                      >每图单位米<input
                        v-model="unit"
                        type="number"
                        @input="
                          marks = [];
                          mode = 'select';
                        "
                        step="any"
                        placeholder="毫米图填 0.001" /></label
                  ></template>
                  <template
                    v-if="
                      !p.info.cad
                        ? !['.dwg', '.dxf'].includes(p.ext)
                        : space === p.info.cad.space
                    "
                    ><button
                      @click="
                        mode = 'mark';
                        marks = [];
                      "
                    >
                      点选已知线段 · {{ marks.length }} / 2</button
                    ><label v-if="mode === 'mark'"
                      >实际长度（米）<input
                        type="number"
                        v-model.number="length" /></label
                  ></template>
                  <button @click="calibrate" class="lineBtn">
                    {{ dirty ? "保存修改并重新识图" : "重新识图" }}
                  </button>
                </details>
                <details>
                  <summary><Info />识图说明</summary>
                  <p v-for="n in p.info.warnings">{{ n }}</p>
                </details>
              </section>
              <section v-if="step === 1">
                <h2>你想了解什么？</h2>
                <button
                  v-for="g in goals"
                  class="option"
                  :class="{ picked: intent.goal === g[0] }"
                  @click="
                    intent.goal = g[0];
                    dirty = true;
                  "
                >
                  <span
                    >{{ g[1] }}<small>{{ g[2] }}</small></span
                  ><Check v-if="intent.goal === g[0]" />
                </button>
                <h3>优先考虑</h3>
                <div class="segments">
                  <button
                    v-for="b in budgets"
                    :class="{ active: intent.preference === b[0] }"
                    @click="
                      intent.preference = b[0];
                      dirty = true;
                    "
                  >
                    {{ b[1] }}
                  </button>
                </div>
                <button class="primary wide" @click="suggest">
                  查看推荐方案 <ChevronRight />
                </button>
              </section>
              <section v-if="step === 2">
                <h2>确认部署方式</h2>
                <button
                  class="primary wide"
                  :disabled="busy"
                  @click="plan(false)"
                >
                  生成初排方案
                </button>
                <button class="lineBtn" @click="manual()">
                  跳过，直接编辑
                </button>

                <div class="advice" v-if="guidance" aria-live="polite">
                  <strong>{{ guidance.message }}</strong>
                  <p>{{ guidance.reason }}</p>
                  <button
                    v-if="guidance.action === 'scale'"
                    @click="
                      step = 0;
                      overlay = false;
                    "
                  >
                    返回图纸标定
                  </button>
                </div>
                <button
                  v-for="g in schemes"
                  class="option"
                  :class="{ picked: intent.method === g[0] }"
                  @click="
                    intent.method = g[0];
                    mode = 'select';
                    marks = [];
                    dirty = true;
                  "
                >
                  <span
                    >{{ g[1] }} <em v-if="recommended === g[0]">推荐</em
                    ><small>{{ g[2] }}</small></span
                  ><Check v-if="intent.method === g[0]" />
                </button>
                <template v-if="intent.method !== 'UWB'"
                  ><h3>道路范围</h3>
                  <p
                    v-if="p.info.cad && p.info.scene.道路.length"
                    class="advice"
                  >
                    CAD
                    可能包含详图和场外道路。请先点「定位」核实范围，再勾选要布点的路段。隐藏图层不会取消选择。
                  </p>
                  <p v-if="!p.info.scene.道路.length">
                    未识别到可靠道路。请核对标定后，可标出直路的中心线与实测净宽。
                  </p>
                  <details :open="!p.info.scene.道路.length">
                    <summary>
                      补画直路 · {{ intent.traces?.length || 0 }} 段
                    </summary>
                    <p>
                      在中心线上依次点两端。交叉路口先留空，再手动核对拐角。
                    </p>
                    <button
                      class="lineBtn"
                      v-if="mode !== 'trace'"
                      @click="
                        marks = [];
                        mode = 'trace';
                      "
                    >
                      点选中心线
                    </button>
                    <template v-else
                      ><label
                        >实测净宽（米）<input
                          type="number"
                          v-model.number="roadWidth"
                          min="2.4"
                          max="35"
                      /></label>
                      <button
                        @click="addTrace"
                        :disabled="
                          marks.length !== 2 ||
                          !(roadWidth >= 2.4 && roadWidth <= 35)
                        "
                      >
                        确认路段 · {{ marks.length }} / 2</button
                      ><button
                        @click="
                          marks = [];
                          mode = 'select';
                        "
                      >
                        取消
                      </button></template
                    >
                    <button
                      v-for="(r, i) in intent.traces"
                      @click="
                        checkpoint();
                        intent.traces?.splice(i, 1);
                      "
                    >
                      手绘{{ i + 1 }} · {{ r.width }} m <Trash2 />
                    </button>
                  </details>
                  <details v-if="experience">
                    <summary>
                      工程经验 · {{ experience.samples }} 张其他图纸
                    </summary>
                    <p v-for="(v, k) in experience.stats">
                      {{ k === "wide" ? "双侧" : "交错" }} · {{ v.n }} 份{{
                        v.median !== null
                          ? "，典型间距 " + v.median + " 米"
                          : "，样本不足"
                      }}{{ v.recommend ? "，建议试算 9 米上限" : "" }}
                    </p>
                    <p v-if="!canApply">沿用默认 8–10 米，未调整规范。</p>
                    <label v-else class="apply"
                      ><input
                        type="checkbox"
                        v-model="intent.useExperience"
                        @change="dirty = true"
                      />同意对有建议的路型试算</label
                    >
                  </details>
                  <p v-if="guidance && p.info.scene.道路.length">
                    较强 {{ guidance.strong }} 段 · 待辨认
                    {{ guidance.pending }} 段
                  </p>
                  <div class="roads">
                    <div
                      class="roadLine"
                      v-for="r in p.info.scene.道路"
                      :key="r.编号"
                      :class="{ checking: focused === r.编号 }"
                    >
                      <label
                        ><input
                          type="checkbox"
                          v-model="intent.roads"
                          :value="r.编号"
                          @change="toggleRoad(r.编号)"
                        />{{ r.编号 }} ·
                        {{ (intent.widths?.[r.编号] ?? r.净宽).toFixed(2) }}
                        {{ p.info.metric ? "m" : "单位"
                        }}<small>{{ r.等级 }}</small></label
                      >
                      <button
                        :aria-label="'定位 ' + r.编号"
                        @click="locate(r.编号)"
                      >
                        定位
                      </button>
                    </div>
                  </div>
                  <div class="advice" v-if="focusedRow">
                    <strong
                      >{{ focusedRow.编号 }} ·
                      {{ focusedRow.证据 || "示范边线" }}</strong
                    >
                    <p v-if="p.info.metric">
                      图上净宽 {{ focusedRow.净宽.toFixed(2) }} 米 ·
                      {{
                        (intent.widths?.[focused] ?? focusedRow.净宽) >= 10
                          ? "两侧安装"
                          : "两侧交错"
                      }}
                    </p>
                    <label
                      v-if="p.info.metric && intent.roads.includes(focused)"
                      >实测净宽（米）<input
                        type="number"
                        min="2.4"
                        max="35"
                        step="any"
                        :key="focused"
                        placeholder="选填，保留原中心线"
                        :value="intent.widths?.[focused]"
                        @change="setWidth(focused, $event)"
                    /></label></div
                ></template>
                <template v-if="intent.method !== 'BL'"
                  ><h3>重点区域 · UWB TOF</h3>
                  <p>
                    只在确认的分区内选站。卡片高度假设 1.4 米，二维采样步长 2
                    米。
                  </p>
                  <div class="segments">
                    <button
                      @click="mode = 'area'"
                      :class="{ active: mode === 'area' }"
                    >
                      圈选 {{ intent.area.length }} 点</button
                    ><button
                      @click="mode = 'sites'"
                      :class="{ active: mode === 'sites' }"
                    >
                      候选 {{ intent.sites.length }} 站
                    </button>
                  </div>
                  <label
                    >安装高度（米）<input
                      type="number"
                      v-model.number="intent.height"
                      @input="dirty = true"
                  /></label>
                  <button
                    @click="
                      checkpoint();
                      intent.sites = [];
                      intent.area = [];
                    "
                  >
                    清除选区与候选站
                  </button></template
                >
                <button
                  class="lineBtn"
                  v-if="!guidance && !advising"
                  @click="step = 1"
                >
                  重新获取建议
                </button>
              </section>
              <section v-if="step === 3">
                <div v-if="regionCount && !item" class="advice">
                  图中有相似区域，当前仅试排一组
                  <div class="segments">
                    <button
                      v-for="n in regionCount"
                      :class="{ active: n === regionIndex + 1 }"
                      :disabled="busy"
                      @click="
                        n === regionIndex + 1
                          ? board?.fitPoints()
                          : plan(true, n - 1)
                      "
                    >
                      图面 {{ n }}
                    </button>
                  </div>
                </div>
                <div
                  class="advice"
                  v-if="draftHint || (!p.info.metric && !item)"
                >
                  {{ draftHint || "比例待核，可先补点或拍照。"
                  }}<button
                    v-if="canPlan && !p.info.metric"
                    @click="
                      sel = '';
                      step = 0;
                    "
                  >
                    补充比例
                  </button>
                </div>
                <details
                  class="advice"
                  v-if="!item && notes.some((n) => n.startsWith('待补 · '))"
                >
                  <summary>
                    部分初排 ·
                    {{
                      notes.filter((n) => n.startsWith("待补 · ")).length
                    }}
                    项待补
                  </summary>
                  <p v-for="n in notes.filter((n) => n.startsWith('待补 · '))">
                    {{ n.slice(5) }}
                  </p>
                  <button
                    v-if="canPlan"
                    @click="
                      step = 2;
                      overlay = true;
                    "
                  >
                    补充范围
                  </button>
                </details>
                <details v-if="concerns.length" open>
                  <summary>现场提醒 · {{ concerns.length }}</summary>
                  <button v-for="v in concerns" @click="showView(v.id)">
                    {{ v.label }} · {{ nearestSite(p, v) || "查看照片" }}
                  </button>
                </details>
                <div v-if="comparison && !dirty" class="compare">
                  <div class="row">
                    <b>R{{ comparison }} → R{{ p.revision }}</b
                    ><button
                      @click="
                        comparison = undefined;
                        changes = [];
                      "
                    >
                      <X />
                    </button>
                  </div>
                  <p>
                    共 {{ changes.length }} 个点位变更 ·
                    绿圈新增，红圈删除，橙圈调整
                  </p>
                  <details v-if="changes.length">
                    <summary>变更明细</summary>
                    <p v-for="c in changes">
                      {{ c.id }} · {{ c.flags.join("、") }}
                      {{ c.meters === null ? "" : c.meters + " m" }}
                    </p>
                  </details>
                  <a
                    class="lineBtn"
                    v-if="p.info.metric && p.state.points.length"
                    :href="
                      '/api/' +
                      route() +
                      '/export?base=' +
                      comparison +
                      '&revision=' +
                      p.revision
                    "
                    ><FileDown />导出图纸和清单</a
                  >
                  <template v-if="['admin', 'lead'].includes(user?.role || '')">
                    <button
                      class="lineBtn"
                      v-if="experience?.current"
                      @click="review(true)"
                    >
                      撤回已复核经验
                    </button>
                    <button
                      v-else-if="comparison < p.revision"
                      class="lineBtn"
                      @click="review()"
                    >
                      复核并加入经验库
                    </button>
                  </template>
                </div>
                <template v-if="item"
                  ><h2>{{ item.id }}</h2>
                  <small>{{ item.kind }} · {{ item.floor }}</small>
                  <Field
                    :site="item"
                    :key="item.id"
                    :editable="canEdit"
                    @patch="patch"
                  /><label v-if="canEdit"
                    >备注<input
                      v-model="item.note"
                      @input="dirty = true"
                      maxlength="320"
                  /></label>
                  <p>
                    {{
                      p.info.cad
                        ? "CAD 坐标　" + rawPosition(item.xy)
                        : "底图像素　" +
                          item.xy.map((x) => x.toFixed(1)).join(" , ")
                    }}
                  </p>
                  <button v-if="canEdit" class="danger" @click="remove">
                    <Trash2 />删除点位
                  </button></template
                >
                <template v-else
                  ><h2>方案复核</h2>
                  <div class="stats">
                    <div>
                      <b>{{ bl }}</b><small>蓝牙信标</small>
                    </div>
                    <div>
                      <b>{{ p.state.points.length - bl }}</b><small
                        >UWB 基站</small
                      >
                    </div>
                  </div>
                  <details v-if="experience">
                    <summary>
                      经验库 · {{ experience.samples }} 张其他图纸
                    </summary>
                    <p>
                      同组织已复核并去重的图纸。{{
                        experience.current
                          ? "当前版本已收录。"
                          : "当前版本未收录。"
                      }}
                    </p>
                    <p v-for="(v, k) in experience.changes">
                      {{ k }} · {{ v }} 个点
                    </p>
                  </details>
                  <p>
                    已安装
                    {{ p.state.points.filter((x) => x.installed).length }} /
                    {{ p.state.points.length }} · 绿色标记
                  </p>
                  <p>
                    点击点位查看属性，拖动调整位置。初排和手动修改需现场复核。
                  </p>
                  <details v-if="notes.length">
                    <summary>待核 {{ notes.length }} 项</summary>
                    <p v-for="n in notes">{{ n }}</p>
                  </details></template
                >
                <label v-if="canEdit"
                  >本次点位变更原因<select
                    class="editCause"
                    v-model="p.state.cause"
                  >
                    <option v-for="x in causes">{{ x }}</option>
                  </select></label
                >
                <label v-if="canEdit"
                  >版本说明<input v-model="reason" maxlength="200"
                /></label>
                <button
                  v-if="canPlan"
                  class="lineBtn"
                  @click="
                    sel = '';
                    step = 0;
                    mode = 'select';
                  "
                >
                  返回规划助手
                </button>
              </section>
              <button
                v-if="step === 1 || step === 2"
                @click="
                  step--;
                  marks = [];
                  mode = 'select';
                  overlay = false;
                "
              >
                <ArrowLeft />上一步
              </button>
            </template>
          </section>
        </div></template
      >
    </main>
    <dialog ref="offlineDialog">
      <button class="close" @click="offlineDialog?.close()"><X /></button>
      <h2>离线作业</h2>
      <p>
        仅保存一份加密副本。请使用独立口令，遗失后无法找回。更换设备或清理浏览器将丢失副本。
      </p>
      <input
        type="password"
        placeholder="离线口令，至少 10 位"
        autocomplete="new-password"
        v-model="pin"
      />
      <template v-if="hasDraft"
        ><button class="primary wide" @click="unlock()">解锁副本</button
        ><button class="danger" @click="clearDraft">
          删除本机副本
        </button></template
      >
      <button
        v-else
        class="primary wide"
        :disabled="!p || !canEdit || dirty || pin.length < 10"
        @click="unlock(true)"
      >
        下载已保存版本
      </button>
    </dialog>
    <dialog ref="teamDialog">
      <button class="close" @click="teamDialog?.close()"><X /></button
      ><Team v-if="user?.role === 'admin' && user.team" :user="user" />
    </dialog>
    <Acceptance
      v-if="p && !localMode && ['admin', 'lead'].includes(user?.role || '')"
      ref="acceptPanel"
      @decision="p.acceptance = $event"
      :project="p"
      :admin="user?.role === 'admin'"
    />
    <dialog ref="logDialog">
      <div class="row">
        <h2>版本记录</h2>
        <button @click="logDialog?.close()"><X /></button>
      </div>
      <p>
        恢复会新增一个版本，保留原记录。确认仅标记设计基准。保存后选一个版本与当前图对比并导出。
      </p>
      <button
        v-if="['admin', 'lead'].includes(user?.role || '')"
        class="lineBtn"
        :disabled="dirty"
        @click="acceptProject"
      >
        项目验收与训练授权
      </button>
      <p v-if="dirty">请先保存本次修改。</p>
      <div v-for="r in revisions" class="record">
        <b>R{{ r.number }}　{{ r.reason }}</b> <em v-if="r.approved">已确认</em>
        <div>
          <small
            >{{ r.by }} · {{ new Date(r.changed * 1000).toLocaleString() }} ·
            {{ r.total }} 点</small
          >
        </div>
        <button :disabled="dirty" @click="compare(r.number)">对比与导出</button>
        <button
          v-if="
            ['admin', 'lead', 'design'].includes(user?.role || '') &&
            r.number !== p?.revision
          "
          @click="revisionAction(r.number, 'restore')"
        >
          恢复此版
        </button>
        <button
          v-if="
            ['admin', 'lead'].includes(user?.role || '') &&
            r.total &&
            !r.approved
          "
          @click="revisionAction(r.number, 'approve')"
        >
          确认设计
        </button>
      </div>
    </dialog>
    <dialog ref="cadDialog">
      <template v-if="p">
        <div class="row">
          <h2>CAD 图纸 · R{{ p.revision }}</h2>
          <button @click="cadDialog?.close()"><X /></button>
        </div>
        <p>只处理副本，原图不变。网页中隐藏的图层仍保留。</p>
        <button
          class="lineBtn"
          v-if="user?.desktopCad"
          @click="cadAction('open_source')"
        >
          用 AutoCAD 打开原图副本
        </button>
        <p v-if="!canMark">
          {{
            dirty
              ? "请先保存当前修改。"
              : !p.info.cad
                ? "旧项目缺少坐标信息，请用原图新建 CAD 项目。"
                : "标定 Model 空间并保存点位后可导出。"
          }}
        </p>
        <template v-else>
          <p>
            将 {{ p.state.points.length }} 个已保存点位写入独立图层并回读校验。
          </p>
          <button class="primary wide" @click="cadAction('download')">
            下载带点位的 {{ p.ext.slice(1).toUpperCase() }}
          </button>
          <button
            v-if="user?.desktopCad"
            class="lineBtn"
            @click="cadAction('open_marked')"
          >
            用 AutoCAD 打开带点副本
          </button>
        </template>
        <p v-if="user?.desktopCad">
          仅打开可信图纸。副本保存在本机数据目录的 cad-open
          文件夹，桌面修改不会自动同步回来。
        </p>
      </template>
    </dialog>
    <dialog ref="upload" @close="error = ''">
      <form @submit.prevent="create()">
        <div class="row">
          <h2>新建项目</h2>
          <button type="button" @click="upload?.close()"><X /></button>
        </div>
        <label
          >选择平面图<input
            type="file"
            accept=".dwg,.dxf,.jpg,.jpeg,.png,.pdf"
            @change="choose(($event.target as HTMLInputElement).files?.[0])"
        /></label>
        <p>{{ file?.name || "DWG 需要本机 AutoCAD，其他系统请用 DXF。" }}</p>
        <label>项目名称<input v-model="title" maxlength="96" required /></label>
        <label v-if="file?.name.match(/\.pdf$/i)"
          >页码<input type="number" v-model.number="page" min="1"
        /></label>
        <template v-if="file?.name.match(/\.dw[gxf]$|\.dxf$/i)"
          ><label>空间<input v-model="space" /></label
          ><label
            >每图单位米（未知可留空）<input
              type="number"
              step="any"
              v-model="unit" /></label
        ></template>
        <p v-if="error" class="danger">{{ error }}</p>
        <button class="primary wide" :disabled="!file || busy">
          {{ busy ? "正在识别…" : "上传并识图" }}
        </button>
      </form>
    </dialog>
    <div
      class="message"
      role="status"
      v-if="busy || error || toast"
      :class="{ bad: error }"
    >
      <LoaderCircle v-if="busy" class="spin" />{{
        busy ? "正在处理…" : error || toast
      }}<button v-if="error" @click="error = ''"><X /></button>
    </div>
  </div>
</template>
