<script setup>
import { computed } from 'vue'
import slidersIcon from '@/assets/icons/phosphor/sliders-horizontal.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import AppStatusBadge from '@/components/ui/AppStatusBadge.vue'
import AppTooltip from '@/components/ui/AppTooltip.vue'
import { useDetectHeader } from './useDetectHeader.js'

const props = defineProps({ zoom: { type: Object, required: true } })
const emit = defineEmits(['zoom', 'open-config', 'open-reference'])

const {
  detect,
  inputFpsText,
  processFpsText,
  handleToggleGrid,
} = useDetectHeader()

const viewDisabled = computed(() => props.zoom.disabled)

// Viewport overlay and zoom toolbar actions, matching StreamDisplayToolbar behavior.
function handleFitZoom() {
  emit('zoom', 'fit')
}

function handleActualZoom() {
  emit('zoom', 'actual')
}

// Header modal triggers.
function handleOpenReference() {
  emit('open-reference')
}

function handleOpenConfig() {
  emit('open-config')
}
</script>

<template>
  <AppPanel aria-label="Detect header">
    <div class="detect-header grid min-w-0 items-center gap-3">
      <div aria-hidden="true" />

      <div class="grid min-w-0 gap-1.5">
        <div class="flex min-w-0 items-center gap-3">
          <div class="min-w-0 flex-1">
            <h1 class="m-0 text-xs leading-tight font-bold tracking-wide uppercase text-[color:var(--hk-text)]">
              Inspection Image
            </h1>
          </div>
          <div class="flex shrink-0 items-center gap-1.5" role="group" aria-label="Viewport controls">
            <AppTooltip v-slot="{ descriptionId }" :text="detect.showGrid ? 'Hide grid' : 'Show grid'">
              <AppButton
                compact
                variant="outline"
                :disabled="viewDisabled"
                :color="detect.showGrid ? 'var(--hk-primary)' : 'var(--hk-hairline)'"
                :text-color="detect.showGrid ? 'var(--hk-accent-ink)' : 'var(--hk-text)'"
                hover-color="var(--hk-green-light)"
                hover-text-color="var(--hk-black)"
                :aria-pressed="Boolean(detect.showGrid)"
                :aria-describedby="descriptionId"
                @click="handleToggleGrid"
              >
                Grid
              </AppButton>
            </AppTooltip>
            <AppTooltip v-slot="{ descriptionId }" text="Fit window">
              <AppButton
                compact
                variant="outline"
                :disabled="viewDisabled"
                :color="zoom.isFit ? 'var(--hk-primary)' : 'var(--hk-hairline)'"
                :text-color="zoom.isFit ? 'var(--hk-accent-ink)' : 'var(--hk-text)'"
                hover-color="var(--hk-green-light)"
                hover-text-color="var(--hk-black)"
                :aria-pressed="zoom.isFit"
                :aria-describedby="descriptionId"
                @click="handleFitZoom"
              >
                Fit
              </AppButton>
            </AppTooltip>
            <AppTooltip v-slot="{ descriptionId }" text="Actual size (1:1)">
              <AppButton
                compact
                variant="outline"
                :disabled="viewDisabled"
                :color="zoom.isActual ? 'var(--hk-primary)' : 'var(--hk-hairline)'"
                :text-color="zoom.isActual ? 'var(--hk-accent-ink)' : 'var(--hk-text)'"
                hover-color="var(--hk-green-light)"
                hover-text-color="var(--hk-black)"
                :aria-pressed="zoom.isActual"
                :aria-describedby="descriptionId"
                @click="handleActualZoom"
              >
                1:1
              </AppButton>
            </AppTooltip>
          </div>
        </div>

        <div
          class="grid grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)_minmax(0,1.1fr)] items-center
                 divide-x divide-[var(--hk-hairline)] border-y border-[var(--hk-hairline)] py-1"
        >
          <div class="flex min-w-0 items-center pr-2">
            <AppStatusBadge label="Status" />
          </div>
          <div class="flex min-w-0 items-center justify-center px-2 text-xs font-bold text-[color:var(--hk-accent-ink)] tabular-nums select-none">
            <AppTooltip text="Frames received from the camera per second">
              <span class="truncate">{{ inputFpsText }}</span>
            </AppTooltip>
          </div>
          <div class="flex min-w-0 items-center justify-center pl-2 text-xs font-bold text-[color:var(--hk-accent-ink)] tabular-nums select-none">
            <AppTooltip text="Completed Live Detect frames per second">
              <span class="truncate">{{ processFpsText }}</span>
            </AppTooltip>
          </div>
        </div>

        <div class="grid grid-cols-[1.15fr_1fr_1.25fr] gap-2">
          <AppButton compact variant="outline" color="var(--hk-hairline)" @click="handleOpenReference">
            Spot reference
          </AppButton>
          <AppButton compact variant="outline" color="var(--hk-hairline)" @click="handleOpenConfig">
            <AppIcon :src="slidersIcon" size="sm" hover-motion="adjust" />
            Config
          </AppButton>
          <AppButton compact>Start Detect</AppButton>
        </div>
      </div>
    </div>
  </AppPanel>
</template>

<style scoped>
.detect-header {
  grid-template-columns: minmax(0, 1fr) minmax(27rem, 34rem);
}

@media (max-width: 1024px) {
  .detect-header {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
