import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  getDetectionStatus,
  startDetection,
  stopDetection,
} from '../services/detection/detectionApi.js'

export const DETECT_TOGGLE_COOLDOWN_MS = 3000

const IDLE_STATUS = Object.freeze({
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

function errorDetail(error, fallback) {
  return typeof error?.body?.detail === 'string' && error.body.detail ? error.body.detail : fallback
}

export const useDetectStore = defineStore('detect', () => {
  const selectedStepId = ref(null)
  const showGrid = ref(false)

  // Session-guarded detection runtime state (never stores raw frame pixels).
  const activeCameraId = ref(null)
  const activeConnectionId = ref(null)
  const sessionRevision = ref(0)
  const status = ref({ ...IDLE_STATUS })
  const loaded = ref(false)
  const actionPending = ref(null)
  const lastError = ref(null)
  let toggleCooldownUntilMs = 0

  const isRunning = computed(() => status.value.running === true)
  const isBusy = computed(() => actionPending.value !== null)

  function cooldownRemainingMs() {
    return Math.max(0, toggleCooldownUntilMs - performance.now())
  }

  // Reset live state when the active camera session changes.
  function syncCameraSession(deviceId, connectionId) {
    if (activeCameraId.value === deviceId && activeConnectionId.value === connectionId) return
    activeCameraId.value = deviceId ?? null
    activeConnectionId.value = connectionId ?? null
    sessionRevision.value += 1
    toggleCooldownUntilMs = 0
    lastError.value = null
    if (
      !deviceId
      || (status.value.deviceId && status.value.deviceId !== deviceId)
      || (status.value.connectionId && status.value.connectionId !== connectionId)
    ) {
      status.value = { ...IDLE_STATUS }
    }
  }

  function applyStatus(nextStatus) {
    if (
      activeConnectionId.value
      && nextStatus.connectionId
      && nextStatus.connectionId !== activeConnectionId.value
    ) {
      return
    }
    status.value = nextStatus
    if (nextStatus.error) lastError.value = nextStatus.error
    else if (nextStatus.running) lastError.value = null
  }

  function applyError(message) {
    lastError.value = message
  }

  function clearRuntimeOnDisconnect() {
    status.value = { ...IDLE_STATUS }
    lastError.value = null
    toggleCooldownUntilMs = 0
  }

  async function requestLoadInitial() {
    try {
      const nextStatus = await getDetectionStatus()
      applyStatus(nextStatus)
      loaded.value = true
      return { ok: true }
    } catch (error) {
      const message = errorDetail(error, 'Could not load detection state.')
      console.log('[Detection] Initial load failed', error.message, error.body ?? error)
      return { error: message }
    }
  }

  async function requestStartLive({ deviceId, connectionId, roi = null }) {
    if (actionPending.value) return { busy: true }
    const remainingMs = cooldownRemainingMs()
    if (remainingMs > 0) return { cooldown: true, remainingMs }
    const rev = sessionRevision.value
    actionPending.value = 'start'
    lastError.value = null
    try {
      const nextStatus = await startDetection({ deviceId, connectionId, roi })
      if (rev === sessionRevision.value) {
        applyStatus(nextStatus)
        toggleCooldownUntilMs = performance.now() + DETECT_TOGGLE_COOLDOWN_MS
      }
      return { ok: true, status: nextStatus }
    } catch (error) {
      const message = errorDetail(error, 'Could not start detection.')
      if (rev === sessionRevision.value) lastError.value = message
      return { error: message }
    } finally {
      if (actionPending.value === 'start') actionPending.value = null
    }
  }

  async function requestStopLive({ deviceId = null, connectionId = null } = {}) {
    if (actionPending.value) return { busy: true }
    const remainingMs = cooldownRemainingMs()
    if (remainingMs > 0) return { cooldown: true, remainingMs }
    const rev = sessionRevision.value
    actionPending.value = 'stop'
    try {
      const nextStatus = await stopDetection({ deviceId, connectionId })
      if (rev === sessionRevision.value) {
        applyStatus(nextStatus)
        toggleCooldownUntilMs = performance.now() + DETECT_TOGGLE_COOLDOWN_MS
      }
      return { ok: true, status: nextStatus }
    } catch (error) {
      const message = errorDetail(error, 'Could not stop detection.')
      if (rev === sessionRevision.value) lastError.value = message
      return { error: message }
    } finally {
      if (actionPending.value === 'stop') actionPending.value = null
    }
  }

  return {
    selectedStepId,
    showGrid,
    status,
    loaded,
    actionPending,
    lastError,
    isRunning,
    isBusy,
    syncCameraSession,
    applyStatus,
    applyError,
    clearRuntimeOnDisconnect,
    requestLoadInitial,
    requestStartLive,
    requestStopLive,
  }
})
