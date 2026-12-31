import assert from 'node:assert/strict'
import { test } from 'node:test'
import vue from '@vitejs/plugin-vue'
import { createPinia, disposePinia, setActivePinia } from 'pinia'
import { EventEmitter } from 'node:events'
import { createServer } from 'vite'
import { effectScope, h, nextTick, reactive, ref, shallowRef } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { listenForCameraEvents } from '../src/services/camera/cameraSocket.js'
import { openCameraStream } from '../src/services/camera/cameraStreamSocket.js'
import { useCameraStore } from '../src/stores/cameraStore.js'
import { useDetectStore } from '../src/stores/detectStore.js'
import { ROI_MIN_SIZE_PX, useStreamStore } from '../src/stores/streamStore.js'
import { useRoi } from '../src/composables/useRoi.js'
import { useCameraPreview } from '../src/features/stream/live_stream/useCameraPreview.js'
import { useViewportZoom } from '../src/composables/useViewportZoom.js'

test('zoom keeps the anchor, constrains pan and preserves the view only within the same stream', async t => {
  const scope = effectScope()
  t.after(() => scope.stop())
  const frame = shallowRef(null)
  const { controls, view, handleZoom, handlePan, handleResize } = scope.run(() => useViewportZoom(frame))
  handleResize(1000, 600)
  assert.equal(controls.value.disabled, true)
  assert.equal(controls.value.isFit, false)
  assert.equal(controls.value.isActual, false)
  const first = { device_id: 'cam', stream_epoch: 1, width: 1600, height: 1200 }
  frame.value = first
  await nextTick()
  assert.equal(controls.value.label, 'Fit')
  assert.equal(controls.value.isFit, true)
  assert.equal(view.value.canPan, false)
  assert.equal(view.value.pixelated, false)
  handleZoom('actual')
  assert.equal(controls.value.isFit, false)
  assert.equal(controls.value.isActual, true)
  assert.equal(view.value.pixelated, true)
  handleZoom('in', 200, -100)
  assert.equal(controls.value.label, '125%')
  assert.equal(view.value.transform, 'translate(-50px, 25px) scale(2.5)')
  handleZoom('in', 200, -100, 2)
  assert.equal(controls.value.label, '195%')
  handleZoom('out', 200, -100, 2)
  assert.equal(view.value.transform, 'translate(-50px, 25px) scale(2.5)')
  handlePan(5000, -5000)
  assert.equal(view.value.transform, 'translate(500px, -450px) scale(2.5)')
  handleResize(1000, 600, 1.25)
  assert.equal(view.value.transform, 'translate(300px, -300px) scale(2)')
  handleZoom('fit')
  assert.equal(controls.value.isFit, true)
  assert.equal(controls.value.isActual, false)
  handleZoom('actual')
  assert.equal(view.value.transform, 'translate(0px, 0px) scale(1.6)')
  for (let i = 0; i < 12; i++) handleZoom('in')
  assert.equal(controls.value.label, '800%')
  assert.equal(controls.value.canZoomIn, false)
  frame.value = null
  await nextTick()
  assert.equal(controls.value.disabled, true)
  frame.value = { ...first, frame_index: 2 }
  await nextTick()
  assert.equal(controls.value.label, '800%')
  frame.value = { ...first, stream_epoch: 2 }
  await nextTick()
  assert.equal(controls.value.label, 'Fit')
  for (let i = 0; i < 6; i++) handleZoom('out')
  assert.equal(controls.value.canZoomOut, false)
  assert.equal(view.value.pixelated, false)
  handleResize(1000, 600)
  handleZoom('out')
  assert.equal(controls.value.label, '30%')
  handleResize(1920, 1080)
  assert.equal(controls.value.label, '54%')
  assert.equal(controls.value.canZoomOut, false)
  assert.equal(view.value.canPan, false)
  frame.value = { ...frame.value, width: 800 }
  await nextTick()
  assert.equal(view.value.transform, '')
})

test('rotation fits the oriented frame and keeps zoom and pan in screen coordinates', async t => {
  const scope = effectScope()
  t.after(() => scope.stop())
  const frame = shallowRef({ device_id: 'cam', stream_epoch: 1, width: 1600, height: 1200 })
  const { controls, view, handleZoom, handleRotate, handlePan, handleResize } = scope.run(() => useViewportZoom(frame))
  handleResize(1000, 600)
  handleRotate(-1)
  assert.equal(view.value.transform, 'translate(0px, 0px) scale(0.75) rotate(270deg)')
  handleZoom('out', 0, 0, 3)
  assert.equal(controls.value.label, '23%') // 22.5% at the zoom floor.
  assert.equal(controls.value.canZoomOut, false)
  handleZoom('fit')
  handleRotate(1)
  assert.equal(view.value.transform, '')

  handleZoom('actual')
  handlePan(80, -50)
  handleRotate(1)
  assert.equal(controls.value.isActual, true)
  assert.equal(view.value.transform, 'translate(50px, 80px) scale(2) rotate(90deg)')
  handlePan(2000, -2000)
  assert.equal(view.value.transform, 'translate(100px, -500px) scale(2) rotate(90deg)')
  handleZoom('fit')
  assert.equal(controls.value.isFit, true)
  assert.equal(view.value.transform, 'translate(0px, 0px) scale(0.75) rotate(90deg)')

  const first = frame.value
  frame.value = null
  await nextTick()
  handleRotate(1)
  frame.value = { ...first, frame_index: 2 }
  await nextTick()
  assert.match(view.value.transform, /rotate\(90deg\)/)

  handleZoom('actual')
  handlePan(40, 60)
  frame.value = { ...first, width: 1280, height: 960 }
  await nextTick()
  assert.equal(controls.value.isFit, true)
  assert.equal(view.value.transform, 'translate(0px, 0px) scale(0.75) rotate(90deg)')
  frame.value = { ...frame.value, stream_epoch: 2 }
  await nextTick()
  assert.equal(view.value.transform, '')
  handleRotate(-1)
  frame.value = { ...frame.value, device_id: 'other' }
  await nextTick()
  assert.equal(view.value.transform, '')
})

test('crosshair maps visible pixels through margins, rotation, zoom, pan and display scaling', t => {
  const scope = effectScope()
  t.after(() => scope.stop())
  const frame = shallowRef({ device_id: 'cam', stream_epoch: 1, width: 8, height: 4 })
  const { view, handleResize, handleRotate, handleZoom, handlePan } = scope.run(() => useViewportZoom(frame))
  handleResize(8, 8)
  const sample = (left, top) => {
    const point = view.value.pixelAt(left, top)
    return point && [point.x, point.y]
  }
  assert.equal(sample(0, 1), null)
  assert.equal(sample(7, 6), null)
  for (const [left, top] of [[1, 4], [3, 1], [6, 3], [4, 6]]) {
    assert.deepEqual(sample(left, top), [1, 2])
    handleRotate(1)
  }
  handleResize(4, 2, 2)
  handleZoom('actual')
  assert.deepEqual(sample(3, 1), [6, 2])
  handleZoom('in')
  handlePan(0.5, 0.25)
  assert.deepEqual(sample(3, 1), [4, 1])
  frame.value = null
  assert.equal(sample(0, 0), null)
})

test('crosshair keeps a source pixel stable at a zoom boundary', t => {
  const scope = effectScope()
  t.after(() => scope.stop())
  const frame = shallowRef({ device_id: 'cam', stream_epoch: 1, width: 1920, height: 1080 })
  const { view, handleResize, handleZoom } = scope.run(() => useViewportZoom(frame))
  handleResize(1100, 720)
  const sample = (left, top) => {
    const { x, y } = view.value.pixelAt(left, top)
    return [x, y]
  }
  assert.deepEqual(sample(550, 360), [960, 540])
  handleZoom('in')
  assert.deepEqual(sample(550, 360), [960, 540])
  assert.deepEqual(sample(549.999, 359.999), [959, 539])
})

test('ROI mapping follows the source frame through rotation and zoom', t => {
  const scope = effectScope()
  t.after(() => scope.stop())
  const frame = shallowRef({ device_id: 'cam', stream_epoch: 1, width: 8, height: 4 })
  const { view, handleResize, handleRotate, handleZoom, handlePan } = scope.run(() => useViewportZoom(frame))
  handleResize(8, 8)
  const roi = { x: 1, y: 1, width: 2, height: 2 }
  assert.deepEqual(view.value.mapSourceRect(roi).roi, { left: 1, top: 3, width: 2, height: 2 })
  handleRotate(1)
  assert.deepEqual(view.value.mapSourceRect(roi).roi, { left: 3, top: 1, width: 2, height: 2 })
  handleZoom('in', 4, 4)
  const mapped = view.value.mapSourceRect(roi).roi
  assert.equal(mapped.width, 2.5)
  assert.equal(mapped.height, 2.5)

  // Inverse mapping recovers an asymmetric ROI across all rotations, zoom and pan.
  const asymmetric = { x: 1, y: 0, width: 3, height: 1 }
  handleZoom('fit')
  for (let turn = 0; turn < 4; turn++) {
    const displayed = view.value.mapSourceRect(asymmetric).roi
    assert.deepEqual(view.value.unmapDisplayRect(displayed), asymmetric)
    handleZoom('in')
    handlePan(1, -0.5)
    const zoomed = view.value.mapSourceRect(asymmetric).roi
    const restored = view.value.unmapDisplayRect(zoomed)
    assert.ok(Math.abs(restored.x - asymmetric.x) < 1e-9)
    assert.ok(Math.abs(restored.y - asymmetric.y) < 1e-9)
    assert.ok(Math.abs(restored.width - asymmetric.width) < 1e-9)
    assert.ok(Math.abs(restored.height - asymmetric.height) < 1e-9)
    handleZoom('fit')
    handleRotate(1)
  }
})

test('ROI store clamps drafts, exits edit when preview stops and persists via MySQL API', async t => {
  const connId = 'a'.repeat(32)
  const calls = []
  const previousFetch = globalThis.fetch
  globalThis.fetch = async (path, options) => {
    calls.push({ path, method: options?.method ?? 'GET', body: options?.body ? JSON.parse(options.body) : null })
    if (options?.method === 'POST') {
      const body = JSON.parse(options.body)
      return {
        ok: true,
        status: 200,
        json: async () => body,
      }
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({
        device_id: 'cam-a',
        connection_id: connId,
        enabled: true,
        rect: { x: 600, y: 450, width: 400, height: 300 },
        frame_width: 1600,
        frame_height: 1200,
      }),
    }
  }
  const pinia = setActivePinia(createPinia())
  t.after(() => {
    disposePinia(pinia)
    globalThis.fetch = previousFetch
  })

  const store = useStreamStore()
  store.resetRoiForCamera('cam-a', connId)
  store.setRoiFrameSize({ width: 1600, height: 1200 })
  store.setRoiFrameSize({ width: 2448, height: 2048 })
  assert.deepEqual(store.roiRect, { x: 0, y: 0, width: 2448, height: 2048 })
  store.setRoiFrameSize({ width: 1600, height: 1200 })
  store.setRoiEditing(true)
  assert.equal(store.roiEditing, false)

  store.setRoiPreviewActive(true)
  store.setRoiEditing(true)
  assert.equal(store.roiEditing, true)
  store.setRoiDraft({ x: 1595, y: -20, width: 4, height: 5000 })
  assert.deepEqual(store.roiDraft, { x: 1600 - ROI_MIN_SIZE_PX, y: 0, width: ROI_MIN_SIZE_PX, height: 1200 })
  store.setRoiEditing(false)
  assert.deepEqual(store.roiDraft, { x: 0, y: 0, width: 1600, height: 1200 })

  // Stopping or hiding the preview exits Edit and drops the unsaved draft.
  store.setRoiEditing(true)
  store.setRoiDraft({ x: 10, y: 20, width: 400, height: 300 })
  store.setRoiPreviewActive(false)
  assert.equal(store.roiEditing, false)
  assert.deepEqual(store.roiDraft, { x: 0, y: 0, width: 1600, height: 1200 })

  // Center + requestSaveRoi posts to /api/camera/roi and applies the confirmed profile.
  store.setRoiPreviewActive(true)
  store.setRoiEditing(true)
  store.setRoiDraft({ x: 0, y: 0, width: 400, height: 300 })
  store.centerRoi()
  assert.deepEqual(store.roiDraft, { x: 600, y: 450, width: 400, height: 300 })
  const toggled = await store.requestSaveRoi({ enabled: true, rect: store.roiRect, exitEditing: false })
  assert.equal(toggled.ok, true)
  assert.equal(store.roiEditing, true)
  const saved = await store.requestSaveRoi({ enabled: true, rect: store.roiDraft, exitEditing: true })
  assert.equal(saved.ok, true)
  assert.equal(store.roiEditing, false)
  assert.deepEqual(store.roiRect, { x: 600, y: 450, width: 400, height: 300 })
  assert.equal(store.roiEnabled, true)
  assert.equal(calls.length, 2)
  assert.equal(calls[1].path, '/api/camera/roi')
  assert.equal(calls[1].method, 'POST')

  // Reloading from backend clamps into a smaller frame without mutating the saved DB record.
  store.resetRoiForCamera(null)
  assert.equal(store.roiRect, null)
  assert.equal(store.roiEnabled, false)

  store.resetRoiForCamera('cam-a', connId)
  const loaded = await store.requestLoadRoi('cam-a', connId)
  assert.equal(loaded.ok, true)
  const duplicateLoad = await store.requestLoadRoi('cam-a', connId)
  assert.equal(duplicateLoad.cached, true)
  assert.equal(calls.length, 3)
  assert.equal(store.roiEnabled, true)
  store.setRoiFrameSize({ width: 800, height: 600 })
  assert.deepEqual(store.roiRect, { x: 400, y: 300, width: 400, height: 300 })

  store.setRoiPreviewActive(true)
  store.setRoiEditing(true)
  store.fullFrameRoi()
  assert.deepEqual(store.roiDraft, { x: 0, y: 0, width: 800, height: 600 })
})

test('shared ROI composable loads from API, locks during Live Detect and syncs via Socket.IO', async t => {
  const connId = 'c'.repeat(32)
  const previousFetch = globalThis.fetch
  const calls = []
  globalThis.fetch = async (path, options) => {
    calls.push({ path, method: options?.method ?? 'GET' })
    return {
      ok: true,
      status: 200,
      json: async () => ({
        device_id: 'cam-detect',
        connection_id: connId,
        enabled: true,
        rect: { x: 120, y: 80, width: 640, height: 480 },
        frame_width: 1600,
        frame_height: 1200,
      }),
    }
  }
  const pinia = setActivePinia(createPinia())
  const scope = effectScope()
  const socket = new EventEmitter()
  t.after(() => {
    scope.stop()
    disposePinia(pinia)
    globalThis.fetch = previousFetch
  })

  const cameras = useCameraStore()
  const detect = useDetectStore()
  const stream = useStreamStore()
  const stopListening = listenForCameraEvents(
    socket, cameras.applyDevices, cameras.applyConnectionStatus,
    cameras.clearConnectionStatus, cameras.applyAutoExposureStatus,
    cameras.applyRecordingStatus, stream.applyRoiProfile,
  )
  t.after(stopListening)

  cameras.applyConnectionStatus({
    connected: true,
    device_id: 'cam-detect',
    connection_id: connId,
    streaming: true,
  })
  const roi = scope.run(() => useRoi({ syncSession: true }))
  await nextTick()
  await new Promise(resolve => setTimeout(resolve, 0))

  assert.equal(stream.roiCameraKey, 'cam-detect')
  assert.equal(calls.length, 1)
  assert.match(calls[0].path, /^\/api\/camera\/roi\?/)
  assert.equal(roi.enabled.value, true)
  stream.setRoiFrameSize({ width: 1600, height: 1200 })
  stream.setRoiPreviewActive(true)
  assert.deepEqual(roi.rect.value, { x: 120, y: 80, width: 640, height: 480 })

  // Entering Live Detect automatically exits Edit mode and locks ROI changes.
  roi.toggleEditing()
  assert.equal(roi.editing.value, true)
  detect.syncCameraSession('cam-detect', connId)
  detect.applyStatus({
    state: 'running',
    running: true,
    deviceId: 'cam-detect',
    connectionId: connId,
    streamEpoch: 1,
    runId: 'live_abc',
    roi: { x: 120, y: 80, width: 640, height: 480 },
    inputFps: 30,
    processingFps: 30,
    processedFrames: 1,
    skippedFrames: 0,
    lastElapsedMs: 0.5,
    frameIndex: 1,
    error: null,
  })
  await nextTick()
  assert.equal(roi.locked.value, true)
  assert.equal(roi.editing.value, false)
  assert.equal(roi.canEdit.value, false)
  const blocked = await roi.setEnabled(false)
  assert.ok(blocked.error)

  // Socket.IO camera-roi updates the open session live.
  socket.emit('camera-roi', {
    device_id: 'cam-detect',
    connection_id: connId,
    enabled: false,
    rect: { x: 200, y: 100, width: 500, height: 400 },
    frame_width: 1600,
    frame_height: 1200,
  })
  assert.equal(roi.enabled.value, false)
  assert.deepEqual(roi.rect.value, { x: 200, y: 100, width: 500, height: 400 })
})

test('camera store synchronizes MP4 recording, locks UserSet save and discards temp files', async t => {
  const pinia = setActivePinia(createPinia())
  const socket = new EventEmitter()
  const cameras = useCameraStore()
  const stopListening = listenForCameraEvents(
    socket, cameras.applyDevices, cameras.applyConnectionStatus,
    cameras.clearConnectionStatus, cameras.applyAutoExposureStatus, cameras.applyRecordingStatus,
  )
  const calls = []
  const responses = [
    {
      ok: true, status: 200,
      json: async () => ({
        device_id: 'GigE:mac:02:AB:CD:EF:00:01', connection_id: 'a'.repeat(32),
        state: 'recording', recording: true, recording_id: 'b'.repeat(32),
        filename: 'hik-record.mp4', size_bytes: null, encoded_frames: 0, dropped_frames: 0,
        duration_seconds: 0, error: null,
      }),
    },
    {
      ok: true, status: 200,
      json: async () => ({
        device_id: 'GigE:mac:02:AB:CD:EF:00:01', connection_id: 'a'.repeat(32),
        state: 'ready', recording: false, recording_id: 'b'.repeat(32),
        filename: 'hik-record.mp4', size_bytes: 204800, encoded_frames: 30, dropped_frames: 1,
        duration_seconds: 1, error: null,
      }),
    },
    {
      ok: true, status: 200,
      json: async () => ({ discarded: true, recording_id: 'b'.repeat(32) }),
    },
  ]
  t.mock.method(globalThis, 'fetch', async (url, options = {}) => {
    calls.push([options.method ?? 'GET', url])
    return responses.shift()
  })
  t.after(() => {
    stopListening()
    disposePinia(pinia)
  })

  cameras.applyConnectionStatus({
    connected: true, device_id: 'GigE:mac:02:AB:CD:EF:00:01', connection_id: 'a'.repeat(32), streaming: true,
  })
  cameras.imageQuality = { exposureUs: { value: 200, min: 50, max: 10000, step: null, writable: true } }
  assert.equal(cameras.canToggleRecording, true)
  assert.equal(cameras.canSaveUserSet, true)

  await cameras.requestRecordingToggle()
  assert.equal(cameras.isRecording, true)
  assert.equal(cameras.canSaveUserSet, false)

  await cameras.requestRecordingToggle()
  assert.equal(cameras.isRecording, false)
  assert.equal(cameras.recordingNotice?.recordingId, 'b'.repeat(32))
  assert.equal(cameras.recordingNotice?.sizeBytes, 204800)

  await cameras.requestDiscardRecording('b'.repeat(32))
  assert.equal(cameras.recordingNotice, null)

  // Socket.IO recording events from another tab update notice and clear on idle.
  socket.emit('camera-recording', {
    device_id: 'GigE:mac:02:AB:CD:EF:00:01', connection_id: 'a'.repeat(32),
    state: 'error', recording: false, recording_id: null, filename: null, size_bytes: null,
    encoded_frames: 0, dropped_frames: 0, duration_seconds: 0, error: 'Disk space low; recording stopped.',
  })
  assert.equal(cameras.recordingNotice?.error, 'Disk space low; recording stopped.')
  socket.emit('camera-recording', { state: 'idle', recording: false })
  assert.equal(cameras.recordingNotice, null)
  assert.deepEqual(calls, [
    ['POST', '/api/camera/start-recording'],
    ['POST', '/api/camera/stop-recording'],
    ['DELETE', `/api/camera/recording-files/${'b'.repeat(32)}`],
  ])
})

test('live header renders zero gain, bandwidth precision and missing readings', async t => {
  const server = await createServer({
    configFile: false,
    plugins: [vue()],
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, watch: null, ws: false },
  })
  t.after(() => server.close())
  const { default: Metrics } = await server.ssrLoadModule('/src/features/stream/live_stream/components/StreamDisplayMetrics.vue')
  async function render(frameInfo, imageQuality) {
    const html = await renderToString(h(Metrics, { frameInfo, imageQuality }))
    return html.replace(/<[^>]+>|&nbsp;/g, ' ').replace(/\s+/g, ' ').trim()
  }

  const settings = { exposureUs: { value: 200 }, gainDb: { value: 0 }, frameRate: { value: 100 } }
  assert.equal(await render(null, settings),
    'FPS -- FRAME -- EXPOSURE 200 us GAIN 0 dB BANDWIDTH -- Mbps SIZE -- x --')
  const frame = { frame_index: 162, width: 1600, height: 1200 }
  assert.equal(await render({ ...frame, fps: 50.493, exposure_us: 1163, gain_db: 0, bandwidth_mbps: 783.36 }),
    'FPS 50.49 FRAME 162 EXPOSURE 1163 us GAIN 0 dB BANDWIDTH 783.4 Mbps SIZE 1600 x 1200')
  const max = 23.981199264526367
  assert.match(await render({ ...frame, fps: 49.99, exposure_us: 200.01, gain_db: max }, { gainDb: { max } }),
    /FPS 49\.99 FRAME 162 EXPOSURE 200\.01 us GAIN 24 dB/)
  assert.match(await render({ ...frame, bandwidth_mbps: 768 }), /BANDWIDTH 768\.0 Mbps/)
  assert.equal(await render({ ...frame, fps: null, exposure_us: null, gain_db: null, bandwidth_mbps: null }, settings),
    'FPS -- FRAME 162 EXPOSURE -- us GAIN -- dB BANDWIDTH -- Mbps SIZE 1600 x 1200')
  assert.equal(await render(null), 'FPS -- FRAME -- EXPOSURE -- us GAIN -- dB BANDWIDTH -- Mbps SIZE -- x --')
})

test('preview accepts skipped or missing frame numbers and pulls again only after drawing', t => {
  const socket = { readyState: WebSocket.OPEN, send: t.mock.fn(), close: t.mock.fn() }
  t.mock.method(globalThis, 'WebSocket', function () { return socket })
  globalThis.location = new URL('http://localhost/')
  globalThis.requestAnimationFrame = t.mock.fn()
  globalThis.cancelAnimationFrame = t.mock.fn()
  t.after(() => {
    delete globalThis.location
    delete globalThis.requestAnimationFrame
    delete globalThis.cancelAnimationFrame
  })

  const draw = t.mock.fn()
  const stop = openCameraStream('cam', draw, t.mock.fn())
  const header = {
    type: 'frame', device_id: 'cam', stream_epoch: 123, captured_at_unix_ms: 1700000000000,
    width: 2, height: 1, pixel_format: 'mono8',
  }
  socket.onopen()
  const metrics = { fps: 29.75, exposure_us: 3200.5, gain_db: 0, bandwidth_mbps: 85.75 }
  const unavailable = { fps: null, exposure_us: null, gain_db: null, bandwidth_mbps: null }
  const invalid = { fps: '30', exposure_us: -1, gain_db: false, bandwidth_mbps: -1 }
  const frames = [[162, metrics], [165, unavailable], [undefined], [null], [0, invalid, unavailable]]
  for (const [i, [frameIndex, readings, expected = readings]] of frames.entries()) {
    assert.deepEqual(socket.send.mock.calls[i].arguments, ['next'])
    socket.onmessage({ data: JSON.stringify({ ...header, frame_index: frameIndex, ...readings }) })
    assert.equal(draw.mock.callCount(), i)
    const pixels = new Uint8Array([i, 7])
    socket.onmessage({ data: pixels.buffer })
    assert.equal(draw.mock.callCount(), i + 1)
    const [info, received] = draw.mock.calls[i].arguments
    assert.equal(info.frame_index, frameIndex)
    if (expected) assert.deepEqual(info, { ...header, frame_index: frameIndex, ...expected })
    assert.deepEqual(received, pixels)
    assert.equal(socket.send.mock.callCount(), i + 1)
    requestAnimationFrame.mock.calls[i].arguments[0]()
  }
  assert.equal(socket.send.mock.callCount(), frames.length + 1)
  assert.equal(socket.close.mock.callCount(), 0)
  t.mock.method(console, 'log', () => {})
  socket.onmessage({ data: JSON.stringify({ ...header, frame_index: -1 }) })
  assert.deepEqual(socket.close.mock.calls[0].arguments, [4000, 'Invalid preview'])
  stop()
})

test('preview retries remote closure with backoff and cancels retries when hidden or invalid', async t => {
  const sockets = []
  const readyState = WebSocket.OPEN
  t.mock.method(globalThis, 'WebSocket', function () {
    const socket = { readyState, send: t.mock.fn(), close: t.mock.fn() }
    sockets.push(socket)
    return socket
  })
  globalThis.location = new URL('http://localhost/')
  globalThis.requestAnimationFrame = t.mock.fn()
  globalThis.cancelAnimationFrame = t.mock.fn()
  t.mock.method(console, 'log', () => {})
  t.mock.timers.enable({ apis: ['setTimeout'] })

  const cameras = reactive({ streaming: true, connectedDeviceId: 'cam' })
  const hidden = ref(false)
  const viewport = shallowRef(null)
  const scope = effectScope()
  t.after(() => {
    scope.stop()
    delete globalThis.location
    delete globalThis.requestAnimationFrame
    delete globalThis.cancelAnimationFrame
  })
  const emit = t.mock.fn()
  const { hasFrame, loading, captureFrame, getPixelReadout } = scope.run(() => useCameraPreview(cameras, hidden, viewport, emit))
  const renderFrame = t.mock.fn()
  const canvas = {
    width: 2, height: 1,
    toBlob: t.mock.fn((callback, type) => callback(new Blob(['frame'], { type }))),
    getContext: t.mock.fn(type => type === 'webgl2' ? null : {
      createImageData: () => ({ data: new Uint8ClampedArray(8) }), putImageData: renderFrame,
    }),
  }
  viewport.value = { surface: canvas }
  await nextTick()
  const frame = {
    type: 'frame', device_id: 'cam', stream_epoch: 123, captured_at_unix_ms: 1700000000000,
    width: 2, height: 1, pixel_format: 'mono8',
  }
  function draw(socket, format = 'mono8', pixels = [1, 2]) {
    socket.onmessage({ data: JSON.stringify({ ...frame, pixel_format: format }) })
    socket.onmessage({ data: new Uint8Array(pixels).buffer })
  }
  function disconnect(socket, code = 1006) {
    socket.onclose({ wasClean: code === 1000, code })
    assert.equal(hasFrame.value, false)
  }

  assert.equal(loading.value, true)
  draw(sockets[0])
  assert.equal(captureFrame(), undefined)
  assert.equal(getPixelReadout(0, 0), undefined)
  assert.equal(canvas.toBlob.mock.callCount(), 0)
  t.mock.timers.tick(999)
  frame.frame_index = 165
  draw(sockets[0])
  assert.deepEqual(emit.mock.calls.at(-1).arguments, ['frame', null])
  assert.equal(hasFrame.value, false)
  t.mock.timers.tick(1)
  assert.equal(hasFrame.value, true)
  assert.equal(loading.value, false)
  assert.deepEqual(emit.mock.calls.at(-1).arguments, ['frame', frame])
  assert.equal((await captureFrame()).type, 'image/png')
  assert.equal(renderFrame.mock.callCount(), 2)
  assert.equal(getPixelReadout(1, 0), 'Gray8 2')
  assert.equal(getPixelReadout(2, 0), undefined)
  draw(sockets[0], 'bgr8', [0, 0, 0, 12, 34, 56])
  assert.equal(getPixelReadout(1, 0), 'BGR8 12, 34, 56')
  draw(sockets[0], 'rgb8', [0, 0, 0, 121, 0, 255])
  assert.equal(getPixelReadout(1, 0), 'BGR8 255, 0, 121')
  disconnect(sockets[0])
  assert.equal(getPixelReadout(1, 0), undefined)
  assert.equal(captureFrame(), undefined)
  assert.equal(canvas.toBlob.mock.callCount(), 1)
  t.mock.timers.tick(249)
  assert.equal(sockets.length, 1)
  t.mock.timers.tick(1)
  disconnect(sockets[1])
  t.mock.timers.tick(499)
  assert.equal(sockets.length, 2)
  t.mock.timers.tick(1)
  draw(sockets[2])
  t.mock.timers.tick(250)
  assert.equal(loading.value, false)
  assert.equal(hasFrame.value, true)
  assert.equal(canvas.getContext.mock.callCount(), 2)
  disconnect(sockets[2], 1000)
  t.mock.timers.tick(250)
  assert.equal(sockets.length, 4)
  disconnect(sockets[3])
  hidden.value = true
  await nextTick()
  t.mock.timers.tick(10000)
  assert.equal(sockets.length, 4)

  hidden.value = false
  await nextTick()
  assert.equal(loading.value, false)
  sockets[4].onmessage({ data: 'invalid header' })
  assert.deepEqual(sockets[4].close.mock.calls[0].arguments, [4000, 'Invalid preview'])
  disconnect(sockets[4])
  assert.equal(loading.value, false)
  t.mock.timers.tick(10000)
  assert.equal(sockets.length, 5)

  hidden.value = true
  await nextTick()
  hidden.value = false
  await nextTick()
  renderFrame.mock.mockImplementation(() => { throw new Error('Renderer unavailable') })
  draw(sockets[5])
  assert.deepEqual(sockets[5].close.mock.calls[0].arguments, [4001, 'Renderer failed'])
  disconnect(sockets[5])
  t.mock.timers.tick(10000)
  assert.equal(sockets.length, 6)

  hidden.value = true
  await nextTick()
  hidden.value = false
  await nextTick()
  renderFrame.mock.mockImplementation(() => {})
  for (const delay of [250, 500, 1000, 2000, 5000]) {
    const socket = sockets.at(-1)
    disconnect(socket)
    t.mock.timers.tick(delay)
    assert.notEqual(sockets.at(-1), socket)
  }
  disconnect(sockets.at(-1))
  t.mock.timers.tick(10000)
  assert.equal(sockets.length, 12)

  // A new acquisition still shows the dialog, even after Hide and Show.
  cameras.streaming = false
  await nextTick()
  cameras.streaming = true
  await nextTick()
  assert.equal(loading.value, true)
  t.mock.timers.tick(5000)
  assert.equal(loading.value, false)
  assert.equal(hasFrame.value, false)
  draw(sockets.at(-1))
  assert.equal(hasFrame.value, true)
  hidden.value = true
  await nextTick()
  assert.equal(loading.value, false)
  assert.equal(hasFrame.value, false)
  assert.equal(sockets.at(-1).close.mock.callCount(), 1)
  hidden.value = false
  await nextTick()
  assert.equal(loading.value, false)
  draw(sockets.at(-1))
  assert.equal(hasFrame.value, true)
  assert.deepEqual(emit.mock.calls.at(-1).arguments, ['frame', frame])
  cameras.streaming = false
  await nextTick()
  t.mock.timers.tick(5000)
  assert.equal(loading.value, false)
  assert.equal(hasFrame.value, false)
})

test('only an explicit stop shows the dialog for at least one second and until the request settles', t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const cameras = reactive({ streaming: true, connectedDeviceId: 'cam', streamAction: null })
  const scope = effectScope()
  const hidden = ref(false)
  const { stopping } = scope.run(() => useCameraPreview(cameras, hidden, shallowRef(null), t.mock.fn()))

  hidden.value = true
  assert.equal(stopping.value, false)
  cameras.streamAction = 'stopping'
  cameras.streaming = false
  cameras.streamAction = null
  t.mock.timers.tick(999)
  assert.equal(stopping.value, true)
  t.mock.timers.tick(1)
  assert.equal(stopping.value, false)

  cameras.streaming = true
  cameras.streamAction = 'stopping'
  t.mock.timers.tick(1000)
  assert.equal(stopping.value, true)
  cameras.streamAction = null
  assert.equal(stopping.value, false)

  cameras.streamAction = 'stopping'
  cameras.streamAction = null
  scope.stop()
  assert.equal(stopping.value, false)
})
