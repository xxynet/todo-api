<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { ArrowLeft, ArrowRight, Calendar, Close, Clock } from '@element-plus/icons-vue'
import { t, useI18n } from '../i18n'
import { formatDate, formatDateTimeLocal } from '../utils/datetime'
import AppSelect from './AppSelect.vue'

const props = defineProps<{ id: string; label: string; initial?: string }>()
const value = defineModel<string>({ required: true })
const { locale } = useI18n()
const dialog = ref<HTMLDialogElement>()
const open = ref(false)
const today = ref(new Date())
const month = ref(new Date())
const date = ref('')
const hour = ref('')
const minute = ref('')
const draft = computed(() => date.value + 'T' + hour.value + ':' + minute.value)
// Local times skipped at the start of daylight saving must not silently shift forward.
const valid = computed(() => formatDateTimeLocal(new Date(draft.value)) === draft.value)

function options(count: number) {
  return Array.from({ length: count }, (_, i) => {
    const label = String(i).padStart(2, '0')
    return { label, value: label }
  })
}
const hours = options(24)
const minutes = options(60)
const weekdays = computed(() => {
  const formatter = new Intl.DateTimeFormat(locale.value, { weekday: 'short' })
  // 2024-01-01 was a Monday.
  return Array.from({ length: 7 }, (_, i) => formatter.format(new Date(2024, 0, i + 1)))
})
const days = computed(() => {
  const year = month.value.getFullYear()
  const index = month.value.getMonth()
  const offset = (month.value.getDay() + 6) % 7
  const lastDay = new Date(year, index + 1, 0).getDate()
  const weeks = Math.ceil((offset + lastDay) / 7)
  return Array.from({ length: weeks * 7 }, (_, i) => {
    const day = new Date(year, index, 1 + i - offset)
    return { day, key: formatDate(day), adjacent: day.getMonth() !== index }
  })
})

function selectDay(day: Date) {
  date.value = formatDate(day)
  month.value = new Date(day.getFullYear(), day.getMonth(), 1)
}

function moveMonth(delta: number) {
  month.value = new Date(month.value.getFullYear(), month.value.getMonth() + delta, 1)
}

async function show() {
  today.value = new Date()
  const current = value.value || props.initial || formatDateTimeLocal(today.value)
  selectDay(new Date(current))
  hour.value = current.slice(11, 13)
  minute.value = current.slice(14, 16)
  open.value = true
  await nextTick()
  dialog.value?.showModal()
}

function apply(next: string) {
  value.value = next
  dialog.value?.close()
}
</script>

<template>
  <button :id="id" type="button" class="select-trigger" aria-haspopup="dialog" :aria-expanded="open" @click="show">
    <span class="select-value" :class="{ 'is-placeholder': !value }">
      {{ value ? value.replace('T', ' ') : t('picker.placeholder') }}
    </span>
    <Calendar class="select-chevron" />
  </button>
  <dialog
    v-if="open" ref="dialog" class="picker" :aria-label="label"
    @close="open = false" @keydown.esc.stop @mousedown.self="dialog?.close()"
  >
    <div class="panel">
      <header>
        <strong>{{ label }}</strong>
        <button type="button" class="icon-btn" :aria-label="t('common.close')" @click="dialog?.close()">
          <Close class="icon" />
        </button>
      </header>
      <div class="month">
        <button type="button" class="icon-btn" :aria-label="t('picker.previous')" @click="moveMonth(-1)">
          <ArrowLeft class="icon" />
        </button>
        <strong aria-live="polite">{{ month.toLocaleDateString(locale, { month: 'long', year: 'numeric' }) }}</strong>
        <button type="button" class="icon-btn" :aria-label="t('picker.next')" @click="moveMonth(1)">
          <ArrowRight class="icon" />
        </button>
      </div>
      <div class="calendar">
        <span v-for="weekday in weekdays" :key="weekday">{{ weekday }}</span>
        <button
          v-for="item in days" :key="item.key" type="button" :aria-label="item.key"
          :aria-pressed="date === item.key" :class="{ adjacent: item.adjacent, today: item.key === formatDate(today) }"
          @click="selectDay(item.day)"
        >{{ item.day.getDate() }}</button>
      </div>
      <div class="shortcuts">
        <button type="button" class="btn btn-sm" @click="selectDay(today)">{{ t('time.today') }}</button>
        <button type="button" class="btn btn-sm" @click="selectDay(new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1))">
          {{ t('time.tomorrow') }}
        </button>
      </div>
      <div class="clock">
        <Clock class="icon" />
        <AppSelect v-model="hour" :options="hours" :aria-label="t('picker.hour')" block />
        <strong>:</strong>
        <AppSelect v-model="minute" :options="minutes" :aria-label="t('picker.minute')" block />
      </div>
      <p v-if="!valid" class="field-error">{{ t('picker.invalid') }}</p>
      <footer>
        <button type="button" class="btn" :disabled="!value" @click="apply('')">{{ t('picker.clear') }}</button>
        <button type="button" class="btn btn-primary" :disabled="!valid" @click="apply(draft)">{{ t('common.confirm') }}</button>
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
.picker {
  width: min(360px, calc(100vw - 24px));
  max-width: none;
  max-height: calc(100dvh - 24px);
  padding: 0;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--surface);
  color: var(--text);
  box-shadow: var(--shadow-md);
  overscroll-behavior: contain;
}
.picker::backdrop { background: var(--overlay); }
.panel { padding: 16px; display: grid; gap: 10px; }
header, .month, footer, .shortcuts { display: flex; align-items: center; justify-content: space-between; }
header { font-size: 16px; }
.calendar { display: grid; grid-template-columns: repeat(7, 1fr); gap: 3px; text-align: center; }
.calendar span { font-size: 12px; color: var(--text-muted); padding-bottom: 4px; }
.calendar button {
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  border-radius: var(--radius-sm);
  height: 34px;
  padding: 0;
}
.calendar .adjacent { color: var(--text-muted); }
.calendar .today { box-shadow: inset 0 0 0 1px var(--primary); }
.calendar button:hover { background: var(--primary-soft); }
.calendar button[aria-pressed="true"] { color: white; background: var(--primary); }
.shortcuts { justify-content: flex-start; gap: 8px; }
.clock {
  display: grid;
  grid-template-columns: auto 1fr auto 1fr;
  align-items: center;
  gap: 12px;
  padding: 12px 0;
  border-block: 1px solid var(--border);
}
.clock :deep(.select-content) { max-height: 210px; }
</style>
