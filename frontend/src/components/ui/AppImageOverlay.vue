<script setup>
import crosshairIcon from '@/assets/icons/phosphor/crosshair.svg'
import AppIcon from './AppIcon.vue'

defineProps({
  grid: Boolean,
  gridSpacing: { type: Number, default: 24 },
  gridColor: { type: String, default: 'var(--hk-primary)' },
  crosshair: Object,
  crosshairLabel: String,
  region: Object,
})
</script>

<template>
  <div class="pointer-events-none absolute inset-0" :aria-hidden="!crosshairLabel">
    <div
      v-if="grid"
      class="image-grid absolute inset-0"
      :style="{ '--grid-spacing': `${gridSpacing}px`, '--grid-color': gridColor }"
    />
    <div
      v-if="crosshair"
      class="image-crosshair absolute overflow-hidden"
      :style="{
        inset: `${crosshair.insetY}px ${crosshair.insetX}px`,
        '--crosshair-x': `${crosshair.left - crosshair.insetX}px`,
        '--crosshair-y': `${crosshair.top - crosshair.insetY}px`,
      }"
    >
      <span class="crosshair-target absolute flex -translate-1/2">
        <AppIcon :src="crosshairIcon" size="xl" color="var(--hk-green-light)" />
      </span>
      <span class="crosshair-readout absolute grid grid-flow-col items-center gap-x-3 gap-y-1 whitespace-nowrap tabular-nums">
        <span><b>X</b> {{ crosshair.x }}</span>
        <span><b>Y</b> {{ crosshair.y }}</span>
        <span class="crosshair-sample">{{ crosshairLabel }}</span>
      </span>
    </div>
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

.image-crosshair {
  anchor-scope: --target;
  container-type: inline-size;
  --line: var(--hk-white) 50%, var(--hk-black) 50%;
}

/* Leave the source pixel visible through the centre of the reticle. */
.image-crosshair::before, .image-crosshair::after {
  --gap: var(--hk-black) calc(var(--axis) - 15px), transparent 0 calc(var(--axis) + 15px), var(--hk-black) 0;
  position: absolute;
  opacity: .5;
  content: '';
}
.image-crosshair::before {
  --axis: var(--crosshair-x);
  inset: var(--crosshair-y) 0 auto;
  height: 2px;
  background: linear-gradient(var(--line));
  mask: linear-gradient(to right, var(--gap));
}
.image-crosshair::after {
  --axis: var(--crosshair-y);
  inset: 0 auto 0 var(--crosshair-x);
  width: 2px;
  background: linear-gradient(to right, var(--line));
  mask: linear-gradient(var(--gap));
}

.crosshair-target {
  anchor-name: --target;
  left: var(--crosshair-x);
  top: var(--crosshair-y);
  filter: drop-shadow(0 0 1px var(--hk-black)) drop-shadow(0 1px 1px var(--hk-black));
}

.crosshair-readout {
  position-anchor: --target;
  position-area: top right;
  position-try-fallbacks: flip-inline, flip-block, flip-block flip-inline, top, bottom;
  z-index: 1;
  width: max-content;
  max-width: calc(100cqw - .5rem);
  padding: .375rem .75rem;
  border: 1px solid color-mix(in srgb, var(--hk-white) 20%, transparent);
  border-radius: .5rem;
  background: color-mix(in srgb, var(--hk-charcoal) 94%, transparent);
  color: var(--hk-white);
  box-shadow: 0 2px 6px color-mix(in srgb, var(--hk-black) 28%, transparent);
  font-size: var(--hk-font-size-panel-body);
  font-weight: 700;
  line-height: 1.4;
}
.crosshair-readout b { color: var(--hk-green-light); }
.crosshair-sample {
  border-left: 1px solid color-mix(in srgb, var(--hk-white) 25%, transparent);
  padding-left: .75rem;
}

/* Keep both coordinates together above the sample on a narrow image. */
@container (width < 16.5rem) {
  .crosshair-sample {
    grid-row: 2;
    grid-column: 1 / span 2;
    border-left: 0;
    padding-left: 0;
    white-space: normal;
  }
}
</style>
