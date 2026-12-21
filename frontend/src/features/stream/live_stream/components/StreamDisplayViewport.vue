<script setup>
import { computed, ref, useTemplateRef } from 'vue'
import { useCameraStore } from '@/stores/cameraStore.js'
import { useCameraPreview } from '../useCameraPreview.js'
import fullscreenIcon from '@/assets/icons/material/fullscreen.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppImageOverlay from '@/components/ui/AppImageOverlay.vue'
import AppTooltip from '@/components/ui/AppTooltip.vue'
import AppViewport from '@/components/ui/AppViewport.vue'

const props = defineProps({ hidden: Boolean })
const emit = defineEmits(['frame'])
const cameras = useCameraStore()
const viewport = useTemplateRef('viewport')
const hidden = computed(() => props.hidden)
const isFullscreen = ref(false)
const fullscreenLabel = computed(() => isFullscreen.value ? 'Exit fullscreen' : 'Fullscreen display')
const { deviceId, hasFrame, loading, stopping } = useCameraPreview(cameras, hidden, viewport, emit)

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
    @fullscreenchange="handleFullscreenChange"
    @keydown.esc="isFullscreen && handleFullscreen()"
  >
    <AppImageOverlay v-if="!hasFrame" grid :grid-spacing="48" grid-color="var(--hk-viewport-grid)" />
    <AppTooltip v-slot="{ descriptionId }" :text="fullscreenLabel" above class="absolute right-2 bottom-2">
      <AppButton
        variant="ghost"
        icon-only
        text-color="var(--hk-text)"
        hover-color="var(--hk-green-light)"
        hover-text-color="var(--hk-black)"
        :aria-labelledby="descriptionId"
        @click="handleFullscreen"
      >
        <AppIcon :src="fullscreenIcon" size="lg" />
      </AppButton>
    </AppTooltip>
  </AppViewport>
  <AppDialog loading :open="loading || stopping" :title="stopping ? 'Stopping camera stream' : 'Loading camera stream'" />
</template>
