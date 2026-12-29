import { defineStore } from 'pinia'
import { computed, reactive, ref } from 'vue'
import {
  connectDevice, discardCameraRecording, disconnectDevice, getAutoExposureStatus, getImageQuality, getRecordingStatus,
  isDeviceId, isImageQualityValue, rebootCamera, saveCameraUserSet, scanDevices, setAppAutoExposure, setCameraStreaming,
  setImageQuality, startCameraRecording, stopCameraRecording,
} from '../services/camera/cameraApi.js'

const SCAN_COOLDOWN_MS = 5000
const IDLE_RECORDING = {
  deviceId: null, connectionId: null, state: 'idle', recording: false, recordingId: null,
  filename: null, startedAtUnixMs: null, sizeBytes: null, encodedFrames: 0, droppedFrames: 0,
  durationSeconds: 0, error: null,
}

function deviceSelectionKey({ device_id: deviceId, transport, mac_address: macAddress, serial }) {
  // ponytail: keep the local key for older servers only. An explicit null means no safe match.
  if (deviceId !== undefined) return deviceId
  const mac = typeof macAddress === 'string' ? macAddress.trim().toUpperCase() : ''
  if (mac) return JSON.stringify([transport, 'mac', mac])
  return serial.trim() ? JSON.stringify([transport, 'serial', serial.trim()]) : null
}

export const useCameraStore = defineStore('camera', () => {
  const devices = ref([])
  const connectedDeviceSnapshot = ref(null)
  const selectedDeviceIndex = ref(-1)
  const scanning = ref(false)
  const scanCooldownUntilMs = ref(0)
  const lastUpdateSource = ref(null)
  const lastUpdatedAtUnixMs = ref(null)
  const connectingDeviceId = ref(null)
  const disconnectingDeviceId = ref(null)
  const rebootingDeviceId = ref(null)
  const savingUserSet = ref(false)
  const connectedDeviceId = ref(null)
  const connectionId = ref(null)
  const imageQuality = ref({})
  const appAutoExposure = ref(null)
  const autoExposureWrite = ref(null)
  let autoExposureRevision = 0
  const imageQualityDrafts = reactive({})
  const imageQualityPending = ref({})
  let qualityWrites = Promise.resolve()
  const imageQualityRead = ref(null)
  const imageQualityLoading = computed(() => imageQualityRead.value !== null)
  const streaming = ref(false)
  const streamAction = ref(null)
  const recordingStatus = ref({ ...IDLE_RECORDING })
  const recordingNotice = ref(null)
  const recordingAction = ref(null)
  const isRecording = computed(() => recordingStatus.value.recording === true)
  const connectionRevision = ref(0)
  const connectionBusy = computed(() => !!(
    connectingDeviceId.value || disconnectingDeviceId.value || rebootingDeviceId.value || savingUserSet.value
      || streamAction.value || autoExposureWrite.value || recordingAction.value
  ))
  const canToggleRecording = computed(() => streaming.value && !!connectionId.value && !connectionBusy.value)
  // Keep Start, Stop and Apply from discarding edits, including the +/- debounce.
  const canToggleStream = computed(() => !!connectedDeviceId.value && !connectionBusy.value
    && !Object.keys(imageQualityDrafts).length && !Object.values(imageQualityPending.value).some(Boolean))
  const connectionState = computed(() => {
    if (connectingDeviceId.value) return 'connecting'
    if (disconnectingDeviceId.value) return 'disconnecting'
    if (rebootingDeviceId.value) return 'rebooting'
    return connectedDeviceId.value ? 'connected' : 'disconnected'
  })

  // Keep the connected card available for Disconnect when it disappears from a scan.
  const displayDevices = computed(() => {
    const snapshot = connectedDeviceSnapshot.value
    if (!snapshot || devices.value.some(device => device.selectionKey !== null && device.selectionKey === snapshot.selectionKey)) return devices.value
    return [...devices.value, { ...snapshot, rowIndex: devices.value.length, connectionOnly: true }]
  })
  const selectedDevice = computed(() => displayDevices.value[selectedDeviceIndex.value] ?? null)
  const hasScanned = computed(() => lastUpdatedAtUnixMs.value !== null)

  // Image Quality reads belong to one connection and acquisition state.
  function cancelImageQualityRead() {
    imageQualityRead.value?.abort()
    imageQualityRead.value = null
  }

  async function requestImageQuality() {
    const deviceId = connectedDeviceId.value
    const id = connectionId.value
    if (!deviceId || !id || imageQualityLoading.value) return
    const revision = autoExposureRevision
    const read = new AbortController()
    imageQualityRead.value = read
    try {
      const result = await getImageQuality(deviceId, id, read.signal)
      if (!read.signal.aborted && connectedDeviceId.value === deviceId && connectionId.value === id
        && revision === autoExposureRevision) applyImageQuality(result)
    } catch (error) {
      if (read.signal.aborted) return
      if (connectedDeviceId.value !== deviceId || connectionId.value !== id || revision !== autoExposureRevision) return
      imageQuality.value = {}
      console.log('[Camera] GET /api/camera/image-quality', error.message)
    } finally {
      if (!read.signal.aborted) imageQualityRead.value = null
    }
  }

  // The Image Quality snapshot supersedes earlier Auto Exposure polls.
  function applyImageQuality({ fields, appAutoExposure: status }) {
    autoExposureRevision += 1
    appAutoExposure.value = status
    imageQuality.value = fields
  }

  // Apply a confirmed Auto Exposure change received from another browser tab.
  function applyAutoExposureStatus(status) {
    if (status?.deviceId !== connectedDeviceId.value || status.connectionId !== connectionId.value) return
    autoExposureRevision += 1
    const snapshot = { ...status }
    delete snapshot.deviceId
    delete snapshot.connectionId
    appAutoExposure.value = snapshot
  }

  // Poll Mean Gray and refresh manual Exposure only when automatic control releases it.
  async function requestAutoExposureStatus(signal) {
    const id = connectionId.value
    if (!id || !streaming.value || connectionBusy.value || signal?.aborted) return
    const revision = autoExposureRevision
    try {
      const status = await getAutoExposureStatus(connectedDeviceId.value, id, signal)
      if (signal?.aborted || connectionId.value !== id || !streaming.value || revision !== autoExposureRevision) return
      const resumeManual = appAutoExposure.value?.enabled && !status.enabled
      autoExposureRevision += 1
      appAutoExposure.value = status
      if (resumeManual) await requestImageQuality()
    } catch (error) {
      if (!signal?.aborted && connectionId.value === id && revision === autoExposureRevision) {
        console.log('[Camera] GET /api/camera/auto-exposure', error.message)
      }
    }
  }

  // Auto Exposure switch and Target Gray updates are scoped to the current camera session.
  async function requestAutoExposure(changes) {
    const id = connectionId.value
    if (!id || !canToggleStream.value || imageQualityLoading.value || !appAutoExposure.value) return
    const write = new AbortController()
    const revision = ++autoExposureRevision
    autoExposureWrite.value = write
    try {
      const status = await setAppAutoExposure(connectedDeviceId.value, id, changes, write.signal)
      if (autoExposureWrite.value !== write || revision !== autoExposureRevision) return
      const resumeManual = !status.enabled && (changes.enabled === false || appAutoExposure.value?.enabled)
      appAutoExposure.value = status
      if (resumeManual || imageQualityLoading.value) {
        cancelImageQualityRead()
        void requestImageQuality()
      }
      return true
    } catch (error) {
      if (autoExposureWrite.value !== write) return
      void requestImageQuality()
      return error.status === 409 && typeof error.body?.detail === 'string'
        ? error.body.detail : 'Auto Exposure could not be confirmed.'
    } finally {
      // Release the busy state only when this request still owns it.
      if (autoExposureWrite.value === write) autoExposureWrite.value = null
    }
  }

  function isExposureLocked(key) {
    return key === 'exposureUs' && appAutoExposure.value?.enabled === true
  }

  // Serialize manual edits because every response contains all three camera settings.
  function requestImageQualityChange(key, value) {
    const pending = imageQualityPending.value
    const setting = imageQuality.value[key]
    if (!connectionId.value || connectionBusy.value || imageQualityLoading.value || pending[key]
      || isExposureLocked(key) || !setting?.writable || value === setting.value || !isImageQualityValue(setting, value)) return
    pending[key] = true
    qualityWrites = qualityWrites.then(async () => {
      if (pending !== imageQualityPending.value) return
      try {
        const current = imageQuality.value[key]
        if (connectionBusy.value || isExposureLocked(key) || !current?.writable || !isImageQualityValue(current, value)) return false
        if (current.value === value) return true
        const updated = await setImageQuality(connectedDeviceId.value, connectionId.value, key, value)
        if (pending !== imageQualityPending.value) return
        cancelImageQualityRead()
        applyImageQuality(updated)
        return true
      } catch (error) {
        if (pending !== imageQualityPending.value) return
        console.log('[Camera] POST /api/camera/image-quality', error.message)
        await requestImageQuality()
        return false
      } finally {
        delete pending[key]
      }
    })
    return qualityWrites
  }

  // Device List selection controls the Device Information panel.
  function selectDevice(index) {
    if (Number.isInteger(index) && index >= -1 && index < displayDevices.value.length) selectedDeviceIndex.value = index
  }

  // Retain the last known card for the active camera until it disconnects.
  function updateConnectedSnapshot() {
    const id = connectedDeviceId.value
    const previous = connectedDeviceSnapshot.value
    connectedDeviceSnapshot.value = id === null ? null
      : devices.value.find(row => row.selectionKey && row.device_id === id)
        ?? (previous?.device_id === id ? previous : null)
  }

  // Reconcile Refresh and Socket.IO results by unique camera identity.
  function applyDevices(results, source) {
    const selectedKey = selectedDevice.value?.selectionKey
    const rows = results.map((device, rowIndex) => ({
      ...device, device_id: device.device_id ?? null, rowIndex, selectionKey: deviceSelectionKey(device),
    }))
    for (const group of Map.groupBy(rows, row => row.selectionKey).values()) {
      if (group.length < 2) continue
      for (const row of group) row.selectionKey = null
    }
    devices.value = rows
    updateConnectedSnapshot()
    selectDevice(selectedKey ? displayDevices.value.findIndex(row => row.selectionKey === selectedKey) : -1)
    lastUpdateSource.value = source
    lastUpdatedAtUnixMs.value = Date.now()
  }

  // Connection and acquisition updates invalidate older HTTP responses.
  function applyConnectionStatus(status) {
    if (selectedDevice.value?.connectionOnly && selectedDevice.value.device_id !== status.device_id) selectDevice(-1)
    connectionRevision.value += 1
    const nextDeviceId = status.connected ? status.device_id : null
    const nextConnectionId = status.connected ? status.connection_id : null
    const nextStreaming = status.connected && status.streaming === true
    const changedSession = connectedDeviceId.value !== nextDeviceId || connectionId.value !== nextConnectionId
    if (changedSession || streaming.value !== nextStreaming) {
      autoExposureRevision += 1
      cancelImageQualityRead()
      qualityWrites = Promise.resolve()
      imageQualityPending.value = {}
    }
    if (changedSession) {
      autoExposureWrite.value?.abort()
      autoExposureWrite.value = null
      appAutoExposure.value = null
      imageQuality.value = {}
    }
    connectedDeviceId.value = nextDeviceId
    connectionId.value = nextConnectionId
    streaming.value = nextStreaming
    updateConnectedSnapshot()
  }

  function clearConnectionStatus() {
    if (recordingStatus.value.recording) recordingStatus.value = { ...IDLE_RECORDING }
    applyConnectionStatus({ connected: false, streaming: false, device_id: null })
  }

  // Keep backend MP4 recording state synchronized across tabs and surface download/error notices.
  function applyRecordingStatus(status) {
    recordingStatus.value = status
    if (status.state === 'ready' || status.state === 'error') {
      recordingNotice.value = status
    } else if (status.state === 'idle' || status.state === 'recording') {
      recordingNotice.value = null
    }
  }

  function clearRecordingNotice() {
    recordingNotice.value = null
  }

  async function requestRecordingToggle() {
    if (!canToggleRecording.value) return
    const deviceId = connectedDeviceId.value
    const id = connectionId.value
    const start = !isRecording.value
    recordingAction.value = start ? 'starting' : 'stopping'
    try {
      const result = start
        ? await startCameraRecording(deviceId, id)
        : await stopCameraRecording(deviceId, id)
      applyRecordingStatus(result)
      return result
    } catch (error) {
      const message = typeof error.body?.detail === 'string' && error.body.detail
        ? error.body.detail
        : (start ? 'Could not start recording.' : 'Could not stop recording.')
      console.log('[Camera] Recording request failed', error.message, error.body ?? error)
      try {
        const verified = await getRecordingStatus()
        applyRecordingStatus(verified)
      } catch {
        // Leave the error modal visible when verification also fails.
      }
      if (!recordingNotice.value || (!recordingNotice.value.error && !recordingNotice.value.recordingId)) {
        recordingNotice.value = { ...IDLE_RECORDING, state: 'error', error: message }
      }
      return null
    } finally {
      recordingAction.value = null
    }
  }

  async function requestDiscardRecording(recordingId) {
    if (!recordingId) {
      recordingNotice.value = null
      return
    }
    if (recordingNotice.value?.recordingId === recordingId) recordingNotice.value = null
    if (recordingStatus.value.recordingId === recordingId && !recordingStatus.value.recording) {
      recordingStatus.value = { ...IDLE_RECORDING }
    }
    try {
      await discardCameraRecording(recordingId)
    } catch (error) {
      console.log('[Camera] DELETE /api/camera/recording-files', error.message)
    }
  }

  // Refresh device list. Enforce one scan at a time and the retry interval.
  async function requestDeviceScan() {
    if (scanning.value) return
    const nowMs = performance.now()
    if (nowMs < scanCooldownUntilMs.value) return { retryAtMs: scanCooldownUntilMs.value }
    scanCooldownUntilMs.value = nowMs + SCAN_COOLDOWN_MS
    scanning.value = true
    // ponytail: prefer a socket update received in flight until the API provides scan revisions.
    const devicesAtStart = devices.value
    try {
      const results = await scanDevices()
      if (devices.value === devicesAtStart) applyDevices(results, 'http')
    } catch (error) {
      console.log('[Camera] GET /api/camera/scan-devices', error.message, error.cause ?? error)
      return { error: error.message || 'Camera scan failed' }
    } finally {
      scanning.value = false
    }
  }

  // Connect the camera chosen with the Link button only when its ID is unambiguous.
  async function requestDeviceConnection(device) {
    if (connectionBusy.value || !isDeviceId(device?.device_id) || device.selectionKey === null || device.connectionOnly
      || devices.value.some(row => row.device_id === device.device_id && row.selectionKey === null)) return
    connectingDeviceId.value = device.device_id
    const revisionAtStart = connectionRevision.value
    try {
      const result = await connectDevice(device)
      if (connectionRevision.value === revisionAtStart) applyConnectionStatus(result)
      console.log('[Camera] POST /api/camera/connect-device', result)
      return result
    } catch (error) {
      if (error.status === 503 && error.body?.connected === false && error.body.streaming === false
        && error.body.device_id === device.device_id
        && connectionRevision.value === revisionAtStart
        && connectedDeviceId.value === device.device_id) {
        clearConnectionStatus()
      }
      console.log('[Camera] POST /api/camera/connect-device', error.message, error.body ?? error)
      return null
    } finally {
      connectingDeviceId.value = null
    }
  }

  // Start acquisition and Stop acquisition target the connected camera.
  async function requestStreamToggle() {
    if (!canToggleStream.value) return
    const deviceId = connectedDeviceId.value
    const revisionAtStart = connectionRevision.value
    const start = !streaming.value
    streamAction.value = start ? 'starting' : 'stopping'
    try {
      const result = await setCameraStreaming(deviceId, start)
      if (connectionRevision.value === revisionAtStart) applyConnectionStatus(result)
      return { ok: true }
    } catch (error) {
      console.log('[Camera] Stream request failed', error.message, error.body ?? error)
      const detail = typeof error.body?.detail === 'string' && error.body.detail ? error.body.detail : null
      return { error: detail ?? (start ? 'Could not start stream.' : 'Could not stop stream.') }
    } finally {
      streamAction.value = null
    }
  }

  // Disconnect is available only on the currently connected card.
  async function requestDeviceDisconnection(device) {
    if (connectionBusy.value || !isDeviceId(device?.device_id) || device.selectionKey === null
      || device.device_id !== connectedDeviceId.value) return
    disconnectingDeviceId.value = device.device_id
    const revisionAtStart = connectionRevision.value
    try {
      const result = await disconnectDevice(device.device_id)
      if (connectionRevision.value === revisionAtStart) applyConnectionStatus(result)
      console.log('[Camera] POST /api/camera/disconnect-device', result)
      return result
    } catch (error) {
      console.log('[Camera] POST /api/camera/disconnect-device', error.message, error.body ?? error)
      return null
    } finally {
      disconnectingDeviceId.value = null
    }
  }

  // Reboot Camera never follows a selection change or a newer connection.
  async function requestDeviceReboot(deviceId, confirmedConnectionId) {
    if (connectionBusy.value || !isDeviceId(deviceId) || deviceId !== connectedDeviceId.value
      || !confirmedConnectionId || confirmedConnectionId !== connectionId.value) return
    rebootingDeviceId.value = deviceId
    const revisionAtStart = connectionRevision.value
    try {
      const result = await rebootCamera(deviceId, confirmedConnectionId)
      if (connectionRevision.value === revisionAtStart) applyConnectionStatus(result)
      return result
    } catch (error) {
      console.log('[Camera] POST /api/camera/reboot-device', error.message, error.body ?? error)
      return null
    } finally {
      rebootingDeviceId.value = null
    }
  }

  const canSaveUserSet = computed(() => canToggleStream.value && !isRecording.value && !!connectionId.value
    && !imageQualityLoading.value && Object.values(imageQuality.value).some(Boolean))

  // Save only the confirmed session. Never retry a flash write automatically.
  async function requestUserSetSave(target) {
    if (!canSaveUserSet.value || target?.deviceId !== connectedDeviceId.value
      || target.connectionId !== connectionId.value || target.streaming !== streaming.value) return null
    const revisionAtStart = connectionRevision.value
    savingUserSet.value = true
    try {
      const result = await saveCameraUserSet(target)
      if (connectionRevision.value === revisionAtStart) applyConnectionStatus(result)
      return result
    } catch (error) {
      if (error.status === 409 && connectionId.value === target.connectionId) {
        await requestImageQuality()
        return { conflict: true }
      }
      console.log('[Camera] POST /api/camera/user-set-save', error.message, error.body ?? error)
      return null
    } finally {
      savingUserSet.value = false
    }
  }

  return {
    devices, displayDevices, selectedDeviceIndex, scanning, scanCooldownUntilMs, lastUpdateSource, lastUpdatedAtUnixMs,
    connectingDeviceId, disconnectingDeviceId, rebootingDeviceId, connectedDeviceId, streaming, streamAction,
    recordingStatus, recordingNotice, recordingAction, isRecording, canToggleRecording,
    connectionId, connectionBusy, connectionState, canToggleStream,
    imageQuality, imageQualityDrafts, imageQualityLoading, imageQualityPending,
    appAutoExposure, requestAutoExposure, requestAutoExposureStatus,
    selectedDevice, connectedDeviceSnapshot, hasScanned,
    requestDeviceScan, requestDeviceConnection, requestDeviceDisconnection, requestDeviceReboot, requestStreamToggle,
    requestRecordingToggle, requestDiscardRecording, clearRecordingNotice,
    canSaveUserSet, savingUserSet, requestUserSetSave,
    applyDevices, applyConnectionStatus, clearConnectionStatus, selectDevice,
    applyAutoExposureStatus, applyRecordingStatus,
    requestImageQuality, requestImageQualityChange, cancelImageQualityRead,
  }
})

// Reload the running Pinia instance when this store changes in Vite.
if (import.meta.hot) import.meta.hot.accept(() => window.location.reload())
