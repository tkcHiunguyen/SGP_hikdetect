import assert from 'node:assert/strict'
import { test } from 'node:test'
import { effectScope, nextTick, reactive, ref, shallowRef } from 'vue'
import { openCameraStream } from '../src/services/camera/cameraStreamSocket.js'
import { useCameraPreview } from '../src/features/stream/live_stream/useCameraPreview.js'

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

test('preview retries remote closure with backoff and cancels retries when hidden or invalid', async t => {
  const sockets = []
  const readyState = WebSocket.OPEN
  t.mock.method(globalThis, 'WebSocket', function () {
    const socket = { readyState, send: t.mock.fn(), close: t.mock.fn() }
    sockets.push(socket)
    return socket
  })
  globalThis.location = new URL('http://localhost/')
  globalThis.requestAnimationFrame = t.mock.fn()
  globalThis.cancelAnimationFrame = t.mock.fn()
  t.mock.method(console, 'log', () => {})
  t.mock.timers.enable({ apis: ['setTimeout'] })

  const cameras = reactive({ streaming: true, connectedDeviceId: 'cam' })
  const hidden = ref(false)
  const viewport = shallowRef(null)
  const scope = effectScope()
  t.after(() => {
    scope.stop()
    delete globalThis.location
    delete globalThis.requestAnimationFrame
    delete globalThis.cancelAnimationFrame
  })
  const { hasFrame } = scope.run(() => useCameraPreview(cameras, hidden, viewport, t.mock.fn()))
  const renderFrame = t.mock.fn()
  const canvas = {
    width: 2, height: 1,
    getContext: t.mock.fn(type => type === 'webgl2' ? null : {
      createImageData: () => ({ data: new Uint8ClampedArray(8) }), putImageData: renderFrame,
    }),
  }
  viewport.value = { surface: canvas }
  await nextTick()
  const frame = {
    type: 'frame', device_id: 'cam', stream_epoch: 123, captured_at_unix_ms: 1700000000000,
    width: 2, height: 1, pixel_format: 'mono8',
  }
  function draw(socket) {
    socket.onmessage({ data: JSON.stringify(frame) })
    socket.onmessage({ data: new Uint8Array([1, 2]).buffer })
  }
  function disconnect(socket, code = 1006) {
    socket.onclose({ wasClean: code === 1000, code })
    assert.equal(hasFrame.value, false)
  }

  draw(sockets[0])
  assert.equal(hasFrame.value, true)
  disconnect(sockets[0])
  t.mock.timers.tick(249)
  assert.equal(sockets.length, 1)
  t.mock.timers.tick(1)
  disconnect(sockets[1])
  t.mock.timers.tick(499)
  assert.equal(sockets.length, 2)
  t.mock.timers.tick(1)
  draw(sockets[2])
  assert.equal(hasFrame.value, true)
  assert.equal(canvas.getContext.mock.callCount(), 2)
  disconnect(sockets[2], 1000)
  t.mock.timers.tick(250)
  assert.equal(sockets.length, 4)
  disconnect(sockets[3])
  hidden.value = true
  await nextTick()
  t.mock.timers.tick(10000)
  assert.equal(sockets.length, 4)

  hidden.value = false
  await nextTick()
  sockets[4].onmessage({ data: 'invalid header' })
  assert.deepEqual(sockets[4].close.mock.calls[0].arguments, [4000, 'Invalid preview'])
  disconnect(sockets[4])
  t.mock.timers.tick(10000)
  assert.equal(sockets.length, 5)

  hidden.value = true
  await nextTick()
  hidden.value = false
  await nextTick()
  renderFrame.mock.mockImplementation(() => { throw new Error('Renderer unavailable') })
  draw(sockets[5])
  assert.deepEqual(sockets[5].close.mock.calls[0].arguments, [4001, 'Renderer failed'])
  disconnect(sockets[5])
  t.mock.timers.tick(10000)
  assert.equal(sockets.length, 6)

  hidden.value = true
  await nextTick()
  hidden.value = false
  await nextTick()
  renderFrame.mock.mockImplementation(() => {})
  for (const delay of [250, 500, 1000, 2000, 5000]) {
    const socket = sockets.at(-1)
    disconnect(socket)
    t.mock.timers.tick(delay)
    assert.notEqual(sockets.at(-1), socket)
  }
  disconnect(sockets.at(-1))
  t.mock.timers.tick(10000)
  assert.equal(sockets.length, 12)
})
