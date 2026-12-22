import { isCameraList, isDeviceId } from './cameraApi.js'

// A disconnected camera cannot be streaming or have an active device ID.
export function isConnectionStatus(status) {
  return typeof status?.connected === 'boolean'
    && typeof status.streaming === 'boolean'
    && (status.connected ? isDeviceId(status.device_id) : !status.streaming && status.device_id === null)
}

// Subscribe to device scans and camera state for the lifetime of App.vue.
export function listenForCameraEvents(socket, applyDevices, applyConnectionStatus, clearConnectionStatus) {
  function receiveDevices(results) {
    if (isCameraList(results)) applyDevices(results, 'socket')
    else console.log('[Socket.IO] camera-devices received invalid camera data')
  }

  function receiveConnectionStatus(status) {
    if (isConnectionStatus(status)) applyConnectionStatus?.(status)
    else console.log('[Socket.IO] camera-connection received invalid status')
  }

  // A lost Socket.IO connection invalidates live status but leaves the last scan intact.
  function clearConnection() {
    clearConnectionStatus?.()
  }

  socket.on('camera-devices', receiveDevices)
  socket.on('camera-connection', receiveConnectionStatus)
  socket.on('disconnect', clearConnection)
  return () => {
    socket.off('camera-devices', receiveDevices)
    socket.off('camera-connection', receiveConnectionStatus)
    socket.off('disconnect', clearConnection)
  }
}
