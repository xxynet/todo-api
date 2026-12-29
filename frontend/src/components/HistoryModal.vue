<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Actor, TodoItem } from '../api/types'
import { apiRequest, getErrorMessage } from '../api/client'
import { formatDateTime } from '../utils/datetime'
import { t, useI18n } from '../i18n'
import AppModal from './AppModal.vue'

type Field = 'title' | 'completed' | 'image_ids' | 'description' | 'tags' | 'category_id' | 'scheduled_start_at' | 'scheduled_end_at' | 'sort_order'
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
const { locale } = useI18n()

function tagAction(event: Event) {
  const pair = event.changes.tags
  if (event.action !== 'update' || !pair || Object.keys(event.changes).length !== 1) return
  const [before, after] = pair
  if (!Array.isArray(before) || !Array.isArray(after)) return
  if (!before.length && after.length) return { label: t('history.addTags'), tags: after }
  if (before.length && !after.length) return { label: t('history.removeTags'), tags: before }
}

const rows = computed(() => {
  const date = new Intl.DateTimeFormat(locale.value, { dateStyle: 'long' })
  const time = new Intl.DateTimeFormat(locale.value, { timeStyle: 'medium', hourCycle: 'h23' })
  let previous = ''
  return events.value.map(event => {
    const timestamp = event.occurred_at * 1000
    const day = date.format(timestamp)
    const heading = day === previous ? '' : day
    previous = day
    return { event, heading, clock: time.format(timestamp), action: tagAction(event) }
  })
})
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
      <strong v-if="item" class="task">{{ item.title }}</strong>
      <p v-else class="muted">{{ t('history.visibility') }}</p>
      <template v-for="{ event, heading, clock, action } in rows" :key="event.id">
        <h3 v-if="heading" class="muted">{{ heading }}</h3>
        <article>
          <time class="muted">{{ clock }}</time>
          <div>
            <div class="summary">
              <strong>{{ action?.label ?? t(`history.${event.action}`) }}</strong>
              <span v-for="tag in action?.tags" :key="tag" class="tag">{{ tag }}</span>
              <span v-if="!item">· {{ event.title }}</span>
            </div>
            <template v-if="!action">
              <div v-for="(pair, field) in event.changes" :key="field">
                <span class="muted">{{ t(field === 'title' ? 'history.taskTitle' : `history.${field}`) }} · {{ display(field, pair![0]) }} → </span>{{ display(field, pair![1]) }}
              </div>
            </template>
            <small class="muted">{{ event.actor.name }} ·
              {{ event.actor.type === 'access_key' ? t('keys.title') + ' #' + event.actor.id + ' · ' : '' }}@{{ event.actor.user_id }}</small>
          </div>
        </article>
      </template>
      <p v-if="error" class="field-error">{{ error }}</p>
      <p v-else-if="busy">{{ t('common.loading') }}</p>
      <p v-else-if="!events.length" class="muted">{{ t('history.empty') }}</p>
      <button v-if="more || error" class="btn" :disabled="busy" @click="load">{{ t('history.more') }}</button>
    </section>
  </AppModal>
</template>

<style scoped>
:global(.modal-overlay:has(.history)) {
  padding-block: min(40px, 5dvh);
  grid-template: minmax(0, 1fr) / minmax(0, 1fr);
}
:global(.modal-card:has(.history)) {
  max-height: 100%;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  overflow: hidden;
}
:global(.modal-body:has(.history)) {
  overflow-y: auto;
  overscroll-behavior: contain;
}
.history { overflow-wrap: anywhere; font-size: 14px; line-height: 1.7; }
.task { font-size: 18px; }
h3 { margin: 16px 0 0; padding-top: 14px; border-top: 1px solid var(--border); font-weight: 500; }
h3, time, small { font-size: 13px; }
article { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 16px; margin: 12px 0; }
time { font-variant-numeric: tabular-nums; }
.summary { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.tag { padding: 0 8px; border-radius: 6px; background: var(--primary-soft); font-size: 13px; }
</style>
