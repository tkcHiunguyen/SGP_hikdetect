import assert from 'node:assert/strict'
import { test } from 'node:test'
import vue from '@vitejs/plugin-vue'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'

test('modal size and actions are chosen by the caller', async t => {
  const server = await createServer({
    configFile: false,
    plugins: [vue()],
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, watch: null, ws: false },
  })
  t.after(() => server.close())
  const { default: Modal } = await server.ssrLoadModule('/src/components/ui/AppModal.vue')
  const render = (props, slots) => renderToString(h(Modal, { title: 'Histogram', ...props }, slots))

  assert.doesNotMatch(await render(), /<footer/)
  const histogram = await render({ width: 640, height: 360, showOk: true })
  assert.match(histogram, /width:640px;height:360px/)
  assert.match(histogram, />OK</)
  assert.doesNotMatch(histogram, />Apply<|>Cancel</)

  const settings = await render({ showApply: true, showCancel: true }, { actions: () => h('button', 'Reset') })
  assert.match(settings, />Reset<.*>Cancel<.*>Apply</s)
  assert.doesNotMatch(settings, />OK</)
})
