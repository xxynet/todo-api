<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import type { TodoItem } from '../api/types'
import { ArrowLeft, ArrowRight, ArrowDown, ArrowUp, Plus, Refresh } from '@element-plus/icons-vue'
import HistoryModal from '../components/HistoryModal.vue'
import TodoCard from '../components/TodoCard.vue'
import TodoFormModal from '../components/TodoFormModal.vue'
import { useTodos } from '../composables/useTodos'
import { calendarDays, schedule, shiftMonth, weekdaysFor } from '../utils/calendar'
import { formatDate } from '../utils/datetime'
import { t, useI18n } from '../i18n'

const {
  categories, todos, loading, formOpen, editingTodo, busyIds, refreshAll,
  openCreate, openEdit, onSaved, toggleCompleted, addSubtask, reorder, removeTodo,
} = useTodos()
const historyItem = ref<TodoItem>()
const { locale } = useI18n()
const selected = ref(new Date())
const today = ref(formatDate(selected.value))
const inbox = ref(false)
const folded = ref(false)
const key = computed(() => formatDate(selected.value))
const month = computed(() => key.value.slice(0, 7))
const weekdays = computed(() => weekdaysFor(locale.value))
const data = computed(() => schedule(todos.value))
const days = computed(() => calendarDays(new Date(month.value + '-01T12:00'), data.value.events))
function continues(index: number, row: number, id: number) {
  return index % 7 !== 0 && days.value[index - 1].bars.get(row)?.todo.id === id
}
const index = computed(() => days.value.findIndex(day => day.key === key.value))
const items = computed(() => inbox.value ? data.value.unscheduled : days.value[index.value].items)
const palette = ['#3985ef', '#0ca991', '#ef922d', '#df6081', '#0799c2', '#78a537']
function color(id: number | null) {
  return id === null ? 'var(--text-muted)' : palette[(id - 1) % palette.length]
}
const legend = computed(() => {
  const names = new Map<number, string>()
  for (const day of days.value) {
    for (const { category } of day.items) if (category) names.set(category.id, category.name)
  }
  return [...names].sort(([a], [b]) => a - b)
})

function select(date: Date) {
  selected.value = date
  inbox.value = false
}
function move(delta: number) {
  select(shiftMonth(selected.value, delta))
}
let touch: Touch | undefined
function swipe(event: TouchEvent) {
  if (!touch) return
  const end = event.changedTouches[0]
  const dx = end.clientX - touch.clientX
  const dy = end.clientY - touch.clientY
  touch = undefined
  if (Math.abs(dx) < 52 || Math.abs(dx) < Math.abs(dy) * 1.5) return
  const delta = dx < 0 ? 1 : -1
  if (folded.value) {
    const date = new Date(selected.value)
    date.setDate(date.getDate() + delta * 7)
    select(date)
  } else move(delta)
}

let timer: number
onMounted(() => {
  void refreshAll()
  timer = window.setInterval(() => { today.value = formatDate(new Date()) }, 60000)
})
onUnmounted(() => window.clearInterval(timer))
</script>

<template>
  <div class="page calendar">
    <header class="tools">
      <h1>{{ selected.toLocaleDateString(locale, { year: 'numeric', month: 'long' }) }}</h1>
      <button class="icon-btn" :aria-label="t('picker.previous')" @click="move(-1)"><ArrowLeft class="icon" /></button>
      <button class="icon-btn" :aria-label="t('picker.next')" @click="move(1)"><ArrowRight class="icon" /></button>
      <button class="btn btn-sm" @click="select(new Date())">{{ t('time.today') }}</button>
      <button class="icon-btn" :aria-label="t('todos.refresh')" :disabled="loading || busyIds.size > 0" @click="refreshAll">
        <Refresh class="icon" />
      </button>
      <div class="legend">
        <span v-for="[id, name] in legend" :key="id"><i :style="{ background: color(id) }" />{{ name }}</span>
      </div>
    </header>
    <div class="layout">
      <section class="card month">
        <div class="grid" :class="{ folded }" @touchstart.passive="touch = $event.touches[0]" @touchend.passive="swipe">
          <span v-for="label in weekdays" :key="label" class="weekday">{{ label }}</span>
          <button
            v-for="(day, i) in days" :key="day.key" class="day"
            :class="{ outside: Math.floor(i / 7) !== Math.floor(index / 7), adjacent: day.adjacent }"
            :aria-label="t('calendar.items', { date: day.key, n: day.items.length })"
            :aria-pressed="day.key === key" :aria-current="day.key === today ? 'date' : undefined"
            @click="select(day.day)"
          >
            <span class="number">{{ day.day.getDate() }}</span>
            <span class="bars">
              <span
                v-for="[row, bar] in day.bars" :key="bar.todo.id" class="bar" :title="bar.todo.title"
                :class="{ done: bar.todo.completed, left: continues(i, row, bar.todo.id), right: bar.last > day.key && i % 7 !== 6 }"
                :style="{ '--tone': color(bar.todo.category_id), gridRow: row + 1 }"
              >{{ continues(i, row, bar.todo.id) ? '' : bar.todo.title }}</span>
            </span>
            <span v-if="day.items.length > day.bars.size" class="more">
              {{ t('calendar.more', { n: day.items.length - day.bars.size }) }}
            </span>
            <span class="dots">
              <i v-for="id in [...new Set(day.items.map(item => item.category_id))].slice(0, 3)"
                 :key="id ?? 'none'" :style="{ background: color(id) }" />
            </span>
          </button>
        </div>
        <button class="fold" :aria-expanded="!folded" :aria-label="t(folded ? 'calendar.expand' : 'calendar.fold')" @click="folded = !folded">
          <component :is="folded ? ArrowDown : ArrowUp" class="icon" />
        </button>
      </section>
      <section class="card agenda">
        <div class="tabs">
          <button :aria-pressed="!inbox" @click="inbox = false">{{ t('calendar.day') }}</button>
          <button :aria-pressed="inbox" @click="inbox = true">{{ t('calendar.inbox') }} · {{ data.unscheduled.length }}</button>
        </div>
        <div v-if="loading" class="empty">{{ t('common.loading') }}</div>
        <template v-else>
          <div class="summary" aria-live="polite">
            <h2>{{ inbox ? t('calendar.inbox') : selected.toLocaleDateString(locale, { month: 'short', day: 'numeric', weekday: 'short' }) }}</h2>
            <small>{{ t('calendar.count', { done: items.filter(item => item.completed).length, total: items.length }) }}</small>
          </div>
          <p v-if="!items.length" class="empty">{{ t(inbox ? 'calendar.clear' : 'calendar.empty') }}</p>
          <ul v-else class="todo-list">
            <TodoCard
              v-for="todo in items" :key="todo.id" :todo="todo" :busy="busyIds.has(todo.id)"
              :style="{ '--tone': color(todo.category_id) }" query="" :add-subtask="addSubtask"
              @history="historyItem = $event" @toggle="toggleCompleted" @edit="openEdit" @remove="removeTodo" @reorder="reorder(todo.id, $event)"
            />
          </ul>
          <button class="btn btn-primary add" @click="openCreate"><Plus class="icon" />{{ t('todos.create') }}</button>
        </template>
      </section>
    </div>
    <HistoryModal :open="!!historyItem" :item="historyItem" @close="historyItem = undefined" />
    <TodoFormModal
      :open="formOpen" :todo="editingTodo" :categories="categories" :initial-start="inbox ? '' : key + 'T09:00'"
      @close="formOpen = false" @saved="onSaved"
    />
  </div>
</template>
<style scoped src="./calendar.css"></style>
