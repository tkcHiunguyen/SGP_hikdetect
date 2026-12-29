import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createPinia, disposePinia, setActivePinia } from 'pinia'
import { effectScope } from 'vue'
import { useToast } from '../src/components/ui/useToast.js'
import { useImageQuality } from '../src/features/stream/camera_control/useImageQuality.js'
import { useDeviceScan } from '../src/features/stream/device_management/useDeviceScan.js'
import { useCameraStore } from '../src/stores/cameraStore.js'

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

test('toast controller caps stack size, auto-dismisses and pauses on hover', t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'] })
  const toast = useToast()
  t.after(() => toast.clear())

  assert.equal(toast.info('   '), null)
  const firstId = toast.info({ title: 'Recording started', message: 'clip.mp4' })
  assert.equal(toast.toasts.value.length, 1)
  assert.equal(toast.toasts.value[0].tone, 'info')

  // Hovering pauses auto-dismiss and resumes with remaining time on leave.
  t.mock.timers.tick(2500)
  toast.pause(firstId)
  assert.equal(toast.toasts.value[0].paused, true)
  t.mock.timers.tick(5000)
  assert.equal(toast.toasts.value.length, 1)
  toast.resume(firstId)
  assert.equal(toast.toasts.value[0].paused, false)
  t.mock.timers.tick(1499)
  assert.equal(toast.toasts.value.length, 1)
  t.mock.timers.tick(1)
  assert.equal(toast.toasts.value.length, 0)

  // Stack trims the oldest entry once more than four toasts are visible.
  for (let i = 1; i <= 5; i++) {
    toast.success(`Saved ${i}`)
  }
  assert.equal(toast.toasts.value.length, 4)
  assert.equal(toast.toasts.value[0].title, 'Saved 2')
  toast.dismiss(toast.toasts.value[0].id)
  assert.equal(toast.toasts.value.length, 3)
})

test('device scan failure and stream toggle failure surface error feedback', async t => {
  const pinia = createPinia()
  setActivePinia(pinia)
  const toast = useToast()
  const scope = effectScope()
  const originalFetch = globalThis.fetch
  t.after(() => {
    globalThis.fetch = originalFetch
    scope.stop()
    toast.clear()
    disposePinia(pinia)
  })

  const cameras = useCameraStore()
  const scan = scope.run(() => useDeviceScan(cameras))
  globalThis.fetch = async () => jsonResponse({ detail: 'Network down' }, 503)

  await scan.handleRefresh()
  assert.equal(toast.toasts.value.length, 1)
  assert.equal(toast.toasts.value[0].tone, 'error')
  assert.equal(toast.toasts.value[0].title, 'Camera scan failed')

  cameras.applyConnectionStatus({
    connected: true,
    streaming: false,
    device_id: 'cam-1',
    connection_id: 'conn-1',
  })
  globalThis.fetch = async () => jsonResponse({ detail: 'Camera busy' }, 409)
  const streamResult = await cameras.requestStreamToggle()
  assert.deepEqual(streamResult, { error: 'Camera busy' })
})

test('clean UserSet1 apply reports success via toast instead of warning modal', async t => {
  const toast = useToast()
  const scope = effectScope()
  t.after(() => {
    scope.stop()
    toast.clear()
  })

  const cameras = {
    connectionId: 'conn-1',
    connectedDeviceId: 'cam-1',
    streaming: false,
    connectionBusy: false,
    imageQualityLoading: false,
    canSaveUserSet: true,
    appAutoExposure: null,
    imageQualityDrafts: {},
    imageQualityPending: {},
    imageQuality: {
      exposureUs: { min: 50, max: 10000, step: 1, value: 1000, writable: true },
      gainDb: { min: 0, max: 24, step: 0.1, value: 0, writable: true },
      frameRate: { min: 1, max: 100, step: 1, value: 30, writable: true },
    },
    requestImageQuality: () => {},
    cancelImageQualityRead: () => {},
    requestUserSetSave: async () => ({ saved: true, startup_set: true, streaming: false }),
  }

  const quality = scope.run(() => useImageQuality(cameras))
  quality.handleApply()
  assert.ok(quality.saveTarget.value)
  await quality.handleConfirmApply()

  assert.equal(quality.warning.value, '')
  assert.equal(toast.toasts.value.length, 1)
  assert.equal(toast.toasts.value[0].tone, 'success')
  assert.equal(toast.toasts.value[0].title, 'UserSet1 saved')
})
