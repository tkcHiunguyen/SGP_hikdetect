import { defineStore } from 'pinia'
import { getCameraRoi, saveCameraRoi } from '../services/camera/cameraApi.js'

const DEFAULT_SIDEBAR_WIDTH_PX = 270
export const ROI_MIN_SIZE_PX = 16

function clampRoi(rect, frameSize) {
  if (!rect || !frameSize?.width || !frameSize?.height) return null
  const minimum = Math.min(ROI_MIN_SIZE_PX, frameSize.width, frameSize.height)
  const width = Math.max(minimum, Math.min(frameSize.width, Math.round(rect.width)))
  const height = Math.max(minimum, Math.min(frameSize.height, Math.round(rect.height)))
  const x = Math.max(0, Math.min(frameSize.width - width, Math.round(rect.x)))
  const y = Math.max(0, Math.min(frameSize.height - height, Math.round(rect.y)))
  return { x, y, width, height }
}

function errorDetail(error, fallback) {
  return typeof error?.body?.detail === 'string' && error.body.detail ? error.body.detail : fallback
}

export const useStreamStore = defineStore('stream', {
  state: () => ({
    sourcesWidth: DEFAULT_SIDEBAR_WIDTH_PX,
    sourcesCollapsed: false,
    controlWidth: DEFAULT_SIDEBAR_WIDTH_PX,
    controlCollapsed: false,
    roiCameraKey: null,
    roiConnectionId: null,
    roiSessionRevision: 0,
    roiFrameSize: null,
    roiPendingRect: null,
    roiPreviewActive: false,
    roiEnabled: false,
    roiEditing: false,
    roiLoading: false,
    roiSaving: false,
    roiLoaded: false,
    roiRect: null,
    roiDraft: null,
  }),
  actions: {
    resetRoiForCamera(cameraKey, connectionId = null) {
      const nextKey = cameraKey ?? null
      const nextConn = connectionId ?? null
      if (nextKey === this.roiCameraKey && nextConn === this.roiConnectionId) return
      this.roiCameraKey = nextKey
      this.roiConnectionId = nextConn
      this.roiSessionRevision += 1
      this.roiEditing = false
      this.roiLoading = false
      this.roiSaving = false
      this.roiLoaded = false
      this.roiPreviewActive = false
      this.roiFrameSize = null
      this.roiPendingRect = null
      this.roiEnabled = false
      this.roiRect = this.roiDraft = null
    },
    applyRoiProfile(profile) {
      if (!profile || profile.deviceId !== this.roiCameraKey) return
      if (this.roiConnectionId && profile.connectionId && profile.connectionId !== this.roiConnectionId) return
      this.roiLoaded = true
      this.roiEnabled = profile.enabled === true
      if (profile.rect) {
        if (this.roiFrameSize) {
          const next = clampRoi(profile.rect, this.roiFrameSize)
          this.roiPendingRect = null
          this.roiRect = next
          if (!this.roiEditing && next) this.roiDraft = { ...next }
        } else {
          this.roiPendingRect = { ...profile.rect }
        }
      } else {
        this.roiPendingRect = null
        if (this.roiFrameSize && !this.roiRect) {
          const full = { x: 0, y: 0, ...this.roiFrameSize }
          this.roiRect = full
          if (!this.roiEditing) this.roiDraft = { ...full }
        }
      }
    },
    async requestLoadRoi(deviceId, connectionId) {
      if (!deviceId || !connectionId) return { skipped: true }
      if (
        deviceId === this.roiCameraKey
        && connectionId === this.roiConnectionId
        && (this.roiLoaded || this.roiLoading)
      ) {
        return { cached: true }
      }
      const rev = this.roiSessionRevision
      this.roiLoading = true
      try {
        const profile = await getCameraRoi(deviceId, connectionId)
        if (rev === this.roiSessionRevision) this.applyRoiProfile(profile)
        return { ok: true, profile }
      } catch (error) {
        const message = errorDetail(error, 'Could not load camera ROI.')
        console.log('[ROI] Load failed', error.message, error.body ?? error)
        return { error: message }
      } finally {
        if (rev === this.roiSessionRevision) this.roiLoading = false
      }
    },
    async requestSaveRoi({ enabled = this.roiEnabled, rect = this.roiDraft ?? this.roiRect, exitEditing = false } = {}) {
      if (this.roiSaving) return { busy: true }
      if (!this.roiCameraKey || !this.roiConnectionId || !this.roiFrameSize || !rect) {
        return { error: 'Camera ROI is not ready to save.' }
      }
      const next = clampRoi(rect, this.roiFrameSize)
      if (!next) return { error: 'Invalid ROI coordinates.' }
      const rev = this.roiSessionRevision
      this.roiSaving = true
      try {
        const confirmed = await saveCameraRoi({
          deviceId: this.roiCameraKey,
          connectionId: this.roiConnectionId,
          enabled: Boolean(enabled),
          rect: next,
          frameWidth: this.roiFrameSize.width,
          frameHeight: this.roiFrameSize.height,
        })
        if (rev === this.roiSessionRevision) {
          if (exitEditing) this.roiEditing = false
          this.applyRoiProfile(confirmed)
        }
        return { ok: true, rect: confirmed.rect ?? next, enabled: confirmed.enabled }
      } catch (error) {
        const message = errorDetail(error, 'Could not save camera ROI.')
        console.log('[ROI] Save failed', error.message, error.body ?? error)
        return { error: message }
      } finally {
        if (rev === this.roiSessionRevision) this.roiSaving = false
      }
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
    },
  },
})
