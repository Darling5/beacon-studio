<script setup lang="ts">
import Konva from "konva";
import { shallowRef, computed } from "vue";
import { readDrawing, nearest, vectors, type Drawing } from "./cad";
const doc = shallowRef<Drawing>();
const panel = ref(false),
  snap = ref(false),
  hidden = ref(new Set<string>()),
  filter = ref(""),
  cadStatus = ref("");
const listed = computed(() =>
  doc.value?.layers.filter((l) =>
    l.name.toLowerCase().includes(filter.value.toLowerCase()),
  ),
);
function toggle(name: string) {
  if (hidden.value.has(name)) hidden.value.delete(name);
  else hidden.value.add(name);
  paint();
}
let ticket = 0;
async function refreshDrawing() {
  const id = ++ticket;
  doc.value = undefined;
  panel.value = false;
  hidden.value.clear();
  filter.value = "";
  snap.value = false;
  cadStatus.value = "";
  if (props.p.base || ![".dwg", ".dxf"].includes(props.p.ext)) return;
  if (!props.p.info.cad) {
    cadStatus.value = "旧版简图 · 请用原图新建项目";
    return;
  }
  cadStatus.value = "读取 CAD…";
  try {
    const d = await readDrawing(props.p);
    if (id !== ticket) return;
    doc.value = d;
    if (d.unitHint) emit("hint", d.unitHint);
    cadStatus.value = "";
    paint();
  } catch (e) {
    if (id === ticket) cadStatus.value = "矢量图不可用 · 简图";
  }
}
function snapped(pt: XY) {
  if (!snap.value || !doc.value) return pt;
  return nearest(
    doc.value,
    hidden.value,
    pt,
    1 / stage.scaleX(),
    props.p.info.size,
  );
}
let marker: Konva.Rect | undefined;
function indicate(pt?: XY) {
  if (!marker) return;
  const q = pt && snapped(pt);
  marker.visible(!!q && q !== pt);
  if (q) marker.position({ x: q[0], y: q[1] });
}

import { onMounted, ref, watch, onBeforeUnmount } from "vue";
import type { Change, Project, XY } from "./types";
import { Plus, Minus, Maximize, Layers3 } from "lucide-vue-next";
const props = defineProps<{
  changes: Change[];
  focused: string;
  p: Project;
  mode: string;
  selected: string;
  activeView?: string;
  marks: XY[];
  showScene: boolean;
  readonly: boolean;
}>();
const emit = defineEmits<{
  pick: [id: string];
  photo: [id: string];
  move: [id: string, xy: XY];
  place: [xy: XY];
  overlay: [];
  hint: [value: [number | null, string]];
}>();
const box = ref<HTMLDivElement>(),
  zoom = ref(100),
  failed = ref(false);
let stage: Konva.Stage,
  layer: Konva.Layer,
  resize: ResizeObserver,
  base: HTMLImageElement,
  fit = 1;
function reset() {
  if (!stage) return;
  const [w, h] = props.p.info.size;
  fit = Math.min(stage.width() / w, stage.height() / h) * 0.97;
  stage.scale({ x: fit, y: fit });
  stage.position({
    x: (stage.width() - w * fit) / 2,
    y: (stage.height() - h * fit) / 2,
  });
  zoom.value = 100;
  paint();
}
function magnify(factor: number, point?: { x: number; y: number }) {
  const center = point || { x: stage.width() / 2, y: stage.height() / 2 };
  const s = stage.scaleX(),
    k = Math.max(
      fit * 0.45,
      Math.min(fit * (doc.value ? 100 : 18), s * factor),
    );
  stage.position({
    x: center.x - ((center.x - stage.x()) * k) / s,
    y: center.y - ((center.y - stage.y()) * k) / s,
  });
  stage.scale({ x: k, y: k });
  zoom.value = Math.round((k / fit) * 100);
  paint();
}
function locate(id: string) {
  const r = props.p.info.scene.道路.find((q) => q.编号 === id);
  if (!r || !stage) return;
  const [x0, y0, k] = props.p.info.frame,
    [[a, b], [c, d]] = r.坐标;
  const scale = Math.min(
    18 * fit,
    (0.79 * stage.width()) / ((Math.abs(c - a) + r.净宽) * k),
    (0.79 * stage.height()) / ((Math.abs(d - b) + r.净宽) * k),
  );
  stage.scale({ x: scale, y: scale });
  stage.position({
    x: stage.width() / 2 - (x0 + ((a + c) * k) / 2) * scale,
    y: stage.height() / 2 - (y0 - ((b + d) * k) / 2) * scale,
  });
  zoom.value = Math.round((scale / fit) * 100);
  paint();
}
function fitPoints() {
  const pts = props.p.state.points;
  if (!stage || !pts.length) return;
  const xs = pts.map((p) => p.xy[0]),
    ys = pts.map((p) => p.xy[1]);
  const a = Math.min(...xs),
    b = Math.min(...ys),
    c = Math.max(...xs),
    d = Math.max(...ys);
  const k = Math.max(
    fit,
    Math.min(
      16 * fit,
      (stage.width() * 0.77) / Math.max(c - a, 1),
      (stage.height() * 0.74) / Math.max(d - b, 1),
    ),
  );
  stage.scale({ x: k, y: k });
  stage.position({
    x: stage.width() / 2 - ((a + c) * k) / 2,
    y: stage.height() / 2 - ((b + d) * k) / 2,
  });
  zoom.value = Math.round((100 * k) / fit);
  paint();
}
function revealView(id: string) {
  const view = props.p.state.views?.find((v) => v.id === id);
  if (!view || !stage) return;
  const [x, y] = view.xy,
    [a, b] = view.target || view.xy;
  const k = Math.max(
    fit,
    Math.min(
      Math.max(stage.scaleX(), fit * 2),
      (stage.width() * 0.65) / Math.max(1, Math.abs(a - x)),
      (stage.height() * 0.6) / Math.max(1, Math.abs(b - y)),
    ),
  );
  stage.scale({ x: k, y: k });
  stage.position({
    x: stage.width() / 2 - ((x + a) * k) / 2,
    y: stage.height() / 2 - ((y + b) * k) / 2,
  });
  zoom.value = Math.round((100 * k) / fit);
  paint();
}
defineExpose({ locate, fitPoints, revealView });
function paint() {
  if (!stage || !base?.naturalWidth) return;
  const project = props.p,
    data = project.info,
    [w, h] = data.size,
    [x0, y0, k] = data.frame,
    u = 1 / stage.scaleX();
  layer.destroyChildren();
  if (doc.value)
    layer.add(vectors(doc.value, hidden.value, u, data.size, props.showScene));
  else
    layer.add(
      new Konva.Image({
        image: base,
        width: w,
        height: h,
        listening: false,
        shadowBlur: 12 * u,
        shadowColor: "#183142",
        shadowOpacity: 0.14,
      }),
    );
  const line = (pts: XY[], color: string, closed = false) =>
    layer.add(
      new Konva.Line({
        points: pts.flat(),
        closed,
        stroke: color,
        strokeWidth: 2 * u,
        dash: [6 * u, 4 * u],
        fill: closed ? color + "15" : undefined,
        listening: false,
      }),
    );
  const mark = (a: XY, t: string, c: string) => {
    const [x, y] = a;
    layer.add(
      new Konva.Circle({
        x,
        y,
        radius: 5 * u,
        fill: c,
        stroke: "white",
        strokeWidth: 1.4 * u,
        listening: false,
      }),
    );
    layer.add(
      new Konva.Text({
        x: x + 7 * u,
        y: y - 17 * u,
        text: t,
        fontSize: 12 * u,
        fill: c,
        fontStyle: "bold",
        listening: false,
      }),
    );
  };
  const labels: XY[] = [];
  if (props.showScene)
    for (const [key, rows] of Object.entries(data.scene)) {
      for (const r of rows.slice(0, 250)) {
        const pts: XY[] = r.坐标.map(([x, y]) => [x0 + x * k, y0 - y * k]);
        const c =
          key === "道路" ? "#007b69" : key === "墙线" ? "#bb5327" : "#5665a3";
        line(pts, c, key === "建筑");
        if (r.编号 === props.focused || (key === "墙线" && zoom.value < 160))
          continue;
        if (
          !labels.some(
            ([x, y]) =>
              Math.abs(x - pts[0][0]) < 52 * u &&
              Math.abs(y - pts[0][1]) < 19 * u,
          )
        ) {
          labels.push(pts[0]);
          mark(pts[0], r.编号, c);
        }
      }
    }
  const intent = project.state.intent;
  if (props.showScene && props.focused) {
    const row = data.scene.道路.find((q) => q.编号 === props.focused);
    if (row) {
      const pts: XY[] = row.坐标.map(([x, y]) => [x0 + x * k, y0 - y * k]);
      const width = intent.widths?.[row.编号] ?? row.净宽;
      layer.add(
        new Konva.Line({
          points: pts.flat(),
          stroke: "#006fcf",
          opacity: 0.2,
          strokeWidth: width * k,
          listening: false,
        }),
      );
      layer.add(
        new Konva.Line({
          points: pts.flat(),
          stroke: "#0060b8",
          strokeWidth: 3 * u,
          listening: false,
        }),
      );
      mark(pts[0], row.编号, "#00457a");
    }
  }
  for (const [i, t] of (intent.traces || []).entries()) {
    line(t.ends, "#008572");
    mark(t.ends[0], "手绘" + (i + 1) + " · " + t.width + " m", "#007565");
  }
  line(intent.area, "#cc7224", true);
  intent.area.forEach((p, i) => mark(p, String(i + 1), "#b86925"));
  intent.sites.forEach((p, i) => mark(p, "T" + (i + 1), "#8e509f"));
  line(props.marks, "#b03441");
  props.marks.forEach((p, i) => mark(p, i ? "B" : "A", "#b03441"));
  for (const change of props.changes) {
    const a = change.before,
      b = change.after;
    const color = !b ? "#cc3040" : a ? "#bc6800" : "#03a077";
    const [x, y] = (b || a)!;
    if (a && b && change.flags.includes("移位"))
      layer.add(
        new Konva.Arrow({
          points: [...a, ...b],
          stroke: color,
          fill: color,
          strokeWidth: 2 * u,
          pointerLength: 8 * u,
          pointerWidth: 7 * u,
          listening: false,
        }),
      );
    layer.add(
      new Konva.Circle({
        x,
        y,
        radius: 12 * u,
        stroke: color,
        strokeWidth: 3 * u,
        listening: false,
      }),
    );
    if (!b) mark([x, y], change.id, color);
  }
  const dense = project.state.points.length > 100 && stage.scaleX() * k < 2.5;
  for (const pt of project.state.points) {
    const active = pt.id === props.selected,
      color = pt.installed
        ? "#008466"
        : pt.kind === "BL"
          ? "#1665d8"
          : "#dc7921";
    const g = new Konva.Group({
      x: pt.xy[0],
      y: pt.xy[1],
      draggable: !props.readonly && props.mode === "select",
      scaleX: dense && !active ? u * 0.48 : u,
      scaleY: dense && !active ? u * 0.48 : u,
    });
    if (active)
      g.add(
        new Konva.Circle({
          radius: 16,
          stroke: color,
          fill: color + "25",
          strokeWidth: 1.5,
        }),
      );
    g.add(
      new Konva.RegularPolygon({
        sides: pt.kind === "BL" ? 30 : 4,
        radius: pt.kind === "BL" ? 7 : 10,
        stroke: "white",
        strokeWidth: 2,
        fill: color,
        hitStrokeWidth: 14,
        shadowColor: "#1a3855",
        shadowBlur: 4,
        shadowOpacity: 0.32,
      }),
    );
    g.add(new Konva.Circle({ radius: 2, fill: "white", listening: false }));
    if (active || (zoom.value > 170 && !dense))
      g.add(
        new Konva.Text({
          x: -28,
          y: -27,
          width: 56,
          text: pt.id,
          align: "center",
          fontSize: 11,
          fill: "#143353",
          stroke: "white",
          strokeWidth: 3,
          fillAfterStrokeEnabled: true,
          listening: false,
        }),
      );
    g.on("click tap", (e) => {
      e.cancelBubble = true;
      if (["photo", "origin", "aim"].includes(props.mode)) emit("place", pt.xy);
      else emit("pick", pt.id);
    });
    g.on("dragmove", () => indicate([g.x(), g.y()]));
    g.on("dragend", () =>
      emit(
        "move",
        pt.id,
        snapped([
          Math.max(0, Math.min(w - 1, g.x())),
          Math.max(0, Math.min(h - 1, g.y())),
        ]),
      ),
    );
    layer.add(g);
  }
  const directing = ["aim", "origin", "photo"].includes(props.mode);
  for (const [i, v] of (project.state.views || []).entries()) {
    const active = v.id === props.activeView;
    const [x, y] = v.xy;
    const color = active
      ? "#00796b"
      : v.label === "禁装" || v.label === "遮挡"
        ? "#b53a28"
        : "#7345b5";
    if (v.target) {
      const dx = v.target[0] - x,
        dy = v.target[1] - y;
      const k = active
        ? 1
        : Math.min(1, (40 * u) / Math.max(Math.hypot(dx, dy), 1e-9));
      layer.add(
        new Konva.Arrow({
          points: [x, y, x + dx * k, y + dy * k],
          stroke: color,
          fill: color,
          pointerLength: 7 * u,
          pointerWidth: 8 * u,
          strokeWidth: 2 * u,
          listening: false,
        }),
      );
    }
    const labelY = y < 35 * u ? 26 : -26;
    const g = new Konva.Group({
      x,
      y,
      scaleX: u,
      scaleY: u,
      listening: !directing,
    });
    g.add(
      new Konva.Line({
        points: [0, 0, 0, labelY],
        stroke: color,
        strokeWidth: 1.5,
        listening: false,
      }),
    );
    g.add(
      new Konva.Circle({
        radius: 3,
        fill: color,
        stroke: "white",
        strokeWidth: 1,
        listening: false,
      }),
    );
    g.add(
      new Konva.Rect({
        x: -18,
        y: labelY - 11,
        width: 36,
        height: 22,
        cornerRadius: 7,
        fill: color,
        stroke: "#fff",
        strokeWidth: active ? 2 : 1,
      }),
    );
    g.add(
      new Konva.Text({
        x: -18,
        y: labelY - 6,
        width: 36,
        text: "图" + (i + 1),
        fontSize: 12,
        fill: "white",
        align: "center",
        listening: false,
      }),
    );
    g.on("click tap", (e) => {
      e.cancelBubble = true;
      emit("photo", v.id);
    });
    layer.add(g);
  }
  marker = undefined;
  if (doc.value && snap.value) {
    marker = new Konva.Rect({
      width: 12 * u,
      height: 12 * u,
      offsetX: 6 * u,
      offsetY: 6 * u,
      stroke: "#009e77",
      strokeWidth: 2 * u,
      fill: "#0ed99c40",
      listening: false,
      visible: false,
    });
    layer.add(marker);
  }
  layer.batchDraw();
}
function load() {
  if (!stage) return;
  layer.destroyChildren();
  layer.draw();
  failed.value = false;
  const img = (base = new Image());
  img.onload = () => {
    if (img === base) {
      reset();
      if (props.p.info.cad && props.p.state.points.length) fitPoints();
    }
  };
  img.onerror = () => {
    if (img === base) failed.value = true;
  };
  img.src =
    props.p.base ||
    "/api/projects/" + props.p.id + "/map?r=" + props.p.revision;
}
onMounted(() => {
  stage = new Konva.Stage({ container: box.value!, draggable: true });
  layer = new Konva.Layer();
  stage.add(layer);
  stage.on("wheel", (e) => {
    e.evt.preventDefault();
    magnify(e.evt.deltaY > 0 ? 0.86 : 1.16, stage.getPointerPosition()!);
  });
  stage.on("mousemove", () => {
    if (!marker || props.mode === "select" || stage.isDragging()) return;
    const p = stage.getRelativePointerPosition();
    if (p) indicate([p.x, p.y]);
  });
  stage.on("mouseleave dragstart", () => indicate());
  stage.on("click tap", () => {
    const p = stage.getRelativePointerPosition(),
      [w, h] = props.p.info.size;
    if (p && p.x >= 0 && p.y >= 0 && p.x < w && p.y < h)
      emit("place", snapped([p.x, p.y]));
  });
  resize = new ResizeObserver(() => {
    stage.size({
      width: box.value!.clientWidth,
      height: box.value!.clientHeight,
    });
    reset();
  });
  resize.observe(box.value!);
  load();
  refreshDrawing();
});
watch(
  () =>
    JSON.stringify([
      props.p.id,
      props.p.info.cad?.space,
      props.p.info.cad?.unit,
      props.p.info.frame,
      props.p.info.cad ? !!props.p.base : props.p.revision,
    ]),
  () => {
    load();
    refreshDrawing();
  },
);
watch(snap, paint);
watch(
  () => [
    props.focused,
    props.changes,
    props.p.state,
    props.mode,
    props.selected,
    props.activeView,
    props.marks,
    props.showScene,
  ],
  paint,
  { deep: true },
);
onBeforeUnmount(() => {
  ticket++;
  resize?.disconnect();
  stage?.destroy();
});
</script>
<template>
  <section class="board">
    <div
      ref="box"
      class="canvas"
      :style="{ cursor: mode === 'select' ? 'grab' : 'crosshair' }"
    ></div>
    <div class="float top">
      <button @click="emit('overlay')" :class="{ active: showScene }">
        <Layers3 />识别图层
      </button>
      <small v-if="cadStatus">{{ cadStatus }}</small>
      <template v-if="doc">
        <button @click="panel = !panel" :class="{ active: panel }">
          CAD 图层 {{ doc.layers.length - hidden.size }}/{{ doc.layers.length }}
        </button>
        <button
          v-if="!readonly"
          title="直线端点与中点、轻量多段线顶点、圆心和弧端点"
          :aria-pressed="snap"
          :class="{ active: snap }"
          @click="snap = !snap"
        >
          捕捉{{ snap ? "开" : "关" }}
        </button>
      </template>
    </div>
    <div v-if="panel && doc" class="float cadPanel">
      <div class="row">
        <strong>矢量底图</strong><button @click="panel = false">关闭</button>
      </div>
      <small
        >仅影响显示和捕捉。跳过
        {{ doc.skipped }} 个对象，标注和外参请核对原图。</small
      >
      <input v-model="filter" placeholder="搜索图层" />
      <div class="row">
        <button
          @click="
            hidden.clear();
            paint();
          "
        >
          全部显示</button
        ><button
          @click="
            hidden = new Set(doc.layers.map((l) => l.name));
            paint();
          "
        >
          全部隐藏
        </button>
      </div>
      <div class="cadList">
        <label v-for="l in listed" :key="l.name"
          ><input
            type="checkbox"
            :checked="!hidden.has(l.name)"
            @change="toggle(l.name)"
          />{{ l.name }}</label
        >
      </div>
    </div>
    <div class="float legend">
      <i class="dot"></i>蓝牙 <i class="dot orange"></i>UWB
    </div>
    <div class="float zoom">
      <button title="缩小" @click="magnify(0.8)"><Minus /></button
      >{{ zoom }}%<button title="放大" @click="magnify(1.25)"><Plus /></button
      ><button title="适应窗口" @click="reset"><Maximize /></button>
    </div>
    <b v-if="failed" class="float">底图加载失败，请刷新</b>
  </section>
</template>
