<script setup>
import { useTemplateRef } from 'vue'

defineProps({
  src: String, alt: String, live: Boolean, hasFrame: Boolean,
  transform: String, pixelated: Boolean, canPan: Boolean, customCursor: Boolean,
})
// Live View draws into this canvas. Zoom and pan are applied through the display props.
const surface = useTemplateRef('surface')
defineExpose({ surface })
</script>

<template>
  <div
    :class="{
      'touch-pinch-zoom select-none': canPan,
      'cursor-grab active:cursor-grabbing': canPan && !customCursor,
      'cursor-none': customCursor,
    }"
    class="relative grid min-h-0 min-w-0 place-items-center overflow-hidden
           rounded-[var(--hk-radius)] border border-solid border-[var(--hk-hairline)]
           bg-[var(--hk-viewport-bg)] [&:fullscreen]:rounded-none [&:fullscreen]:border-0"
  >
    <div v-if="src" class="relative max-h-full max-w-full">
      <img :src="src" :alt="alt ?? ''" class="block max-h-full max-w-full object-contain" />
      <slot name="overlay" />
    </div>
    <template v-else>
      <slot name="background" />
      <canvas
        v-if="live"
        v-show="hasFrame"
        ref="surface"
        role="img"
        :aria-label="alt"
        :style="{ transform, imageRendering: pixelated ? 'pixelated' : undefined }"
        class="pointer-events-none absolute inset-0 size-full object-contain"
      />
      <slot name="overlay" />
      <slot />
    </template>
  </div>
</template>
