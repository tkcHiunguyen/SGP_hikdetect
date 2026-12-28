import assert from 'node:assert/strict'
import { test } from 'node:test'
import { setImmediate as settle } from 'node:timers/promises'
import { createPinia, disposePinia } from 'pinia'
import { effectScope, nextTick, ref } from 'vue'
import { useNumberStep } from '../src/components/ui/useNumberStep.js'
import { useCameraStore } from '../src/stores/cameraStore.js'
import { useImageQuality } from '../src/features/stream/camera_control/useImageQuality.js'

const session = { connected: true, streaming: false, device_id: 'USB3:A & B', connection_id: 'a'.repeat(32) }
const settings = {
  device_id: session.device_id, connection_id: session.connection_id, auto_exposure: false,
  exposure_us: { value: 200, min: 45, max: 981003, step: null, writable: true },
  gain_db: { value: 0, min: 0, max: 24, step: 0.1, writable: true },
  frame_rate: { value: 30, min: 10, max: 90, step: 10, writable: false },
}

function openControls(t, response = () => Response.json(settings)) {
  const fetch = t.mock.method(globalThis, 'fetch', response)
  const pinia = createPinia()
  const store = useCameraStore(pinia)
  const scope = effectScope()
  const controls = scope.run(() => useImageQuality(store))
  t.after(() => { scope.stop(); disposePinia(pinia) })
  const refresh = changes => {
    fetch.mock.mockImplementationOnce(() => Response.json({ ...settings, ...changes }))
    return store.requestImageQuality()
  }
  return { store, scope, fetch, refresh, ...controls }
}

test('Image Quality loads the connected camera once per session and acquisition change', async t => {
  const { store, fetch, fields, handleValue, canSetValue, refresh } = openControls(t)
  assert.equal(fetch.mock.callCount(), 0)
  store.applyConnectionStatus(session)
  await settle()
  const [url, options] = fetch.mock.calls[0].arguments
  assert.equal(url, '/api/camera/image-quality?device_id=USB3%3AA+%26+B&connection_id=' + session.connection_id)
  assert.equal(options.method ?? 'GET', 'GET')
  assert.equal(options.cache, 'no-store')
  assert.deepEqual(fields.value.map(field => field.value), [200, 0, 30])
  assert.ok(fields.value[0].presets.every(value => canSetValue(fields.value[0], value)))
  handleValue(fields.value[0], 500)
  store.applyDevices([{ device_id: 'other', serial: 'other' }], 'socket')
  store.selectDevice(0)
  store.applyConnectionStatus(session)
  await nextTick()
  assert.equal(fetch.mock.callCount(), 1)
  for (const streaming of [true, false]) {
    store.applyConnectionStatus({ ...session, streaming })
    await settle()
    assert.equal(fields.value[0].value, 500)
    assert.equal(fields.value[0].confirmed, 200)
  }
  assert.equal(fetch.mock.callCount(), 3)
  const max = 23.981199264526367
  await refresh({ gain_db: { ...settings.gain_db, step: null, value: max, max } })
  assert.equal(fields.value[1].value, max)
  assert.equal(fields.value[1].displayMax, 24)
  assert.equal(canSetValue(fields.value[1], 24), true)
  assert.equal(canSetValue(fields.value[1], 12), true)
})

test('App Auto Exposure updates one field, locks manual Exposure and ignores an older status after disabling', async t => {
  const { store, fetch, fields } = openControls(t)
  const off = { enabled: false, target_gray: 110, mean_gray: null, exposure_us: null, status: 'off' }
  const on = { ...off, enabled: true, status: 'waiting' }
  const observed = { ...on, mean_gray: 116, exposure_us: 250, status: 'adjusting' }
  const stopped = { ...settings, app_auto_exposure: off }
  fetch.mock.mockImplementationOnce(() => Response.json(stopped))
  store.applyConnectionStatus({ ...session, streaming: true })
  await settle()
  assert.equal(store.appAutoExposure.targetGray, 110)
  fetch.mock.mockImplementationOnce(() => Response.json({ ...session, ...on }))
  assert.equal(await store.requestAutoExposure({ enabled: true }), true)
  assert.deepEqual(JSON.parse(fetch.mock.calls[1].arguments[1].body), {
    device_id: session.device_id, connection_id: session.connection_id, enabled: true,
  })
  assert.equal(fields.value[0].canEdit, false)
  assert.equal(fields.value[1].canEdit, true)
  await store.requestImageQualityChange('exposureUs', 500)
  assert.equal(fetch.mock.callCount(), 2)

  fetch.mock.mockImplementationOnce(() => Response.json({ ...session, ...on, target_gray: 125 }))
  assert.equal(await store.requestAutoExposure({ targetGray: 125 }), true)
  assert.deepEqual(JSON.parse(fetch.mock.calls[2].arguments[1].body), {
    device_id: session.device_id, connection_id: session.connection_id, target_gray: 125,
  })
  fetch.mock.mockImplementationOnce(() => Response.json({ ...session, ...observed }))
  await store.requestAutoExposureStatus(new AbortController().signal)
  assert.equal(fields.value[0].value, 250)
  const late = Promise.withResolvers()
  fetch.mock.mockImplementationOnce(() => late.promise)
  const read = store.requestAutoExposureStatus(new AbortController().signal)
  const disabled = { ...off, target_gray: 125 }
  const refresh = Promise.withResolvers()
  fetch.mock.mockImplementationOnce(() => Response.json({ ...session, ...disabled }))
  const disable = store.requestAutoExposure({ enabled: false })
  fetch.mock.mockImplementationOnce(() => refresh.promise)
  assert.equal(await disable, true)
  late.resolve(Response.json({ ...session, ...observed }))
  await read
  assert.equal(store.appAutoExposure.enabled, false)
  assert.equal(store.canToggleStream, true)
  refresh.resolve(Response.json({
    ...stopped, exposure_us: { ...settings.exposure_us, value: 250 }, app_auto_exposure: disabled,
  }))
  await settle()
  assert.equal(fields.value[0].canEdit, true)
  assert.equal(fields.value[0].value, 250)
})

test('newer Socket.IO Auto Exposure status wins over a late POST response', async t => {
  const off = { enabled: false, target_gray: 110, mean_gray: null, exposure_us: null, status: 'off' }
  const { store, fetch } = openControls(t, () => Response.json({ ...settings, app_auto_exposure: off }))
  store.applyConnectionStatus(session)
  await settle()
  const oldReply = Promise.withResolvers()
  fetch.mock.mockImplementationOnce(() => oldReply.promise)
  const write = store.requestAutoExposure({ targetGray: 120 })
  store.applyAutoExposureStatus({
    deviceId: session.device_id, connectionId: session.connection_id,
    enabled: false, targetGray: 200, meanGray: null, exposureUs: null, status: 'off',
  })
  oldReply.resolve(Response.json({
    ...session, enabled: false, target_gray: 120, mean_gray: null, exposure_us: null, status: 'off',
  }))
  await write
  assert.equal(store.appAutoExposure.targetGray, 200)
})

test('newer Socket.IO Auto Exposure status wins over a late Image Quality read', async t => {
  const off = { enabled: false, target_gray: 110, mean_gray: null, exposure_us: null, status: 'off' }
  const { store, fetch } = openControls(t, () => Response.json({ ...settings, app_auto_exposure: off }))
  store.applyConnectionStatus(session)
  await settle()
  const oldRead = Promise.withResolvers()
  fetch.mock.mockImplementationOnce(() => oldRead.promise)
  const read = store.requestImageQuality()
  store.applyAutoExposureStatus({
    deviceId: session.device_id, connectionId: session.connection_id,
    enabled: true, targetGray: 180, meanGray: 100, exposureUs: 300, status: 'adjusting',
  })
  oldRead.resolve(Response.json({ ...settings, app_auto_exposure: { ...off, target_gray: 120 } }))
  await read
  assert.equal(store.appAutoExposure.targetGray, 180)
})

test('A pending Auto Exposure write is cancelled on session change and cannot clear the new write', async t => {
  const { store, fetch } = openControls(t)
  const off = { enabled: false, target_gray: 110, mean_gray: null, exposure_us: null, status: 'off' }
  const on = { ...off, enabled: true, status: 'waiting' }
  fetch.mock.mockImplementationOnce(() => Response.json({ ...settings, app_auto_exposure: off }))
  store.applyConnectionStatus(session)
  await settle()
  const oldReply = Promise.withResolvers()
  fetch.mock.mockImplementationOnce(() => oldReply.promise)
  const oldWrite = store.requestAutoExposure({ enabled: true })
  const { signal } = fetch.mock.calls[1].arguments[1]
  assert.equal(store.canToggleStream, false)

  const next = { ...session, connection_id: 'b'.repeat(32), streaming: true }
  fetch.mock.mockImplementationOnce(() => Response.json({ ...settings, ...next, app_auto_exposure: off }))
  store.applyConnectionStatus(next)
  await settle()
  assert.equal(signal.aborted, true)
  assert.equal(store.canToggleStream, true)

  const newReply = Promise.withResolvers()
  fetch.mock.mockImplementationOnce(() => newReply.promise)
  const newWrite = store.requestAutoExposure({ targetGray: 0 })
  oldReply.resolve(Response.json({ ...session, ...on }))
  assert.equal(await oldWrite, undefined)
  assert.equal(store.appAutoExposure.enabled, false)
  assert.equal(store.connectionBusy, true)

  newReply.resolve(Response.json({ ...next, ...off, target_gray: 0 }))
  assert.equal(await newWrite, true)
  assert.equal(store.appAutoExposure.targetGray, 0)
  assert.equal(store.canToggleStream, true)
})

test('Apply waits for pending edits and discards cancelled or stale confirmations', async t => {
  const { store, fields, fetch, canApply, saveTarget, handleStep, handleCommit,
    handleApply, handleDismiss, handleConfirmApply } = openControls(t)
  assert.equal(canApply.value, false)
  store.applyConnectionStatus(session)
  await settle()
  handleStep(fields.value[0], 250)
  handleApply()
  assert.equal(saveTarget.value, null)
  const edit = handleCommit('exposureUs')
  assert.equal(canApply.value, false)
  await edit
  assert.equal(canApply.value, true)
  handleApply()
  assert.equal(saveTarget.value.streaming, false)
  handleDismiss()
  await handleConfirmApply()
  handleApply()
  const stale = saveTarget.value
  store.applyConnectionStatus({ ...session, streaming: true })
  await settle()
  assert.equal(saveTarget.value, null)
  await store.requestUserSetSave(stale)
  handleApply()
  store.clearConnectionStatus()
  await nextTick()
  await handleConfirmApply()
  assert.equal(saveTarget.value, null)
  assert.equal(fetch.mock.calls.filter(c => c.arguments[0].endsWith('user-set-save')).length, 0)
})

test('Apply sends one save for the current stream and reports startup and restart failures separately', async t => {
  const { store, fields, fetch, handleApply, handleConfirmApply, warning } = openControls(t)
  store.applyConnectionStatus({ ...session, streaming: true })
  await settle()
  const reply = Promise.withResolvers()
  fetch.mock.mockImplementationOnce(() => reply.promise)
  handleApply()
  const save = handleConfirmApply()
  await handleConfirmApply()
  await store.requestStreamToggle()
  assert.equal(store.savingUserSet, true)
  assert.ok(fields.value.every(field => !field.canEdit))
  assert.equal(fetch.mock.callCount(), 2)
  const [url, options] = fetch.mock.calls[1].arguments
  assert.equal(url, '/api/camera/user-set-save')
  assert.equal(options.method, 'POST')
  assert.deepEqual(JSON.parse(options.body), {
    device_id: session.device_id, connection_id: session.connection_id, streaming: true,
    expected_image_quality: { exposure_us: 200, gain_db: 0, frame_rate: 30 },
  })
  store.applyConnectionStatus(session)
  reply.resolve(Response.json({ ...session, user_set: 'UserSet1', startup_set: false }))
  await save
  assert.equal(store.streaming, false)
  assert.equal(store.connectionBusy, false)
  assert.match(warning.value, /UserSet1 saved/)
  assert.match(warning.value, /startup/i)
  assert.match(warning.value, /stream/i)
})

test('Apply sends the original readings and refreshes a conflict without retrying the save', async t => {
  const { store, fetch, refresh, handleApply, handleConfirmApply, warning, saveTarget } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  const max = 23.981199264526367
  await refresh({ gain_db: { ...settings.gain_db, step: null, value: max, max }, frame_rate: null })
  handleApply()
  fetch.mock.mockImplementationOnce(() => Response.json({}, { status: 409 }))
  await handleConfirmApply()
  const requests = fetch.mock.calls.slice(2).map(call => call.arguments[1])
  assert.deepEqual(requests.map(r => r.method ?? 'GET'), ['POST', 'GET'])
  assert.deepEqual(JSON.parse(requests[0].body).expected_image_quality,
    { exposure_us: 200, gain_db: max, frame_rate: null })
  assert.match(warning.value, /changed/i)
  assert.equal(saveTarget.value, null)
  assert.equal(store.imageQuality.gainDb.value, 0)
  assert.equal(store.savingUserSet, false)
})

test('Apply keeps idle cameras stopped and never retries an unconfirmed save', async t => {
  t.mock.method(console, 'log', () => {})
  const { store, fetch, handleApply, handleDismiss, handleConfirmApply, warning } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  const saved = { ...session, user_set: 'UserSet1', startup_set: true }
  for (const response of [Response.json({}, { status: 503 }), Response.json({ ...saved, user_set: 'UserSet0' }),
    Response.json({ ...saved, streaming: true })]) {
    handleApply()
    fetch.mock.mockImplementationOnce(() => response)
    await handleConfirmApply()
    assert.match(warning.value, /not confirmed/)
    assert.equal(store.streaming, false)
    handleDismiss()
  }
  assert.equal(fetch.mock.callCount(), 4)
})

test('Gain 24 writes the exact near-24 SDK maximum and never expands a lower range', async t => {
  const { store, fields, fetch, refresh, handlePreset, canSetValue } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  const max = 23.981199264526367
  const gain = { ...settings.gain_db, step: null, value: 12, max }
  await refresh({ gain_db: gain })
  fetch.mock.mockImplementationOnce(() => Response.json({ ...settings, gain_db: { ...gain, value: max } }))
  await handlePreset(fields.value[1], 24)
  assert.equal(JSON.parse(fetch.mock.calls.at(-1).arguments[1].body).value, max)
  assert.equal(fields.value[1].displayMax, 24)
  assert.equal(fields.value[1].confirmed, max)
  assert.equal(canSetValue(fields.value[1], 23.99), false)
  await handlePreset(fields.value[1], 24)
  assert.equal(fetch.mock.callCount(), 3)
  await refresh({ gain_db: { ...gain, value: 18, max: 18 } })
  assert.equal(fields.value[1].displayMax, 18)
  assert.equal(canSetValue(fields.value[1], 24), false)
})

test('Gain steps from the exact ceiling, even when the number input shows 24', () => {
  const max = 23.981199264526367
  const props = { min: 0, max, step: null, increment: 0.1 }
  const number = ref(max)
  const slider = ref(max)
  const controls = useNumberStep(number, props, ref(24))
  controls.handleKeydown({ key: 'ArrowDown', currentTarget: { type: 'number', value: '24', valueAsNumber: 24 },
    preventDefault() {} })
  useNumberStep(slider, props).handleIncrement(-1)
  assert.equal(number.value, slider.value)
  assert.ok(Math.abs(number.value - (max - 0.1)) < 1e-12)
})

test('sliders use the Qt working ranges within the camera limits without changing the reading', async t => {
  const { store, fields, fetch, refresh } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  assert.deepEqual(fields.value.map(f => [f.sliderMin, f.sliderMax]), [[50, 10000], [0, 24], [10, 90]])
  const max = 23.981199264526367
  await refresh({
    exposure_us: { ...settings.exposure_us, value: 15000 },
    gain_db: { ...settings.gain_db, step: null, max, value: max },
    frame_rate: { ...settings.frame_rate, min: 1, max: 100000, step: null, value: 100 },
  })
  assert.deepEqual(fields.value.map(f => [f.sliderMin, f.sliderMax]), [[50, 10000], [0, max], [1, 100]])
  assert.deepEqual(fields.value.map(f => f.sliderValue), [10000, max, 100])
  assert.equal(fields.value[0].value, 15000)
  assert.equal(fields.value[0].max, 981003)
  assert.equal(fetch.mock.callCount(), 2)
})

test('slider release writes once and uses the camera reading even when the device rounds it', async t => {
  const { store, fields, fetch, handleValue, handleCommit } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  handleValue(fields.value[1], 1)
  handleValue(fields.value[1], 1.2)
  assert.equal(fetch.mock.callCount(), 1)
  fetch.mock.mockImplementationOnce(() => Response.json({ ...settings, gain_db: { ...settings.gain_db, value: 1.1 } }))
  const write = handleCommit('gainDb')
  assert.equal(fields.value[1].canEdit, false)
  await handleCommit('gainDb')
  await write
  assert.equal(fetch.mock.callCount(), 2)
  const [path, options] = fetch.mock.calls[1].arguments
  assert.equal(path, '/api/camera/image-quality')
  assert.equal(options.method, 'POST')
  assert.deepEqual(JSON.parse(options.body), {
    device_id: session.device_id, connection_id: session.connection_id, parameter: 'gain_db', value: 1.2,
  })
  assert.equal(fields.value[1].value, 1.1)
  assert.equal(fields.value[1].confirmed, 1.1)
  assert.equal(fields.value[1].dirty, false)
  assert.equal(fields.value[1].canEdit, true)
})

test('step edits debounce independently and a preset replaces an unsent step', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { store, fields, fetch, handleStep, handlePreset } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  const posts = () => fetch.mock.calls.filter(c => c.arguments[1].method === 'POST')
    .map(c => JSON.parse(c.arguments[1].body).value)
  handleStep(fields.value[0], 250)
  t.mock.timers.tick(200)
  handleStep(fields.value[0], 300)
  handleStep(fields.value[1], 0.1)
  t.mock.timers.tick(279)
  await settle()
  assert.deepEqual(posts(), [])
  await handlePreset(fields.value[1], 12)
  assert.deepEqual(posts(), [12])
  t.mock.timers.tick(1)
  await settle()
  assert.deepEqual(posts(), [12, 300])
  handleStep(fields.value[0], 250)
  store.streamAction = 'starting'
  t.mock.timers.tick(280)
  assert.equal(fields.value[0].value, fields.value[0].confirmed)
  store.streamAction = null
  handleStep(fields.value[0], 350)
  store.clearConnectionStatus()
  t.mock.timers.tick(300)
  await settle()
  assert.deepEqual(posts(), [12, 300])
})

test('stepping to the nominal Gain ceiling already confirmed skips scheduling a timer', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { store, fields, fetch, refresh, handleStep } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  const max = 23.981199264526367
  await refresh({ gain_db: { ...settings.gain_db, step: null, value: max, max } })
  const setTimeoutSpy = t.mock.method(globalThis, 'setTimeout')
  handleStep(fields.value[1], 24)
  assert.equal(fields.value[1].dirty, false)
  assert.equal(setTimeoutSpy.mock.callCount(), 0)
  assert.equal(fetch.mock.callCount(), 2)
})

test('Start and Stop cannot discard an unsent step, an active write or the next queued field', async t => {
  const { store, fields, fetch, handleStep, handlePreset } = openControls(t)
  for (const streaming of [false, true]) {
    store.applyConnectionStatus({ ...session, streaming })
    await settle()
    const start = fetch.mock.callCount()
    handleStep(fields.value[0], 250)
    await store.requestStreamToggle()
    assert.equal(fetch.mock.callCount(), start)
    const first = Promise.withResolvers()
    fetch.mock.mockImplementationOnce(() => first.promise)
    const exposure = handlePreset(fields.value[0], 500)
    await settle()
    const gain = handlePreset(fields.value[1], 12)
    await store.requestStreamToggle()
    assert.equal(fetch.mock.callCount(), start + 1)
    first.resolve(Response.json({ ...settings, exposure_us: { ...settings.exposure_us, value: 500 } }))
    await Promise.all([exposure, gain])
    assert.deepEqual(fetch.mock.calls.slice(start).map(c => JSON.parse(c.arguments[1].body).parameter),
      ['exposure_us', 'gain_db'])
    assert.equal(store.canToggleStream, true)
  }
})

test('the store checks step alignment both before enqueue and after a range change', async t => {
  const { store, fetch } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  await store.requestImageQualityChange('gainDb', 0.15)
  assert.equal(fetch.mock.callCount(), 1)
  fetch.mock.mockImplementationOnce(() => Response.json({ ...settings, gain_db: { ...settings.gain_db, step: 1 } }))
  const first = store.requestImageQualityChange('exposureUs', 500)
  const queued = store.requestImageQualityChange('gainDb', 0.5)
  await first
  assert.equal(await queued, false)
  assert.equal(fetch.mock.callCount(), 2)
})

test('a failed edit reads back once and a late write cannot affect a reconnected camera', async t => {
  t.mock.method(console, 'log', () => {})
  const { store, fields, fetch, handlePreset, warning } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  fetch.mock.mockImplementationOnce(() => Response.json({}, { status: 503 }))
  await handlePreset(fields.value[0], 500)
  assert.deepEqual(fetch.mock.calls.map(call => call.arguments[1].method ?? 'GET'), ['GET', 'POST', 'GET'])
  assert.equal(fields.value[0].value, 200)
  assert.match(warning.value, /Exposure/)
  const delayed = Promise.withResolvers()
  fetch.mock.mockImplementationOnce(() => delayed.promise)
  const first = handlePreset(fields.value[0], 1000)
  await settle()
  const queued = handlePreset(fields.value[1], 12)
  const next = { ...session, connection_id: 'b'.repeat(32) }
  fetch.mock.mockImplementationOnce(() => Response.json({ ...settings, connection_id: next.connection_id }))
  store.applyConnectionStatus(next)
  await settle()
  delayed.resolve(Response.json({ ...settings, exposure_us: { ...settings.exposure_us, value: 1000 } }))
  await Promise.all([first, queued])
  assert.equal(fetch.mock.callCount(), 5)
  assert.equal(warning.value, '')
  assert.deepEqual(fields.value.map(field => field.value), [200, 0, 30])
  assert.ok(fields.value.every(field => !field.pending && !field.dirty))
})

test('a superseded read cannot unlock or overwrite a new session or a closed page', async t => {
  const first = Promise.withResolvers()
  const second = Promise.withResolvers()
  const { store, fields, scope, fetch, handleValue } = openControls(t, () => first.promise)
  store.applyConnectionStatus(session)
  await nextTick()
  await store.requestImageQuality()
  assert.equal(fetch.mock.callCount(), 1)
  const next = { ...session, connection_id: 'b'.repeat(32) }
  fetch.mock.mockImplementationOnce(() => second.promise)
  store.applyConnectionStatus(next)
  await nextTick()
  assert.ok(fetch.mock.calls[0].arguments[1].signal.aborted)
  first.resolve(Response.json(settings))
  await settle()
  assert.ok(store.imageQualityLoading)
  assert.ok(fields.value.every(field => field.value === null && !field.canEdit))
  second.resolve(Response.json({ ...settings, connection_id: next.connection_id }))
  await settle()
  handleValue(fields.value[0], 1000)
  const previous = fields.value[0]
  assert.equal(previous.value, 1000)
  store.imageQualityPending.gainDb = true
  store.clearConnectionStatus()
  assert.ok(fields.value.every(field => field.value === null && !field.dirty && !field.pending))
  fetch.mock.mockImplementationOnce(() => Response.json(settings))
  store.applyConnectionStatus(session)
  await settle()
  handleValue(previous, 5000)
  assert.equal(fields.value[0].value, 200)
  store.applyConnectionStatus({ ...session, streaming: true })
  await nextTick()
  scope.stop()
  assert.ok(fetch.mock.calls.at(-1).arguments[1].signal.aborted)
  assert.equal(store.imageQualityLoading, false)
})

test('valid drafts survive refreshes and clear on confirmation, undo or changed limits', async t => {
  const { store, fields, handleValue, canSetValue, refresh } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  const gain = () => fields.value[1]
  const updateGain = (value, step = 0.1) => refresh({ gain_db: { ...settings.gain_db, value, step } })
  assert.equal(canSetValue(fields.value[0], 1000000), false)
  for (const invalid of [NaN, '12', -1, 0.15, 25]) handleValue(gain(), invalid)
  assert.equal(gain().dirty, false)
  handleValue(gain(), 0.3)
  assert.equal(gain().confirmed, 0)
  await updateGain(0.1)
  assert.equal(gain().value, 0.3)
  await updateGain(0.3)
  assert.equal(gain().dirty, false)
  handleValue(gain(), 12)
  handleValue(gain(), 0.3)
  assert.equal(gain().dirty, false)
  handleValue(gain(), 1.1)
  await updateGain(2, 0.5)
  assert.equal(gain().value, 2)
  assert.equal(gain().dirty, false)
})

test('Auto Exposure, pending, read-only and malformed settings lock only the affected controls', async t => {
  const { store, fields, handleValue, refresh } = openControls(t)
  store.applyConnectionStatus(session)
  await settle()
  await refresh({ auto_exposure: true })
  assert.deepEqual(fields.value.map(field => field.canEdit), [false, true, false])
  const gain = fields.value[1]
  store.imageQualityPending.gainDb = true
  await refresh({ auto_exposure: null, frame_rate: null })
  assert.equal(fields.value[0].canEdit, true)
  assert.equal(fields.value[1].pending, true)
  assert.equal(fields.value[2].value, null)
  handleValue(gain, 12)
  assert.equal(fields.value[1].value, 0)
  assert.equal(fields.value[1].canEdit, false)
  store.imageQualityPending.gainDb = false
  store.streamAction = 'starting'
  assert.ok(fields.value.every(field => !field.canEdit))
  store.streamAction = null
  await refresh({
    exposure_us: { ...settings.exposure_us, step: 0 },
    gain_db: { ...settings.gain_db, value: '0' },
    frame_rate: { ...settings.frame_rate, max: 20 },
  })
  assert.ok(fields.value.every(field => !field.canEdit && field.value === null))
})

test('wrong response IDs and failed reads cannot leave stale controls enabled', async t => {
  const { store, fields, fetch, refresh } = openControls(t)
  t.mock.method(console, 'log', () => {})
  store.applyConnectionStatus(session)
  await settle()
  for (const invalid of [{ device_id: 'other' }, { connection_id: 'b'.repeat(32) }, { auto_exposure: 'false' }]) {
    await refresh(invalid)
    assert.ok(fields.value.every(field => field.value === null && !field.canEdit))
    await store.requestImageQuality()
    assert.equal(fields.value[0].canEdit, true)
  }
  fetch.mock.mockImplementationOnce(() => Response.json({}, { status: 503 }))
  await store.requestImageQuality()
  assert.equal(store.imageQualityLoading, false)
  assert.ok(fields.value.every(field => field.value === null && !field.canEdit))
})
