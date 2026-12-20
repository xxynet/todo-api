<script setup lang="ts">
import { computed, ref } from 'vue'
import { permissions, type AccessKey, type Policy, type Permission } from '../api/accessKeys'
import type { Category } from '../api/types'
import { t } from '../i18n'
import AppCheckbox from './AppCheckbox.vue'
import AppSelect from './AppSelect.vue'

const props = defineProps<{ item?: AccessKey; categories: Category[]; busy: boolean }>()
const emit = defineEmits<{ cancel: []; save: [policy: Policy, days: number] }>()
const defaults: Permission[] = ['todos:read', 'todos:create', 'todos:update', 'todos:complete', 'categories:read']
const item = props.item
const days = ref(90)
const form = ref<Policy>({
  name: item?.name ?? '',
  permissions: [...(item?.permissions ?? defaults)],
  allow_shared: item?.allow_shared ?? false,
  allow_uncategorized: item?.allow_uncategorized ?? false,
  category_ids: item?.category_ids?.filter(id => props.categories.some(c => c.id === id)) ?? null,
  write_scope: item?.write_scope ?? 'created_by_self',
})
const durations = computed(() => [7, 30, 90, 365, 0].map(value => ({
  value, label: value ? t('keys.days', { count: value }) : t('keys.forever'),
})))
const scopes = computed(() => (['created_by_self', 'owned', 'all'] as const).map(value => ({
  value, label: t(`keys.${value}`),
})))
const needsRead = computed(() => !form.value.permissions.includes('todos:read') &&
  form.value.permissions.some(p => p !== 'todos:create' && p !== 'categories:read'))
const noRange = computed(() => !form.value.allow_uncategorized && form.value.category_ids?.length === 0)
const valid = computed(() => !!form.value.name.trim() && form.value.permissions.length && !needsRead.value && !noRange.value)
</script>

<template>
  <form class="form key-editor" @submit.prevent="valid && emit('save', form, days)">
    <div class="field">
      <label for="key-name">{{ t('keys.name') }}</label>
      <input id="key-name" v-model.trim="form.name" type="text" required maxlength="60" autocomplete="off" />
    </div>
    <div v-if="!item" class="field">
      <label>{{ t('keys.duration') }}</label>
      <AppSelect v-model="days" :options="durations" :aria-label="t('keys.duration')" />
    </div>
    <section>
      <strong>{{ t('keys.permissions') }}</strong>
      <div class="actions">
        <button type="button" class="btn btn-sm" @click="form.permissions = ['todos:read','categories:read']">{{ t('keys.readOnly') }}</button>
        <button type="button" class="btn btn-sm" @click="form.permissions = [...defaults]">{{ t('keys.standard') }}</button>
      </div>
      <div class="choices">
        <AppCheckbox v-for="permission in permissions" :key="permission" v-model="form.permissions" :value="permission">
          {{ t(`keys.${permission}`) }}
        </AppCheckbox>
      </div>
      <p v-if="needsRead" class="field-error">{{ t('keys.needsRead') }}</p>
    </section>
    <section>
      <strong>{{ t('keys.range') }}</strong>
      <div class="actions">
        <button type="button" class="btn btn-sm" :class="{ 'btn-primary': !form.category_ids }"
          @click="form.category_ids = null">{{ t('keys.every') }}</button>
        <button type="button" class="btn btn-sm" :class="{ 'btn-primary': form.category_ids }"
          @click="form.category_ids ??= []">{{ t('keys.selected') }}</button>
      </div>
      <div v-if="form.category_ids" class="choices">
        <AppCheckbox v-for="category in categories" :key="category.id" v-model="form.category_ids" :value="category.id">
          {{ category.name }}
        </AppCheckbox>
      </div>
      <AppCheckbox v-model="form.allow_uncategorized">{{ t('keys.private') }}</AppCheckbox>
      <AppCheckbox v-model="form.allow_shared">{{ t('keys.shared') }}</AppCheckbox>
      <p v-if="noRange" class="field-error">{{ t('keys.noRange') }}</p>
    </section>
    <div class="field">
      <label>{{ t('keys.scope') }}</label>
      <AppSelect v-model="form.write_scope" :options="scopes" :aria-label="t('keys.scope')" />
    </div>
    <footer class="form-actions">
      <button type="button" class="btn" :disabled="busy" @click="emit('cancel')">{{ t('common.cancel') }}</button>
      <button class="btn btn-primary" :disabled="busy || !valid">{{ t(item ? 'common.save' : 'common.create') }}</button>
    </footer>
  </form>
</template>

<style scoped>
section { display: grid; gap: 6px; font-size: 14px; min-width: 0; }
.actions { display: flex; gap: 8px; flex-wrap: wrap; margin: 4px 0; }
.choices { display: grid; grid-template-columns: repeat(auto-fit,minmax(130px,1fr)); gap: 4px 10px; }
@media (max-width: 600px), (max-height: 840px) {
  :global(.modal-overlay:has(.key-editor)) { padding: 12px; }
  :global(.modal-card:has(.key-editor)) { overflow: auto; max-height: calc(100dvh - 24px); }
  :global(.modal-body:has(.key-editor)) { padding: 16px 16px 0; }
  .form-actions {
    position: sticky; bottom: 0; z-index: 2; margin: 0 -16px;
    padding: 12px 16px max(12px, env(safe-area-inset-bottom));
    background: var(--surface); border-top: 1px solid var(--border);
  }
  .form-actions button { flex: 1; min-height: 42px; }
}
</style>
