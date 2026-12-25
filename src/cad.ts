import Konva from "konva";
import { api, type Project, type XY } from "./types";
type Label = [number, number, number, number, number, string];
type Layer = { name: string; paths: number[][]; texts: Label[]; snaps: XY[] };
export async function readDrawing(p: Project) {
  const result: {
    layers: Layer[];
    skipped: number;
    unitHint?: [number | null, string];
  } = await api("projects/" + p.id + "/vectors?revision=" + p.revision);
  const layers = result.layers.map(({ name, paths, texts, snaps }) => {
    const path = new Path2D();
    for (const pts of paths) {
      path.moveTo(pts[0], pts[1]);
      for (let i = 2; i < pts.length; i += 2) path.lineTo(pts[i], pts[i + 1]);
    }
    return { name, path, texts, snaps };
  });
  return { skipped: result.skipped, layers, unitHint: result.unitHint };
}
export type Drawing = Awaited<ReturnType<typeof readDrawing>>;
export function vectors(
  doc: Drawing,
  hidden: Set<string>,
  u: number,
  [w, h]: XY,
  dim: boolean,
) {
  const visible = doc.layers.filter((l) => !hidden.has(l.name));
  return new Konva.Shape({
    listening: false,
    sceneFunc(ctx) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, w, h);
      ctx.clip();
      ctx.setAttr("fillStyle", "#fff");
      ctx.fillRect(0, 0, w, h);
      ctx.setAttr("strokeStyle", dim ? "#9caebb" : "#425769");
      ctx.setAttr("lineWidth", 0.85 * u);
      ctx.setAttr("lineJoin", "round");
      for (const l of visible) ctx.stroke(l.path);
      ctx.setAttr("fillStyle", dim ? "#677985" : "#112e42");
      ctx.setAttr("font", '20px "Microsoft YaHei", "PingFang SC", sans-serif');
      for (const l of visible)
        for (const [x, y, size, angle, anchor, t] of l.texts) {
          if (size < 1.4 * u) continue;
          ctx.save();
          ctx.translate(x, y);
          ctx.rotate(angle);
          ctx.scale(size / 18, size / 18);
          ctx.setAttr(
            "textAlign",
            ["left", "center", "right"][(anchor - 1) % 3],
          );
          const lines = t.split("\n");
          const off =
            anchor <= 3
              ? 16
              : anchor <= 6
                ? 7 - (lines.length - 1) * 12
                : -(lines.length - 1) * 24;
          lines.forEach((text, i) => ctx.fillText(text, 0, off + i * 24));
          ctx.restore();
        }
      ctx.restore();
    },
  });
}
export function nearest(
  doc: Drawing,
  hidden: Set<string>,
  pt: XY,
  u: number,
  [w, h]: XY,
) {
  let dist = (8 * u) ** 2,
    chosen = pt;
  for (const layer of doc.layers)
    if (!hidden.has(layer.name))
      for (const q of layer.snaps) {
        const d = (pt[0] - q[0]) ** 2 + (pt[1] - q[1]) ** 2;
        if (d < dist && q[0] >= 0 && q[1] >= 0 && q[0] < w && q[1] < h) {
          dist = d;
          chosen = q;
        }
      }
  return chosen;
}
