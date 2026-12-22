<script setup>
import { ref, shallowRef } from 'vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import StreamDisplayMetrics from './components/StreamDisplayMetrics.vue'
import StreamDisplayToolbar from './components/StreamDisplayToolbar.vue'
import StreamDisplayViewport from './components/StreamDisplayViewport.vue'
import { useViewportZoom } from './useViewportZoom.js'

const hidden = ref(false)
const frameInfo = shallowRef(null)
// The toolbar and viewport share the current preview's zoom, pan and rotation.
const { controls, view, handleZoom, handleRotate, handlePan, handleResize } = useViewportZoom(frameInfo)
</script>

<template>
  <AppPanel title="Live View" title-tag="h2" title-id="stream-display-title" wrap-header>
    <template #actions>
      <StreamDisplayMetrics :frame-info="frameInfo" />
    </template>
    <div class="grid h-full min-h-0 min-w-0 grid-rows-[auto_minmax(0,1fr)] gap-2">
      <StreamDisplayToolbar v-model:hidden="hidden" :zoom="controls" @zoom="handleZoom" @rotate="handleRotate" />
      <StreamDisplayViewport
        :hidden="hidden"
        :view="view"
        @frame="frameInfo = $event"
        @resize="handleResize"
        @zoom="handleZoom"
        @pan="handlePan"
      />
    </div>
  </AppPanel>
</template>
