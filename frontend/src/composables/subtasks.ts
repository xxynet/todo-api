import type { Todo, TodoItem } from '../api/types'
import { confirmDialog } from './confirm'
import { t } from '../i18n'

export function sourceId(item: TodoItem) {
  const by = item.created_by
  if (!by) return 'unknown'
  return by.type + '/' + by.id
}

export function matchesTask(item: TodoItem, query: string): boolean {
  const fields = [item.title, item.description ?? '', ...item.tags]
  if (item.parent_id === null) fields.push(item.category?.name ?? '', item.user_id)
  return fields.join(' ').toLocaleLowerCase().includes(query)
}

export function confirmCompletion(todo: TodoItem | Todo): Promise<boolean> | undefined {
  if (!('subtasks' in todo)) return
  const count = todo.subtasks.filter((child) => !child.completed).length
  if (!count) return
  return confirmDialog({
    title: t('subtasks.completeTitle'),
    message: t('subtasks.completeMessage', { count }),
    confirmText: t('subtasks.completeAll'),
  })
}

export function mergeSavedTodo(roots: Todo[], saved: Todo): void {
  if (saved.parent_id === null) {
    const index = roots.findIndex((item) => item.id === saved.id)
    if (index < 0) roots.unshift(saved)
    else roots.splice(index, 1, saved)
    return
  }
  const parent = roots.find((item) => item.id === saved.parent_id)
  if (!parent) return
  const index = parent.subtasks.findIndex((item) => item.id === saved.id)
  if (index < 0) parent.subtasks.push(saved)
  else parent.subtasks.splice(index, 1, saved)
  if (!saved.completed) parent.completed = false
}
