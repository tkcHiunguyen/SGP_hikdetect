function isDeviceId(value) {
  return typeof value === 'string' && value.trim().length > 0 && value.length <= 128
}

// Validate detection output frame metadata before accepting its binary payload.
function isDetectionFrame(info, deviceId, runId) {
  return info?.type === 'frame'
    && info.device_id === deviceId
    && typeof info.run_id === 'string' && info.run_id.length > 0
    && (!runId || info.run_id === runId)
    && Number.isSafeInteger(info.stream_epoch) && info.stream_epoch > 0
    && (info.frame_index == null || (Number.isSafeInteger(info.frame_index) && info.frame_index >= 0))
    && Number.isSafeInteger(info.captured_at_unix_ms) && info.captured_at_unix_ms > 0
    && Number.isSafeInteger(info.width) && info.width > 0
    && Number.isSafeInteger(info.height) && info.height > 0
    && ['mono8', 'rgb8', 'bgr8'].includes(info.pixel_format)
}

// Pull newest processed output frames from the active LiveDetectionWorker.
export function openDetectionStream(deviceId, draw, onClose, { runId = null } = {}) {
  if (!isDeviceId(deviceId)) throw new SyntaxError('Invalid camera ID')
  const url = new URL('/ws/detection/stream', location.href)
  url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
  url.searchParams.set('device_id', deviceId)
  if (runId) url.searchParams.set('run_id', runId)

  const socket = new WebSocket(url)
  socket.binaryType = 'arraybuffer'
  let info = null
  let epoch
  let animationId
  let failureReason = null

  function requestNext() {
    if (socket.readyState === WebSocket.OPEN) socket.send('next')
  }

  socket.onopen = requestNext
  socket.onmessage = ({ data }) => {
    try {
      if (typeof data === 'string' && !info) {
        const header = JSON.parse(data)
        if (header?.type === 'waiting') return requestNext()
        if (!isDetectionFrame(header, deviceId, runId) || (epoch && header.stream_epoch !== epoch)) {
          throw new SyntaxError('Invalid detection frame header')
        }
        if (header.elapsed_ms != null && (!Number.isFinite(header.elapsed_ms) || header.elapsed_ms < 0)) {
          header.elapsed_ms = null
        }
        epoch = header.stream_epoch
        info = header
        return
      }
      if (!info || !(data instanceof ArrayBuffer)
        || data.byteLength !== info.width * info.height * (info.pixel_format === 'mono8' ? 1 : 3)) {
        throw new SyntaxError('Invalid detection frame pixels')
      }
    } catch (error) {
      failureReason = 'protocol'
      console.log('[Detection] Invalid preview data', error)
      return socket.close(4000, 'Invalid preview')
    }
    try {
      draw(info, new Uint8Array(data))
    } catch (error) {
      failureReason = 'renderer'
      console.log('[Detection] Preview renderer failed', error)
      return socket.close(4001, 'Renderer failed')
    }
    info = null
    // Keep at most one pull request in flight per painted animation frame.
    animationId = requestAnimationFrame(requestNext)
  }
  socket.onclose = event => {
    cancelAnimationFrame(animationId)
    if (!event.wasClean || event.code !== 1000) console.log('[Detection] Preview closed', event.code)
    onClose?.(event, failureReason)
  }
  return () => {
    cancelAnimationFrame(animationId)
    socket.onopen = socket.onmessage = socket.onclose = null
    socket.close()
  }
}
