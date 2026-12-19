import assert from 'node:assert/strict'
import { test, after } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
})
after(() => vite.close())

const storage = new Map()
const key = 'todo-frontend/session'
const localStorage = {
  getItem: k => storage.get(k) ?? null,
  setItem: (k, v) => storage.set(k, v),
  removeItem: k => storage.delete(k),
}
Object.defineProperty(globalThis, 'localStorage', { value: localStorage, configurable: true })
globalThis.window = new EventTarget()
const { useSession } = await vite.ssrLoadModule('/src/stores/session.ts')
const { apiRequest } = await vite.ssrLoadModule('/src/api/client.ts')
const { useAuth } = await vite.ssrLoadModule('/src/stores/auth.ts')
const session = useSession()
session.onUnauthorized(() => session.clear())

function signIn() {
  session.setSession('old', null, 'refresh', null, { id: 'alice' })
}

function switchAccount(id) {
  if (id) storage.set(key, JSON.stringify({ token: id, refreshToken: id + '-refresh', user: { id } }))
  else storage.delete(key)
  window.dispatchEvent(Object.assign(new Event('storage'), { key }))
}

for (const status of [0, 503, 429]) {
  test(`refresh error ${status} preserves the session and reports the failure`, async () => {
    signIn()
    const original = storage.get(key)
    globalThis.fetch = async url => {
      if (url !== '/api/v1/auth/refresh') return new Response(null, { status: 401 })
      if (!status) throw new TypeError('offline')
      return new Response(null, { status })
    }
    await useAuth().validateStoredSession()
    assert.equal(session.token.value, 'old')
    await assert.rejects(apiRequest('/todos'), { status })
    assert.equal(storage.get(key), original)
    assert.equal(session.refreshToken.value, 'refresh')
  })
}

test('a rejected refresh token clears the session', async () => {
  signIn()
  globalThis.fetch = async () => new Response(null, { status: 401 })
  await assert.rejects(apiRequest('/todos'), { status: 401 })
  assert.equal(session.isAuthenticated.value, false)
  assert.equal(storage.has(key), false)
})

test('two concurrent requests share one successful refresh and retry', async () => {
  signIn()
  let refreshes = 0
  globalThis.fetch = async (url, options) => {
    if (url === '/api/v1/auth/refresh') {
      refreshes++
      return Response.json({ access_token: 'new', refresh_token: 'next' })
    }
    if (options.headers.Authorization === 'Bearer old') return new Response(null, { status: 401 })
    assert.equal(options.headers.Authorization, 'Bearer new')
    return Response.json([])
  }
  await Promise.all([apiRequest('/todos'), apiRequest('/categories')])
  assert.equal(refreshes, 1)
  assert.equal(session.refreshToken.value, 'next')
})

test('a late refresh cannot overwrite a new account or replay a mutation as that user', async () => {
  signIn()
  const requests = []
  globalThis.fetch = async (url, options) => {
    requests.push([url, options.method])
    if (url !== '/api/v1/auth/refresh') return new Response(null, { status: 401 })
    switchAccount('bob')
    return Response.json({ access_token: 'alice-new', refresh_token: 'alice-new-refresh' })
  }
  await assert.rejects(apiRequest('/todos/1', { method: 'DELETE' }))
  assert.deepEqual(requests, [['/api/v1/todos/1', 'DELETE'], ['/api/v1/auth/refresh', 'POST']])
  assert.equal(session.token.value, 'bob')
  assert.equal(JSON.parse(storage.get(key)).user.id, 'bob')
})

test('a late profile response cannot restore a signed-out account', async () => {
  signIn()
  globalThis.fetch = async () => {
    switchAccount(null)
    return Response.json({ id: 'alice' })
  }
  await useAuth().validateStoredSession()
  assert.equal(session.user.value, null)
  assert.equal(storage.has(key), false)
})
