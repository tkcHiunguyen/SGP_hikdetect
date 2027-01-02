<script setup>
import { computed, ref, useId } from 'vue'
import infoIcon from '@/assets/icons/phosphor/info.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppKeyValueList from '@/components/ui/AppKeyValueList.vue'
import AppTooltip from '@/components/ui/AppTooltip.vue'

const props = defineProps({
  status: { type: Object, required: true },
  badge: { type: Object, default: null },
})

const expanded = ref(false)
const panelId = useId()

const toggleTooltip = computed(() => (expanded.value ? 'Hide inspection info' : 'Show inspection info'))

function formatPercent(ratio) {
  return typeof ratio === 'number' && Number.isFinite(ratio) ? `${(ratio * 100).toFixed(1)}%` : '—'
}

function formatBand(range) {
  if (!Array.isArray(range) || range.length !== 2) return '—'
  const low = Math.ceil(range[0])
  const high = Math.floor(range[1])
  if (low > high) return `${range[0].toFixed(1)} – ${range[1].toFixed(1)}`
  return `${low} – ${high}`
}

const infoItems = computed(() => {
  const s = props.status
  const disabled = s.paperState === 'PAPER_CHECK_DISABLED'
  const hasBand = !disabled && Array.isArray(s.paperBrightnessRange)
  const confirm = !disabled ? s.paperConfirmFrames : null
  const release = !disabled ? s.paperReleaseFrames : null
  const size = !disabled ? s.paperResizeShape : null
  return [
    { label: 'Brightness Band', value: hasBand ? formatBand(s.paperBrightnessRange) : '—' },
    { label: 'Accepted Ratio', value: hasBand ? formatPercent(s.paperAcceptedRatio) : '—' },
    { label: 'Accept Threshold', value: disabled ? '—' : formatPercent(s.paperAcceptRatio) },
    {
      label: 'Confirm / Release',
      value: confirm != null && release != null ? `${confirm} / ${release} frames` : '—',
    },
    { label: 'Processed Size', value: Array.isArray(size) ? `${size[0]} × ${size[1]} px` : '—' },
    {
      label: 'Flatten',
      value: !disabled && typeof s.paperFlattenApplied === 'boolean'
        ? (s.paperFlattenApplied ? 'ON' : 'OFF')
        : '—',
    },
  ]
})

const frameReadout = computed(() => {
  const hasFrame = Number.isSafeInteger(props.status.frameIndex)
  const frame = hasFrame ? `#${props.status.frameIndex}` : '—'
  const elapsed = hasFrame && Number.isFinite(props.status.lastElapsedMs)
    ? props.status.lastElapsedMs.toFixed(2)
    : '—'
  return `Frame ${frame} · ${elapsed} ms`
})

function handleToggle() {
  expanded.value = !expanded.value
}
</script>

<template>
  <div
    class="paper-info-overlay pointer-events-none absolute top-2.5 right-2.5 z-10 flex max-w-[calc(100%-1.25rem)]
           flex-col items-end gap-2 select-none"
    @pointerdown.stop
    @wheel.stop
  >
    <AppTooltip v-slot="{ descriptionId }" :text="toggleTooltip" :above="expanded">
      <AppButton
        class="paper-info-toggle pointer-events-auto"
        :data-active="expanded || undefined"
        variant="outline"
        icon-only
        compact
        :color="expanded ? 'var(--hk-primary)' : 'var(--hk-hairline)'"
        text-color="var(--hk-white)"
        hover-color="var(--hk-white)"
        hover-text-color="var(--hk-black)"
        :aria-labelledby="descriptionId"
        :aria-expanded="expanded"
        :aria-controls="panelId"
        @click="handleToggle"
      >
        <AppIcon :src="infoIcon" size="sm" hover-motion="pop" />
      </AppButton>
    </AppTooltip>

    <Transition name="paper-info">
      <section
        v-if="expanded"
        :id="panelId"
        class="paper-info-card pointer-events-auto grid w-[min(17.5rem,100%)] cursor-default gap-2.5
               rounded-[var(--hk-radius)] px-3.5 py-3 text-[color:var(--hk-white)]"
        role="region"
        aria-label="Paper inspection info"
      >
        <header class="paper-info-header flex items-center gap-2 pb-2">
          <span
            class="paper-info-dot size-2 shrink-0 rounded-full"
            :data-tone="badge?.tone ?? 'neutral'"
            aria-hidden="true"
          />
          <h3 class="m-0 min-w-0 flex-1 truncate text-xs leading-tight font-bold tracking-wide uppercase">
            {{ badge?.label ?? 'Paper Check' }}
          </h3>
        </header>

        <AppKeyValueList :items="infoItems" inline style="row-gap: .4rem" />

        <footer class="paper-info-footer pt-2 text-[0.6875rem] font-semibold tabular-nums">
          {{ frameReadout }}
        </footer>
      </section>
    </Transition>
  </div>
</template>

<style scoped>
.paper-info-toggle.app-button {
  flex: 0 0 2rem;
  width: 2rem;
  height: 2rem;
  border-width: 1px;
  background: color-mix(in srgb, var(--hk-charcoal) 92%, transparent);
}

.paper-info-toggle.app-button[data-active] {
  border-color: var(--hk-primary);
  background: var(--hk-primary);
  color: var(--hk-white);
}

@media (hover: hover) {
  .paper-info-toggle.app-button:enabled:hover {
    border-color: var(--hk-white);
    background: var(--hk-white);
    color: var(--hk-black);
  }
}

.paper-info-card {
  --hk-text-muted: color-mix(in srgb, var(--hk-white) 72%, transparent);
  border: 1px solid var(--hk-hairline);
  border-block-start: 2px solid var(--hk-primary);
  background: color-mix(in srgb, var(--hk-charcoal) 94%, transparent);
  box-shadow: var(--hk-popover-shadow);
}

.paper-info-header {
  border-block-end: 1px solid color-mix(in srgb, var(--hk-white) 14%, transparent);
}

.paper-info-footer {
  border-block-start: 1px solid color-mix(in srgb, var(--hk-white) 14%, transparent);
  color: color-mix(in srgb, var(--hk-white) 72%, transparent);
}

.paper-info-dot {
  background: var(--hk-text-muted);
}

.paper-info-dot[data-tone='ok'] {
  background: var(--hk-primary);
}

.paper-info-dot[data-tone='danger'] {
  background: var(--hk-danger-solid);
}

.paper-info-dot[data-tone='warning'] {
  background: var(--hk-toast-warning);
}

.paper-info-enter-active,
.paper-info-leave-active {
  transition: opacity var(--hk-motion-fast) ease, transform var(--hk-motion-fast) var(--hk-motion-ease-out);
}

.paper-info-enter-from,
.paper-info-leave-to {
  opacity: 0;
  transform: translate3d(0, -6px, 0);
}

@media (prefers-reduced-motion: reduce) {
  .paper-info-enter-active,
  .paper-info-leave-active {
    transition-duration: 0.01ms;
  }
}
</style>
