import { computed, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { useCameraStore } from '../stores/cameraStore.js'
import { ROI_MIN_SIZE_PX, useStreamStore } from '../stores/streamStore.js'

// Share application-side ROI state between the Control panel and Live View.
export function useRoi({ syncSession = false } = {}) {
  const cameras = useCameraStore()
  const stream = useStreamStore()
  const { connectedDeviceId } = storeToRefs(cameras)
  const {
    roiFrameSize: frameSize, roiPreviewActive: previewActive,
    roiEnabled: enabled, roiEditing: editing, roiRect: rect, roiDraft: draft,
  } = storeToRefs(stream)

  // Keep one camera watcher in Live View to load or clear the local ROI profile per session.
  if (syncSession) {
    watch(connectedDeviceId, deviceId => stream.resetRoiForCamera(deviceId), { immediate: true })
  }

  const ready = computed(() => !!frameSize.value && !!draft.value)
  const canEdit = computed(() => ready.value && previewActive.value)
  const displayRect = computed(() => editing.value ? draft.value : rect.value)
  const widthMax = computed(() => frameSize.value?.width ?? 1)
  const heightMax = computed(() => frameSize.value?.height ?? 1)
  const minSize = computed(() => Math.min(ROI_MIN_SIZE_PX, widthMax.value, heightMax.value))
  const offsetXMax = computed(() => Math.max(0, widthMax.value - (draft.value?.width ?? 0)))
  const offsetYMax = computed(() => Math.max(0, heightMax.value - (draft.value?.height ?? 0)))

  // Numeric controls update only the draft. Save ROI is the explicit commit.
  function updateDraft(field, value) {
    if (!editing.value || !Number.isFinite(value) || !draft.value) return
    stream.setRoiDraft({ ...draft.value, [field]: Math.round(value) })
  }

  function toggleEditing() {
    if (editing.value) stream.setRoiEditing(false)
    else if (canEdit.value) stream.setRoiEditing(true)
  }

  function save() {
    if (ready.value) stream.saveRoi()
  }

  function setDraft(nextRect) {
    if (editing.value) stream.setRoiDraft(nextRect)
  }

  return {
    frameSize, previewActive, enabled, editing, rect, draft, displayRect, ready, canEdit,
    minSize, widthMax, heightMax, offsetXMax, offsetYMax,
    setEnabled: stream.setRoiEnabled.bind(stream),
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
