<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { ArrowRight, Bell } from '@element-plus/icons-vue'
import { ApiError, apiRequest } from '../api/client'
import { useI18n } from '../i18n'
import { toast } from '../composables/toast'
import AppModal from './AppModal.vue'

interface Channel {
  id?: number
  name: string
  provider: 'ntfy'
  enabled: boolean
  server: string
  has_token?: boolean
  token?: string
  destination: string
  deadline: boolean
  show_description: boolean
}

const emit = defineEmits<{ close: [] }>()
const { locale, t } = useI18n()
const path = '/users/me/notifications'
const settings = ref<{channels: Channel[]}>()
const form = ref<Channel>()
const choosing = ref(false)
const removing = ref(false)

function back() {
  form.value = undefined
  choosing.value = removing.value = false
  error.value = ''
}

function create() {
  choosing.value = false
  form.value = { name: '', provider: 'ntfy', enabled: true, server: 'https://ntfy.sh', destination: '', deadline: false, show_description: false }
}
const busy = ref(false)
const error = ref('')
const options = ['deadline', 'show_description'] as const

const actions = ref<HTMLElement>()

function focusPanel() {
  const dialog = actions.value?.closest('[role="dialog"]')
  const target = dialog?.querySelector<HTMLElement>(
    '.modal-body input:enabled, .modal-body button:enabled, .modal-footer button:enabled',
  ) ?? dialog?.querySelector<HTMLElement>('.modal-close')
  target?.focus()
}

watch([form, choosing, removing, busy], focusPanel, { flush: 'post' })

onMounted(async () => {
  focusPanel()
  try {
    settings.value = await apiRequest(path)
  } catch {
    error.value = t('notify.failed')
  }
})

async function submit(action: 'test' | 'save' | 'delete') {
  if (!form.value || busy.value || !settings.value) return
  const { id, has_token, ...fields } = form.value
  if (action !== 'delete' && !/^[a-zA-Z0-9_-]{1,64}$/.test(fields.destination)) {
    error.value = t('notify.invalid')
    return
  }
  busy.value = true
  error.value = ''
  const body = { ...fields, channel_id: id, name: fields.name || fields.provider, english: locale.value === 'en' }
  const list = settings.value.channels
  try {
    if (action === 'test') {
      await apiRequest(path + '/test', { method: 'POST', body })
      toast.success(t('notify.sent'))
      return
    }
    if (action === 'delete') {
      await apiRequest(path + '/' + id, { method: 'DELETE' })
      settings.value.channels = list.filter(item => item.id !== id)
    } else {
      const saved = await apiRequest<Channel>(id ? path + '/' + id : path, { method: id ? 'PUT' : 'POST', body })
      if (id) settings.value.channels = list.map(item => item.id === id ? saved : item)
      else list.push(saved)
    }
    toast.success(t('notify.saved'))
    back()
  } catch (e) {
    error.value = t(e instanceof ApiError && e.status === 409 ? 'notify.duplicate'
      : e instanceof ApiError && e.status === 422 ? 'notify.invalidServer' : 'notify.failed')
  } finally {
    busy.value = false
  }
}

function generate() {
  if (!form.value) return
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  form.value.destination = 'todo-' + Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
}
</script>

<template>
  <AppModal open trap-focus width="490px" :title="t(form?.id ? 'notify.edit' : choosing || form ? 'notify.add' : 'notify.title')" @close="!busy && emit('close')">
    <p v-if="removing">{{ t('notify.confirm') }} {{ form?.name }}</p>
    <div v-else-if="choosing" class="form">
      <p class="muted">{{ t('notify.choose') }}</p>
      <button class="btn channel" @click="create">
        <Bell class="icon" /><span>ntfy<small class="muted">{{ t('notify.mobile') }}</small></span>
        <ArrowRight class="icon" />
      </button>
    </div>
    <div v-else-if="form" class="form">
      <div class="field">
        <label for="channel-name">{{ t('notify.name') }}</label>
        <input id="channel-name" v-model.trim="form.name" maxlength="60" :disabled="busy" placeholder="ntfy" />
      </div>
      <button class="toggle" type="button" role="switch" :aria-checked="form.enabled"
        :disabled="busy" @click="form.enabled = !form.enabled; error = ''">
        {{ t('notify.enable') }}<span />
      </button>
      <template v-if="form.provider === 'ntfy'">
        <div class="field">
          <label for="ntfy-server">{{ t('notify.server') }}</label>
          <input id="ntfy-server" v-model.trim="form.server" type="url" placeholder="https://ntfy.sh"
            :disabled="busy" @input="form.token = undefined; form.has_token = false" />
          <small class="muted">{{ t('notify.custom') }}</small>
        </div>
        <p>{{ t('notify.guide', { server: form.server }) }}</p>
        <div class="field">
          <label for="destination">{{ t('notify.topic') }}</label>
          <div class="destination">
            <input id="destination" v-model.trim="form.destination" maxlength="64" :disabled="busy" autocomplete="off" />
            <button class="btn" :disabled="busy" @click="generate">{{ t('notify.gen') }}</button>
          </div>
          <small class="muted">{{ t('notify.warn') }}</small>
        </div>
        <details>
          <summary>{{ t('notify.more') }}</summary>
          <div class="field">
            <label for="ntfy-token">{{ t('notify.token') }}</label>
            <input id="ntfy-token" v-model.trim="form.token" type="password" autocomplete="new-password"
              :disabled="busy" :placeholder="t(form.has_token && form.token !== '' ? 'notify.keep' : 'notify.optional')"
              @change="form.token = form.token || undefined" />
            <button v-if="form.has_token" class="btn" :disabled="busy"
              @click="form.token = form.token === '' ? undefined : ''">
              {{ t(form.token === '' ? 'notify.undo' : 'notify.clear') }}
            </button>
          </div>
          <button v-for="key in options" :key="key" class="toggle" role="switch"
            :aria-checked="form[key]" :disabled="busy" @click="form[key] = !form[key]">
            {{ t(`notify.${key}`) }}<span />
          </button>
        </details>
      </template>
    </div>
    <div v-else-if="settings" class="form">
      <p class="muted">{{ t('notify.intro') }}</p>
      <p v-if="!settings.channels.length">{{ t('notify.empty') }}</p>
      <button v-for="item in settings.channels" :key="item.id" class="btn channel"
        @click="form = { ...item }; error = ''">
        <Bell class="icon" />
        <span>{{ item.name }}<small class="muted">{{ item.provider }} · {{ item.server }} · {{ t(!item.enabled ? 'notify.off' : item.deadline ? 'notify.both' : 'notify.start') }}</small></span>
        <ArrowRight class="icon" />
      </button>
    </div>
    <p v-else-if="!error">{{ t('common.loading') }}</p>
    <p v-if="error" class="field-error" role="alert">{{ error }}</p>
    <template #footer>
      <div ref="actions" class="actions">
        <button v-if="form || choosing" class="btn" :disabled="busy" @click="removing ? removing = false : back()">{{ t('notify.back') }}</button>
        <button v-if="form?.id" class="btn danger" :disabled="busy" @click="removing ? submit('delete') : removing = true">{{ t('notify.remove') }}</button>
        <template v-if="form && !removing">
          <button class="btn" :disabled="busy || !form.destination" @click="submit('test')">{{ t('notify.test') }}</button>
          <button class="btn btn-primary" :disabled="busy || !form.destination || !form.name" @click="submit('save')">{{ t('common.save') }}</button>
        </template>
        <button v-else-if="settings && !choosing && !form" class="btn btn-primary" @click="choosing = true">{{ t('notify.add') }}</button>
      </div>
    </template>
  </AppModal>
</template>

<style scoped>
.actions { display:flex; width:100%; justify-content:flex-end; flex-wrap:wrap; gap:8px }
.actions .danger { color:#eb6464 }
.btn.channel { display:flex; text-align:left; height:auto; padding:14px; gap:12px; width:100% }
.channel span { flex:1; min-width:0; overflow-wrap:anywhere; white-space:normal }
.channel small { display:block; margin-top:5px }
.channel .icon:first-child { color:#438bf5; width:20px; height:20px }
.destination, .toggle { display:flex; align-items:center; gap:8px }
.destination input { min-width:0; flex:1 }
.toggle { justify-content:space-between; width:100%; padding:10px 0; border:none; background:none; color:inherit; font:inherit }
.toggle, summary { cursor:pointer }
.toggle:hover, summary:hover { color:#438bf5 }
.toggle:focus-visible, summary:focus-visible { outline:2px solid #438bf5; outline-offset:2px }
.toggle:disabled { opacity:.55; cursor:wait }
.toggle span { background:#788396; border-radius:14px; padding:3px; width:38px; box-sizing:border-box }
.toggle span::before { content:''; display:block; background:white; width:16px; height:16px; border-radius:50% }
.toggle[aria-checked=true] span { background:#2671dc }
.toggle[aria-checked=true] span::before { transform:translateX(16px) }
p { overflow-wrap:anywhere; margin:0 }
</style>
