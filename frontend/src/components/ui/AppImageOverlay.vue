<script setup>
defineProps({
  grid: Boolean,
  gridSpacing: { type: Number, default: 24 },
  gridColor: { type: String, default: 'var(--hk-primary)' },
  crosshair: Boolean,
  region: Object,
})
</script>

<template>
  <div class="pointer-events-none absolute inset-0" aria-hidden="true">
    <div
      v-if="grid"
      class="image-grid absolute inset-0"
      :style="{ '--grid-spacing': `${gridSpacing}px`, '--grid-color': gridColor }"
    />
    <div v-if="crosshair" class="image-crosshair absolute inset-0" />
    <div
      v-if="region"
      class="absolute border-2 border-solid border-[var(--hk-primary)]"
      :style="{
        left: `${region.x}%`, top: `${region.y}%`,
        width: `${region.width}%`, height: `${region.height}%`,
      }"
    />
  </div>
</template>

<style scoped>
.image-grid {
  background-image: linear-gradient(to right, var(--grid-color) 1px, transparent 1px),
    linear-gradient(to bottom, var(--grid-color) 1px, transparent 1px);
  background-size: var(--grid-spacing) var(--grid-spacing);
  opacity: .55;
}

.image-crosshair::before, .image-crosshair::after {
  position: absolute;
  background: var(--hk-white);
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--hk-black) 45%, transparent);
  content: '';
}
.image-crosshair::before { inset: 50% 0 auto; height: 1px; }
.image-crosshair::after { inset: 0 auto 0 50%; width: 1px; }
</style>
