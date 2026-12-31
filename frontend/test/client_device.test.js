import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  collectClientMetadata,
  getOrCreateClientUid,
  resetCachedClientUid,
} from '../src/services/clientIdentity.js'
import { postJson } from '../src/services/http.js'

test('getOrCreateClientUid persists one UUID in localStorage and reuses it', t => {
  const storage = new Map()
  const prevStorage = globalThis.localStorage
  globalThis.localStorage = {
    getItem: key => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, String(value)),
  }
  resetCachedClientUid()
  t.after(() => {
    resetCachedClientUid()
    if (prevStorage === undefined) delete globalThis.localStorage
    else globalThis.localStorage = prevStorage
  })

  const first = getOrCreateClientUid()
  assert.match(first, /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/)
  resetCachedClientUid()
  assert.equal(getOrCreateClientUid(), first)
})

test('collectClientMetadata gathers browser, OS, resolution, DPR and desktop detection', t => {
  const prevWindow = globalThis.window
  const prevScreen = globalThis.screen
  const prevNavigator = globalThis.navigator
  resetCachedClientUid()

  Object.defineProperty(globalThis, 'navigator', {
    value: { userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Edg/132.0.0.0' },
    configurable: true,
  })
  globalThis.screen = { width: 1920, height: 1080 }
  globalThis.window = { devicePixelRatio: 1.25 }

  t.after(() => {
    resetCachedClientUid()
    if (prevWindow === undefined) delete globalThis.window
    else globalThis.window = prevWindow
    if (prevScreen === undefined) delete globalThis.screen
    else globalThis.screen = prevScreen
    Object.defineProperty(globalThis, 'navigator', { value: prevNavigator, configurable: true })
  })

  const webMeta = collectClientMetadata()
  assert.equal(webMeta.client_type, 'web')
  assert.equal(webMeta.os_name, 'Windows')
  assert.equal(webMeta.browser_name, 'Edge')
  assert.equal(webMeta.screen_resolution, '1920x1080')
  assert.equal(webMeta.device_pixel_ratio, 1.25)
  assert.equal(typeof webMeta.timezone, 'string')

  globalThis.window = { devicePixelRatio: 1.5, chrome: { webview: {} } }
  const webviewMeta = collectClientMetadata()
  assert.equal(webviewMeta.client_type, 'desktop')
  assert.equal(webviewMeta.browser_name, 'WebView2')
  assert.equal(webviewMeta.device_pixel_ratio, 1.5)

  globalThis.window = { devicePixelRatio: 1.5, pywebview: {} }
  const desktopMeta = collectClientMetadata()
  assert.equal(desktopMeta.client_type, 'desktop')
  assert.equal(desktopMeta.browser_name, 'WebView2')
})

test('http requests attach x-client-id alongside content-type', async t => {
  const calls = []
  const prevFetch = globalThis.fetch
  globalThis.fetch = async (path, options) => {
    calls.push({ path, options })
    return { ok: true, status: 200, json: async () => ({ ok: true }) }
  }
  t.after(() => { globalThis.fetch = prevFetch })

  await postJson('/api/clients/register', { client_uid: getOrCreateClientUid() })
  assert.equal(calls.length, 1)
  assert.equal(calls[0].options.headers['content-type'], 'application/json')
  assert.equal(calls[0].options.headers['x-client-id'], getOrCreateClientUid())
})
