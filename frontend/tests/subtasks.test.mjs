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
const { buildTagIndex, tagKey, matchesTask, mergeSavedTodo, confirmCompletion } = await vite.ssrLoadModule('/src/composables/subtasks.ts')
const { settleConfirm, useConfirmState } = await vite.ssrLoadModule('/src/composables/confirm.ts')

const root = { id: 1, parent_id: null, user_id: 'alice', title: 'Ship', category: { name: 'Work' }, tags: [] }
const child = { ...root, id: 2, parent_id: 1, title: 'Review', tags: ['Backend'], description: 'Check API' }

test('tag filters group case variants across cards and children and keep the first label', () => {
  const first = { ...root, tags: ['WORK'], subtasks: [{ ...child, tags: ['Work', 'API'] }] }
  const second = { ...root, id: 3, subtasks: [{ ...child, tags: ['work'] }] }
  const { labels, byTodo } = buildTagIndex([first, second])
  assert.deepEqual([...labels], [['work', 'WORK'], ['api', 'API']])
  assert.deepEqual(byTodo.get(1), new Set(['work', 'api']))
  assert.deepEqual(byTodo.get(3), new Set(['work']))
  const selected = tagKey('WoRk')
  assert.equal(tagKey(first.subtasks[0].tags[0]), selected)
  assert.equal(buildTagIndex([second]).labels.get(selected), 'work')
})

test('search identifies only actual child matches for automatic expansion', () => {
  for (const term of ['review', 'backend', 'api']) assert.ok(matchesTask(child, term))
  for (const term of ['alice', 'work']) {
    assert.ok(matchesTask(root, term))
    assert.equal(matchesTask(child, term), false)
  }
})

test('child saves update one card, preserving order and manual parent completion', () => {
  const roots = [{ ...root, completed: true, subtasks: [] }]
  mergeSavedTodo(roots, { ...child, completed: false })
  assert.equal(roots[0].completed, false)
  mergeSavedTodo(roots, { ...child, id: 3, completed: true })
  mergeSavedTodo(roots, { ...child, completed: true })
  assert.equal(roots.length, 1)
  assert.deepEqual(roots[0].subtasks.map(item => item.id), [2, 3])
  assert.equal(roots[0].completed, false)
  assert.equal(confirmCompletion(roots[0]), undefined)
  mergeSavedTodo(roots, { ...roots[0], completed: true, subtasks: [...roots[0].subtasks].reverse() })
  assert.deepEqual(roots[0].subtasks.map(item => item.id), [3, 2])
  mergeSavedTodo(roots, { ...child, completed: false })
  assert.equal(roots[0].completed, false)
})

test('bulk completion requires confirmation only for unfinished children', async () => {
  assert.equal(confirmCompletion(child), undefined)
  const parent = { ...root, subtasks: [{ ...child, completed: false }] }
  for (const answer of [false, true]) {
    const decision = confirmCompletion(parent)
    assert.ok(useConfirmState().visible)
    settleConfirm(answer)
    assert.equal(await decision, answer)
  }
})

test('English and Chinese locale keys and placeholders match', async () => {
  const { zhCN } = await vite.ssrLoadModule('/src/i18n/zh-CN.ts')
  const { en } = await vite.ssrLoadModule('/src/i18n/en.ts')
  assert.deepEqual(Object.keys(zhCN).sort(), Object.keys(en).sort())
  const vars = text => (text.match(/{\w+}/g) ?? []).sort()
  for (const key in zhCN) assert.deepEqual(vars(zhCN[key]), vars(en[key]), key)
})
