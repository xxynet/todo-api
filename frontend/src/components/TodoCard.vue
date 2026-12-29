<script setup lang="ts">
import TodoDescription from './TodoDescription.vue'
import { computed, ref } from 'vue'
import type { Todo, TodoItem } from '../api/types'
import ActionMenu from './ActionMenu.vue'
import SubtaskList from './SubtaskList.vue'
import { useSession } from '../stores/session'
import { formatDateTime, formatSchedule, parseApiDate } from '../utils/datetime'
import { t } from '../i18n'
import { Key, Clock, Check, EditPen, Delete, AlarmClock, Folder, User, Plus } from '@element-plus/icons-vue'

const props = defineProps<{
  todo: Todo
  selectedTags?: string[]
  source?: string
  query: string
  addSubtask: (parentId: number, title: string) => Promise<boolean>
  busy?: boolean
}>()

const emit = defineEmits<{ history: [item: TodoItem]; toggle: [item: TodoItem]; edit: [item: TodoItem]; remove: [item: TodoItem]; reorder: [ids: number[]] }>()
const list = ref<InstanceType<typeof SubtaskList>>()

const session = useSession()

const isMine = computed(() => props.todo.user_id === session.user.value?.id)
const scheduleText = computed(() => formatSchedule(props.todo.scheduled_start_at, props.todo.scheduled_end_at))
const overdue = computed(() => {
  if (props.todo.completed) return false
  const end = parseApiDate(props.todo.scheduled_end_at)
  return end !== null && end.getTime() < Date.now()
})
const checkLabel = computed(() =>
  props.todo.completed ? t('todos.aria.markActive') : t('todos.aria.markDone'),
)
</script>

<template>
  <li class="todo-card card" :class="{ 'todo-completed': todo.completed }">
    <button
      type="button"
      class="todo-check"
      :class="{ checked: todo.completed }"
      :disabled="busy || !todo.can_edit"
      :aria-label="checkLabel"
      @click="emit('toggle', todo)"
    >
      <Check v-if="todo.completed" class="icon" />
    </button>

    <div class="todo-body">
      <div class="todo-title-row">
        <h3 class="todo-title">{{ todo.title }}</h3>
        <span v-if="!isMine" class="chip chip-shared" :title="t('todoCard.sharedTitle')">
          <User class="icon" />
          {{ t('todoCard.shared') }} · {{ todo.user_id }}
        </span>
        <span v-if="overdue" class="chip chip-overdue">{{ t('todoCard.overdue') }}</span>
      </div>

      <TodoDescription :item="todo" />

      <div class="todo-meta">
        <span v-if="todo.category" class="chip chip-category">
          <Folder class="icon" />
          {{ todo.category.name }}
        </span>
        <span v-for="tag in todo.tags" :key="tag" class="chip chip-tag"># {{ tag }}</span>
        <span v-if="scheduleText" class="chip chip-schedule" :class="{ 'chip-overdue-text': overdue }">
          <AlarmClock class="icon" />
          {{ scheduleText }}
        </span>
        <span v-if="todo.created_by?.type === 'access_key'" class="chip chip-category source-badge">
          <Key class="icon" />{{ t('history.badge', { name: todo.created_by.name }) }}
        </span>
        <span class="todo-time">{{ t('todoCard.createdAt', { time: formatDateTime(todo.created_at) }) }}</span>
      </div>
    </div>

    <div class="todo-tools">
      <div v-if="todo.can_edit" class="todo-actions">
        <button type="button" class="icon-btn" :title="t('subtasks.add')" :disabled="busy" @click="list?.startAdding()">
          <Plus class="icon" />
        </button>
        <button type="button" class="icon-btn" :title="t('todoCard.edit')" :disabled="busy" @click="emit('edit', todo)">
          <EditPen class="icon" />
        </button>
      </div>
      <ActionMenu :name="todo.title" :disabled="busy">
        <button type="button" role="menuitem" @click="emit('history', todo)">
          <Clock class="icon" />{{ t('history.title') }}
        </button>
        <button v-if="todo.can_edit" type="button" role="menuitem" class="danger" @click="emit('remove', todo)">
          <Delete class="icon" />{{ t('todoCard.delete') }}
        </button>
      </ActionMenu>
    </div>
    <SubtaskList
      @history="emit('history', $event)"
      :source="source" :selected-tags="selectedTags" ref="list" :todo="todo" :busy="busy" :query="query" :add-subtask="addSubtask"
      @toggle="emit('toggle', $event)" @edit="emit('edit', $event)"
      @remove="emit('remove', $event)" @reorder="emit('reorder', $event)"
    />
  </li>
</template>

<style scoped>
.source-badge { max-width: 100%; white-space: normal; overflow-wrap: anywhere; }
.todo-tools { display: flex; align-items: center; gap: 2px; }
</style>
