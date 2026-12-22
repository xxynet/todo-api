import { reactive, ref } from 'vue'
import { t } from '../i18n'
import type { Category, Todo, TodoItem } from '../api/types'
import { confirmCompletion, mergeSavedTodo } from '../composables/subtasks'
import { getErrorMessage } from '../api/client'
import { listCategories } from '../api/categories'
import { createTodo, deleteTodo, listTodos, updateTodo } from '../api/todos'
import { useSession } from '../stores/session'
import { toast } from '../composables/toast'
import { confirmDialog } from '../composables/confirm'

export function useTodos() {
  const session = useSession()

  const categoriesLoaded = ref(false)
  const categories = ref<Category[]>([])
  const todos = ref<Todo[]>([])
  const loading = ref(false)

  const formOpen = ref(false)
  const editingTodo = ref<TodoItem | null>(null)
  const busyIds = reactive(new Set<number>())

  /** 全量拉取（后端单页上限 100，循环翻页取完） */
  async function fetchAllTodos(): Promise<Todo[]> {
    const all: Todo[] = []
    const limit = 100
    for (let offset = 0; offset < 100_000; offset += limit) {
      const batch = await listTodos({ offset, limit })
      all.push(...batch)
      if (batch.length < limit) return all
    }
    return all
  }

  async function refreshAll(): Promise<void> {
    loading.value = true
    try {
      const [categoryList, todoList] = await Promise.all([listCategories(), fetchAllTodos()])
      categories.value = categoryList
      categoriesLoaded.value = true
      todos.value = todoList
    } catch (error) {
      toast.error(getErrorMessage(error))
    } finally {
      loading.value = false
    }
  }

  function openCreate(): void {
    editingTodo.value = null
    formOpen.value = true
  }

  function openEdit(todo: TodoItem): void {
    editingTodo.value = todo
    formOpen.value = true
  }

  function onSaved(saved: Todo): void {
    mergeSavedTodo(todos.value, saved)
    formOpen.value = false
  }

  async function saveChange(rootId: number, request: () => Promise<Todo>): Promise<boolean> {
    if (busyIds.has(rootId)) return false
    busyIds.add(rootId)
    try {
      mergeSavedTodo(todos.value, await request())
      return true
    } catch (error) {
      toast.error(getErrorMessage(error))
      return false
    } finally {
      busyIds.delete(rootId)
    }
  }

  async function toggleCompleted(todo: TodoItem): Promise<void> {
    const confirmation = !todo.completed && confirmCompletion(todo)
    if (confirmation && !(await confirmation)) return
    await saveChange(todo.parent_id ?? todo.id, () => updateTodo(todo.id, {
      completed: !todo.completed, complete_subtasks: !!confirmation,
    }))
  }

  async function addSubtask(parentId: number, title: string): Promise<boolean> {
    const user = session.user.value
    if (!user) return false
    return saveChange(parentId, () => createTodo({ user_id: user.id, parent_id: parentId, title }))
  }

  function reorder(parentId: number, ids: number[]): void {
    void saveChange(parentId, () => updateTodo(parentId, { subtask_ids: ids }))
  }

  async function removeTodo(todo: TodoItem): Promise<void> {
    const rootId = todo.parent_id ?? todo.id
    if (busyIds.has(rootId)) return
    const parent = todos.value.find((item) => item.id === rootId)
    if (!parent) return
    const count = todo.parent_id === null ? parent.subtasks.length : 0
    const confirmed = await confirmDialog({
      title: t('todos.deleteTitle'),
      message: count ? t('subtasks.deleteMessage', { title: todo.title, count }) : t('todos.deleteMessage', { title: todo.title }),
      confirmText: t('common.delete'),
      danger: true,
    })
    if (!confirmed) return
    busyIds.add(rootId)
    try {
      await deleteTodo(todo.id)
      if (todo.parent_id === null) todos.value = todos.value.filter((item) => item.id !== todo.id)
      else parent.subtasks = parent.subtasks.filter((item) => item.id !== todo.id)
      toast.success(t('todos.deleted'))
    } catch (error) {
      toast.error(getErrorMessage(error))
    } finally {
      busyIds.delete(rootId)
    }
  }

  return {
    categories, categoriesLoaded, todos, loading, formOpen, editingTodo, busyIds, refreshAll,
    openCreate, openEdit, onSaved, toggleCompleted, addSubtask, reorder, removeTodo,
  }
}
