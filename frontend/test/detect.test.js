import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { test } from 'node:test'
import { createPinia, disposePinia, setActivePinia } from 'pinia'
import { effectScope } from 'vue'
import { useDetectHeader } from '../src/features/detect/detect_header/useDetectHeader.js'
import { listenForDetectionEvents } from '../src/services/detection/detectionSocket.js'
import { useCameraStore } from '../src/stores/cameraStore.js'
import { useDetectStore } from '../src/stores/detectStore.js'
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

test('detect header toggles Start/Stop Detect, sends ROI or null, and updates status badge', async t => {
  const pinia = createPinia()
  setActivePinia(pinia)
  const scope = effectScope()
  const requests = []
  let nextResponse = null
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
  t.after(() => {
    scope.stop()
    disposePinia(pinia)
    globalThis.fetch = previousFetch
  })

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

  // Clicking while running sends POST /api/detection/stop and returns to Idle.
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
  assert.equal(detect.isRunning, false)
  assert.deepEqual(header.statusBadge.value, { label: 'Idle', tone: 'neutral' })
  assert.equal(header.elapsedMsText.value, '-- ms')
  assert.equal(header.frameIndexText.value, 'Frame --')
})
