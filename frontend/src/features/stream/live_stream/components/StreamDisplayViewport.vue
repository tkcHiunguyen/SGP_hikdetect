<script setup>
import { computed, ref, useTemplateRef, watch } from 'vue'
import { openCameraStream } from '@/services/camera/cameraStreamSocket.js'
import { useCameraStore } from '@/stores/cameraStore.js'
import { useFrameRenderer } from '../useFrameRenderer.js'
import fullscreenIcon from '@/assets/icons/material/fullscreen.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppImageOverlay from '@/components/ui/AppImageOverlay.vue'
import AppViewport from '@/components/ui/AppViewport.vue'

const props = defineProps({ hidden: Boolean })
const emit = defineEmits(['frame'])
const cameras = useCameraStore()
const deviceId = computed(() => cameras.streaming && !props.hidden ? cameras.connectedDeviceId : null)
const viewport = useTemplateRef('viewport')
const hasFrame = ref(false)
const isFullscreen = ref(false)
const fullscreenLabel = computed(() => isFullscreen.value ? 'Exit fullscreen' : 'Fullscreen display')

function clearFrame() {
  hasFrame.value = false
  emit('frame', null)
}

watch([deviceId, () => viewport.value?.surface], ([id, canvas], _, onCleanup) => {
  clearFrame()
  if (!id || !canvas) return
  let draw
  onCleanup(openCameraStream(id, (info, pixels) => {
    draw ??= useFrameRenderer(canvas)
    draw(info, pixels)
    hasFrame.value = true
    emit('frame', info)
  }, clearFrame))
}, { flush: 'post' })

function handleFullscreenChange(event) {
  isFullscreen.value = document.fullscreenElement === event.currentTarget
}

async function handleFullscreen() {
  const element = viewport.value.$el
  try {
    if (document.fullscreenElement === element) await document.exitFullscreen()
    else await element.requestFullscreen()
  } catch (error) {
    console.log('[StreamViewport] fullscreen failed', error)
  }
}
</script>

<template>
  <AppViewport
    ref="viewport"
    :live="!!deviceId"
    :has-frame="hasFrame"
    alt="Live camera image"
    role="region"
    aria-label="Stream viewport"
    class="rounded-[var(--hk-radius)] border border-solid border-[var(--hk-hairline)]
           bg-[var(--hk-viewport-bg)] [&:fullscreen]:rounded-none [&:fullscreen]:border-0"
    @fullscreenchange="handleFullscreenChange"
    @keydown.esc="isFullscreen && handleFullscreen()"
  >
    <AppImageOverlay v-if="!hasFrame" grid :grid-spacing="48" grid-color="var(--hk-viewport-grid)" />
    <AppButton
      variant="ghost"
      icon-only
      text-color="var(--hk-text)"
      hover-color="var(--hk-green-light)"
      hover-text-color="var(--hk-black)"
      :aria-label="fullscreenLabel"
      :title="fullscreenLabel"
      class="absolute right-2 bottom-2"
      @click="handleFullscreen"
    >
      <AppIcon :src="fullscreenIcon" size="lg" />
    </AppButton>
  </AppViewport>
</template>
