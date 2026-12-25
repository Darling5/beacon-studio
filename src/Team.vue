<script setup lang="ts">
import { ref, onMounted } from "vue";
import { api, type User } from "./types";
const props = defineProps<{ user?: User }>();
const emit = defineEmits<{ login: [] }>();
const name = ref(""),
  password = ref(""),
  role = ref("design"),
  error = ref(""),
  busy = ref(false);
const members = ref<{ name: string; enabled: boolean; role: string }[]>([]);
const roles: Record<string, string> = {
  admin: "管理员",
  sales: "售前",
  design: "设计",
  field: "实施",
  lead: "负责人",
};
async function run(action: string, target = "") {
  busy.value = true;
  error.value = "";
  try {
    if (action === "login" || action === "team") {
      await api(action, "POST", {
        name: name.value,
        password: password.value,
        ...(props.user ? { role: role.value } : {}),
      });
      password.value = "";
      name.value = "";
      if (!props.user) {
        emit("login");
        return;
      }
    } else if (action)
      await api("team/" + encodeURIComponent(target) + "/toggle", "POST");
    members.value = await api("team");
  } catch (e: any) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
onMounted(() => {
  if (props.user) run("");
});
</script>
<template>
  <form @submit.prevent="run(user ? 'team' : 'login')">
    <h2>{{ user ? "团队成员" : "登录工作台" }}</h2>
    <div v-for="m in members" class="row">
      {{ m.name }} · {{ roles[m.role]
      }}<button
        type="button"
        :disabled="busy || m.name === user?.name"
        @click="run('toggle', m.name)"
      >
        {{ m.enabled ? "停用" : "启用" }}
      </button>
    </div>
    <label>账号<input v-model="name" autocomplete="username" required /></label>
    <label
      >密码<input
        v-model="password"
        type="password"
        :autocomplete="user ? 'new-password' : 'current-password'"
        minlength="12"
        placeholder="至少 12 个字符"
        required
    /></label>
    <label v-if="user"
      >分配角色<select v-model="role">
        <option v-for="(text, id) in roles" :value="id">{{ text }}</option>
      </select></label
    >
    <p class="danger" v-if="error">{{ error }}</p>
    <button class="primary wide" :disabled="busy">
      {{ user ? "添加成员" : "登录" }}
    </button>
  </form>
</template>
