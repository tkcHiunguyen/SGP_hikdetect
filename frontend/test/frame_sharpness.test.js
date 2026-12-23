import assert from 'node:assert/strict'
import { test } from 'node:test'
import { effectScope, nextTick, ref, shallowRef } from 'vue'
import { useFrameSharpness } from '../src/features/stream/live_stream/useFrameSharpness.js'

test('sharpness matches OpenCV Laplacian variance on mono8, rgb8 and bgr8 frames', async t => {
  globalThis.self = { postMessage: t.mock.fn() }
  t.after(() => { delete globalThis.self })
  await import('../src/features/stream/live_stream/workers/frameSharpness.worker.js')
  function score(width, height, format, values) {
    const info = { width, height, pixel_format: format }
    self.onmessage({ data: { info, pixels: new Uint8Array(values) } })
    return self.postMessage.mock.calls.at(-1).arguments[0]
  }

  assert.equal(score(1, 1, 'mono8', [7]), 0)
  assert.equal(score(2, 1, 'mono8', [0, 1]), 4)
  assert.equal(score(3, 3, 'mono8', [0, 0, 120, 0, 0, 120, 0, 0, 120]), 22400)
  const rgb = [255, 0, 0, 0, 255, 0, 0, 0, 255, 11, 26, 175, 146, 48, 155, 253, 107, 53]
  const bgr = [0, 0, 255, 0, 255, 0, 255, 0, 0, 175, 26, 11, 155, 48, 146, 53, 107, 253]
  for (const [format, pixels] of [['rgb8', rgb], ['bgr8', bgr]]) {
    assert.ok(Math.abs(score(3, 2, format, pixels) - 81746.88888888889) < 1e-8)
  }
})

test('sharpness samples only the latest frame while idle and resets on hide, preview loss and disposal', async t => {
  t.mock.timers.enable({ apis: ['setInterval'] })
  const workers = []
  globalThis.Worker = class {
    constructor() { workers.push(this) }
    postMessage = t.mock.fn()
    terminate = t.mock.fn()
  }
  const scope = effectScope()
  t.after(() => {
    scope.stop()
    delete globalThis.Worker
  })
  const frame = shallowRef(null)
  const enabled = ref(false)
  const { currentScore, maxScore } = scope.run(() => useFrameSharpness(frame, enabled))
  const scores = () => [currentScore.value, maxScore.value]
  const sample = value => ({ info: { width: 1, height: 1, pixel_format: 'mono8' }, pixels: Uint8Array.of(value) })
  frame.value = sample(1)
  await nextTick()
  assert.equal(workers.length, 0)
  enabled.value = true
  await nextTick()
  const [worker] = workers
  frame.value = sample(2)
  t.mock.timers.tick(150)
  assert.equal(worker.postMessage.mock.callCount(), 1)
  worker.onmessage({ data: 45 })
  frame.value = sample(3)
  t.mock.timers.tick(150)
  assert.deepEqual(worker.postMessage.mock.calls[1].arguments, [frame.value])
  worker.onmessage({ data: 0 })
  assert.deepEqual(scores(), [0, 45])
  t.mock.timers.tick(150)
  assert.equal(worker.postMessage.mock.callCount(), 2)

  enabled.value = false
  await nextTick()
  assert.equal(worker.terminate.mock.callCount(), 1)
  assert.deepEqual(scores(), [null, null])
  enabled.value = true
  await nextTick()
  workers[1].onmessage({ data: 10 })
  assert.deepEqual(scores(), [10, 10])
  frame.value = null
  await nextTick()
  assert.equal(workers[1].terminate.mock.callCount(), 1)
  assert.deepEqual(scores(), [null, null])
  frame.value = sample(4)
  await nextTick()
  scope.stop()
  assert.equal(workers[2].terminate.mock.callCount(), 1)
})
