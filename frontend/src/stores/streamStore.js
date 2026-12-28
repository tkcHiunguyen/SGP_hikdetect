import { defineStore } from 'pinia'

const DEFAULT_SIDEBAR_WIDTH_PX = 270
const ROI_STORAGE_PREFIX = 'hik-roi:'
export const ROI_MIN_SIZE_PX = 16

function validRoiProfile(value) {
  const rect = value?.rect
  if (!Array.isArray(rect) || rect.length !== 4 || rect.some(item => !Number.isInteger(item))) return null
  const [x, y, width, height] = rect
  if (x < 0 || y < 0 || width <= 0 || height <= 0) return null
  return { rect: { x, y, width, height }, enabled: value.enabled === true }
}

function loadRoiProfile(cameraKey) {
  try {
    return validRoiProfile(JSON.parse(globalThis.localStorage?.getItem(ROI_STORAGE_PREFIX + cameraKey) ?? 'null'))
  } catch {
    return null
  }
}

function clampRoi(rect, frameSize) {
  if (!rect || !frameSize?.width || !frameSize?.height) return null
  const minimum = Math.min(ROI_MIN_SIZE_PX, frameSize.width, frameSize.height)
  const width = Math.max(minimum, Math.min(frameSize.width, Math.round(rect.width)))
  const height = Math.max(minimum, Math.min(frameSize.height, Math.round(rect.height)))
  const x = Math.max(0, Math.min(frameSize.width - width, Math.round(rect.x)))
  const y = Math.max(0, Math.min(frameSize.height - height, Math.round(rect.y)))
  return { x, y, width, height }
}

export const useStreamStore = defineStore('stream', {
  state: () => ({
    sourcesWidth: DEFAULT_SIDEBAR_WIDTH_PX,
    sourcesCollapsed: false,
    controlWidth: DEFAULT_SIDEBAR_WIDTH_PX,
    controlCollapsed: false,
    roiCameraKey: null,
    roiFrameSize: null,
    roiPendingRect: null,
    roiPreviewActive: false,
    roiEnabled: false,
    roiEditing: false,
    roiRect: null,
    roiDraft: null,
  }),
  actions: {
    resetRoiForCamera(cameraKey) {
      if (cameraKey === this.roiCameraKey) return
      this.roiCameraKey = cameraKey ?? null
      this.roiEditing = false
      this.roiPreviewActive = false
      this.roiFrameSize = null
      this.roiPendingRect = null
      if (!cameraKey) {
        this.roiEnabled = false
        this.roiRect = this.roiDraft = null
        return
      }
      const profile = loadRoiProfile(cameraKey)
      this.roiEnabled = profile?.enabled ?? false
      this.roiPendingRect = profile?.rect ?? null
      this.roiRect = this.roiDraft = null
    },
    setRoiFrameSize(size) {
      if (!size?.width || !size?.height) return
      const nextSize = { width: Math.round(size.width), height: Math.round(size.height) }
      const wasFullFrame = !!this.roiFrameSize && !!this.roiRect
        && this.roiRect.x === 0 && this.roiRect.y === 0
        && this.roiRect.width === this.roiFrameSize.width
        && this.roiRect.height === this.roiFrameSize.height
      this.roiFrameSize = nextSize
      const next = this.roiPendingRect
        ? clampRoi(this.roiPendingRect, nextSize)
        : !this.roiRect || wasFullFrame
          ? { x: 0, y: 0, ...nextSize }
          : clampRoi(this.roiRect, nextSize)
      this.roiPendingRect = null
      this.roiRect = next
      this.roiDraft = this.roiEditing ? clampRoi(this.roiDraft ?? next, nextSize) : { ...next }
    },
    setRoiPreviewActive(active) {
      this.roiPreviewActive = Boolean(active)
      if (!this.roiPreviewActive && this.roiEditing) this.setRoiEditing(false)
    },
    setRoiEnabled(enabled) {
      this.roiEnabled = Boolean(enabled)
      this.persistRoi()
    },
    setRoiEditing(editing) {
      this.roiEditing = Boolean(editing) && this.roiPreviewActive && !!this.roiRect
      this.roiDraft = this.roiRect ? { ...this.roiRect } : this.roiDraft
    },
    setRoiDraft(rect) {
      const next = clampRoi(rect, this.roiFrameSize)
      if (next) this.roiDraft = next
    },
    centerRoi() {
      if (!this.roiFrameSize || !this.roiDraft) return
      this.setRoiDraft({
        ...this.roiDraft,
        x: (this.roiFrameSize.width - this.roiDraft.width) / 2,
        y: (this.roiFrameSize.height - this.roiDraft.height) / 2,
      })
    },
    fullFrameRoi() {
      if (this.roiFrameSize) this.setRoiDraft({ x: 0, y: 0, ...this.roiFrameSize })
    },
    saveRoi() {
      const next = clampRoi(this.roiDraft, this.roiFrameSize)
      if (!next) return
      this.roiRect = next
      this.roiDraft = { ...next }
      this.roiEditing = false
      this.persistRoi()
    },
    persistRoi() {
      if (!this.roiCameraKey || !this.roiRect) return
      try {
        globalThis.localStorage?.setItem(ROI_STORAGE_PREFIX + this.roiCameraKey, JSON.stringify({
          rect: [this.roiRect.x, this.roiRect.y, this.roiRect.width, this.roiRect.height],
          enabled: this.roiEnabled,
        }))
      } catch {
        // Local persistence is optional. The active session remains usable when storage is unavailable.
      }
    },
  },
})
