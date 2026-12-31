import {
  isCameraList, isConnectionStatus, readAutoExposureEvent, readCameraRoiEvent, readRecordingStatus,
} from './cameraApi.js'

// Subscribe to device scans and camera state for the lifetime of App.vue.
export function listenForCameraEvents(
  socket, applyDevices, applyConnectionStatus, clearConnectionStatus,
  applyAutoExposureStatus, applyRecordingStatus, applyRoiProfile,
) {
  function receiveDevices(results) {
    if (isCameraList(results)) applyDevices(results, 'socket')
    else console.log('[Socket.IO] camera-devices received invalid camera data')
  }

  function receiveConnectionStatus(status) {
    if (isConnectionStatus(status)) applyConnectionStatus?.(status)
    else console.log('[Socket.IO] camera-connection received invalid status')
  }

  function receiveAutoExposureStatus(status) {
    let snapshot
    try {
      snapshot = readAutoExposureEvent(status)
    } catch {
      console.log('[Socket.IO] camera-auto-exposure received invalid status')
      return
    }
    applyAutoExposureStatus?.(snapshot)
  }

  function receiveRecordingStatus(status) {
    let snapshot
    try {
      snapshot = readRecordingStatus(status)
    } catch {
      console.log('[Socket.IO] camera-recording received invalid status')
      return
    }
    applyRecordingStatus?.(snapshot)
  }

  function receiveRoiProfile(status) {
    let snapshot
    try {
      snapshot = readCameraRoiEvent(status)
    } catch {
      console.log('[Socket.IO] camera-roi received invalid status')
      return
    }
    applyRoiProfile?.(snapshot)
  }

  // A lost Socket.IO connection invalidates live status but leaves the last scan intact.
  function clearConnection() {
    clearConnectionStatus?.()
  }

  socket.on('camera-devices', receiveDevices)
  socket.on('camera-connection', receiveConnectionStatus)
  socket.on('camera-auto-exposure', receiveAutoExposureStatus)
  socket.on('camera-recording', receiveRecordingStatus)
  socket.on('camera-roi', receiveRoiProfile)
  socket.on('disconnect', clearConnection)
  return () => {
    socket.off('camera-devices', receiveDevices)
    socket.off('camera-connection', receiveConnectionStatus)
    socket.off('camera-auto-exposure', receiveAutoExposureStatus)
    socket.off('camera-recording', receiveRecordingStatus)
    socket.off('camera-roi', receiveRoiProfile)
    socket.off('disconnect', clearConnection)
  }
}
