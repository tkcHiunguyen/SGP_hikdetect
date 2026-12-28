import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { test } from 'node:test'
import { createPinia, disposePinia, setActivePinia, storeToRefs } from 'pinia'
import { effectScope } from 'vue'
import { useCameraStore } from '../src/stores/cameraStore.js'
import { listenForCameraEvents } from '../src/services/camera/cameraSocket.js'
import { useDeviceScan } from '../src/features/stream/device_management/useDeviceScan.js'
import { useDeviceConnection } from '../src/features/stream/device_management/useDeviceConnection.js'
import { useDetectStore } from '../src/stores/detectStore.js'
import { useReportStore } from '../src/stores/reportStore.js'
import { useSettingsStore } from '../src/stores/settingsStore.js'
import { useStreamStore } from '../src/stores/streamStore.js'

function openDeviceList(t) {
  const pinia = setActivePinia(createPinia())
  const socket = new EventEmitter()
  const store = useCameraStore()
  const stopListening = listenForCameraEvents(
    socket,
    store.applyDevices,
    store.applyConnectionStatus,
    store.clearConnectionStatus,
    store.applyAutoExposureStatus,
  )
  const scope = effectScope()
  const scan = scope.run(() => useDeviceScan(store))
  t.after(() => {
    scope.stop()
    stopListening()
    disposePinia(pinia)
  })
  return { pinia, socket, store, scope, stopListening, ...storeToRefs(store), ...scan }
}

test('feature stores share state within one app and start fresh in a new app', t => {
  const pinia = createPinia()
  const fresh = createPinia()
  t.after(() => { disposePinia(pinia); disposePinia(fresh) })
  for (const [useStore, field, initial, value] of [
    [useStreamStore, 'sourcesWidth', 270, 320],
    [useStreamStore, 'controlWidth', 270, 340],
    [useDetectStore, 'selectedStepId', null, 'spot'],
    [useReportStore, 'selectedReportId', null, 12],
    [useSettingsStore, 'selectedSection', null, 'display'],
  ]) {
    assert.equal(useStore(pinia)[field], initial)
    useStore(pinia)[field] = value
    assert.equal(useStore(pinia)[field], value)
    assert.equal(useStore(fresh)[field], initial)
  }
})

test('selection follows a unique MAC across IP changes, never a reused IP or an ambiguous serial', t => {
  const { store, socket } = openDeviceList(t)
  const camera = { model: 'A', serial: 'S1', transport: 'GigE', mac_address: '00:AB:00:00:00:01', ip: '192.0.2.1' }
  const other = { ...camera, mac_address: '00:AB:00:00:00:02' }
  socket.emit('camera-devices', [camera])
  store.selectDevice(0)
  const moved = { ...camera, ip: '192.0.2.2', mac_address: camera.mac_address.toLowerCase() }
  store.applyDevices([other, moved], 'http')
  assert.equal(store.selectedDevice.ip, moved.ip)
  socket.emit('camera-devices', [other])
  assert.equal(store.selectedDevice, null)

  const legacy = { model: 'A', serial: 'S1', transport: 'GigE', ip: '192.0.2.1' }
  const changedIp = { ...legacy, ip: '192.0.2.2' }
  socket.emit('camera-devices', [legacy])
  store.selectDevice(0)
  socket.emit('camera-devices', [changedIp])
  assert.equal(store.selectedDevice.ip, changedIp.ip)
  assert.equal(store.selectedDevice.device_id, null)
  socket.emit('camera-devices', [legacy, changedIp])
  assert.equal(store.selectedDeviceIndex, -1)

  const usb = { model: 'USB-A', serial: 'S1', transport: 'USB3', ip: null }
  const duplicate = { ...usb, model: 'USB-B' }
  for (const [before, after] of [
    [[usb], [usb, duplicate]],
    [[usb, duplicate], [usb, duplicate]],
    [[usb, duplicate], [usb]],
    [[{ ...usb, serial: '' }], [{ ...usb, serial: '' }]],
  ]) {
    store.applyDevices(before, 'http')
    store.selectDevice(before.length - 1)
    assert.equal(store.selectedDevice.model, before.at(-1).model)
    socket.emit('camera-devices', after)
    assert.equal(store.selectedDeviceIndex, -1)
    assert.equal(store.selectedDevice, null)
  }
})

test('HTTP and socket use the backend device_id and never infer an explicit null ID', async t => {
  const { store, socket } = openDeviceList(t)
  const camera = { device_id: 'USB3:guid:A', model: 'Test', serial: 'S1', transport: 'USB3', ip: null }
  const other = { ...camera, device_id: 'USB3:guid:B' }
  t.mock.method(globalThis, 'fetch', () => Response.json([camera, other]))
  await store.requestDeviceScan()
  store.selectDevice(0)
  socket.emit('camera-devices', [other, camera])
  assert.equal(store.selectedDeviceIndex, 1)
  assert.equal(store.selectedDevice.device_id, camera.device_id)
  socket.emit('camera-devices', [camera, camera])
  assert.equal(store.selectedDevice, null)
  const unknown = { ...camera, device_id: null }
  socket.emit('camera-devices', [unknown])
  store.selectDevice(0)
  socket.emit('camera-devices', [unknown])
  assert.equal(store.selectedDevice, null)
  const log = t.mock.method(console, 'log', () => {})
  const previous = store.devices
  for (const device_id of [0, '', '   ', 'x'.repeat(129)]) {
    socket.emit('camera-devices', [{ ...camera, device_id }])
    assert.equal(store.devices, previous)
  }
  assert.equal(log.mock.callCount(), 4)
  socket.emit('camera-devices', [{ ...camera, device_id: 'x'.repeat(128) }])
  assert.equal(store.devices[0].device_id, 'x'.repeat(128))
})

test('Auto Exposure changes from another tab update only the active camera session', t => {
  const { store, socket } = openDeviceList(t)
  const session = { device_id: 'GigE:mac:AA', connection_id: 'a'.repeat(32), connected: true, streaming: true }
  store.applyConnectionStatus(session)
  socket.emit('camera-auto-exposure', {
    device_id: session.device_id, connection_id: session.connection_id,
    enabled: true, target_gray: 128, mean_gray: 110.5, exposure_us: 250, status: 'adjusting',
  })
  assert.deepEqual(store.appAutoExposure, {
    enabled: true, targetGray: 128, meanGray: 110.5, exposureUs: 250, status: 'adjusting',
  })
  socket.emit('camera-auto-exposure', {
    device_id: session.device_id, connection_id: 'b'.repeat(32),
    enabled: false, target_gray: 10, mean_gray: null, exposure_us: null, status: 'off',
  })
  assert.equal(store.appAutoExposure.enabled, true)
})

const gige = {
  device_id: 'GigE:mac:02:AB:CD:EF:00:01', model: 'Test', serial: 'S1',
  ip: '192.0.2.1', transport: 'GigE', device_user: null,
  mac_address: '02:AB:CD:EF:00:01', subnet_mask: '255.255.255.0', gateway: null,
  manufacturer: 'Hikrobot', version: '1.0', occupy_user: null,
}
const usb = { ...gige, device_id: 'USB3:guid:B', serial: 'S2', transport: 'USB3', ip: null,
  mac_address: null, subnet_mask: null }
const connected = {
  connected: true, streaming: false, device_id: gige.device_id, connection_id: 'a'.repeat(32), message: 'Camera connected',
}
const disconnected = { connected: false, streaming: false, device_id: null, connection_id: null }

test('connect posts only the clicked summary once and preserves independent selection', async t => {
  const { store, socket, pinia, scope } = openDeviceList(t)
  const { handleConnection, connectionLabel, connectionNotice } = scope.run(() => useDeviceConnection(store))
  const pending = Promise.withResolvers()
  const fetch = t.mock.method(globalThis, 'fetch', () => pending.promise)
  const log = t.mock.method(console, 'log', () => {})
  socket.emit('camera-devices', [usb, gige])
  store.selectDevice(0)
  const request = handleConnection(store.devices[1])
  assert.equal(connectionNotice.value, 'Connecting to Test')
  assert.equal(store.connectionState, 'connecting')
  assert.equal(store.connectingDeviceId, gige.device_id)
  assert.match(connectionLabel(store.devices[1]), /^Connecting/)
  await handleConnection(store.devices[0])
  assert.equal(fetch.mock.callCount(), 1)
  const [url, options] = fetch.mock.calls[0].arguments
  assert.equal(url, '/api/camera/connect-device')
  assert.equal(options.method, 'POST')
  assert.equal(options.headers['content-type'], 'application/json')
  assert.deepEqual(JSON.parse(options.body), gige)
  socket.emit('camera-devices', [gige, usb])
  pending.resolve(Response.json(connected))
  assert.deepEqual(await request, connected)
  assert.equal(store.connectingDeviceId, null)
  assert.equal(useCameraStore(pinia).connectedDeviceId, gige.device_id)
  assert.equal(store.connectionId, connected.connection_id)
  assert.equal(store.connectionState, 'connected')
  assert.equal(store.selectedDevice.device_id, usb.device_id)
  assert.match(connectionLabel(store.devices[0]), /^Disconnect /)
  assert.deepEqual(log.mock.calls[0].arguments[1], connected)
  assert.equal(connectionNotice.value, 'Connecting to Test')
  await handleConnection(store.devices[1])
  assert.equal(fetch.mock.callCount(), 1)
  scope.stop()
  assert.equal(connectionNotice.value, '')
})

test('disconnect posts only its ID, blocks repeat clicks for 1 s and keeps the list and selection', async t => {
  const { store, socket, scope } = openDeviceList(t)
  const { handleConnection, connectionLabel, connectionNotice } = scope.run(() => useDeviceConnection(store))
  t.mock.timers.enable({ apis: ['setTimeout'] })
  t.mock.method(performance, 'now', () => 0)
  const pending = Promise.withResolvers()
  const fetch = t.mock.method(globalThis, 'fetch', () => pending.promise)
  t.mock.method(console, 'log', () => {})
  socket.emit('camera-devices', [usb, gige])
  socket.emit('camera-connection', connected)
  store.selectDevice(0)
  const rows = store.devices
  await store.requestDeviceDisconnection(rows[0])
  await store.requestDeviceDisconnection({ ...gige, selectionKey: null })
  const request = handleConnection(rows[1])
  assert.equal(store.connectionState, 'disconnecting')
  assert.equal(store.connectedDeviceId, gige.device_id)
  assert.match(connectionLabel(rows[1]), /^Disconnecting from /)
  assert.equal(connectionNotice.value, 'Disconnecting from Test')
  await handleConnection(rows[1])
  await store.requestDeviceConnection(rows[0])
  assert.equal(fetch.mock.callCount(), 1)
  const [url, options] = fetch.mock.calls[0].arguments
  assert.equal(url, '/api/camera/disconnect-device')
  assert.equal(options.method, 'POST')
  assert.deepEqual(JSON.parse(options.body), { device_id: gige.device_id })
  pending.resolve(Response.json(disconnected))
  assert.deepEqual(await request, disconnected)
  assert.equal(store.connectionState, 'disconnected')
  assert.equal(store.connectionBusy, false)
  assert.match(connectionLabel(rows[1]), /^Connect /)
  assert.equal(store.devices, rows)
  assert.equal(store.selectedDevice, rows[0])
  t.mock.timers.tick(999)
  assert.equal(connectionNotice.value, 'Disconnecting from Test')
  await handleConnection(rows[1])
  assert.equal(fetch.mock.callCount(), 1)
  t.mock.timers.tick(1)
  assert.equal(connectionNotice.value, '')
})

test('failed disconnects keep the active camera and late replies respect newer Socket.IO state', async t => {
  const { store, socket } = openDeviceList(t)
  socket.emit('camera-connection', connected)
  const fetch = t.mock.method(globalThis, 'fetch', () => Response.json({ detail: 'Conflict' }, { status: 409 }))
  const log = t.mock.method(console, 'log', () => {})
  assert.equal(await store.requestDeviceDisconnection(gige), null)
  assert.equal(store.connectedDeviceId, gige.device_id)
  fetch.mock.mockImplementation(() => Response.json({ ...disconnected, device_id: gige.device_id }))
  assert.equal(await store.requestDeviceDisconnection(gige), null)
  assert.equal(log.mock.calls.at(-1).arguments[1], 'Invalid disconnection data')
  assert.equal(store.connectionState, 'connected')
  const pending = Promise.withResolvers()
  fetch.mock.mockImplementation(() => pending.promise)
  const request = store.requestDeviceDisconnection(gige)
  socket.emit('camera-connection', disconnected)
  socket.emit('camera-connection', { ...connected, device_id: usb.device_id })
  pending.resolve(Response.json(disconnected))
  await request
  assert.equal(store.connectedDeviceId, usb.device_id)
  assert.equal(store.connectionBusy, false)
})

test('reboot posts the confirmed session, blocks repeat actions and clears the connection', async t => {
  const { store, socket } = openDeviceList(t)
  const pending = Promise.withResolvers()
  const fetch = t.mock.method(globalThis, 'fetch', () => pending.promise)
  await store.requestDeviceReboot(gige.device_id, connected.connection_id)
  socket.emit('camera-devices', [usb, gige])
  store.selectDevice(0)
  socket.emit('camera-connection', { ...connected, streaming: true })
  await store.requestDeviceReboot(usb.device_id, connected.connection_id)
  await store.requestDeviceReboot(gige.device_id)
  assert.equal(fetch.mock.callCount(), 0)
  const request = store.requestDeviceReboot(gige.device_id, connected.connection_id)
  assert.equal(store.connectionState, 'rebooting')
  assert.equal(store.rebootingDeviceId, gige.device_id)
  await store.requestDeviceReboot(gige.device_id, connected.connection_id)
  await store.requestDeviceDisconnection(gige)
  await store.requestStreamToggle()
  assert.equal(fetch.mock.callCount(), 1)
  const [path, options] = fetch.mock.calls[0].arguments
  assert.equal(path, '/api/camera/reboot-device')
  assert.equal(options.method, 'POST')
  assert.deepEqual(JSON.parse(options.body), { device_id: gige.device_id, connection_id: connected.connection_id })

  pending.resolve(Response.json(disconnected))
  assert.deepEqual(await request, disconnected)
  assert.equal(store.connectionState, 'disconnected')
  assert.equal(store.connectionId, null)
  assert.equal(store.streaming, false)
  assert.equal(store.selectedDevice.device_id, usb.device_id)
  assert.equal(store.rebootingDeviceId, null)
  assert.equal(store.connectionBusy, false)
})

test('reboot rejects invalid status and an old confirmation after the same camera reconnects', async t => {
  const { store, socket } = openDeviceList(t)
  socket.emit('camera-connection', connected)
  t.mock.method(console, 'log', () => {})
  const fetch = t.mock.method(globalThis, 'fetch', () => Response.json(connected))
  assert.equal(await store.requestDeviceReboot(gige.device_id, connected.connection_id), null)
  assert.equal(store.connectionState, 'connected')
  const pending = Promise.withResolvers()
  fetch.mock.mockImplementation(() => pending.promise)
  const request = store.requestDeviceReboot(gige.device_id, connected.connection_id)
  const next = { ...connected, connection_id: 'b'.repeat(32) }
  socket.emit('camera-connection', next)
  pending.resolve(Response.json(disconnected))
  await request
  assert.equal(store.connectedDeviceId, gige.device_id)
  assert.equal(store.connectionId, next.connection_id)
  assert.equal(store.connectionBusy, false)
  await store.requestDeviceReboot(gige.device_id, connected.connection_id)
  assert.equal(fetch.mock.callCount(), 2)
})

test('reboot distinguishes an unconfirmed command from accepted reset with cleanup failure', async t => {
  const { store, socket } = openDeviceList(t)
  t.mock.method(console, 'log', () => {})
  const pending = Promise.withResolvers()
  const fetch = t.mock.method(globalThis, 'fetch', () => pending.promise)
  socket.emit('camera-connection', connected)
  const request = store.requestDeviceReboot(gige.device_id, connected.connection_id)
  socket.emit('camera-connection', disconnected)
  pending.resolve(Response.json({ error: { code: 'HTTP_503' } }, { status: 503 }))
  assert.equal(await request, null)
  assert.equal(store.connectionId, null)

  socket.emit('camera-connection', connected)
  fetch.mock.mockImplementation(() => Response.json({
    ...disconnected, error: { code: 'REBOOT_CLEANUP_FAILED' },
  }, { status: 503 }))
  const result = await store.requestDeviceReboot(gige.device_id, connected.connection_id)
  assert.equal(result.cleanupFailed, true)
  assert.equal(store.connectionState, 'disconnected')
  assert.equal(fetch.mock.callCount(), 2)
})

test('camera-connection status highlights the connected card and survives list reorder', t => {
  const { store, socket } = openDeviceList(t)
  socket.emit('camera-connection', connected)
  socket.emit('camera-devices', [usb, gige])
  store.selectDevice(0)
  assert.equal(store.connectedDeviceId, gige.device_id)
  assert.equal(store.selectedDevice.device_id, usb.device_id)
  socket.emit('camera-devices', [gige, usb])
  assert.equal(store.connectedDeviceId, gige.device_id)
  assert.equal(store.selectedDevice.device_id, usb.device_id)
  socket.emit('camera-connection', disconnected)
  assert.equal(store.connectedDeviceId, null)
  assert.equal(store.selectedDevice.device_id, usb.device_id)
})

test('a connected camera missing from a scan remains available for disconnect', async t => {
  const { store, socket } = openDeviceList(t)
  socket.emit('camera-devices', [gige, usb])
  socket.emit('camera-connection', connected)
  store.selectDevice(0)
  socket.emit('camera-devices', [usb])
  assert.deepEqual(store.devices.map(device => device.device_id), [usb.device_id])
  assert.deepEqual(store.displayDevices.map(device => device.device_id), [usb.device_id, gige.device_id])
  assert.deepEqual(store.displayDevices.map(device => device.rowIndex), [0, 1])
  assert.equal(store.displayDevices.at(-1).connectionOnly, true)
  assert.equal(store.displayDevices.at(-1).selectionKey, gige.device_id)
  assert.equal(store.selectedDeviceIndex, 1)
  assert.equal(store.selectedDevice.device_id, gige.device_id)

  const fetch = t.mock.method(globalThis, 'fetch', () => Response.json(disconnected))
  await store.requestDeviceConnection(store.displayDevices.at(-1))
  assert.equal(fetch.mock.callCount(), 0)
  await store.requestDeviceDisconnection(store.displayDevices.at(-1))
  assert.equal(fetch.mock.calls[0].arguments[0], '/api/camera/disconnect-device')
  assert.deepEqual(JSON.parse(fetch.mock.calls[0].arguments[1].body), { device_id: gige.device_id })
  assert.deepEqual(store.displayDevices.map(device => device.device_id), [usb.device_id])
  assert.equal(store.selectedDeviceIndex, -1)
})

test('an empty scan keeps the connected camera until disconnect is confirmed', t => {
  const { store, socket } = openDeviceList(t)
  socket.emit('camera-devices', [gige])
  socket.emit('camera-connection', connected)
  store.selectDevice(0)

  socket.emit('camera-devices', [])

  assert.deepEqual(store.devices, [])
  assert.deepEqual(store.displayDevices.map(device => device.device_id), [gige.device_id])
  assert.equal(store.displayDevices[0].connectionOnly, true)
  assert.equal(store.selectedDevice.device_id, gige.device_id)

  socket.emit('camera-connection', disconnected)
  assert.deepEqual(store.displayDevices, [])
  assert.equal(store.selectedDeviceIndex, -1)
})

test('a duplicate ID cannot replace the last connected snapshot or authorize a new connection', async t => {
  const { store, socket } = openDeviceList(t)
  const fetch = t.mock.method(globalThis, 'fetch', () => Response.json(connected))
  socket.emit('camera-devices', [gige])
  socket.emit('camera-connection', connected)
  store.selectDevice(0)
  socket.emit('camera-devices', [{ ...gige, model: 'Duplicate' }, gige])
  assert.deepEqual(store.devices.map(row => row.selectionKey), [null, null])
  assert.equal(store.selectedDeviceIndex, 2)
  assert.equal(store.selectedDevice.model, gige.model)
  assert.equal(store.selectedDevice.connectionOnly, true)
  await store.requestDeviceConnection(gige)
  assert.equal(fetch.mock.callCount(), 0)
  socket.emit('camera-devices', [gige])
  assert.equal(store.displayDevices.length, 1)
  assert.equal(store.selectedDeviceIndex, 0)
  socket.emit('camera-devices', [])
  socket.emit('disconnect')
  assert.equal(store.displayDevices.length, 0)
  assert.equal(store.selectedDeviceIndex, -1)
})

test('invalid connection events are ignored and a newer socket status wins over a late POST', async t => {
  const { store, socket } = openDeviceList(t)
  const log = t.mock.method(console, 'log', () => {})
  socket.emit('camera-devices', [gige])
  socket.emit('camera-connection', connected)
  const invalid = [
    { ...connected, device_id: '' },
    { ...connected, connection_id: undefined },
    { ...connected, connection_id: 'x'.repeat(32) },
    { ...disconnected, connection_id: connected.connection_id },
    { ...connected, device_id: 'x'.repeat(129) },
    { ...connected, streaming: 'true', device_id: usb.device_id },
    { ...disconnected, device_id: undefined },
    { ...disconnected, streaming: true },
    { ...disconnected, device_id: gige.device_id },
  ]
  for (const status of invalid) {
    socket.emit('camera-connection', status)
    assert.equal(store.connectedDeviceId, gige.device_id)
  }
  assert.equal(log.mock.callCount(), invalid.length)
  socket.emit('camera-connection', disconnected)
  assert.equal(store.connectedDeviceId, null)

  const pending = Promise.withResolvers()
  t.mock.method(globalThis, 'fetch', () => pending.promise)
  const request = store.requestDeviceConnection(gige)
  socket.emit('camera-connection', { ...connected, device_id: usb.device_id, connection_id: 'b'.repeat(32) })
  pending.resolve(Response.json(connected))
  assert.deepEqual(await request, connected)
  assert.equal(store.connectedDeviceId, usb.device_id)
})

test('stream commands use the connected ID, serialize clicks and defer to newer socket updates', async t => {
  const { store, socket } = openDeviceList(t)
  const pending = Promise.withResolvers()
  const fetch = t.mock.method(globalThis, 'fetch', () => pending.promise)
  await store.requestStreamToggle()
  assert.equal(fetch.mock.callCount(), 0)
  socket.emit('camera-devices', [usb, gige])
  store.selectDevice(0)
  socket.emit('camera-connection', connected)
  const request = store.requestStreamToggle()
  assert.equal(store.streamAction, 'starting')
  await store.requestStreamToggle()
  assert.equal(fetch.mock.callCount(), 1)
  const [path, options] = fetch.mock.calls[0].arguments
  assert.equal(path, '/api/camera/start-stream')
  assert.equal(options.method, 'POST')
  assert.deepEqual(JSON.parse(options.body), { device_id: gige.device_id })
  assert.equal(store.streaming, false)
  const running = { ...connected, streaming: true }
  socket.emit('camera-connection', running)
  assert.equal(store.streaming, true)
  socket.emit('camera-connection', disconnected)
  pending.resolve(Response.json(running))
  await request
  assert.equal(store.streaming, false)
  assert.equal(store.connectionBusy, false)
  assert.equal(store.streamAction, null)
  socket.emit('camera-connection', running)
  fetch.mock.mockImplementation(() => Response.json(connected))
  const stopRequest = store.requestStreamToggle()
  assert.equal(store.streamAction, 'stopping')
  await stopRequest
  assert.equal(store.streamAction, null)
  assert.equal(fetch.mock.calls[1].arguments[0], '/api/camera/stop-stream')
  assert.equal(store.streaming, false)
  assert.equal(store.connectedDeviceId, gige.device_id)
})

test('errors on a different device keep the connection, a confirmed failure clears it', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', () => Response.json(connected))
  const log = t.mock.method(console, 'log', () => {})
  const { store } = openDeviceList(t)
  await store.requestDeviceConnection(gige)
  for (const status of [404, 409, 422, 503]) {
    fetch.mock.mockImplementation(() => Response.json({ connected: false, device_id: usb.device_id }, { status }))
    assert.equal(await store.requestDeviceConnection(usb), null)
    assert.equal(store.connectedDeviceId, gige.device_id)
    assert.equal(store.connectingDeviceId, null)
    assert.equal(log.mock.calls.at(-1).arguments[1], `HTTP ${status}`)
  }
  fetch.mock.mockImplementation(() => Response.json({ ...connected, connected: false, streaming: true }, { status: 503 }))
  await store.requestDeviceConnection(gige)
  assert.equal(store.connectedDeviceId, gige.device_id)
  fetch.mock.mockImplementation(() => Response.json({ ...connected, connected: false }, { status: 503 }))
  await store.requestDeviceConnection(gige)
  assert.equal(store.connectionState, 'disconnected')
  assert.equal(store.connectedDeviceId, null)
})

test('missing or ambiguous IDs, malformed payloads and mismatched responses are never connected', async t => {
  const { store } = openDeviceList(t)
  const fetch = t.mock.method(globalThis, 'fetch', () => Response.json(connected))
  const log = t.mock.method(console, 'log', () => {})
  store.applyDevices([gige, gige, { ...usb, device_id: null }, { ...usb, version: undefined }], 'http')
  for (const row of store.devices) await store.requestDeviceConnection(row)
  assert.equal(fetch.mock.callCount(), 0)
  assert.equal(await store.requestDeviceConnection(usb), null)
  assert.equal(log.mock.calls.at(-1).arguments[1], 'Invalid connection data')
  fetch.mock.mockImplementation(() => Promise.reject(new DOMException('Timed out', 'TimeoutError')))
  await store.requestDeviceConnection(usb)
  assert.equal(store.connectionState, 'disconnected')
  assert.equal(store.connectingDeviceId, null)
  assert.equal(store.connectedDeviceId, null)
})

test('socket disconnect preserves the selected camera and reconnect accepts the next valid list', t => {
  const { socket, store } = openDeviceList(t)
  const camera = { model: 'Test', serial: 'S1', transport: 'USB3', ip: null }
  socket.emit('camera-devices', [camera])
  store.selectDevice(0)
  const lastScan = store.lastUpdatedAtUnixMs
  socket.emit('disconnect')
  socket.emit('connect_error', new Error('Offline'))
  assert.equal(store.scanning, false)
  assert.equal(store.selectedDevice.serial, 'S1')
  assert.equal(store.lastUpdatedAtUnixMs, lastScan)
  socket.emit('connect')
  socket.emit('camera-devices', [{ serial: 1 }])
  assert.equal(store.selectedDevice.serial, 'S1')
  socket.emit('camera-devices', [{ ...camera, model: 'Updated' }])
  assert.equal(store.selectedDevice.model, 'Updated')
})

test('retry counts from scan start and a slow request never overlaps another scan', async t => {
  let now = 0
  t.mock.method(performance, 'now', () => now)
  const fetch = t.mock.method(globalThis, 'fetch', () => Response.json([]))
  const { store, handleRefresh, retrySeconds, retryId, scanning, handleDismissRetry } = openDeviceList(t)

  await handleRefresh()
  assert.equal(retrySeconds.value, 0)
  now = 2200
  assert.deepEqual(await store.requestDeviceScan(), { retryAtMs: 5000 })
  await handleRefresh()
  assert.equal(retrySeconds.value, 3)
  const firstNotice = retryId.value
  await handleRefresh()
  assert.notEqual(retryId.value, firstNotice)
  assert.equal(retrySeconds.value, 3)
  handleDismissRetry()
  assert.equal(retrySeconds.value, 0)
  now = 4999
  await handleRefresh()
  assert.equal(retrySeconds.value, 1)
  assert.equal(fetch.mock.callCount(), 1)

  now = 5000
  const pending = handleRefresh()
  assert.equal(retrySeconds.value, 0)
  assert.equal(scanning.value, true)
  now = 11000
  await handleRefresh()
  assert.equal(retrySeconds.value, 0)
  await pending
  assert.equal(fetch.mock.callCount(), 2)
  await handleRefresh()
  assert.equal(fetch.mock.callCount(), 3)
})

test('scan errors only log and keep the last selection, a successful empty list clears it', async t => {
  let now = 0
  t.mock.method(performance, 'now', () => now)
  t.mock.method(Date, 'now', () => 1700000000000 + now)
  const fetch = t.mock.method(globalThis, 'fetch')
  const log = t.mock.method(console, 'log', () => {})
  const { store, handleRefresh, devices, selectedDeviceIndex, selectedDevice, hasScanned, scanning } = openDeviceList(t)
  assert.equal(hasScanned.value, false)
  assert.equal(store.lastUpdatedAtUnixMs, null)
  assert.equal(store.lastUpdateSource, null)
  async function scan(result) {
    now += 5000
    fetch.mock.mockImplementation(() => result instanceof Error ? Promise.reject(result) : result)
    await handleRefresh()
    assert.equal(scanning.value, false)
  }

  await scan(new TypeError('Failed to fetch'))
  assert.equal(hasScanned.value, false)
  assert.equal(devices.value.length, 0)
  assert.equal(log.mock.callCount(), 1)
  assert.equal(log.mock.calls[0].arguments[1], 'Cannot reach backend')
  const camera = { model: 'Test', serial: 'S1', transport: 'USB3', ip: null }
  await scan(Response.json([camera]))
  assert.equal(log.mock.callCount(), 1)
  const firstScanAtUnixMs = Date.now()
  assert.equal(store.lastUpdatedAtUnixMs, firstScanAtUnixMs)
  assert.equal(store.lastUpdateSource, 'http')
  store.selectDevice(0)
  for (const index of ['0', -2, 1, 0.5]) {
    store.selectDevice(index)
    assert.equal(selectedDeviceIndex.value, 0)
  }
  for (const [result, message] of [
    [new TypeError('Failed to fetch'), 'Cannot reach backend'],
    [new Response(null, { status: 502 }), 'Cannot reach backend'],
    [new Response(null, { status: 503 }), 'MVS SDK scan failed'],
    [new DOMException('Timeout', 'TimeoutError'), 'Scan timed out (15 s)'],
    [new DOMException('Aborted', 'AbortError'), 'Scan cancelled'],
    [new Response(null, { status: 408 }), 'Scan timed out'],
    [new Response(null, { status: 504 }), 'Scan timed out'],
    [new Response('<html>'), 'Invalid camera data'],
    [Response.json([camera, { serial: 1 }]), 'Invalid camera data'],
    [Response.json([{ ...camera, device_id: 'x'.repeat(129) }]), 'Invalid camera data'],
    [new Response('Internal details', { status: 500 }), 'Scan failed (HTTP 500)'],
    [new Error('Unexpected failure'), 'Camera scan failed'],
  ]) {
    const before = log.mock.callCount()
    await scan(result)
    assert.equal(log.mock.callCount(), before + 1)
    assert.equal(log.mock.calls.at(-1).arguments[1], message)
    assert.equal(selectedDevice.value.serial, 'S1')
    assert.equal(store.lastUpdatedAtUnixMs, firstScanAtUnixMs)
  }
  await scan(Response.json([]))
  assert.equal(hasScanned.value, true)
  assert.equal(store.lastUpdatedAtUnixMs, Date.now())
  assert.equal(selectedDevice.value, null)
  assert.equal(devices.value.length, 0)
  assert.equal(selectedDeviceIndex.value, -1)
})

test('pushed scans preserve selection and take precedence over an outstanding HTTP result', async t => {
  const now = 5000
  t.mock.method(performance, 'now', () => now)
  const request = Promise.withResolvers()
  t.mock.method(globalThis, 'fetch', () => request.promise)
  const { pinia, socket, store, scope, stopListening, handleRefresh, devices, selectedDeviceIndex, retrySeconds } = openDeviceList(t)
  const camera = { model: 'Test', serial: 'S1', transport: 'GigE', ip: '192.0.2.1' }
  const other = { ...camera, serial: 'S2', ip: '192.0.2.2' }
  assert.equal(socket.listenerCount('camera-devices'), 1)
  socket.emit('camera-devices', [camera])
  store.selectDevice(0)
  const pending = handleRefresh()
  assert.equal(devices.value[selectedDeviceIndex.value].ip, camera.ip)
  socket.emit('camera-devices', [other, camera])
  socket.emit('camera-devices', [{ serial: 1 }])
  request.resolve(Response.json([]))
  await pending
  assert.equal(store.lastUpdateSource, 'socket')
  assert.equal(selectedDeviceIndex.value, 1)
  assert.equal(devices.value[selectedDeviceIndex.value].ip, camera.ip)
  await handleRefresh()
  assert.equal(retrySeconds.value, 5)
  scope.stop()
  assert.equal(retrySeconds.value, 0)
  const reopened = useCameraStore(pinia)
  assert.equal(reopened.selectedDevice.ip, camera.ip)
  assert.equal(reopened.scanCooldownUntilMs, now + 5000)
  assert.equal(reopened, store)
  assert.equal(socket.listenerCount('camera-devices'), 1)
  socket.emit('camera-devices', [])
  assert.equal(selectedDeviceIndex.value, -1)
  assert.equal(reopened.selectedDevice, null)
  assert.equal(reopened.hasScanned, true)
  stopListening()
  assert.equal(socket.listenerCount('camera-devices'), 0)
})

test('a late HTTP error only logs and keeps the valid socket update', async t => {
  const { socket, store, handleRefresh } = openDeviceList(t)
  const log = t.mock.method(console, 'log', () => {})
  const clock = t.mock.method(Date, 'now', () => 1700000000000)
  const request = Promise.withResolvers()
  t.mock.method(globalThis, 'fetch', () => request.promise)
  const pending = handleRefresh()
  socket.emit('camera-devices', [{ model: 'Test', serial: 'S1', transport: 'USB3', ip: null }])
  clock.mock.mockImplementation(() => 1700000001000)
  request.reject(new TypeError('Failed to fetch'))
  await pending
  assert.equal(log.mock.callCount(), 1)
  assert.equal(log.mock.calls[0].arguments[1], 'Cannot reach backend')
  assert.equal(store.lastUpdateSource, 'socket')
  assert.equal(store.lastUpdatedAtUnixMs, 1700000000000)
  assert.equal(store.devices[0].serial, 'S1')
  assert.equal(store.scanning, false)
})

test('invalid socket data cannot suppress HTTP results, leaving the page cancels a pending notice', async t => {
  t.mock.method(performance, 'now', () => 100)
  t.mock.method(globalThis, 'fetch', () => Response.json([]))
  const { socket, store, handleRefresh, retrySeconds, scope } = openDeviceList(t)
  const pending = handleRefresh()
  socket.emit('camera-devices', [{ serial: 1 }])
  await pending
  assert.equal(store.lastUpdateSource, 'http')
  assert.equal(store.hasScanned, true)
  const retry = handleRefresh()
  scope.stop()
  await retry
  assert.equal(retrySeconds.value, 0)
})
