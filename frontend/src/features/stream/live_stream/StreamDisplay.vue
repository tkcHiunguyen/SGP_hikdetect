<script setup>
import { onUnmounted, ref, shallowRef, useTemplateRef, watch } from 'vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import { useToast } from '@/components/ui/useToast.js'
import { useCameraStore } from '@/stores/cameraStore.js'
import StreamDisplayMetrics from './components/StreamDisplayMetrics.vue'
import StreamDisplayToolbar from './components/StreamDisplayToolbar.vue'
import StreamDisplayViewport from './components/StreamDisplayViewport.vue'
import { useViewportZoom } from '@/composables/useViewportZoom.js'
import { useRoi } from '@/composables/useRoi.js'

const cameras = useCameraStore()
const toast = useToast()
const hidden = ref(false)
const crosshair = ref(false)
const grid = ref(false)
const sharpness = ref(false)
const histogramOpen = ref(false)
const frameInfo = shallowRef(null)
const viewport = useTemplateRef('viewport')
const saving = ref(false)

// The toolbar and viewport share the current preview's zoom, pan and rotation.
const { controls, view, handleZoom, handleRotate, handlePan, handleResize } = useViewportZoom(frameInfo)
const { enabled: roiEnabled, editing: roiEditing, displayRect: roiRect, setFrameSize, setPreviewActive, setDraft } =
  useRoi({ syncSession: true })

function handleRoiUpdate(rect) { setDraft(rect) }

// Keep ROI coordinates in source pixels as frames arrive and leave Edit when the preview stops or hides.
watch(() => [frameInfo.value?.width, frameInfo.value?.height], ([width, height]) => {
  if (width && height) {
    setFrameSize({ width, height })
    setPreviewActive(true)
  } else {
    setPreviewActive(false)
  }
}, { immediate: true })
onUnmounted(() => setPreviewActive(false))

// Save frame downloads the untransformed canvas in the camera's original orientation.
async function handleCaptureFrame() {
  const frame = frameInfo.value
  if (!frame || saving.value) return
  saving.value = true
  let url
  try {
    const png = await viewport.value.captureFrame()
    if (!png) throw new Error('No PNG data')
    const link = document.createElement('a')
    const index = frame.frame_index == null ? '' : `-${frame.frame_index}`
    link.download = `hik-frame-${frame.captured_at_unix_ms}${index}.png`
    url = URL.createObjectURL(png)
    link.href = url
    link.click()
    toast.success({ title: 'Frame saved', message: link.download })
  } catch (error) {
    console.log('[StreamDisplay] Save frame failed', error)
    toast.error({ title: 'Save frame failed', message: 'Could not capture the current frame.' })
  } finally {
    if (url) setTimeout(() => URL.revokeObjectURL(url), 0)
    saving.value = false
  }
}
</script>

<template>
  <AppPanel title="Live View" title-tag="h2" title-id="stream-display-title" wrap-header>
    <template #actions>
      <StreamDisplayMetrics :frame-info="frameInfo" :image-quality="cameras.imageQuality" :streaming="cameras.streaming" />
    </template>
    <div class="grid h-full min-h-0 min-w-0 grid-rows-[auto_minmax(0,1fr)] gap-2">
      <StreamDisplayToolbar
        v-model:hidden="hidden"
        v-model:crosshair="crosshair"
        v-model:grid="grid"
        v-model:sharpness="sharpness"
        :capture-disabled="!frameInfo || saving"
        :zoom="controls"
        @capture="handleCaptureFrame"
        @histogram="histogramOpen = true"
        @zoom="handleZoom"
        @rotate="handleRotate"
      />
      <StreamDisplayViewport
        ref="viewport"
        v-model:histogram-open="histogramOpen"
        :crosshair="crosshair"
        :grid="grid"
        :sharpness="sharpness"
        :hidden="hidden"
        :roi-enabled="roiEnabled"
        :roi-editing="roiEditing"
        :roi-rect="roiRect"
        :view="view"
        @frame="frameInfo = $event"
        @resize="handleResize"
        @zoom="handleZoom"
        @pan="handlePan"
        @roi="handleRoiUpdate"
      />
    </div>
  </AppPanel>
</template>
