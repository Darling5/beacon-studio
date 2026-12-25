import type { XY, Project } from "./types";
export type View = {
  id: string;
  xy: XY;
  target?: XY | null;
  label: string;
  note: string;
  floor: string;
  asset?: string;
  image?: string;
};
export const viewSrc = (p: Project, v: View) =>
  v.image || "/api/projects/" + p.id + "/views/" + v.asset;
export function nearestSite(p: Project, v: View) {
  const xy = v.target || v.xy;
  let distance = Infinity,
    id = "";
  for (const pt of p.state.points) {
    if (pt.floor !== v.floor) continue;
    const d = Math.hypot(pt.xy[0] - xy[0], pt.xy[1] - xy[1]);
    if (d < distance) {
      id = pt.id;
      distance = d;
    }
  }
  if (!id || !p.info.metric || distance > 10 * p.info.frame[2]) return "";
  return (
    id +
    (p.info.metric
      ? " · " + (distance / p.info.frame[2]).toFixed(1) + " 米"
      : "")
  );
}
export async function compress(file: File) {
  const img = await createImageBitmap(file);
  try {
    const c = document.createElement("canvas");
    const ctx = c.getContext("2d")!;
    for (const max of [1600, 1280, 960, 720]) {
      const k = Math.min(1, max / Math.max(img.width, img.height));
      c.width = Math.max(1, Math.round(img.width * k));
      c.height = Math.max(1, Math.round(img.height * k));
      ctx.drawImage(img, 0, 0, c.width, c.height);
      const jpeg = c.toDataURL("image/jpeg", 0.84);
      if (jpeg.length < 1100000) return jpeg;
    }
    throw Error("照片过大");
  } finally {
    img.close();
  }
}
export async function offlineViews(p: Project) {
  const result = [];
  for (const v of p.state.views || []) {
    if (!v.asset) {
      result.push(v);
      continue;
    }
    const r = await fetch(viewSrc(p, v));
    if (!r.ok) throw Error("现场照片下载失败，请重新下载");
    const blob = await r.blob();
    const cached = await new Promise<string>((resolve, reject) => {
      const f = new FileReader();
      f.onload = () => resolve(String(f.result));
      f.onerror = reject;
      f.readAsDataURL(blob);
    });
    result.push({ ...v, image: cached });
  }
  return result;
}
