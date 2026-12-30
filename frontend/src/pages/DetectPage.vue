<script setup>
import { onActivated, onMounted, shallowRef } from 'vue'
import { useViewportZoom } from '@/composables/useViewportZoom.js'
import DetectHeader from '@/features/detect/detect_header/DetectHeader.vue'
import DetectDisplay from '@/features/detect/inspection_view/DetectDisplay.vue'
import DetectDetail from '@/features/detect/results_panel/DetectDetail.vue'
import DetectEventStrip from '@/features/detect/results_panel/DetectEventStrip.vue'
import { useDetectStore } from '@/stores/detectStore.js'

const detect = useDetectStore()
const frameInfo = shallowRef(null)
// Share zoom, pan and viewport bounds between DetectHeader and Inspection View.
const { controls, view, handleZoom, handlePan, handleResize } = useViewportZoom(frameInfo)

function handleFrame(frame) {
  frameInfo.value = frame
}

// Hydrate initial detection status and configuration when opening the Detect page.
function ensureInitialDetectionState() {
  if (!detect.configuration) void detect.requestLoadInitial()
}

onMounted(ensureInitialDetectionState)
onActivated(ensureInitialDetectionState)
</script>

<template>
  <section
    class="grid min-h-0 min-w-0 grid-rows-[auto_minmax(0,1fr)_11rem] gap-2 p-2"
    aria-label="Detect"
  >
    <DetectHeader :zoom="controls" @zoom="handleZoom" />

    <div class="grid min-h-0 min-w-0 grid-cols-[minmax(0,1fr)_20rem] gap-2">
      <DetectDisplay
        :view="view"
        @frame="handleFrame"
        @resize="handleResize"
        @zoom="handleZoom"
        @pan="handlePan"
      />
      <DetectDetail />
    </div>

    <DetectEventStrip />
  </section>
</template>
