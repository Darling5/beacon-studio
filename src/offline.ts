import { get, set, del } from "idb-keyval";
import type { Project, User } from "./types";
type Draft = { user: User; project: Project; reason: string };
const id = "beacon-offline-1";
export const exists = async () => !!(await get(id));
export const discard = () => del(id);
const utf = new TextEncoder();
async function derive(pin: string, salt: Uint8Array<ArrayBuffer>) {
  const k = await crypto.subtle.importKey(
    "raw",
    utf.encode(pin),
    "PBKDF2",
    false,
    ["deriveKey"],
  );
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", salt, iterations: 600000, hash: "SHA-256" },
    k,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
}
export async function storeDraft(d: Draft, pin: string) {
  if (pin.length < 10) throw Error("离线口令至少 10 位");
  const salt = crypto.getRandomValues(new Uint8Array(16)),
    iv = crypto.getRandomValues(new Uint8Array(12));
  const data = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    await derive(pin, salt),
    utf.encode(JSON.stringify(d)),
  );
  await set(id, { salt, iv, data });
}
export async function readDraft(pin: string): Promise<Draft> {
  const v = await get(id);
  if (!v) throw Error("本机暂无离线副本");
  try {
    const data = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: v.iv },
      await derive(pin, v.salt),
      v.data,
    );
    return JSON.parse(new TextDecoder().decode(data));
  } catch {
    throw Error("离线口令不正确或副本损坏");
  }
}
export async function mapURL(path: string) {
  const response = await fetch("/api/" + path + "/map");
  if (!response.ok) throw Error("无法下载底图");
  const blob = await response.blob();
  return new Promise<string>((resolve, reject) => {
    const f = new FileReader();
    f.onload = () => resolve(String(f.result));
    f.onerror = reject;
    f.readAsDataURL(blob);
  });
}
