import { computed, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { useCameraStore } from '../stores/cameraStore.js'
import { useDetectStore } from '../stores/detectStore.js'
import { ROI_MIN_SIZE_PX, useStreamStore } from '../stores/streamStore.js'

// Share MySQL-persisted ROI state between Stream Control, Live View and Detect.
export function useRoi({ syncSession = false } = {}) {
  const cameras = useCameraStore()
  const detect = useDetectStore()
  const stream = useStreamStore()
  const { connectedDeviceId, connectionId } = storeToRefs(cameras)
  const {
    roiFrameSize: frameSize, roiPreviewActive: previewActive,
    roiEnabled: enabled, roiEditing: editing, roiSaving: saving, roiRect: rect, roiDraft: draft,
  } = storeToRefs(stream)

  const locked = computed(() => detect.isRunning)

  // Keep one camera watcher to reset and load the persisted ROI profile per session.
  if (syncSession) {
    watch(
      () => [connectedDeviceId.value, connectionId.value],
      ([deviceId, connId]) => {
        stream.resetRoiForCamera(deviceId, connId)
        if (deviceId && connId) void stream.requestLoadRoi(deviceId, connId)
      },
      { immediate: true },
    )
  }

  watch(locked, isLocked => {
    if (isLocked && editing.value) stream.setRoiEditing(false)
  }, { immediate: true })

  const ready = computed(() => !!frameSize.value && !!draft.value)
  const canEdit = computed(() => ready.value && previewActive.value && !locked.value && !saving.value)
  const displayRect = computed(() => editing.value ? draft.value : rect.value)
  const widthMax = computed(() => frameSize.value?.width ?? 1)
  const heightMax = computed(() => frameSize.value?.height ?? 1)
  const minSize = computed(() => Math.min(ROI_MIN_SIZE_PX, widthMax.value, heightMax.value))
  const offsetXMax = computed(() => Math.max(0, widthMax.value - (draft.value?.width ?? 0)))
  const offsetYMax = computed(() => Math.max(0, heightMax.value - (draft.value?.height ?? 0)))

  // Numeric controls update only the draft. Save ROI commits to MySQL.
  function updateDraft(field, value) {
    if (!editing.value || locked.value || !Number.isFinite(value) || !draft.value) return
    stream.setRoiDraft({ ...draft.value, [field]: Math.round(value) })
  }

  function toggleEditing() {
    if (editing.value) stream.setRoiEditing(false)
    else if (canEdit.value) stream.setRoiEditing(true)
  }

  async function setEnabled(value) {
    if (locked.value) return { error: 'Stop Live Detect before changing ROI.' }
    if (!ready.value || saving.value) return { skipped: true }
    return stream.requestSaveRoi({ enabled: Boolean(value), rect: rect.value, exitEditing: false })
  }

  async function save() {
    if (locked.value) return { error: 'Stop Live Detect before changing ROI.' }
    if (!ready.value || saving.value) return { skipped: true }
    return stream.requestSaveRoi({ enabled: enabled.value, rect: draft.value, exitEditing: true })
  }

  function setDraft(nextRect) {
    if (editing.value && !locked.value) stream.setRoiDraft(nextRect)
  }

  return {
    frameSize, previewActive, enabled, editing, saving, locked, rect, draft, displayRect, ready, canEdit,
    minSize, widthMax, heightMax, offsetXMax, offsetYMax,
    setEnabled,
    toggleEditing,
    updateDraft,
    setDraft,
    setFrameSize: stream.setRoiFrameSize.bind(stream),
    setPreviewActive: stream.setRoiPreviewActive.bind(stream),
    center: stream.centerRoi.bind(stream),
    fullFrame: stream.fullFrameRoi.bind(stream),
    save,
  }
}
