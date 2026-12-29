<script setup lang="ts">
import TodoDescription from './TodoDescription.vue'
import { computed, nextTick, ref, watch } from 'vue'
import ActionMenu from './ActionMenu.vue'
import { Clock, ArrowDown, ArrowUp, Check, Delete, Plus } from '@element-plus/icons-vue'
import type { Todo, TodoItem } from '../api/types'
import { matchesTask, sourceId, tagKey } from '../composables/subtasks'
import { formatSchedule } from '../utils/datetime'
import { t } from '../i18n'

const props = defineProps<{
  todo: Todo
  busy?: boolean
  selectedTags?: string[]
  source?: string
  query: string
  addSubtask: (parentId: number, title: string) => Promise<boolean>
}>()
const emit = defineEmits<{
  history: [item: TodoItem]
  toggle: [item: TodoItem]
  edit: [item: TodoItem]
  remove: [item: TodoItem]
  reorder: [ids: number[]]
}>()

const items = computed(() => props.todo.subtasks)
const completed = computed(() => items.value.filter((item) => item.completed).length)
const expanded = ref(false)
const draft = ref('')
const input = ref<HTMLInputElement>()
const dragged = ref<number | null>(null)
const dropTarget = ref<number | null>(null)
const matches = computed(() => new Set(
  items.value.filter(item => (props.query && matchesTask(item, props.query)) ||
    item.tags.some(tag => props.selectedTags?.includes(tagKey(tag))) ||
    (props.source && props.source !== 'all' && sourceId(item) === props.source)).map(item => item.id),
))
const searchExpanded = ref<boolean>()
watch(() => [props.query, props.source, props.selectedTags], () => { searchExpanded.value = undefined })
const open = computed(() => matches.value.size ? searchExpanded.value ?? true : expanded.value)

function expand(value: boolean): void {
  expanded.value = value
  if (matches.value.size) searchExpanded.value = value
}

async function startAdding(): Promise<void> {
  expand(true)
  await nextTick()
  input.value?.focus()
}
defineExpose({ startAdding })

async function submit(): Promise<void> {
  const title = draft.value.trim()
  if (props.busy || !title) return
  if (await props.addSubtask(props.todo.id, title)) draft.value = ''
  await nextTick()
  input.value?.focus()
}

function move(from: number, to: number): void {
  if (props.busy || from < 0 || from === to || to < 0 || to >= items.value.length) return
  const ids = items.value.map((item) => item.id)
  ids.splice(to, 0, ...ids.splice(from, 1))
  emit('reorder', ids)
}

function endDrag(): void {
  dragged.value = null
  dropTarget.value = null
}

function drop(index: number): void {
  if (dragged.value !== null) move(dragged.value, index)
  endDrag()
}
</script>

<template>
  <div v-if="items.length || open" class="subtasks">
    <button type="button" class="subtask-toggle" :aria-expanded="open" @click="expand(!open)">
      <ArrowDown class="icon" :class="{ collapsed: !open }" />
      {{ items.length ? t('subtasks.label') : t('subtasks.add') }}
      <span v-if="items.length" aria-live="polite">{{ completed }}/{{ items.length }}</span>
      <span v-if="items.length" class="track" aria-hidden="true">
        <span :style="{ width: completed / items.length * 100 + '%' }" :class="{ full: completed === items.length }"></span>
      </span>
    </button>
    <div v-if="open" class="subtask-panel">
      <ul>
        <li
          v-for="(item, index) in items" :key="item.id" class="subtask"
          :class="{ match: matches.has(item.id), target: dropTarget === index && dragged !== index }"
          :draggable="todo.can_edit && !busy && items.length > 1"
          @dragstart="dragged = index"
          @dragover.prevent="dragged !== null && (dropTarget = index)"
          @drop.prevent="drop(index)" @dragend="endDrag"
        >
          <button
            class="todo-check" type="button" :class="{ checked: item.completed }"
            :disabled="busy || !todo.can_edit" :aria-pressed="item.completed"
            :aria-label="t(item.completed ? 'todos.aria.markActive' : 'todos.aria.markDone') + ' ' + item.title"
            @click="emit('toggle', item)"
          >
            <Check v-if="item.completed" class="icon" />
          </button>
          <div class="detail">
            <button
              type="button" class="name" :class="{ done: item.completed }" :disabled="busy || !todo.can_edit"
              @click="emit('edit', item)"
            >{{ item.title }}</button>
            <span v-if="item.created_by?.type === 'access_key'" class="source-name">
              {{ t('history.badge', { name: item.created_by.name }) }}
            </span>
            <TodoDescription :item="item" />
            <div v-if="item.tags.length || item.scheduled_start_at" class="meta">
              <span v-for="tag in item.tags" :key="tag"># {{ tag }}</span>
              <span v-if="item.scheduled_start_at">{{ formatSchedule(item.scheduled_start_at, item.scheduled_end_at) }}</span>
            </div>
          </div>
          <div class="controls">
            <template v-if="todo.can_edit && items.length > 1">
              <button class="icon-btn" :disabled="busy || !index" :title="t('subtasks.up')" @click="move(index, index - 1)">
                <ArrowUp class="icon" />
              </button>
              <button class="icon-btn" :disabled="busy || index === items.length - 1" :title="t('subtasks.down')" @click="move(index, index + 1)">
                <ArrowDown class="icon" />
              </button>
            </template>
            <ActionMenu :name="item.title" :disabled="busy">
              <button type="button" role="menuitem" @click="emit('history', item)">
                <Clock class="icon" />{{ t('history.title') }}
              </button>
              <button v-if="todo.can_edit" type="button" role="menuitem" class="danger" @click="emit('remove', item)">
                <Delete class="icon" />{{ t('todoCard.delete') }}
              </button>
            </ActionMenu>
          </div>
        </li>
      </ul>
      <form v-if="todo.can_edit" @submit.prevent="submit">
        <Plus class="icon" />
        <div class="field">
          <input
            ref="input" v-model="draft" type="text" maxlength="200" :readonly="busy"
            :placeholder="t('subtasks.placeholder')" :aria-label="t('subtasks.add')" @keydown.esc="expand(false)"
          />
        </div>
        <button class="btn btn-sm" type="submit" :disabled="busy || !draft.trim()">{{ t('subtasks.submit') }}</button>
      </form>
    </div>
  </div>
</template>

<style scoped>
.source-name { display: block; color: var(--primary); font-size: 12px; overflow-wrap: anywhere; }
.subtasks { grid-column: 2 / -1; min-width: 0; }
.subtask-toggle, .subtask, form, .controls, .meta { display: flex; align-items: center; }
.subtask-toggle, .name { background: transparent; border: 0; padding: 0; color: inherit; font: inherit; text-align: left; }
.subtask-toggle { gap: 8px; font-size: 13px; color: var(--text-secondary); width: 100%; min-height: 24px; }
.collapsed { transform: rotate(-90deg); }
.subtask-toggle span, .name:hover:enabled { color: var(--primary); }
.track { flex: 1; max-width: 140px; height: 5px; border-radius: 6px; background: var(--control); }
.track span { display: block; height: 100%; border-radius: inherit; background: var(--primary); }
.track .full { background: var(--success); }
.subtask-panel { margin-top: 7px; border-top: 1px solid var(--border); }
ul { list-style: none; padding: 0; margin: 0; }
.subtask, form { gap: 10px; padding: 7px 0; }
.subtask { border-bottom: 1px solid var(--border); }
.subtask[draggable=true] { cursor: grab; }
.subtask.target { box-shadow: inset 0 -2px var(--primary); }
.match { background: var(--primary-soft); }
.todo-check { width: 17px; height: 17px; margin: 0; }
.detail { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.name { font-size: 14px; }
.name.done { color: var(--text-muted); text-decoration: line-through; }
.meta, .detail p { color: var(--text-secondary); font-size: 12px; }
.meta { flex-wrap: wrap; gap: 2px 10px; }
form { padding-bottom: 0; color: var(--text-secondary); }
form .field { flex: 1; }
@media (max-width: 540px) {
  .subtasks { grid-column: 1 / -1; }
  form .icon { display: none; }
  .subtask { gap: 6px; }
}
</style>
