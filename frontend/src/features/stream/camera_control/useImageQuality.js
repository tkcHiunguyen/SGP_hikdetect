import { computed, onScopeDispose, ref, watch } from 'vue'
import { useToast } from '../../../components/ui/useToast.js'
import { isImageQualityValue } from '../../../services/camera/cameraApi.js'
import { useGainDisplay } from '../shared/useGainDisplay.js'

const STEP_DELAY_MS = 280
const IMAGE_QUALITY_FIELDS = [
  { key: 'exposureUs', label: 'Exposure', unit: 'µs', range: [50, 10000], increment: 50, presets: [500, 1000, 5000, 10000] },
  { key: 'gainDb', label: 'Gain', unit: 'dB', range: [0, 24], increment: 0.1, presets: [0, 12, 24] },
  { key: 'frameRate', label: 'Frame Rate', unit: 'fps', range: [1, 100], increment: 1, presets: [30, 60, 100] },
]

// Limit dragging to the Qt working range. Manual entry keeps the full camera range.
function sliderRange([low, high], min, max, step) {
  let sliderMin = Math.max(low, min)
  let sliderMax = Math.min(high, max)
  if (step !== null) {
    sliderMin = min + Math.ceil((sliderMin - min) / step - 1e-9) * step
    sliderMax = min + Math.floor((sliderMax - min) / step + 1e-9) * step
  }
  if (sliderMin > sliderMax) return { sliderMin: min, sliderMax: min }
  return { sliderMin, sliderMax }
}

// Presets and manual edits use the same camera limits and step.
function canSetValue(field, value) {
  return field.canEdit && isImageQualityValue(field, normalizeValue(field, value))
}

// A rounded display preset maps back to the exact camera maximum before writing.
function normalizeValue(field, value) {
  return value === field.displayMax && field.displayMax > field.max ? field.max : value
}

export function useImageQuality(cameras) {
  const toast = useToast()
  const drafts = cameras.imageQualityDrafts
  const timers = {}
  const warning = ref('')
  const saveTarget = ref(null)

  // Recheck permissions on entry, connection changes and Start/Stop acquisition.
  const session = [() => cameras.connectionId, () => cameras.connectedDeviceId, () => cameras.streaming]
  watch(session, ([connectionId], [previousId], onCleanup) => {
    const pending = cameras.imageQualityPending
    if (connectionId !== previousId) handleDismiss()
    else saveTarget.value = null
    cameras.requestImageQuality()
    onCleanup(() => {
      for (const key of Object.keys(pending)) delete drafts[key]
      for (const key of Object.keys(timers)) {
        clearStep(key)
        delete drafts[key]
      }
    })
  }, { immediate: true })
  onScopeDispose(() => {
    cameras.cancelImageQualityRead()
    for (const key of Object.keys(drafts)) delete drafts[key]
  })

  const gainDisplayMax = useGainDisplay(() => cameras.imageQuality.gainDb)
  // Show the latest Auto Exposure reading and disable manual Exposure while it runs.
  const fields = computed(() => IMAGE_QUALITY_FIELDS.map(definition => {
    const { key } = definition
    const setting = cameras.imageQuality[key]
    const { min = 0, max = 0, step = null, value: confirmed = null } = setting ?? {}
    const automatic = key === 'exposureUs' && cameras.appAutoExposure?.enabled
    const writable = setting?.writable && !automatic
    const pending = cameras.imageQualityPending[key] === true
    const { sliderMin, sliderMax } = sliderRange(definition.range, min, max, step)
    const value = drafts[key] ?? (automatic && cameras.streaming ? cameras.appAutoExposure.exposureUs : null) ?? confirmed
    const displayMax = key === 'gainDb' && setting ? gainDisplayMax.value : max
    return {
      ...definition, min, max, step, confirmed, writable, pending, value, sliderMin, sliderMax,
      displayMax,
      sliderValue: Math.max(sliderMin, Math.min(sliderMax, value ?? sliderMin)),
      dirty: drafts[key] !== undefined,
      canEdit: writable && min < max && !pending && !cameras.connectionBusy && !cameras.imageQualityLoading,
    }
  }))

  // Keep edits across refreshes until confirmed, invalidated or disconnected.
  watch([() => cameras.imageQuality, () => cameras.appAutoExposure?.enabled], () => {
    for (const field of fields.value) {
      if (field.dirty && (!field.writable || field.value === field.confirmed || !isImageQualityValue(field, field.value))) {
        delete drafts[field.key]
      }
    }
  }, { flush: 'sync' })

  // Cancel any unsent +/- edit when a different action takes over the control.
  function clearStep(key) {
    clearTimeout(timers[key])
    delete timers[key]
  }

  // Ignore events from controls rendered before a session or permission change.
  function handleValue(field, value) {
    if (!fields.value.includes(field) || !canSetValue(field, value)) return
    clearStep(field.key)
    const actual = normalizeValue(field, value)
    if (actual === field.confirmed) delete drafts[field.key]
    else drafts[field.key] = actual
    return true
  }

  // Group repeated +/- clicks per parameter. Presets apply immediately.
  function handleStep(field, value) {
    if (handleValue(field, value) && drafts[field.key] !== undefined) {
      timers[field.key] = setTimeout(() => handleCommit(field.key), STEP_DELAY_MS)
    }
  }

  function handlePreset(field, value) {
    if (handleValue(field, value)) return handleCommit(field.key)
  }

  // Confirm manual edits from the camera, including hardware rounding.
  async function handleCommit(key) {
    clearStep(key)
    const field = fields.value.find(item => item.key === key)
    if (!field?.dirty || field.pending) return
    if (!canSetValue(field, field.value)) {
      delete drafts[key]
      return
    }
    const pending = cameras.imageQualityPending
    const confirmed = await cameras.requestImageQualityChange(key, field.value)
    if (pending !== cameras.imageQualityPending) return
    if (drafts[key] === field.value) delete drafts[key]
    if (confirmed === false) warning.value = field.label + ' update could not be confirmed. Check the camera settings.'
  }

  // Apply waits for all edits, including the +/- debounce, before asking to overwrite UserSet1.
  const canApply = computed(() => cameras.canSaveUserSet)

  function handleApply() {
    if (!canApply.value) return
    saveTarget.value = {
      deviceId: cameras.connectedDeviceId, connectionId: cameras.connectionId, streaming: cameras.streaming,
      expectedImageQuality: Object.fromEntries(fields.value.map(field => [field.key, field.confirmed])),
    }
  }

  // Cancel, Escape and Close never send a camera command.
  function handleDismiss() {
    saveTarget.value = null
    warning.value = ''
  }

  // Report the save, startup selection and stream restart independently.
  async function handleConfirmApply() {
    const target = saveTarget.value
    saveTarget.value = null
    if (!target || !canApply.value) return
    const result = await cameras.requestUserSetSave(target)
    if (cameras.connectionId !== target.connectionId) return
    if (result?.conflict) {
      warning.value = 'Camera settings or acquisition changed. Review the current values and click Apply again.'
      return
    }
    if (!result) {
      warning.value = 'UserSet1 save not confirmed. Check the camera settings and stream before trying again.'
      return
    }
    const issues = []
    if (!result.startup_set) issues.push('Startup selection could not be confirmed.')
    if (target.streaming && !result.streaming) issues.push('Stream did not restart. Use Start acquisition to resume.')
    if (issues.length) warning.value = 'UserSet1 saved. ' + issues.join(' ')
    else toast.success({ title: 'UserSet1 saved', message: 'Selected as startup configuration.' })
  }

  return {
    fields, canSetValue, handleValue, handleStep, handlePreset, handleCommit, warning,
    canApply, saveTarget, handleApply, handleDismiss, handleConfirmApply,
  }
}
