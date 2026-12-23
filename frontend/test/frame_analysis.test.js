import assert from 'node:assert/strict'
import { test } from 'node:test'
import { effectScope, nextTick, ref, shallowRef } from 'vue'
import { useFrameAnalysis } from '../src/features/stream/live_stream/useFrameAnalysis.js'

test('worker matches OpenCV Gray8 counts and Laplacian variance on mono8, rgb8 and bgr8', async t => {
  globalThis.self = { postMessage: t.mock.fn() }
  t.after(() => { delete globalThis.self })
  await import('../src/features/stream/live_stream/workers/frameAnalysis.worker.js')
  function analyze(width, height, format, values, sharpness = true, histogram = false) {
    const info = { width, height, pixel_format: format }
    self.onmessage({ data: { info, pixels: new Uint8Array(values), sharpness, histogram } })
    return self.postMessage.mock.calls.at(-1).arguments[0]
  }

  assert.deepEqual(analyze(1, 1, 'mono8', [7]), { score: 0, bins: null })
  assert.equal(analyze(2, 1, 'mono8', [0, 1]).score, 4)
  assert.equal(analyze(3, 3, 'mono8', [0, 0, 120, 0, 0, 120, 0, 0, 120]).score, 22400)
  const levels = Array.from({ length: 256 }, (_, i) => i)
  const mono = analyze(259, 1, 'mono8', [...levels, 0, 128, 255], false, true)
  assert.equal(mono.score, null)
  assert.deepEqual(mono.bins, levels.map(i => [0, 128, 255].includes(i) ? 2 : 1))

  const rgb = [255, 0, 0, 0, 255, 0, 0, 0, 255, 11, 26, 175, 146, 48, 155, 253, 107, 53]
  const bgr = [0, 0, 255, 0, 255, 0, 255, 0, 0, 175, 26, 11, 155, 48, 146, 53, 107, 253]
  for (const [format, pixels] of [['rgb8', rgb], ['bgr8', bgr]]) {
    const { score, bins } = analyze(3, 2, format, pixels, true, true)
    assert.ok(Math.abs(score - 81746.88888888889) < 1e-8)
    assert.deepEqual(bins, levels.map(i => [76, 150, 29, 38, 89, 145].includes(i) ? 1 : 0))
  }
})

function setupAnalysis(t) {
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
  const sharpness = ref(false)
  const histogram = ref(false)
  const analysis = scope.run(() => useFrameAnalysis(frame, sharpness, histogram))
  return { workers, scope, frame, sharpness, histogram, ...analysis }
}

test('tools share a worker, sample the latest frame and reset independently or on preview loss', async t => {
  const { workers, scope, frame, sharpness, histogram, currentScore, maxScore, histogramBins } = setupAnalysis(t)
  const scores = () => [currentScore.value, maxScore.value]
  const sample = value => ({ info: { width: 1, height: 1, pixel_format: 'mono8' }, pixels: Uint8Array.of(value) })
  frame.value = sample(1)
  await nextTick()
  assert.equal(workers.length, 0)
  sharpness.value = true
  await nextTick()
  const [worker] = workers
  frame.value = sample(2)
  t.mock.timers.tick(150)
  assert.equal(worker.postMessage.mock.callCount(), 1)
  worker.onmessage({ data: { score: 45, bins: null } })
  frame.value = sample(3)
  t.mock.timers.tick(150)
  assert.deepEqual(worker.postMessage.mock.calls[1].arguments, [{ ...frame.value, sharpness: true, histogram: false }])
  worker.onmessage({ data: { score: 0, bins: null } })
  assert.deepEqual(scores(), [0, 45])
  t.mock.timers.tick(150)
  assert.equal(worker.postMessage.mock.callCount(), 2)

  // Opening Histogram on a stationary image must resample it in the same worker.
  histogram.value = true
  await nextTick()
  t.mock.timers.tick(150)
  assert.equal(workers.length, 1)
  assert.deepEqual(worker.postMessage.mock.calls[2].arguments, [{ ...frame.value, sharpness: true, histogram: true }])
  const bins = new Array(256).fill(0)
  bins[3] = 1
  worker.onmessage({ data: { score: 12, bins } })
  assert.equal(histogramBins.value, bins)
  assert.deepEqual(scores(), [12, 45])
  frame.value = sample(4)
  t.mock.timers.tick(150)
  histogram.value = false
  await nextTick()
  worker.onmessage({ data: { score: 100, bins } })
  assert.deepEqual(histogramBins.value, [])
  assert.deepEqual(scores(), [100, 100])
  assert.equal(worker.terminate.mock.callCount(), 0)

  sharpness.value = false
  await nextTick()
  assert.equal(worker.terminate.mock.callCount(), 1)
  assert.deepEqual(scores(), [null, null])
  sharpness.value = true
  histogram.value = true
  await nextTick()
  // Reopening Sharpness must not accept its old score or drop the pending histogram.
  sharpness.value = false
  await nextTick()
  sharpness.value = true
  await nextTick()
  workers[1].onmessage({ data: { score: 99, bins } })
  assert.deepEqual(scores(), [null, null])
  assert.equal(histogramBins.value, bins)
  t.mock.timers.tick(150)
  workers[1].onmessage({ data: { score: 10, bins } })
  assert.deepEqual(scores(), [10, 10])
  sharpness.value = false
  await nextTick()
  assert.deepEqual(scores(), [null, null])
  assert.equal(histogramBins.value, bins)
  frame.value = null
  await nextTick()
  assert.equal(workers[1].terminate.mock.callCount(), 1)
  assert.deepEqual(histogramBins.value, [])
  assert.deepEqual(scores(), [null, null])
  frame.value = sample(5)
  await nextTick()
  assert.deepEqual(workers[2].postMessage.mock.calls[0].arguments, [{ ...frame.value, sharpness: false, histogram: true }])
  scope.stop()
  assert.equal(workers[2].terminate.mock.callCount(), 1)
})

test('reopening Histogram after worker failure retries once and keeps the Sharpness peak', async t => {
  t.mock.method(console, 'log', () => {})
  const { workers, frame, sharpness, histogram, currentScore, maxScore, histogramBins } = setupAnalysis(t)
  frame.value = { info: {}, pixels: Uint8Array.of(7) }
  sharpness.value = histogram.value = true
  await nextTick()
  const bins = new Array(256).fill(0)
  bins[8] = 1
  workers[0].onmessage({ data: { score: 100, bins } })
  workers[0].onerror(new Error('worker failed'))
  assert.equal(workers[0].terminate.mock.callCount(), 1)
  assert.equal(currentScore.value, null)
  assert.equal(maxScore.value, 100)
  assert.deepEqual(histogramBins.value, [])
  histogram.value = false
  await nextTick()
  frame.value = { info: {}, pixels: Uint8Array.of(8) }
  await nextTick()
  t.mock.timers.tick(1500)
  assert.equal(workers.length, 1)
  histogram.value = true
  await nextTick()
  assert.equal(workers.length, 2)
  assert.deepEqual(workers[1].postMessage.mock.calls[0].arguments, [{ ...frame.value, sharpness: true, histogram: true }])
  workers[1].onmessage({ data: { score: 16, bins } })
  assert.equal(histogramBins.value, bins)
  assert.equal(currentScore.value, 16)
  assert.equal(maxScore.value, 100)
  frame.value = null
  await nextTick()
  assert.equal(maxScore.value, null)
})

test('invalid worker replies clear current readings and release the next frame', async t => {
  const { workers, frame, sharpness, histogram, currentScore, maxScore, histogramBins } = setupAnalysis(t)
  const nextFrame = () => {
    frame.value = { info: {}, pixels: Uint8Array.of(0) }
    t.mock.timers.tick(150)
  }
  sharpness.value = histogram.value = true
  nextFrame()
  await nextTick()
  const [worker] = workers
  const bins = new Array(256).fill(0)
  bins[0] = 1
  for (const fail of [() => worker.onmessage({ data: null }), () => worker.onmessage({}), () => worker.onmessageerror({})]) {
    worker.onmessage({ data: { score: 42, bins } })
    assert.equal(histogramBins.value, bins)
    nextFrame()
    fail()
    assert.equal(currentScore.value, null)
    assert.equal(maxScore.value, 42)
    assert.deepEqual(histogramBins.value, [])
    nextFrame()
  }
  worker.onmessage({ data: { score: 0, bins } })
  assert.equal(currentScore.value, 0)
  assert.equal(histogramBins.value, bins)
  assert.equal(worker.postMessage.mock.callCount(), 7)
})

test('malformed worker bins are cleared before reaching the chart', async t => {
  const { workers, frame, histogram, histogramBins } = setupAnalysis(t)
  histogram.value = true
  frame.value = { info: {}, pixels: Uint8Array.of(0) }
  await nextTick()
  const valid = new Array(256).fill(0)
  valid[0] = 1
  const sparse = valid.slice()
  delete sparse[50]
  for (const bins of [valid, sparse, [0, 0, -1, NaN], valid.with(0, -1), valid.with(0, NaN)]) {
    workers[0].onmessage({ data: { score: null, bins } })
    assert.deepEqual(histogramBins.value, bins === valid ? valid : [])
    frame.value = { info: {}, pixels: Uint8Array.of(0) }
    t.mock.timers.tick(150)
  }
})
