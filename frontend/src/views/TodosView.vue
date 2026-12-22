<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useSession } from '../stores/session'
import type { TodoItem } from '../api/types'
import { useRoute, useRouter } from 'vue-router'
import { matchesTask, sourceId } from '../composables/subtasks'
import { useTodos } from '../composables/useTodos'
import { parseApiDate } from '../utils/datetime'
import { t, useI18n } from '../i18n'
import HistoryModal from '../components/HistoryModal.vue'
import TodoCard from '../components/TodoCard.vue'
import TodoFormModal from '../components/TodoFormModal.vue'
import AppSelect, { type AppSelectOption } from '../components/AppSelect.vue'
import {
  Close,
  Plus,
  Refresh,
  Search,
  Tickets,
  Folder,
  ArrowLeft,
  ArrowRight,
} from '@element-plus/icons-vue'

const PAGE_SIZE = 10

type StatusFilter = 'all' | 'active' | 'done'
type SortKey = 'created_desc' | 'created_asc' | 'schedule_asc' | 'schedule_desc' | 'title_asc'

const historyItem = ref<TodoItem>()
const { locale } = useI18n()

const sortOptions = computed<AppSelectOption<SortKey>[]>(() => [
  { value: 'created_desc', label: t('todos.sort.createdDesc') },
  { value: 'created_asc', label: t('todos.sort.createdAsc') },
  { value: 'schedule_asc', label: t('todos.sort.scheduleAsc') },
  { value: 'schedule_desc', label: t('todos.sort.scheduleDesc') },
  { value: 'title_asc', label: t('todos.sort.titleAsc') },
])

const route = useRoute()
const router = useRouter()
const {
  categories, categoriesLoaded, todos, loading, formOpen, editingTodo, busyIds, refreshAll,
  openCreate, openEdit, onSaved, toggleCompleted, addSubtask, reorder, removeTodo,
} = useTodos()

const statusFilter = ref<StatusFilter>('all')
const sortKey = ref<SortKey>('created_desc')
const selectedCategory = computed(() => {
  const category = route.query.category
  if (typeof category !== 'string' || !/^[1-9]\d*$/.test(category)) return
  return categories.value.find(item => item.id === Number(category))
})
const categoryFilter = computed<number | 'all'>({
  get: () => selectedCategory.value?.id ?? 'all',
  set: category => {
    void router.replace({ hash: route.hash, query: { ...route.query, category: category === 'all' ? undefined : String(category) } })
  },
})
watch([categoriesLoaded, categories, () => route.query.category], ([loaded, , category]) => {
  if (loaded && category !== undefined && !selectedCategory.value) categoryFilter.value = 'all'
})

const selectedTags = ref<string[]>([])
const tagsByTodo = computed(() => new Map(todos.value.map(todo => [
  todo.id, new Set([todo, ...todo.subtasks].flatMap(item => item.tags)),
])))
const tags = computed(() => {
  const names = new Set<string>()
  for (const group of tagsByTodo.value.values()) {
    for (const tag of group) names.add(tag)
  }
  return [...names].sort((a, b) => a.localeCompare(b, locale.value))
})

function toggleTag(tag: string) {
  selectedTags.value = selectedTags.value.includes(tag)
    ? selectedTags.value.filter(name => name !== tag)
    : [...selectedTags.value, tag]
}

watch(tags, names => {
  const remaining = selectedTags.value.filter(tag => names.includes(tag))
  if (remaining.length !== selectedTags.value.length) selectedTags.value = remaining
})
const searchQuery = ref('')

const page = ref(1)
const session = useSession()
const source = ref('all')
const sources = computed(() => {
  const options = new Map<string, string>([['all', t('history.sources')]])
  for (const todo of todos.value) {
    for (const item of [todo, ...todo.subtasks]) {
      const by = item.created_by
      const label = !by ? t('history.legacy') : by.type === 'access_key' ? by.name + ' · #' + by.id
        : by.id === session.user.value?.id ? t('history.mine') : by.name + ' · @' + by.id
      if (!options.has(sourceId(item))) options.set(sourceId(item), label)
    }
  }
  return Array.from(options, ([value, label]) => ({ value, label }))
})
watch(sources, options => {
  if (!options.some(o => o.value === source.value)) source.value = 'all'
})

const query = computed(() => searchQuery.value.trim().toLocaleLowerCase())

/** 依据分类、标签、状态、关键词与排序得到当前应展示的待办 */
const visibleTodos = computed(() => {
  const filtered = todos.value.filter((todo) => {
    if (source.value !== 'all' && ![todo, ...todo.subtasks].some(item => sourceId(item) === source.value)) return false
    if (categoryFilter.value !== 'all' && todo.category_id !== categoryFilter.value) return false
    if (!selectedTags.value.every(tag => tagsByTodo.value.get(todo.id)?.has(tag))) return false
    if (statusFilter.value === 'active' && todo.completed) return false
    if (statusFilter.value === 'done' && !todo.completed) return false
    return !query.value || matchesTask(todo, query.value)
      || todo.subtasks.some((item) => matchesTask(item, query.value))
  })
  const time = (value: string | null) => (value ? (parseApiDate(value)?.getTime() ?? null) : null)
  return filtered.sort((a, b) => {
    if (sortKey.value === 'created_asc') {
      return (time(a.created_at) ?? 0) - (time(b.created_at) ?? 0)
    }
    if (sortKey.value === 'schedule_asc') {
      return (time(a.scheduled_start_at) ?? Number.POSITIVE_INFINITY) - (time(b.scheduled_start_at) ?? Number.POSITIVE_INFINITY)
    }
    if (sortKey.value === 'schedule_desc') {
      return (time(b.scheduled_start_at) ?? Number.NEGATIVE_INFINITY) - (time(a.scheduled_start_at) ?? Number.NEGATIVE_INFINITY)
    }
    if (sortKey.value === 'title_asc') {
      return a.title.localeCompare(b.title, locale.value)
    }
    return (time(b.created_at) ?? 0) - (time(a.created_at) ?? 0)
  })
})

const maxPage = computed(() => Math.max(1, Math.ceil(visibleTodos.value.length / PAGE_SIZE)))
const pageTodos = computed(() =>
  visibleTodos.value.slice((page.value - 1) * PAGE_SIZE, page.value * PAGE_SIZE),
)

/** 参考实现：首页、末页与当前页附近，间隔以省略号表示 */
const pageButtons = computed(() => {
  const pages: Array<{ page: number; gap: boolean }> = []
  const relevant = Array.from({ length: maxPage.value }, (_, index) => index + 1).filter(
    (item) => item === 1 || item === maxPage.value || Math.abs(item - page.value) <= 1,
  )
  let previous = 0
  for (const item of relevant) {
    if (item - previous > 1) pages.push({ page: 0, gap: true })
    pages.push({ page: item, gap: false })
    previous = item
  }
  return pages
})

watch([source, statusFilter, categoryFilter, selectedTags, sortKey, searchQuery], () => {
  page.value = 1
})

watch(maxPage, (value) => {
  if (page.value > value) page.value = value
})

onMounted(() => { void refreshAll() })
</script>

<template>
  <div class="page todos-page">
    <aside class="todos-sidebar">
      <section class="sidebar-panel">
        <h2 class="sidebar-title">{{ t('todos.categories') }}</h2>
        <nav class="sidebar-nav">
          <button
            type="button"
            class="sidebar-item"
            :class="{ active: categoryFilter === 'all' }"
            @click="categoryFilter = 'all'"
          >
            <Tickets class="icon sidebar-icon" />
            {{ t('todos.allTodos') }}
          </button>
          <button
            v-for="category in categories"
            :key="category.id"
            type="button"
            class="sidebar-item"
            :class="{ active: categoryFilter === category.id }"
            @click="categoryFilter = category.id"
          >
            <Folder class="icon sidebar-icon" />
            {{ category.name }}
          </button>
          <p v-if="!loading && categories.length === 0" class="sidebar-empty muted">
            {{ t('todos.categoriesEmpty') }}
          </p>
        </nav>
        <p class="sidebar-hint muted">{{ t('todos.categoriesHint') }}</p>
      </section>
      <section v-if="tags.length" class="sidebar-panel">
        <h2 class="sidebar-title">{{ t('history.tags') }}</h2>
        <div class="filter-chips">
          <button v-for="tag in tags" :key="tag" type="button" class="chip"
            :class="selectedTags.includes(tag) ? 'chip-category' : 'chip-tag'"
            :aria-pressed="selectedTags.includes(tag)" @click="toggleTag(tag)">
            # {{ tag }}
          </button>
        </div>
      </section>
    </aside>

    <section class="todos-main">
      <header class="todos-header">
        <div>
          <h1>{{ t('todos.title') }}</h1>
          <p class="muted">{{ t('todos.count', { count: visibleTodos.length }) }}</p>
        </div>
        <button type="button" class="btn btn-primary" @click="openCreate">
          <Plus class="icon" />
          {{ t('todos.create') }}
        </button>
      </header>

      <div class="toolbar">
        <div class="segmented">
          <button type="button" :class="{ active: statusFilter === 'all' }" @click="statusFilter = 'all'">
            {{ t('todos.filter.all') }}
          </button>
          <button type="button" :class="{ active: statusFilter === 'active' }" @click="statusFilter = 'active'">
            {{ t('todos.filter.active') }}
          </button>
          <button type="button" :class="{ active: statusFilter === 'done' }" @click="statusFilter = 'done'">
            {{ t('todos.filter.done') }}
          </button>
        </div>
        <div class="search-box">
          <Search class="icon search-icon" />
          <input
            v-model="searchQuery"
            type="search"
            class="search-input"
            :placeholder="t('todos.searchPlaceholder')"
          />
        </div>
        <AppSelect v-model="source" class="sort-select" :options="sources" :aria-label="t('history.source')" />
        <AppSelect v-model="sortKey" class="sort-select" :options="sortOptions" :aria-label="t('todos.sortAria')" />
        <button type="button" class="btn" :disabled="loading || busyIds.size > 0" @click="refreshAll">
          <Refresh class="icon" />
          {{ t('todos.refresh') }}
        </button>
      </div>

      <div v-if="selectedCategory || selectedTags.length" class="filter-chips active-filters">
        <button v-if="selectedCategory" type="button" class="chip chip-category"
          :aria-label="t('todos.removeCategoryFilter', { name: selectedCategory.name })"
          @click="categoryFilter = 'all'">
          <Folder class="icon" /> {{ selectedCategory.name }} <Close class="icon" />
        </button>
        <button v-for="tag in selectedTags" :key="tag" type="button" class="chip chip-tag"
          :aria-label="t('todos.removeTagFilter', { name: tag })" @click="toggleTag(tag)">
          # {{ tag }} <Close class="icon" />
        </button>
      </div>

      <div v-if="loading" class="empty-state">
        <span class="spinner spinner-lg"></span>
        <p class="muted">{{ t('common.loading') }}</p>
      </div>

      <div v-else-if="pageTodos.length === 0" class="empty-state card">
        <div class="empty-icon"><Tickets class="icon icon-xl" /></div>
        <p class="empty-title">
          {{ visibleTodos.length === 0 ? t('todos.emptyFiltered') : t('todos.emptyPage') }}
        </p>
        <p class="muted">{{ t('todos.emptyHint') }}</p>
        <button type="button" class="btn btn-primary" @click="openCreate">
          <Plus class="icon" />
          {{ t('todos.create') }}
        </button>
      </div>

      <ul v-else class="todo-list">
        <TodoCard
          v-for="todo in pageTodos"
          :key="todo.id"
          :todo="todo"
          :busy="busyIds.has(todo.id)"
          :query="query" :source="source" :selected-tags="selectedTags" @history="historyItem = $event"
          :add-subtask="addSubtask"
          @toggle="toggleCompleted"
          @edit="openEdit"
          @remove="removeTodo"
          @reorder="reorder(todo.id, $event)"
        />
      </ul>

      <footer v-if="!loading && maxPage > 1" class="pagination">
        <button
          type="button"
          class="btn btn-sm"
          :disabled="page <= 1"
          @click="page -= 1"
        >
          <ArrowLeft class="icon" />
          {{ t('todos.prevPage') }}
        </button>
        <template v-for="item in pageButtons" :key="item.gap ? `gap-${item.page}` : `page-${item.page}`">
          <span v-if="item.gap" class="page-gap">…</span>
          <button
            v-else
            type="button"
            class="page-button"
            :class="{ active: item.page === page }"
            :aria-current="item.page === page ? 'page' : undefined"
            @click="page = item.page"
          >
            {{ item.page }}
          </button>
        </template>
        <button
          type="button"
          class="btn btn-sm"
          :disabled="page >= maxPage"
          @click="page += 1"
        >
          {{ t('todos.nextPage') }}
          <ArrowRight class="icon" />
        </button>
      </footer>
    </section>

    <HistoryModal :open="!!historyItem" :item="historyItem" @close="historyItem = undefined" />
    <TodoFormModal
      :open="formOpen"
      :todo="editingTodo"
      :categories="categories"
      @close="formOpen = false"
      @saved="onSaved"
    />
  </div>
</template>
