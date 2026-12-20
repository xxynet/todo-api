import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
})
after(() => vite.close())
const { monthDays, calendarDays, schedule, shiftMonth } = await vite.ssrLoadModule('/src/utils/calendar.ts')

function todo(id, start, end) {
  return { id, scheduled_start_at: start?.toISOString(), scheduled_end_at: end?.toISOString() }
}

test('weeks start on Monday and month changes clamp to leap days', () => {
  const jan = new Date(2024, 0, 31)
  const feb = shiftMonth(jan, 1)
  assert.equal(feb.getDate(), 29)
  assert.equal(monthDays(feb)[0].key, '2024-01-29')
  assert.equal(monthDays(feb).at(-1).key, '2024-03-03')
  assert.equal(monthDays(new Date(2026, 2, 12)).length, 42)
  assert.equal(shiftMonth(jan, -1).getFullYear(), 2023)
})

test('calendar uses local days and orders roots without flattening scheduled children', () => {
  const child = todo(3, new Date(2026, 2, 1))
  const parent = { ...todo(4), subtasks: [child] }
  const { events, unscheduled } = schedule([
    todo(1, new Date(2026, 2, 1, 23, 59)), todo(2, new Date(2026, 2, 1, 0, 1)), parent,
  ])
  assert.deepEqual(unscheduled, [parent])
  const day = calendarDays(new Date(2026, 2, 1), events).find(d => d.key === '2026-03-01')
  assert.deepEqual(day.items.map(t => t.id), [2, 1])
})

test('multi-day bars keep their row, include both endpoints and preserve overflow in agenda', () => {
  const day = d => new Date(2026, 11, d, 12)
  const { events } = schedule([
    todo(1, day(-1), day(2)), todo(2, day(1), day(8)),
    todo(3, day(2)), todo(4, day(2)), todo(5, day(2)),
  ])
  const grid = calendarDays(day(5), events)
  const on = d => grid.find(x => x.day.getTime() === new Date(2026, 11, d).getTime())
  assert.equal(on(2).items.length, 5)
  assert.equal(on(2).bars.size, 3)
  assert.equal(on(2).bars.get(1).todo.id, 2)
  assert.equal(on(3).bars.get(1).todo.id, 2)
  assert.equal(on(8).items[0].id, 2)
  assert.equal(on(9).items.length, 0)
})

test('a hidden bar becomes visible as soon as a row opens up', () => {
  const day = d => new Date(2026, 11, d, 12)
  const { events } = schedule([
    ...[1, 2, 3].map(id => todo(id, day(1), day(2))), todo(4, day(2), day(4)),
  ])
  const days = calendarDays(day(1), events)
  assert.equal(days[2].bars.size, 3)
  assert.equal(days[3].bars.get(0).todo.id, 4)
})
