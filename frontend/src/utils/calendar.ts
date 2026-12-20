import type { Todo } from '../api/types'
import { formatDate, parseApiDate } from './datetime'

export function weekdaysFor(locale: string) {
  const formatter = new Intl.DateTimeFormat(locale, { weekday: 'short' })
  // 2024-01-01 was a Monday.
  return Array.from({ length: 7 }, (_, i) => formatter.format(new Date(2024, 0, i + 1)))
}

export function monthDays(month: Date) {
  const year = month.getFullYear()
  const index = month.getMonth()
  const offset = (new Date(year, index, 1).getDay() + 6) % 7
  const lastDay = new Date(year, index + 1, 0).getDate()
  const weeks = Math.ceil((offset + lastDay) / 7)
  return Array.from({ length: weeks * 7 }, (_, i) => {
    const day = new Date(year, index, 1 + i - offset)
    return { day, key: formatDate(day), adjacent: day.getMonth() !== index }
  })
}

export function shiftMonth(date: Date, by: number) {
  const year = date.getFullYear()
  const month = date.getMonth() + by
  const last = new Date(year, month + 1, 0).getDate()
  return new Date(year, month, Math.min(date.getDate(), last))
}

export function schedule(todos: Todo[]) {
  const unscheduled: Todo[] = []
  const events = []
  for (const todo of todos) {
    const start = parseApiDate(todo.scheduled_start_at)
    if (!start) {
      unscheduled.push(todo)
      continue
    }
    const end = parseApiDate(todo.scheduled_end_at) ?? start
    events.push({ todo, time: start.getTime(), first: formatDate(start), last: formatDate(end) })
  }
  events.sort((a, b) => a.time - b.time || a.todo.id - b.todo.id)
  return { events, unscheduled }
}

// Keep each multi-day bar in the same row until Sunday, even when another bar ends.
export function calendarDays(month: Date, events: ReturnType<typeof schedule>['events']) {
  const days = monthDays(month).map(day => ({
    ...day, items: [] as Todo[], bars: new Map<number, (typeof events)[number]>(),
  }))
  const visible = events.filter(e => e.first <= days[days.length - 1].key && e.last >= days[0].key)
  for (const [index, day] of days.entries()) {
    const active = visible.filter(e => e.first <= day.key && e.last >= day.key)
    day.items = active.map(e => e.todo)
    if (index % 7 !== 0) {
      for (const [row, event] of days[index - 1].bars) {
        if (event.last >= day.key) day.bars.set(row, event)
      }
    }
    if (day.bars.size === 3) continue
    const continuing = new Set(day.bars.values())
    const candidates = active.filter(e => !continuing.has(e))
    candidates.sort((a, b) => Number(a.first === a.last) - Number(b.first === b.last))
    for (const event of candidates) {
      const row = [0, 1, 2].find(r => !day.bars.has(r))
      if (row === undefined) break
      day.bars.set(row, event)
    }
  }
  return days
}
