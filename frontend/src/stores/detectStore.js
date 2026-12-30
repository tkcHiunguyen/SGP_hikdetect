import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  getDetectionConfiguration,
  getDetectionStatus,
} from '../services/detection/detectionApi.js'

const IDLE_STATUS = Object.freeze({
  state: 'idle',
  running: false,
  deviceId: null,
  connectionId: null,
  streamEpoch: null,
  runId: null,
  roi: null,
  configVersion: 1,
  hasBackgroundReference: false,
  inputFps: 0,
  processingFps: 0,
  processedFrames: 0,
  skippedFrames: 0,
  totalSpots: 0,
  lastResultId: null,
  error: null,
})

function errorDetail(error, fallback) {
  return typeof error?.body?.detail === 'string' && error.body.detail ? error.body.detail : fallback
}

export const useDetectStore = defineStore('detect', () => {
  // Layout & UI selection state (selectedStepId kept null on fresh store for scaffold compatibility).
  const selectedStepId = ref(null)
  const selectedStage = ref('result')
  const showGrid = ref(false)

  // Session-guarded detection runtime state (never stores raw frame pixels).
  const activeCameraId = ref(null)
  const activeConnectionId = ref(null)
  const sessionRevision = ref(0)
  const status = ref({ ...IDLE_STATUS })
  const configuration = ref(null)
  const actionPending = ref(null)
  const lastError = ref(null)

  const isRunning = computed(() => status.value.running === true)
  const isBusy = computed(() => actionPending.value !== null)
  const hasBackgroundReference = computed(() =>
    Boolean(configuration.value?.settings?.use_background_reference && configuration.value?.backgroundSample)
    || status.value.hasBackgroundReference,
  )
  const configVersion = computed(() => configuration.value?.version ?? status.value.configVersion ?? 1)

  // Reset live results when the active camera session changes.
  function syncCameraSession(deviceId, connectionId) {
    if (activeCameraId.value === deviceId && activeConnectionId.value === connectionId) return
    activeCameraId.value = deviceId ?? null
    activeConnectionId.value = connectionId ?? null
    sessionRevision.value += 1
    lastError.value = null
    if (!deviceId || (status.value.deviceId && status.value.deviceId !== deviceId)) {
      status.value = {
        ...IDLE_STATUS,
        configVersion: configVersion.value,
        hasBackgroundReference: hasBackgroundReference.value,
      }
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

  function applyConfiguration(nextConfig) {
    configuration.value = nextConfig
  }

  function applyError(message) {
    lastError.value = message
  }

  function clearRuntimeOnDisconnect() {
    status.value = {
      ...IDLE_STATUS,
      configVersion: configVersion.value,
      hasBackgroundReference: hasBackgroundReference.value,
    }
  }

  async function requestLoadInitial() {
    try {
      const [nextStatus, nextConfig] = await Promise.all([
        getDetectionStatus(),
        getDetectionConfiguration(),
      ])
      applyConfiguration(nextConfig)
      applyStatus(nextStatus)
      return { ok: true }
    } catch (error) {
      const message = errorDetail(error, 'Could not load detection state.')
      console.log('[Detection] Initial load failed', error.message, error.body ?? error)
      return { error: message }
    }
  }

  return {
    selectedStage,
    selectedStepId,
    showGrid,
    status,
    configuration,
    actionPending,
    lastError,
    isRunning,
    isBusy,
    hasBackgroundReference,
    configVersion,
    syncCameraSession,
    applyStatus,
    applyConfiguration,
    applyError,
    clearRuntimeOnDisconnect,
    requestLoadInitial,
  }
})
