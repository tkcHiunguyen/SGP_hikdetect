import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  DEFAULT_PAPER_CHECK_CONFIG,
  applyPaperReference as apiApplyPaperReference,
  capturePaperSnapshot as apiCapturePaperSnapshot,
  clearPaperReference as apiClearPaperReference,
  getDetectionConfig as apiGetDetectionConfig,
  getDetectionStatus,
  getPaperReference as apiGetPaperReference,
  startDetection,
  stopDetection,
  updateDetectionConfig as apiUpdateDetectionConfig,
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
  paperState: null,
  paperAcceptedRatio: null,
  paperAcceptRatio: null,
  paperBrightnessRange: null,
  paperConfirmFrames: null,
  paperReleaseFrames: null,
  paperFlattenApplied: null,
  paperAllowDownstream: null,
  paperCandidate: null,
  paperResizeShape: null,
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

  // Session-guarded persisted clean paper reference metadata and detection config.
  const paperSample = ref(null)
  const paperSampleLoaded = ref(false)
  const paperSampleLoading = ref(false)
  const paperSampleBusy = ref(false)
  const paperCheckConfig = ref({ ...DEFAULT_PAPER_CHECK_CONFIG })
  const configVersion = ref(0)
  const configLoaded = ref(false)
  const configLoading = ref(false)
  const configSaving = ref(false)
  const configError = ref(null)

  const isRunning = computed(() => status.value.running === true)
  const isBusy = computed(() => actionPending.value !== null)

  function cooldownRemainingMs() {
    return Math.max(0, toggleCooldownUntilMs - performance.now())
  }

  // Reset live state and clean paper reference cache when the active camera session changes.
  function syncCameraSession(deviceId, connectionId) {
    if (activeCameraId.value === deviceId && activeConnectionId.value === connectionId) return
    activeCameraId.value = deviceId ?? null
    activeConnectionId.value = connectionId ?? null
    sessionRevision.value += 1
    toggleCooldownUntilMs = 0
    lastError.value = null
    paperSample.value = null
    paperSampleLoaded.value = false
    paperSampleLoading.value = false
    paperSampleBusy.value = false
    paperCheckConfig.value = { ...DEFAULT_PAPER_CHECK_CONFIG }
    configVersion.value = 0
    configLoaded.value = false
    configLoading.value = false
    configSaving.value = false
    configError.value = null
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
    else if (nextStatus.running || nextStatus.state === 'idle') lastError.value = null
  }

  function applyPaperReference(payload) {
    if (!payload || payload.deviceId !== activeCameraId.value) return
    if (activeConnectionId.value && payload.connectionId !== activeConnectionId.value) return
    paperSample.value = payload.sample ?? null
    paperSampleLoaded.value = true
  }

  function applyConfig(payload) {
    if (!payload || payload.deviceId !== activeCameraId.value) return
    if (activeConnectionId.value && payload.connectionId !== activeConnectionId.value) return
    const incomingVersion = payload.version ?? 0
    if (configLoaded.value && incomingVersion < configVersion.value) return
    paperCheckConfig.value = { ...payload.paperCheck }
    configVersion.value = incomingVersion
    configLoaded.value = true
    configError.value = null
  }

  function applyError(message) {
    lastError.value = message
  }

  function clearRuntimeOnDisconnect() {
    sessionRevision.value += 1
    status.value = { ...IDLE_STATUS }
    lastError.value = null
    toggleCooldownUntilMs = 0
    paperSample.value = null
    paperSampleLoaded.value = false
    paperSampleLoading.value = false
    paperSampleBusy.value = false
    paperCheckConfig.value = { ...DEFAULT_PAPER_CHECK_CONFIG }
    configVersion.value = 0
    configLoaded.value = false
    configLoading.value = false
    configSaving.value = false
    configError.value = null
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

  async function requestLoadConfig(deviceId = activeCameraId.value, connectionId = activeConnectionId.value) {
    if (!deviceId || !connectionId) return { skipped: true }
    if (
      deviceId === activeCameraId.value
      && connectionId === activeConnectionId.value
      && (configLoaded.value || configLoading.value)
    ) {
      return { cached: true }
    }
    const rev = sessionRevision.value
    configLoading.value = true
    configError.value = null
    try {
      const payload = await apiGetDetectionConfig(deviceId, connectionId)
      if (rev !== sessionRevision.value) return { stale: true }
      applyConfig(payload)
      return { ok: true, config: payload.paperCheck }
    } catch (error) {
      const message = errorDetail(error, 'Could not load detection configuration.')
      if (rev === sessionRevision.value) configError.value = message
      console.log('[DetectionConfig] Load failed', error.message, error.body ?? error)
      return { error: message, status: error?.status }
    } finally {
      if (rev === sessionRevision.value) configLoading.value = false
    }
  }

  async function requestSaveConfig(paperCheck) {
    if (configSaving.value) return { busy: true }
    if (!activeCameraId.value || !activeConnectionId.value) {
      return { error: 'Connect a camera before saving detection configuration.' }
    }
    const rev = sessionRevision.value
    configSaving.value = true
    try {
      const payload = await apiUpdateDetectionConfig({
        deviceId: activeCameraId.value,
        connectionId: activeConnectionId.value,
        paperCheck,
      })
      if (rev !== sessionRevision.value) return { stale: true }
      applyConfig(payload)
      return { ok: true, config: payload.paperCheck, version: payload.version }
    } catch (error) {
      const message = errorDetail(error, 'Could not save detection configuration.')
      console.log('[DetectionConfig] Save failed', error.message, error.body ?? error)
      return { error: message, status: error?.status }
    } finally {
      if (rev === sessionRevision.value) configSaving.value = false
    }
  }

  async function requestLoadPaperReference(deviceId = activeCameraId.value, connectionId = activeConnectionId.value) {
    if (!deviceId || !connectionId) return { skipped: true }
    if (
      deviceId === activeCameraId.value
      && connectionId === activeConnectionId.value
      && (paperSampleLoaded.value || paperSampleLoading.value)
    ) {
      return { cached: true }
    }
    const rev = sessionRevision.value
    paperSampleLoading.value = true
    try {
      const payload = await apiGetPaperReference(deviceId, connectionId)
      if (rev !== sessionRevision.value) return { stale: true }
      applyPaperReference(payload)
      return { ok: true, sample: payload.sample }
    } catch (error) {
      const message = errorDetail(error, 'Could not load clean paper sample.')
      console.log('[PaperSample] Load failed', error.message, error.body ?? error)
      return { error: message, status: error?.status }
    } finally {
      if (rev === sessionRevision.value) paperSampleLoading.value = false
    }
  }

  async function requestCapturePaperSnapshot({ fresh = false } = {}) {
    if (!activeCameraId.value || !activeConnectionId.value) {
      return { error: 'Connect a camera before capturing a clean paper sample.' }
    }
    const rev = sessionRevision.value
    try {
      const snapshot = await apiCapturePaperSnapshot({
        deviceId: activeCameraId.value,
        connectionId: activeConnectionId.value,
        fresh,
      })
      if (rev !== sessionRevision.value) return { stale: true }
      return { ok: true, snapshot }
    } catch (error) {
      const message = errorDetail(error, 'Could not acquire camera frame.')
      console.log('[PaperSample] Snapshot failed', error.message, error.body ?? error)
      return { error: message, status: error?.status }
    }
  }

  async function requestApplyPaperReference({ snapshotId, crop }) {
    if (paperSampleBusy.value) return { busy: true }
    if (!activeCameraId.value || !activeConnectionId.value) {
      return { error: 'Connect a camera before saving a clean paper sample.' }
    }
    const rev = sessionRevision.value
    paperSampleBusy.value = true
    try {
      const payload = await apiApplyPaperReference({
        deviceId: activeCameraId.value,
        connectionId: activeConnectionId.value,
        snapshotId,
        crop,
      })
      if (rev !== sessionRevision.value) return { stale: true }
      applyPaperReference(payload)
      return { ok: true, sample: payload.sample }
    } catch (error) {
      const message = errorDetail(error, 'Could not save clean paper sample.')
      console.log('[PaperSample] Apply failed', error.message, error.body ?? error)
      return { error: message, status: error?.status }
    } finally {
      if (rev === sessionRevision.value) paperSampleBusy.value = false
    }
  }

  async function requestClearPaperReference() {
    if (paperSampleBusy.value) return { busy: true }
    if (!activeCameraId.value || !activeConnectionId.value) {
      return { error: 'Connect a camera before clearing the clean paper sample.' }
    }
    const rev = sessionRevision.value
    paperSampleBusy.value = true
    try {
      const payload = await apiClearPaperReference({
        deviceId: activeCameraId.value,
        connectionId: activeConnectionId.value,
      })
      if (rev !== sessionRevision.value) return { stale: true }
      applyPaperReference(payload)
      return { ok: true }
    } catch (error) {
      const message = errorDetail(error, 'Could not clear clean paper sample.')
      console.log('[PaperSample] Clear failed', error.message, error.body ?? error)
      return { error: message, status: error?.status }
    } finally {
      if (rev === sessionRevision.value) paperSampleBusy.value = false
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
    paperSample,
    paperSampleLoaded,
    paperSampleLoading,
    paperSampleBusy,
    paperCheckConfig,
    configVersion,
    configLoaded,
    configLoading,
    configSaving,
    configError,
    syncCameraSession,
    applyStatus,
    applyConfig,
    applyPaperReference,
    applyError,
    clearRuntimeOnDisconnect,
    requestLoadInitial,
    requestLoadConfig,
    requestSaveConfig,
    requestLoadPaperReference,
    requestCapturePaperSnapshot,
    requestApplyPaperReference,
    requestClearPaperReference,
    requestStartLive,
    requestStopLive,
  }
})
