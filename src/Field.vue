<script setup lang="ts">
import { ref } from "vue";
import jsQR from "jsqr";
import type { Site } from "./types";
import { Camera, QrCode } from "lucide-vue-next";
const props = defineProps<{ site: Site; editable: boolean }>();
const emit = defineEmits<{ patch: [id: string, v: Partial<Site>] }>();
const err = ref("");
async function capture(e: Event, qr = false) {
  const input = e.target as HTMLInputElement,
    f = input.files?.[0],
    id = props.site.id;
  if (!f) return;
  err.value = "";
  input.value = "";
  try {
    const img = await createImageBitmap(f);
    const c = document.createElement("canvas"),
      k = Math.min(1, (qr ? 1600 : 800) / Math.max(img.width, img.height));
    c.width = Math.max(1, Math.round(img.width * k));
    c.height = Math.max(1, Math.round(img.height * k));
    const ctx = c.getContext("2d")!;
    ctx.drawImage(img, 0, 0, c.width, c.height);
    img.close();
    if (qr) {
      const code = jsQR(
        ctx.getImageData(0, 0, c.width, c.height).data,
        c.width,
        c.height,
      )?.data.trim();
      if (!code || code.length > 80 || /[\x00-\x1f]/.test(code))
        throw Error("请重拍二维码或手动输入设备号");
      emit("patch", id, { device: code });
    } else emit("patch", id, { photo: c.toDataURL("image/jpeg", 0.68) });
  } catch (e: any) {
    err.value = e.message;
  }
}
</script>
<template>
  <div class="field">
    <label
      >设备编号<input
        :disabled="!editable"
        :value="site.device"
        maxlength="80"
        placeholder="手动输入或扫码"
        @change="
          emit('patch', site.id, {
            device: ($event.target as HTMLInputElement).value.trim(),
          })
        "
    /></label>
    <div class="segments" v-if="editable">
      <label
        ><QrCode />扫码绑定<input
          hidden
          type="file"
          accept="image/*"
          capture="environment"
          @change="capture($event, true)"
      /></label>
      <label
        ><Camera />现场拍照<input
          hidden
          type="file"
          accept="image/*"
          capture="environment"
          @change="capture($event)"
      /></label>
    </div>
    <p class="danger" v-if="err">{{ err }}</p>
    <template v-if="site.photo"
      ><img :src="site.photo" alt="现场照片" /><button
        v-if="editable"
        @click="emit('patch', site.id, { photo: '' })"
      >
        移除照片
      </button></template
    >
    <label class="installed"
      ><input
        type="checkbox"
        :disabled="!editable"
        :checked="site.installed"
        @change="emit('patch', site.id, { installed: !site.installed })"
      />现场已安装</label
    >
  </div>
</template>
<style scoped>
.field img {
  max-width: 100%;
  max-height: 150px;
}
.segments label,
.installed {
  display: flex;
  gap: 6px;
  cursor: pointer;
  justify-content: center;
  align-items: center;
  padding: 10px 6px;
  margin: 0;
  color: #096658;
}
.segments label {
  flex: 1;
}
.field input[hidden] {
  display: none;
}
.installed input {
  width: auto;
  accent-color: #087b6e;
}
</style>
