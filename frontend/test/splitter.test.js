import assert from 'node:assert/strict'
import { test } from 'node:test'
import vue from '@vitejs/plugin-vue'
import { createServer } from 'vite'
import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'

test('splitter clamps its initial size and disables resizing at a fixed size', async () => {
  const server = await createServer({
    configFile: false,
    plugins: [vue()],
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, watch: null, ws: false },
    appType: 'custom',
  })
  try {
    const { default: AppSplitter } = await server.ssrLoadModule('/src/components/ui/AppSplitter.vue')
    const render = props => renderToString(createSSRApp({ render: () => h(AppSplitter, props) }))

    const clamped = await render({ modelValue: 85, max: 60 })
    assert.match(clamped, /aria-valuenow="60"/)
    assert.match(clamped, /aria-orientation="vertical"/)

    const fixed = await render({ modelValue: 33, min: 8, max: 8, orientation: 'vertical' })
    assert.match(fixed, /aria-valuenow="8"/)
    assert.match(fixed, /aria-orientation="horizontal"/)
    assert.match(fixed, /tabindex="-1" aria-disabled="true"/)
  } finally {
    await server.close()
  }
})
