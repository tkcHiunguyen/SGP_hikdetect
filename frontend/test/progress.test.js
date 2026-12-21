import assert from 'node:assert/strict'
import { test } from 'node:test'
import vue from '@vitejs/plugin-vue'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'

test('progress clamps percentages and omits the value for indeterminate loading', async t => {
  const server = await createServer({
    configFile: false,
    plugins: [vue()],
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, watch: null, ws: false },
  })
  t.after(() => server.close())
  const { default: AppProgress } = await server.ssrLoadModule('/src/components/ui/AppProgress.vue')
  const render = (mode, value) => renderToString(h(AppProgress, { class: mode, value }))

  assert.match(await render('determinate', 35), /<progress [^>]*value="35"/)
  assert.match(await render('determinate paused', -1), /<progress [^>]*value="0"/)
  assert.match(await render('determinate', 105), /<progress [^>]*value="100"/)
  assert.doesNotMatch(await render('indeterminate w-full', 35), /<progress [^>]*value=/)
})
