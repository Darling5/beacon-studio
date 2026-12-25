export type XY = [number, number];
export type Change = {
  id: string;
  flags: string[];
  before: XY | null;
  after: XY | null;
  meters: number | null;
};
export type Site = {
  id: string;
  kind: "BL" | "UWB";
  xy: XY;
  floor: string;
  note: string;
  installed?: boolean;
  device?: string;
  photo?: string;
};
export type Intent = {
  traces?: { ends: XY[]; width: number }[];
  useExperience?: boolean;
  goal: string;
  preference: string;
  method: string;
  roads: string[];
  widths?: Record<string, number>;
  area: XY[];
  sites: XY[];
  height: number;
};
export type Row = {
  编号: string;
  净宽: number;
  坐标: XY[];
  等级: string;
  证据: string;
};
export type Project = {
  base?: string;
  acceptance?: string;
  id: string;
  name: string;
  revision: number;
  ext: string;
  info: {
    size: XY;
    frame: [number, number, number];
    cad?: {
      space: string;
      spaces: string[];
      unit: number | null;
      header: number;
      evidence: string;
      suggested: number | null;
    };
    scene: Record<string, Row[]>;
    warnings: string[];
    estimate: boolean;
    metric: boolean;
    floor: string;
    demo: boolean;
    page: number;
    pages: number;
  };
  state: {
    run?: string;
    cause?: string;
    points: Site[];
    views?: import("./views").View[];
    intent: Intent;
    notes?: string[];
  };
};
export type User = {
  name: string;
  role: string;
  team: boolean;
  desktopCad?: boolean;
  version: string;
  org: string;
};
export type Summary = {
  name: string;
  id: string;
  revision: number;
  total: number;
};
export const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x));
export async function api(path: string, method = "GET", data?: unknown) {
  const form = data instanceof FormData;
  const r = await fetch("/api/" + path, {
    method,
    headers: {
      "X-Studio": "1",
      ...(!form && data ? { "Content-Type": "application/json" } : {}),
    },
    body: form ? data : JSON.stringify(data),
  });
  const body = await r.json();
  if (!r.ok)
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : body.detail?.[0]?.msg || "请求失败",
    );
  return body;
}
