<script setup lang="ts">
import { ref, computed } from "vue";
import { Camera, X, Trash2, ArrowUpRight, MapPin } from "lucide-vue-next";
import { viewSrc, nearestSite, type View } from "./views";
import type { Project } from "./types";
const props = defineProps<{
  p: Project;
  current?: View;
  mode: string;
  editable: boolean;
}>();
const emit = defineEmits<{
  pick: [id: string];
  set: [v: Partial<View>];
  mode: [s: string];
  close: [];
  remove: [];
  more: [];
}>();
const zoom = ref<HTMLDialogElement>();
const near = computed(
  () => props.current && nearestSite(props.p, props.current),
);
const angle = computed(() => {
  const v = props.current;
  if (!v?.target) return "";
  const d =
    (Math.atan2(v.target[0] - v.xy[0], v.xy[1] - v.target[1]) * 180) / Math.PI;
  return ((Math.round(d) + 360) % 360) + "°";
});
</script>
<template>
  <div class="row">
    <h2>现场照片</h2>
    <button aria-label="关闭现场照片" @click="emit('close')"><X /></button>
  </div>
  <p v-if="mode === 'photo'" class="advice">
    点图上的拍摄位置，选择照片。方向可以稍后再补。
  </p>
  <p v-if="mode === 'aim'" class="advice">在图上点一下镜头对准的位置。</p>
  <p v-if="mode === 'origin'" class="advice">点选新的拍摄位置。</p>
  <template v-if="current">
    <button class="preview" @click="zoom?.showModal()" title="放大现场照片">
      <img :src="viewSrc(p, current)" alt="现场照片预览" />
    </button>
    <dialog ref="zoom" @click="zoom?.close()">
      <img :src="viewSrc(p, current)" alt="现场照片大图" />
    </dialog>
    <p>
      {{ current.floor }} ·
      {{ angle ? "朝向 " + angle + "（图上方为 0°）" : "拍摄方向未标记"
      }}<br v-if="near" />{{
        near ? (current.target ? "目标附近 " : "相机附近 ") + near : ""
      }}
    </p>
    <template v-if="editable">
      <div class="row">
        <button class="active" @click="emit('mode', 'aim')">
          <ArrowUpRight />{{ angle ? "改方向" : "标方向" }}</button
        ><button @click="emit('mode', 'origin')"><MapPin />改位置</button
        ><button title="移除这张照片" @click="emit('remove')">
          <Trash2 />
        </button>
      </div>
      <div class="tags">
        <button
          v-for="key in ['现场', '遮挡', '禁装', '可安装', '路缘', '楼梯']"
          :class="{ active: current.label === key }"
          @click="emit('set', { label: key })"
        >
          {{ key }}
        </button>
      </div>
      <input
        :value="current.note"
        placeholder="现场说明（选填）"
        maxlength="320"
        @change="
          emit('set', { note: ($event.target as HTMLInputElement).value })
        "
      />
      <button class="lineBtn" @click="emit('more')">
        <Camera />同一位置再拍一张
      </button>
    </template>
    <p v-else>{{ current.label }} {{ current.note }}</p>
  </template>
  <div class="gallery" v-if="p.state.views?.length">
    <button
      v-for="(v, i) in p.state.views"
      :class="{ active: v.id === current?.id }"
      @click="emit('pick', v.id)"
    >
      <img loading="lazy" :src="viewSrc(p, v)" alt="" />{{ i + 1 }} ·
      {{ v.label }}
    </button>
  </div>
  <button
    v-if="editable && mode !== 'photo'"
    class="lineBtn"
    @click="emit('mode', 'photo')"
  >
    添加其他位置
  </button>
  <p>随项目保存，不进入训练导出。现场标签供人工复核。</p>
</template>
<style scoped>
h2 {
  margin: 0;
}
.tags,
.gallery {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
  margin: 10px 0;
}
.tags button {
  font-size: 13px;
  padding: 8px;
}
.preview {
  padding: 0;
  width: 100%;
  background: #edf2f4;
}
.preview img {
  width: 100%;
  max-height: 215px;
  object-fit: contain;
}
.gallery button {
  display: grid;
  font-size: 11px;
  gap: 4px;
  padding: 5px;
}
.gallery img {
  width: 55px;
  height: 43px;
  object-fit: cover;
  border-radius: 4px;
}
dialog {
  padding: 6px;
  width: fit-content;
  cursor: zoom-out;
}
dialog img {
  max-width: 88vw;
  max-height: 84vh;
}
</style>
