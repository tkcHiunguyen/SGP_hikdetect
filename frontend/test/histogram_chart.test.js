import assert from 'node:assert/strict'
import { test } from 'node:test'
import vue from '@vitejs/plugin-vue'
import { createServer } from 'vite'
import { createRenderer, h, nextTick, shallowReactive, ssrContextKey } from 'vue'
import { renderToString } from 'vue/server-renderer'

test('Gray8 histogram draws only supplied pixel counts and stays empty without data', async t => {
  const server = await createServer({
    configFile: false,
    plugins: [vue()],
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, watch: null, ws: false },
  })
  t.after(() => server.close())
  const { default: Chart } = await server.ssrLoadModule('/src/features/stream/live_stream/components/StreamHistogramChart.vue')
  const render = props => renderToString(h(Chart, props))

  const bins = new Array(256).fill(0)
  bins[0] = 8
  bins[255] = 2
  const live = await render({ bins })
  assert.match(live, /Gray8 histogram from 0 to 255, 256 bins/)
  assert.doesNotMatch(live, /Sample data/)
  assert.equal((live.match(/<rect /g) ?? []).length, 256)
  assert.match(live, /x="0" y="0"[^>]*height="8"/)
  assert.match(live, /x="255" y="6"[^>]*height="2"/)
  assert.doesNotMatch(await render({ bins: [] }), /Sample data|<rect |NaN|Infinity/)

  // A few pixels around the old 4,000 boundary used to double the scale.
  for (const peak of [3999, 4001]) {
    bins[0] = peak
    const chart = await render({ bins })
    assert.match(chart, /viewBox="0 0 256 4800"/)
    assert.match(chart, new RegExp(`x="0" y="${4800 - peak}"[^>]*height="${peak}"`))
  }

  await t.test('one live Y axis grows immediately and shrinks only after a full second below half', async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] })
    // Keep the chart setup alive across updates without mounting a browser DOM.
    const { createApp } = createRenderer({ createComment: () => ({}), insert() {}, remove() {} })
    const props = shallowReactive({ bins })
    let yMax
    const app = createApp({
      setup(_, context) { yMax = Chart.setup(props, context).yMax },
      render: () => null,
    }).provide(ssrContextKey, {})
    app.mount({})
    t.after(() => app.unmount())
    async function update(peak, expected) {
      props.bins = bins.with(0, peak)
      await nextTick()
      assert.equal(yMax.value, expected)
    }
    await update(3999, 4800)
    await update(5200, 6000)
    await update(2200, 6000)
    t.mock.timers.tick(700)
    await update(3000, 6000)
    await update(2100, 6000)
    t.mock.timers.tick(999)
    await update(2330, 6000)
    t.mock.timers.tick(1)
    assert.equal(yMax.value, 2600)
  })
})
