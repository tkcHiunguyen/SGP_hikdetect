import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { test } from 'node:test'
import { createPinia, disposePinia, setActivePinia } from 'pinia'
import { effectScope, nextTick, ref, shallowRef } from 'vue'
import { clearToasts, useToast } from '../src/components/ui/useToast.js'
import { useDetectHeader } from '../src/features/detect/detect_header/useDetectHeader.js'
import { useDetectionPreview } from '../src/features/detect/inspection_view/useDetectionPreview.js'
import { listenForDetectionEvents } from '../src/services/detection/detectionSocket.js'
import { openDetectionStream } from '../src/services/detection/detectionStreamSocket.js'
import { useCameraStore } from '../src/stores/cameraStore.js'
import { DETECT_TOGGLE_COOLDOWN_MS, useDetectStore } from '../src/stores/detectStore.js'
import { useStreamStore } from '../src/stores/streamStore.js'

const CONN_A = 'a'.repeat(32)
const CONN_B = 'b'.repeat(32)

test('detect store applies active session state and rejects stale sessions', async t => {
  const pinia = createPinia()
  setActivePinia(pinia)
  t.after(() => disposePinia(pinia))

  const store = useDetectStore()
  store.syncCameraSession('cam-1', CONN_A)

  const socket = new EventEmitter()
  const stop = listenForDetectionEvents(socket, {
    onState: store.applyStatus,
    onError: store.applyError,
    onDisconnect: store.clearRuntimeOnDisconnect,
  })
  t.after(stop)

  // Status from a different connection is ignored.
  socket.emit('detection-state', {
    state: 'running',
    running: true,
    device_id: 'cam-1',
    connection_id: CONN_B,
    stream_epoch: 100,
  })
  assert.equal(store.isRunning, false)

  // Status from the active connection updates running state.
  socket.emit('detection-state', {
    state: 'running',
    running: true,
    device_id: 'cam-1',
    connection_id: CONN_A,
    stream_epoch: 100,
    run_id: 'live_123456789abc',
  })
  assert.equal(store.isRunning, true)

  // Reconnecting the same camera with a new connectionId clears stale running state.
  store.syncCameraSession('cam-1', CONN_B)
  assert.equal(store.isRunning, false)

  // Socket disconnect clears any prior error along with runtime state.
  store.applyError('Worker failed')
  assert.equal(store.lastError, 'Worker failed')
  store.clearRuntimeOnDisconnect()
  assert.equal(store.lastError, null)
})

test('detect header toggles Start/Stop Detect, enforces cooldown warning toast, and updates status badge', async t => {
  const pinia = createPinia()
  setActivePinia(pinia)
  const scope = effectScope()
  const requests = []
  let nextResponse = null
  let nowMs = 1000
  t.mock.method(performance, 'now', () => nowMs)
  const previousFetch = globalThis.fetch
  globalThis.fetch = async (path, options) => {
    requests.push({ path, method: options?.method, body: options?.body ? JSON.parse(options.body) : null })
    const res = nextResponse
    return {
      ok: res.ok,
      status: res.status,
      json: async () => res.body,
    }
  }
  clearToasts()
  t.after(() => {
    clearToasts()
    scope.stop()
    disposePinia(pinia)
    globalThis.fetch = previousFetch
  })

  const toast = useToast()

  const cameras = useCameraStore()
  const detect = useDetectStore()
  const stream = useStreamStore()
  const header = scope.run(() => useDetectHeader())

  // Disabled until camera is connected and streaming.
  assert.equal(header.toggleDisabled.value, true)
  assert.deepEqual(header.statusBadge.value, { label: 'Idle', tone: 'neutral' })
  assert.equal(header.elapsedMsText.value, '-- ms')
  assert.equal(header.frameIndexText.value, 'Frame --')
  await header.handleToggleDetect()
  assert.equal(requests.length, 0)

  // Streaming with ROI disabled sends roi: null; failure sets Error badge.
  cameras.applyConnectionStatus({
    connected: true,
    streaming: true,
    device_id: 'cam-1',
    connection_id: CONN_A,
  })
  detect.syncCameraSession('cam-1', CONN_A)
  assert.equal(header.toggleDisabled.value, false)

  nextResponse = {
    ok: false,
    status: 409,
    body: { detail: 'Start camera acquisition before running detection.' },
  }
  await header.handleToggleDetect()
  assert.equal(requests.length, 1)
  assert.equal(requests[0].path, '/api/detection/start')
  assert.deepEqual(requests[0].body, {
    device_id: 'cam-1',
    connection_id: CONN_A,
    roi: null,
  })
  assert.equal(detect.isRunning, false)
  assert.equal(detect.isBusy, false)
  assert.deepEqual(header.statusBadge.value, { label: 'Error', tone: 'danger' })

  // Streaming with ROI enabled sends the active ROI rectangle and transitions to Running.
  stream.setRoiFrameSize({ width: 640, height: 480 })
  stream.setRoiPreviewActive(true)
  stream.setRoiEditing(true)
  stream.setRoiDraft({ x: 40, y: 20, width: 320, height: 240 })
  stream.saveRoi()
  stream.setRoiEnabled(true)

  nextResponse = {
    ok: true,
    status: 200,
    body: {
      state: 'running',
      running: true,
      device_id: 'cam-1',
      connection_id: CONN_A,
      stream_epoch: 10,
      run_id: 'live_123456789abc',
      roi: { x: 40, y: 20, width: 320, height: 240 },
      input_fps: 0,
      processing_fps: 0,
      processed_frames: 0,
      skipped_frames: 0,
      last_elapsed_ms: 12.35,
      frame_index: 42,
      error: null,
    },
  }
  await header.handleToggleDetect()
  assert.equal(requests.length, 2)
  assert.deepEqual(requests[1].body, {
    device_id: 'cam-1',
    connection_id: CONN_A,
    roi: { x: 40, y: 20, width: 320, height: 240 },
  })
  assert.equal(detect.isRunning, true)
  assert.equal(header.toggleDisabled.value, false)
  assert.deepEqual(header.statusBadge.value, { label: 'Running', tone: 'success' })
  assert.equal(header.elapsedMsText.value, '12.35 ms')
  assert.equal(header.frameIndexText.value, 'Frame 42')

  // Clicking Stop immediately inside 3s cooldown is blocked and shows remaining seconds.
  assert.equal(DETECT_TOGGLE_COOLDOWN_MS, 3000)
  clearToasts()
  nowMs += 200
  await header.handleToggleDetect()
  assert.equal(requests.length, 2)
  assert.equal(toast.toasts.value.length, 1)
  assert.equal(toast.toasts.value[0].tone, 'warning')
  assert.equal(toast.toasts.value[0].message, 'Try after 3s')

  // Clicking again in the same second stays blocked without duplicating the toast.
  nowMs += 200
  await header.handleToggleDetect()
  assert.equal(requests.length, 2)
  assert.equal(toast.toasts.value.length, 1)
  assert.equal(toast.toasts.value[0].message, 'Try after 3s')

  // Clicking after another second replaces the toast with the updated remaining seconds.
  nowMs += 1100
  await header.handleToggleDetect()
  assert.equal(requests.length, 2)
  assert.equal(toast.toasts.value.length, 1)
  assert.equal(toast.toasts.value[0].message, 'Try after 2s')

  // Clicking after cooldown expires sends POST /api/detection/stop and returns to Idle.
  nowMs += DETECT_TOGGLE_COOLDOWN_MS
  nextResponse = {
    ok: true,
    status: 200,
    body: {
      state: 'idle',
      running: false,
      device_id: null,
      connection_id: null,
      stream_epoch: null,
      run_id: null,
      roi: null,
      input_fps: 0,
      processing_fps: 0,
      processed_frames: 0,
      skipped_frames: 0,
      last_elapsed_ms: 0,
      frame_index: null,
      error: null,
    },
  }
  await header.handleToggleDetect()
  assert.equal(requests.length, 3)
  assert.equal(requests[2].path, '/api/detection/stop')
  assert.deepEqual(requests[2].body, { device_id: 'cam-1', connection_id: CONN_A })
  assert.equal(toast.toasts.value.length, 0)
  assert.equal(detect.isRunning, false)
  assert.deepEqual(header.statusBadge.value, { label: 'Idle', tone: 'neutral' })
  assert.equal(header.elapsedMsText.value, '-- ms')
  assert.equal(header.frameIndexText.value, 'Frame --')
})

test('openDetectionStream pulls frames on rAF and rejects mismatched run_id headers', t => {
  const sockets = []
  t.mock.method(globalThis, 'WebSocket', function (url) {
    const socket = { url: String(url), readyState: WebSocket.OPEN, send: t.mock.fn(), close: t.mock.fn() }
    sockets.push(socket)
    return socket
  })
  const raf = t.mock.fn()
  const cancelRaf = t.mock.fn()
  globalThis.location = new URL('http://localhost/')
  globalThis.requestAnimationFrame = raf
  globalThis.cancelAnimationFrame = cancelRaf
  t.mock.method(console, 'log', () => {})
  t.after(() => {
    delete globalThis.location
    delete globalThis.requestAnimationFrame
    delete globalThis.cancelAnimationFrame
  })

  const draw = t.mock.fn()
  const stop = openDetectionStream('cam-1', draw, t.mock.fn(), { runId: 'live_abc' })
  const socket = sockets[0]
  assert.match(socket.url, /\/ws\/detection\/stream\?device_id=cam-1&run_id=live_abc$/)

  socket.onopen()
  assert.equal(socket.send.mock.callCount(), 1)
  socket.onmessage({ data: JSON.stringify({ type: 'waiting' }) })
  assert.equal(socket.send.mock.callCount(), 2)

  const header = {
    type: 'frame',
    device_id: 'cam-1',
    run_id: 'live_abc',
    stream_epoch: 7,
    frame_index: 3,
    captured_at_unix_ms: 1700000000000,
    width: 2,
    height: 1,
    pixel_format: 'bgr8',
    elapsed_ms: 1.5,
  }
  socket.onmessage({ data: JSON.stringify(header) })
  socket.onmessage({ data: new Uint8Array([10, 200, 30, 10, 200, 30]).buffer })
  assert.equal(draw.mock.callCount(), 1)
  assert.equal(raf.mock.callCount(), 1)
  raf.mock.calls[0].arguments[0]()
  assert.equal(socket.send.mock.callCount(), 3)

  socket.onmessage({ data: JSON.stringify({ ...header, run_id: 'live_other' }) })
  assert.deepEqual(socket.close.mock.calls[0].arguments, [4000, 'Invalid preview'])
  stop()
})

test('useDetectionPreview switches smoothly between camera and detection WebSockets', async t => {
  const sockets = []
  t.mock.method(globalThis, 'WebSocket', function (url) {
    const socket = { url: String(url), readyState: WebSocket.OPEN, send: t.mock.fn(), close: t.mock.fn() }
    sockets.push(socket)
    return socket
  })
  globalThis.location = new URL('http://localhost/')
  globalThis.requestAnimationFrame = t.mock.fn()
  globalThis.cancelAnimationFrame = t.mock.fn()
  t.mock.method(console, 'log', () => {})

  const pinia = createPinia()
  setActivePinia(pinia)
  const scope = effectScope()
  t.after(() => {
    scope.stop()
    disposePinia(pinia)
    delete globalThis.location
    delete globalThis.requestAnimationFrame
    delete globalThis.cancelAnimationFrame
  })

  const cameras = useCameraStore()
  const detect = useDetectStore()
  cameras.applyConnectionStatus({
    connected: true,
    streaming: true,
    device_id: 'cam-1',
    connection_id: CONN_A,
  })
  detect.syncCameraSession('cam-1', CONN_A)

  const paused = ref(false)
  const renderFrame = t.mock.fn()
  const canvas = {
    width: 2,
    height: 1,
    getContext: t.mock.fn(type => (type === 'webgl2' ? null : {
      createImageData: () => ({ data: new Uint8ClampedArray(8) }),
      putImageData: renderFrame,
    })),
  }
  const viewport = shallowRef({ surface: canvas })
  const emit = t.mock.fn()
  const preview = scope.run(() => useDetectionPreview(cameras, detect, paused, viewport, emit))
  await nextTick()

  // Idle starts on /ws/camera/stream.
  assert.equal(preview.streamMode.value, 'camera')
  assert.equal(sockets.length, 1)
  assert.match(sockets[0].url, /\/ws\/camera\/stream\?device_id=cam-1$/)

  const camHeader = {
    type: 'frame',
    device_id: 'cam-1',
    stream_epoch: 55,
    frame_index: 1,
    captured_at_unix_ms: 1700000000000,
    width: 2,
    height: 1,
    pixel_format: 'mono8',
  }
  sockets[0].onmessage({ data: JSON.stringify(camHeader) })
  sockets[0].onmessage({ data: new Uint8Array([100, 120]).buffer })
  assert.equal(preview.hasFrame.value, true)

  // Switching to Running closes camera WS, opens detection WS, and preserves hasFrame without flashing.
  detect.applyStatus({
    state: 'running',
    running: true,
    deviceId: 'cam-1',
    connectionId: CONN_A,
    streamEpoch: 55,
    runId: 'live_run1',
    roi: null,
    inputFps: 30,
    processingFps: 30,
    processedFrames: 1,
    skippedFrames: 0,
    lastElapsedMs: 0.2,
    frameIndex: 1,
    error: null,
  })
  await nextTick()
  assert.equal(preview.streamMode.value, 'detection')
  assert.equal(sockets[0].close.mock.callCount(), 1)
  assert.equal(sockets.length, 2)
  assert.match(sockets[1].url, /\/ws\/detection\/stream\?device_id=cam-1&run_id=live_run1$/)
  assert.equal(preview.hasFrame.value, true)

  const detHeader = {
    ...camHeader,
    run_id: 'live_run1',
    frame_index: 2,
    pixel_format: 'bgr8',
    elapsed_ms: 0.5,
  }
  sockets[1].onmessage({ data: JSON.stringify(detHeader) })
  sockets[1].onmessage({ data: new Uint8Array([10, 200, 30, 10, 200, 30]).buffer })
  assert.equal(preview.frame.value.frame_index, 2)
  assert.equal(renderFrame.mock.callCount(), 2)

  // Stopping detection switches cleanly back to /ws/camera/stream without clearing the frame.
  detect.applyStatus({
    state: 'idle',
    running: false,
    deviceId: null,
    connectionId: null,
    streamEpoch: null,
    runId: null,
    roi: null,
    inputFps: 0,
    processingFps: 0,
    processedFrames: 0,
    skippedFrames: 0,
    lastElapsedMs: 0,
    frameIndex: null,
    error: null,
  })
  await nextTick()
  assert.equal(preview.streamMode.value, 'camera')
  assert.equal(sockets[1].close.mock.callCount(), 1)
  assert.equal(sockets.length, 3)
  assert.match(sockets[2].url, /\/ws\/camera\/stream\?device_id=cam-1$/)
  assert.equal(preview.hasFrame.value, true)

  // Stopping camera stream clears the viewport frame.
  cameras.applyConnectionStatus({
    connected: true,
    streaming: false,
    device_id: 'cam-1',
    connection_id: CONN_A,
  })
  await nextTick()
  assert.equal(preview.streamMode.value, null)
  assert.equal(preview.hasFrame.value, false)
})

test('detect store loads, captures, applies, clears and syncs real clean paper samples', async t => {
  const pinia = createPinia()
  setActivePinia(pinia)
  const requests = []
  let nextResponse = null
  const previousFetch = globalThis.fetch
  globalThis.fetch = async (path, options) => {
    requests.push({
      path,
      method: options?.method ?? 'GET',
      body: options?.body ? JSON.parse(options.body) : null,
    })
    const res = nextResponse
    return {
      ok: res.ok,
      status: res.status,
      json: async () => res.body,
    }
  }
  t.after(() => {
    globalThis.fetch = previousFetch
    disposePinia(pinia)
  })

  const store = useDetectStore()
  store.syncCameraSession('cam-1', CONN_A)

  const socket = new EventEmitter()
  const stop = listenForDetectionEvents(socket, {
    onState: store.applyStatus,
    onPaperReference: store.applyPaperReference,
    onError: store.applyError,
    onDisconnect: store.clearRuntimeOnDisconnect,
  })
  t.after(stop)

  // 1. Capture snapshot sends fresh flag to backend.
  nextResponse = {
    ok: true,
    status: 200,
    body: {
      snapshot_id: 'f'.repeat(32),
      device_id: 'cam-1',
      connection_id: CONN_A,
      width: 1600,
      height: 1200,
      frame_index: 88,
      captured_at_unix_ms: 1700000000000,
      image_url: `/api/detection/paper-reference/snapshots/${'f'.repeat(32)}`,
    },
  }
  const snapRes = await store.requestCapturePaperSnapshot({ fresh: true })
  assert.equal(snapRes.ok, true)
  assert.equal(snapRes.snapshot.frameIndex, 88)
  assert.equal(requests[0].path, '/api/detection/paper-reference/snapshot')
  assert.deepEqual(requests[0].body, { device_id: 'cam-1', connection_id: CONN_A, fresh: true })

  // 2. Apply sample saves crop and updates store paperSample.
  nextResponse = {
    ok: true,
    status: 200,
    body: {
      device_id: 'cam-1',
      connection_id: CONN_A,
      sample: {
        source_width: 1600,
        source_height: 1200,
        frame_index: 88,
        captured_at_unix_ms: 1700000000000,
        crop: { x: 10, y: 20, width: 200, height: 120 },
        level: 194.5,
        sigma: 2.97,
        preview_url: '/api/detection/paper-reference/image?kind=preview&v=1',
        context_url: '/api/detection/paper-reference/image?kind=context&v=1',
        version: 1,
      },
    },
  }
  const applyRes = await store.requestApplyPaperReference({
    snapshotId: 'f'.repeat(32),
    crop: { x: 10, y: 20, width: 200, height: 120 },
  })
  assert.equal(applyRes.ok, true)
  assert.equal(store.paperSample.level, 194.5)
  assert.equal(store.paperSample.sigma, 2.97)
  assert.equal(store.paperSample.frameIndex, 88)

  // 3. Socket broadcast from stale connection is ignored; matching connection clears sample.
  socket.emit('detection-paper-reference', {
    device_id: 'cam-1',
    connection_id: CONN_B,
    sample: null,
  })
  assert.equal(store.paperSample.level, 194.5)

  socket.emit('detection-paper-reference', {
    device_id: 'cam-1',
    connection_id: CONN_A,
    sample: null,
  })
  assert.equal(store.paperSample, null)

  // 4. Clear endpoint resets persisted sample cleanly.
  nextResponse = {
    ok: true,
    status: 200,
    body: { device_id: 'cam-1', connection_id: CONN_A, sample: null },
  }
  const clearRes = await store.requestClearPaperReference()
  assert.equal(clearRes.ok, true)
  assert.equal(requests[2].method, 'DELETE')
})
