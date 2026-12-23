import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { connectDevice, disconnectDevice, isDeviceId, rebootCamera, scanDevices, setCameraStreaming } from '../services/camera/cameraApi.js'

const SCAN_COOLDOWN_MS = 5000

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
  const connectedDeviceId = ref(null)
  const connectionId = ref(null)
  const streaming = ref(false)
  const streamAction = ref(null)
  const connectionRevision = ref(0)
  const connectionBusy = computed(() => !!(
    connectingDeviceId.value || disconnectingDeviceId.value || rebootingDeviceId.value || streamAction.value
  ))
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
    connectedDeviceId.value = status.connected ? status.device_id : null
    connectionId.value = status.connected ? status.connection_id : null
    streaming.value = status.connected && status.streaming === true
    updateConnectedSnapshot()
  }

  function clearConnectionStatus() {
    applyConnectionStatus({ connected: false, streaming: false, device_id: null })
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
    const deviceId = connectedDeviceId.value
    if (!deviceId || connectionBusy.value) return
    const revisionAtStart = connectionRevision.value
    const start = !streaming.value
    streamAction.value = start ? 'starting' : 'stopping'
    try {
      const result = await setCameraStreaming(deviceId, start)
      if (connectionRevision.value === revisionAtStart) applyConnectionStatus(result)
    } catch (error) {
      console.log('[Camera] Stream request failed', error.message, error.body ?? error)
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

  return {
    devices, displayDevices, selectedDeviceIndex, scanning, scanCooldownUntilMs, lastUpdateSource, lastUpdatedAtUnixMs,
    connectingDeviceId, disconnectingDeviceId, rebootingDeviceId, connectedDeviceId, streaming, streamAction,
    connectionId, connectionBusy, connectionState,
    selectedDevice, connectedDeviceSnapshot, hasScanned,
    requestDeviceScan, requestDeviceConnection, requestDeviceDisconnection, requestDeviceReboot, requestStreamToggle,
    applyDevices, applyConnectionStatus, clearConnectionStatus, selectDevice,
  }
})
