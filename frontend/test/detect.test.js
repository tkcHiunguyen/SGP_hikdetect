import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { test } from 'node:test'
import { createPinia, disposePinia, setActivePinia } from 'pinia'
import { listenForDetectionEvents } from '../src/services/detection/detectionSocket.js'
import { useDetectStore } from '../src/stores/detectStore.js'

const CONN_A = 'a'.repeat(32)
const CONN_B = 'b'.repeat(32)

test('detect store guards stale sessions and tracks config version', async t => {
  const pinia = createPinia()
  setActivePinia(pinia)
  t.after(() => disposePinia(pinia))

  const store = useDetectStore()
  store.syncCameraSession('cam-1', CONN_A)

  // Socket events update state and configuration while rejecting wrong sessions.
  const socket = new EventEmitter()
  const stop = listenForDetectionEvents(socket, {
    onState: store.applyStatus,
    onConfiguration: store.applyConfiguration,
    onError: store.applyError,
    onDisconnect: store.clearRuntimeOnDisconnect,
  })
  t.after(stop)

  socket.emit('detection-configuration', {
    version: 2,
    persisted: true,
    settings: { use_background_reference: true, paper_accept_ratio: 0.9 },
    background_sample: {
      camera_id: 'cam-1',
      source_width: 320,
      source_height: 240,
      frame_index: 1,
      crop: [0, 0, 320, 240],
      level: 190,
      sigma: 1.2,
      preview_png: 'iVBORw0KGgo=',
      has_context_png: true,
    },
  })
  assert.equal(store.configVersion, 2)
  assert.equal(store.hasBackgroundReference, true)

  // Status from a different connection is ignored.
  socket.emit('detection-state', {
    state: 'running',
    running: true,
    device_id: 'cam-1',
    connection_id: CONN_B,
    stream_epoch: 100,
    config_version: 2,
    has_background_reference: true,
  })
  assert.equal(store.isRunning, false)
})
