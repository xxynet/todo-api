<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import ActionMenu from './ActionMenu.vue'
import { Key, Plus, EditPen, VideoPause, VideoPlay, Refresh, CircleClose, Delete } from '@element-plus/icons-vue'
import { getErrorMessage } from '../api/client'
import { listCategories } from '../api/categories'
import type { Category } from '../api/types'
import { listKeys, createKey, editKey, changeKey, type Policy, type Action, type AccessKey } from '../api/accessKeys'
import { t } from '../i18n'
import { toast } from '../composables/toast'
import AppModal from './AppModal.vue'
import KeyEditor from './KeyEditor.vue'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: [] }>()
const keys = ref<AccessKey[]>([])
const categories = ref<Category[]>([])
const selected = ref<AccessKey>()
const action = ref<Action>()
const secret = ref('')
const editor = ref(false)
const busy = ref(false)
const error = ref('')
const panel = ref<HTMLElement>()
const title = computed(() => {
  if (secret.value) return t('keys.secret')
  if (action.value) return t(`keys.${action.value}`)
  if (editor.value) return t(selected.value ? 'keys.edit' : 'keys.new')
  return t('keys.title')
})

function reset() {
  selected.value = undefined
  action.value = undefined
  secret.value = ''
  editor.value = false
  error.value = ''
}

async function run(operation: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try { await operation() }
  catch (e) { error.value = getErrorMessage(e) }
  finally { busy.value = false }
}

async function reload() {
  const [items, cats] = await Promise.all([listKeys(), listCategories()])
  keys.value = items
  categories.value = cats
}

watch(() => props.open, open => {
  reset()
  keys.value = []
  if (open) void run(reload)
})

watch([title, () => props.open, busy], async () => {
  await nextTick()
  if (!panel.value || busy.value) return
  panel.value.closest('.modal-overlay')?.scrollTo(0, 0)
  panel.value.querySelector<HTMLElement>('input, button:not(:disabled)')?.focus()
})

function save(policy: Policy, days: number) {
  void run(async () => {
    const id = selected.value?.id
    if (id) await editKey(id, policy)
    else secret.value = (await createKey(policy, days)).secret
    editor.value = false
    await reload()
  })
}

function apply(item: AccessKey, operation: Action) {
  void run(async () => {
    const updated = await changeKey(item.id, operation)
    reset()
    if (updated?.secret) secret.value = updated.secret
    await reload()
  })
}

async function copy() {
  try {
    await navigator.clipboard.writeText(secret.value)
    toast.success(t('keys.copied'))
  } catch { error.value = t('keys.copyFailed') }
}

function status(item: AccessKey) {
  if (item.revoked_at) return 'revoked'
  if (item.expires_at && item.expires_at * 1000 <= Date.now()) return 'expired'
  return item.enabled ? 'active' : 'paused'
}
const date = (seconds: number) => new Date(seconds * 1000).toLocaleString()
const destructive = { rotate: Refresh, revoke: CircleClose, delete: Delete } as const
</script>

<template>
  <AppModal :open="open" :title="title" trap-focus width="540px" @close="!busy && emit('close')">
    <div ref="panel" class="keys" :aria-busy="busy">
      <template v-if="secret">
        <p>{{ t('keys.once') }}</p>
        <code class="secret" dir="ltr">{{ secret }}</code>
        <div class="row">
          <button class="btn btn-primary" @click="copy">{{ t('keys.copy') }}</button>
          <button class="btn" @click="reset">{{ t('common.close') }}</button>
        </div>
      </template>
      <KeyEditor v-else-if="editor" :item="selected" :categories="categories" :busy="busy" @cancel="reset" @save="save" />
      <template v-else-if="action && selected">
        <strong>{{ selected.name }} · {{ selected.prefix }}…</strong>
        <p>{{ t(action === 'rotate' ? 'keys.rotateNote' : 'keys.stopNote') }}</p>
        <footer class="form-actions">
          <button class="btn" :disabled="busy" @click="reset">{{ t('common.cancel') }}</button>
          <button class="btn btn-danger" :disabled="busy" @click="apply(selected, action)">{{ title }}</button>
        </footer>
      </template>
      <template v-else>
        <div class="row">
          <span class="muted">{{ t('keys.hint') }}</span>
          <button class="btn btn-primary" :disabled="busy" @click="reset(); editor = true">
            <Plus class="icon" />{{ t('keys.new') }}
          </button>
        </div>
        <p v-if="busy">{{ t('common.loading') }}</p>
        <article v-for="item in keys" :key="item.id">
          <div class="row">
            <Key class="icon" /><strong>{{ item.name }}</strong>
            <span class="chip" :class="status(item) === 'active' ? 'chip-role-edit' : 'chip-tag'">{{ t(`keys.${status(item)}`) }}</span>
            <ActionMenu :name="item.name" :disabled="busy">
              <template v-if="!item.revoked_at && status(item) !== 'expired'">
                <button type="button" role="menuitem" @click="selected = item; editor = true">
                  <EditPen class="icon" />{{ t('keys.edit') }}
                </button>
                <button type="button" role="menuitem" @click="apply(item, item.enabled ? 'pause' : 'resume')">
                  <component :is="item.enabled ? VideoPause : VideoPlay" class="icon" />
                  {{ t(item.enabled ? 'keys.pause' : 'keys.resume') }}
                </button>
              </template>
              <template v-for="(icon, op) in destructive" :key="op">
                <button v-if="op === 'delete' || (!item.revoked_at && status(item) !== 'expired')"
                  type="button" role="menuitem" :class="{ danger: op !== 'rotate' }" @click="selected = item; action = op">
                  <component :is="icon" class="icon" />{{ t(`keys.${op}`) }}
                </button>
              </template>
            </ActionMenu>
          </div>
          <code class="muted">{{ item.prefix }}…</code>
          <p>{{ item.permissions.map(p => t(`keys.${p}`)).join(' · ') }}</p>
          <p class="muted">{{ item.category_ids ? categories.filter(c => item.category_ids?.includes(c.id)).map(c => c.name).join(' / ') : t('keys.every') }}
            <span v-if="item.allow_uncategorized"> · {{ t('keys.private') }}</span>
            <span v-if="item.allow_shared"> · {{ t('keys.shared') }}</span>
          </p>
          <p class="muted">{{ t('keys.scope') }} · {{ t(`keys.${item.write_scope}`) }}</p>
          <p class="muted">{{ t('keys.last') }} · {{ item.last_used_at ? date(item.last_used_at) : t('keys.never') }}</p>
          <p class="muted">{{ t('keys.expires') }} · {{ item.expires_at ? date(item.expires_at) : t('keys.forever') }}</p>
        </article>
      </template>
      <p v-if="error" role="alert" class="field-error">{{ error }}</p>
    </div>
  </AppModal>
</template>

<style scoped>
.keys, article { display: grid; gap: 14px; font-size: 14px; overflow-wrap: anywhere; grid-template-columns: minmax(0, 1fr); }
article { border-top: 1px solid var(--border); padding-top: 16px; gap: 7px; }
.row { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
article .row { flex-wrap: nowrap; }
.row > strong, .row > .muted { flex: 1 1 130px; min-width: 0; }
.secret { padding: 14px; border-radius: var(--radius-sm); background: var(--primary-soft); user-select: all; }
</style>
