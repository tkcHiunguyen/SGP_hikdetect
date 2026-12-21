import assert from 'node:assert/strict'
import { test } from 'node:test'
import { openCameraStream } from '../src/services/camera/cameraStreamSocket.js'

test('preview accepts skipped or missing frame numbers and pulls again only after drawing', t => {
  const socket = { readyState: WebSocket.OPEN, send: t.mock.fn(), close: t.mock.fn() }
  t.mock.method(globalThis, 'WebSocket', function () { return socket })
  globalThis.location = new URL('http://localhost/')
  globalThis.requestAnimationFrame = t.mock.fn()
  globalThis.cancelAnimationFrame = t.mock.fn()
  t.after(() => {
    delete globalThis.location
    delete globalThis.requestAnimationFrame
    delete globalThis.cancelAnimationFrame
  })

  const draw = t.mock.fn()
  const stop = openCameraStream('cam', draw, t.mock.fn())
  const header = {
    type: 'frame', device_id: 'cam', stream_epoch: 123, captured_at_unix_ms: 1700000000000,
    width: 2, height: 1, pixel_format: 'mono8',
  }
  socket.onopen()
  const frameNumbers = [162, 165, undefined, null, 0]
  for (const [i, frameIndex] of frameNumbers.entries()) {
    assert.deepEqual(socket.send.mock.calls[i].arguments, ['next'])
    socket.onmessage({ data: JSON.stringify({ ...header, frame_index: frameIndex }) })
    assert.equal(draw.mock.callCount(), i)
    const pixels = new Uint8Array([i, 7])
    socket.onmessage({ data: pixels.buffer })
    assert.equal(draw.mock.callCount(), i + 1)
    const [info, received] = draw.mock.calls[i].arguments
    assert.equal(info.frame_index, frameIndex)
    assert.deepEqual(received, pixels)
    assert.equal(socket.send.mock.callCount(), i + 1)
    requestAnimationFrame.mock.calls[i].arguments[0]()
  }
  assert.equal(socket.send.mock.callCount(), frameNumbers.length + 1)
  assert.equal(socket.close.mock.callCount(), 0)
  t.mock.method(console, 'log', () => {})
  socket.onmessage({ data: JSON.stringify({ ...header, frame_index: -1 }) })
  assert.deepEqual(socket.close.mock.calls[0].arguments, [4000, 'Invalid preview'])
  stop()
})
