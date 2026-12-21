import { isDeviceId } from './cameraApi.js'

function isFrame(info, deviceId) {
  return info?.type === 'frame' && info.device_id === deviceId
    && Number.isSafeInteger(info.stream_epoch) && info.stream_epoch > 0
    && (info.frame_index == null || (Number.isSafeInteger(info.frame_index) && info.frame_index >= 0))
    && Number.isSafeInteger(info.captured_at_unix_ms) && info.captured_at_unix_ms > 0
    && Number.isSafeInteger(info.width) && info.width > 0
    && Number.isSafeInteger(info.height) && info.height > 0
    && ['mono8', 'rgb8', 'bgr8'].includes(info.pixel_format)
}

export function openCameraStream(deviceId, draw, clear) {
  if (!isDeviceId(deviceId)) throw new SyntaxError('Invalid camera ID')
  const url = new URL('/ws/camera/stream', location.href)
  url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
  url.searchParams.set('device_id', deviceId)
  const socket = new WebSocket(url)
  socket.binaryType = 'arraybuffer'
  let info = null
  let epoch
  let animationId

  function requestNext() {
    if (socket.readyState === WebSocket.OPEN) socket.send('next')
  }

  socket.onopen = requestNext
  socket.onmessage = ({ data }) => {
    try {
      if (typeof data === 'string' && !info) {
        const header = JSON.parse(data)
        if (header?.type === 'waiting') return requestNext()
        if (!isFrame(header, deviceId) || (epoch && header.stream_epoch !== epoch)) {
          throw new SyntaxError('Invalid frame header')
        }
        epoch = header.stream_epoch
        info = header
        return
      }
      if (!info || !(data instanceof ArrayBuffer)
        || data.byteLength !== info.width * info.height * (info.pixel_format === 'mono8' ? 1 : 3)) {
        throw new SyntaxError('Invalid frame pixels')
      }
      draw(info, new Uint8Array(data))
      info = null
      // Keep at most one request in flight, even when the browser is too busy to paint.
      animationId = requestAnimationFrame(requestNext)
    } catch (error) {
      console.log('[Camera] Preview failed', error)
      socket.close(4000, 'Invalid preview')
    }
  }
  socket.onclose = event => {
    cancelAnimationFrame(animationId)
    clear()
    if (!event.wasClean || event.code !== 1000) console.log('[Camera] Preview closed', event.code)
  }
  return () => {
    cancelAnimationFrame(animationId)
    socket.onopen = socket.onmessage = socket.onclose = null
    socket.close()
  }
}
