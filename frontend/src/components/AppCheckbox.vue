<script setup lang="ts" generic="T extends string | number">
import { Check } from '@element-plus/icons-vue'

defineProps<{ value?: T }>()
const model = defineModel<boolean | T[]>({ required: true })
</script>

<template>
  <label class="app-checkbox">
    <input v-model="model" type="checkbox" :value="value" />
    <span class="box" aria-hidden="true"><Check class="icon" /></span>
    <span><slot /></span>
  </label>
</template>

<style scoped>
.app-checkbox {
  display: flex; align-items: center; gap: 9px; min-height: 36px; position: relative;
  cursor: pointer; overflow-wrap: anywhere; color: var(--text); user-select: none;
}
input { position: absolute; opacity: 0; margin: 0; width: 18px; height: 18px; cursor: pointer; }
.box {
  display: grid; place-items: center; width: 18px; height: 18px; flex: none;
  border: 1.5px solid var(--check-border); border-radius: 5px; background: var(--surface);
  color: white; transition: background .15s, border-color .15s;
}
.icon { visibility: hidden; font-size: 13px; stroke: currentColor; stroke-width: 60; }
.app-checkbox:hover .box { border-color: var(--primary); }
input:checked + .box { background: var(--primary); border-color: var(--primary); }
input:checked + .box .icon { visibility: visible; }
input:focus-visible + .box { box-shadow: 0 0 0 3px var(--ring); }
</style>
