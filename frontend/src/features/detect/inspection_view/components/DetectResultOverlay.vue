<script setup>
import { computed } from 'vue'

const props = defineProps({
  roi: { type: Object, default: null },
  view: { type: Object, required: true },
})

const geometry = computed(() => props.roi ? props.view.mapSourceRect(props.roi) : null)

// Mask bars cover the image area outside the ROI, matching StreamRoiOverlay.
const mask = computed(() => {
  const shape = geometry.value
  if (!shape) return []
  const { image, roi } = shape
  const right = image.left + image.width
  const bottom = image.top + image.height
  return [
    { left: image.left, top: image.top, width: image.width, height: Math.max(0, roi.top - image.top) },
    { left: image.left, top: roi.top + roi.height, width: image.width, height: Math.max(0, bottom - roi.top - roi.height) },
    { left: image.left, top: roi.top, width: Math.max(0, roi.left - image.left), height: roi.height },
    { left: roi.left + roi.width, top: roi.top, width: Math.max(0, right - roi.left - roi.width), height: roi.height },
  ]
})
</script>

<template>
  <div class="pointer-events-none absolute inset-0 overflow-hidden">
    <div
      v-for="(part, index) in mask"
      :key="index"
      class="absolute bg-black/50"
      :style="{ left: `${part.left}px`, top: `${part.top}px`, width: `${part.width}px`, height: `${part.height}px` }"
    />
    <div
      v-if="geometry"
      class="roi-box absolute"
      :style="{
        left: `${geometry.roi.left}px`,
        top: `${geometry.roi.top}px`,
        width: `${geometry.roi.width}px`,
        height: `${geometry.roi.height}px`,
      }"
    />
  </div>
</template>

<style scoped>
.roi-box {
  border: 1px dashed var(--hk-primary);
}
</style>
