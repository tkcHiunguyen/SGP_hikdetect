import assert from 'node:assert/strict'
import { test } from 'node:test'
import vue from '@vitejs/plugin-vue'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'

test('tabs render WAI-ARIA tablist, active tab selection and panel content', async t => {
  const server = await createServer({
    configFile: false,
    plugins: [vue()],
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, watch: null, ws: false },
  })
  t.after(() => server.close())
  const { default: Tabs } = await server.ssrLoadModule('/src/components/ui/AppTabs.vue')
  const items = [
    { id: 'flow', label: 'Flow Diagram', icon: '/flow.svg', hoverMotion: 'flow' },
    { id: 'paper', label: 'Paper Check', icon: '/check.svg', hoverMotion: 'check' },
    { id: 'params', label: 'Parameters', disabled: true },
  ]

  const html = await renderToString(
    h(Tabs, { tabs: items, modelValue: 'paper', label: 'Detection Config sections' }, {
      default: ({ active }) => h('p', `Panel: ${active}`),
    }),
  )

  assert.match(html, /role="tablist"/)
  assert.match(html, /aria-label="Detection Config sections"/)
  assert.match(html, /role="tab"[^>]*aria-selected="false"[^>]*tabindex="-1"[^>]*>.*data-motion="flow".*Flow Diagram/s)
  assert.match(html, /role="tab"[^>]*aria-selected="true"[^>]*tabindex="0"[^>]*>.*data-motion="check".*Paper Check/s)
  assert.match(html, /disabled[^>]*>.*Parameters/s)
  assert.match(html, /role="tabpanel"/)
  assert.match(html, /Panel: paper/)
})
