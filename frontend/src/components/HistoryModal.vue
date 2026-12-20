<script setup lang="ts">
import { ref, watch } from 'vue'
import type { Actor, TodoItem } from '../api/types'
import { apiRequest, getErrorMessage } from '../api/client'
import { formatDateTime } from '../utils/datetime'
import { t } from '../i18n'
import AppModal from './AppModal.vue'

type Field = 'title' | 'completed' | 'description' | 'tags' | 'category_id' | 'scheduled_start_at' | 'scheduled_end_at' | 'sort_order'
interface Event {
  id: number
  title: string
  actor: Actor
  occurred_at: number
  action: 'create' | 'update' | 'complete' | 'reopen' | 'delete' | 'move' | 'reorder'
  changes: Partial<Record<Field, [unknown, unknown]>>
}
const props = defineProps<{ open: boolean; item?: TodoItem }>()
defineEmits<{ close: [] }>()
const events = ref<Event[]>([])
const busy = ref(false)
const more = ref(false)
const error = ref('')
let version = 0

async function load() {
  const current = ++version
  busy.value = true
  error.value = ''
  try {
    const page = await apiRequest<Event[]>('/todo-history', {
      query: { history_id: props.item?.history_id, before: events.value.at(-1)?.id },
    })
    if (current !== version) return
    events.value.push(...page)
    more.value = page.length === 30
  } catch (e) {
    if (current === version) error.value = getErrorMessage(e)
  } finally {
    if (current === version) busy.value = false
  }
}
watch(() => props.open, open => {
  version++
  events.value = []
  more.value = false
  if (open && (!props.item || props.item.history_id)) void load()
})

function display(field: Field, value: unknown) {
  if (value == null || value === '') return '—'
  if (typeof value === 'boolean') return t(value ? 'history.complete' : 'history.reopen')
  if (field.startsWith('scheduled_')) return formatDateTime(String(value))
  if (field === 'sort_order') return Number(value) + 1
  if (field === 'category_id') return '#' + value
  return Array.isArray(value) ? value.join(', ') || '—' : String(value)
}
</script>

<template>
  <AppModal :open="open" :title="t('history.title')" trap-focus @close="$emit('close')">
    <section class="history">
      <template v-if="item">
        <strong>{{ item.title }}</strong>
        <p v-if="item.created_by">{{ t('history.creator') }} · {{ item.created_by.name }} (@{{ item.created_by.user_id }})</p>
        <p v-if="item.updated_by">{{ t('history.editor') }} · {{ item.updated_by.name }} (@{{ item.updated_by.user_id }})</p>
      </template>
      <p class="muted">{{ t('history.visibility') }}</p>
      <article v-for="event in events" :key="event.id">
        <small class="muted">{{ new Date(event.occurred_at * 1000).toLocaleString() }}</small>
        <p><strong>{{ event.actor.name }}</strong> ·
          {{ event.actor.type === 'access_key' ? t('keys.title') + ' #' + event.actor.id + ' · ' : '' }}@{{ event.actor.user_id }}</p>
        <p>{{ t(`history.${event.action}`) }} · {{ event.title }}</p>
        <p v-for="(pair, field) in event.changes" :key="field" class="muted">
          {{ t(field === 'title' ? 'history.taskTitle' : `history.${field}`) }} · {{ display(field, pair![0]) }} → {{ display(field, pair![1]) }}
        </p>
      </article>
      <p v-if="error" class="field-error">{{ error }}</p>
      <p v-else-if="busy">{{ t('common.loading') }}</p>
      <p v-else-if="!events.length" class="muted">{{ t('history.empty') }}</p>
      <button v-if="more || error" class="btn" :disabled="busy" @click="load">{{ t('history.more') }}</button>
    </section>
  </AppModal>
</template>

<style scoped>
.history { overflow-wrap: anywhere; font-size: 14px; line-height: 1.7; }
article { margin-top: 12px; padding: 12px 0 0 14px; border-top: 1px solid var(--border); position: relative; }
article::before { content: ''; position: absolute; top: 20px; left: 0; width: 6px; height: 6px; border-radius: 50%; background: var(--primary); }
</style>
