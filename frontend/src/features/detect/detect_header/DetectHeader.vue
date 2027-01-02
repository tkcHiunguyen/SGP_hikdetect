<script setup>
import { computed, onDeactivated, ref } from 'vue'
import actualSize from '@/assets/icons/mvs/ActualSize.png'
import fitToWindow from '@/assets/icons/mvs/FitToWindow.png'
import gridNormal from '@/assets/icons/mvs/ic_grid_normal.png'
import crosshairIcon from '@/assets/icons/phosphor/crosshair.svg'
import playIcon from '@/assets/icons/phosphor/play.svg'
import slidersIcon from '@/assets/icons/phosphor/sliders-horizontal.svg'
import stopIcon from '@/assets/icons/phosphor/stop.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import AppStatusBadge from '@/components/ui/AppStatusBadge.vue'
import AppTooltip from '@/components/ui/AppTooltip.vue'
import DetectConfigModal from './components/DetectConfigModal.vue'
import { useDetectHeader } from './useDetectHeader.js'

const props = defineProps({ zoom: { type: Object, required: true } })
const emit = defineEmits(['zoom'])
const configOpen = ref(false)

const {
  detect,
  inputFpsText,
  processFpsText,
  elapsedMsText,
  frameIndexText,
  statusBadge,
  toggleDisabled,
  toggleLoading,
  toggleLoadingLabel,
  handleToggleGrid,
  handleToggleDetect,
} = useDetectHeader()

const viewDisabled = computed(() => props.zoom.disabled)

// Viewport overlay and zoom toolbar actions, matching StreamDisplayToolbar behavior.
function handleFitZoom() {
  emit('zoom', 'fit')
}

function handleActualZoom() {
  emit('zoom', 'actual')
}

function handleOpenConfig() {
  configOpen.value = true
}

onDeactivated(() => {
  configOpen.value = false
})
</script>

<template>
  <AppPanel aria-label="Detect header">
    <div class="detect-header grid min-w-0 items-center gap-3">
      <div aria-hidden="true" />

      <div class="grid min-w-0 gap-2">
        <div class="flex min-w-0 items-center gap-2">
          <AppStatusBadge
            class="detect-status min-h-[var(--hk-compact-control-height)] min-w-[5.25rem] justify-center"
            :data-state="statusBadge.label.toLowerCase()"
            :label="statusBadge.label"
            :tone="statusBadge.tone"
          />
          <div
            class="detect-metrics grid min-h-[var(--hk-compact-control-height)] min-w-0 flex-1 items-stretch
                   divide-x divide-[var(--hk-hairline)] rounded-[var(--hk-radius)] border border-[var(--hk-hairline)]
                   bg-[var(--hk-viewport-bg)] text-[0.6875rem] font-bold tabular-nums select-none"
          >
            <span class="detect-metric-cell detect-metric-accent flex min-w-0 items-center justify-center px-1.5">
              <AppTooltip v-slot="{ descriptionId }" text="Frames received from the camera per second">
                <span class="whitespace-nowrap" :aria-describedby="descriptionId">{{ inputFpsText }}</span>
              </AppTooltip>
            </span>
            <span class="detect-metric-cell detect-metric-accent flex min-w-0 items-center justify-center px-1.5">
              <AppTooltip v-slot="{ descriptionId }" text="Completed Live Detect frames per second">
                <span class="whitespace-nowrap" :aria-describedby="descriptionId">{{ processFpsText }}</span>
              </AppTooltip>
            </span>
            <span class="detect-metric-cell flex min-w-0 items-center justify-center px-1.5">
              <AppTooltip v-slot="{ descriptionId }" text="Processing time of the latest frame">
                <span class="whitespace-nowrap" :aria-describedby="descriptionId">{{ elapsedMsText }}</span>
              </AppTooltip>
            </span>
            <span class="detect-metric-cell flex min-w-0 items-center justify-center px-1.5">
              <AppTooltip v-slot="{ descriptionId }" text="Current processed camera frame number">
                <span class="whitespace-nowrap" :aria-describedby="descriptionId">{{ frameIndexText }}</span>
              </AppTooltip>
            </span>
          </div>
          <div class="flex shrink-0 items-center gap-1" role="group" aria-label="Viewport controls">
            <AppTooltip v-slot="{ descriptionId }" :text="detect.showGrid ? 'Hide grid' : 'Show grid'">
              <AppButton
                class="detect-tool-btn"
                variant="ghost"
                icon-only
                :disabled="viewDisabled"
                :text-color="detect.showGrid ? 'var(--hk-accent-ink)' : 'var(--hk-text)'"
                hover-color="var(--hk-white)"
                hover-text-color="var(--hk-black)"
                :aria-labelledby="descriptionId"
                :aria-pressed="Boolean(detect.showGrid)"
                @click="handleToggleGrid"
              >
                <AppIcon :src="gridNormal" hover-motion="grid" size="md" />
              </AppButton>
            </AppTooltip>
            <AppTooltip v-slot="{ descriptionId }" text="Fit window">
              <AppButton
                class="detect-tool-btn"
                variant="ghost"
                icon-only
                :disabled="viewDisabled"
                :text-color="zoom.isFit ? 'var(--hk-accent-ink)' : 'var(--hk-text)'"
                hover-color="var(--hk-white)"
                hover-text-color="var(--hk-black)"
                :aria-labelledby="descriptionId"
                :aria-pressed="zoom.isFit"
                @click="handleFitZoom"
              >
                <AppIcon :src="fitToWindow" hover-motion="fit" size="md" />
              </AppButton>
            </AppTooltip>
            <AppTooltip v-slot="{ descriptionId }" text="Actual size (1:1)">
              <AppButton
                class="detect-tool-btn"
                variant="ghost"
                icon-only
                :disabled="viewDisabled"
                :text-color="zoom.isActual ? 'var(--hk-accent-ink)' : 'var(--hk-text)'"
                hover-color="var(--hk-white)"
                hover-text-color="var(--hk-black)"
                :aria-labelledby="descriptionId"
                :aria-pressed="zoom.isActual"
                @click="handleActualZoom"
              >
                <AppIcon :src="actualSize" hover-motion="focus" size="md" />
              </AppButton>
            </AppTooltip>
          </div>
        </div>

        <div class="grid grid-cols-3 gap-2">
          <AppButton
            class="detect-sec-btn"
            compact
            variant="outline"
            color="var(--hk-hairline)"
            text-color="var(--hk-text)"
            hover-color="var(--hk-white)"
            hover-text-color="var(--hk-black)"
          >
            <AppIcon :src="crosshairIcon" size="sm" color="var(--hk-primary)" hover-motion="focus" />
            Spot reference
          </AppButton>
          <AppButton
            class="detect-sec-btn"
            compact
            variant="outline"
            color="var(--hk-hairline)"
            text-color="var(--hk-text)"
            hover-color="var(--hk-white)"
            hover-text-color="var(--hk-black)"
            @click="handleOpenConfig"
          >
            <AppIcon :src="slidersIcon" size="sm" color="var(--hk-primary)" hover-motion="adjust" />
            Config
          </AppButton>
          <AppButton
            :class="detect.isRunning ? 'detect-stop-btn' : 'detect-start-btn'"
            compact
            :variant="detect.isRunning ? 'danger' : 'primary'"
            :color="detect.isRunning ? 'var(--hk-danger-solid)' : 'var(--hk-primary)'"
            :text-color="detect.isRunning ? 'var(--hk-white)' : 'var(--hk-black)'"
            :hover-color="'var(--hk-white)'"
            :hover-text-color="'var(--hk-black)'"
            :disabled="toggleDisabled"
            :loading="toggleLoading"
            :loading-label="toggleLoadingLabel"
            @click="handleToggleDetect"
          >
            <AppIcon
              :src="detect.isRunning ? stopIcon : playIcon"
              size="sm"
              :hover-motion="detect.isRunning ? 'stop' : 'play'"
            />
            {{ detect.isRunning ? 'Stop Detect' : 'Start Detect' }}
          </AppButton>
        </div>
      </div>
    </div>
    <DetectConfigModal v-model:open="configOpen" />
  </AppPanel>
</template>

<style scoped>
.detect-header {
  grid-template-columns: minmax(0, 1fr) minmax(31rem, 35rem);
}

.detect-status.status-badge {
  border-color: var(--hk-hairline);
  border-left: 3px solid var(--hk-primary);
  background-color: var(--hk-viewport-bg);
  color: var(--hk-text);
}

.detect-status.status-badge[data-state='running'] {
  border-color: var(--hk-primary);
  border-left-color: var(--hk-primary);
  background-color: var(--hk-primary);
  color: var(--hk-white);
}

.detect-status.status-badge[data-state='pending'] {
  border-color: var(--hk-toast-warning);
  border-left-color: var(--hk-toast-warning);
  background-color: var(--hk-toast-warning);
  color: var(--hk-white);
}

.detect-status.status-badge[data-state='error'] {
  border-color: var(--hk-danger-border);
  border-left-color: var(--hk-danger-border);
  color: var(--hk-danger-text);
}

.detect-metrics {
  grid-template-columns: 1.05fr 1.2fr 0.7fr 1.05fr;
}

.detect-metric-cell {
  color: var(--hk-text);
  cursor: default;
  transition: background-color var(--hk-motion-fast), color var(--hk-motion-fast), box-shadow var(--hk-motion-fast);
}

.detect-metric-accent {
  color: var(--hk-accent-ink);
}

.detect-metric-cell:first-child {
  border-radius: calc(var(--hk-radius) - 1px) 0 0 calc(var(--hk-radius) - 1px);
}

.detect-metric-cell:last-child {
  border-radius: 0 calc(var(--hk-radius) - 1px) calc(var(--hk-radius) - 1px) 0;
}

.detect-sec-btn.app-button[data-variant='outline'] {
  border-width: 1px;
  border-left: 3px solid var(--hk-primary);
  background-color: var(--hk-surface-soft);
}

.detect-stop-btn.app-button[data-variant='danger'] {
  border-width: 1px;
  border-color: var(--hk-danger-solid);
  background-color: var(--hk-danger-solid);
  color: var(--hk-white);
}

.detect-stop-btn :deep(.app-icon) {
  color: var(--hk-white);
}

@media (hover: hover) {
  .detect-metric-cell:hover {
    background-color: var(--hk-white);
    color: var(--hk-black);
    box-shadow: inset 0 -3px 0 0 var(--hk-primary);
  }

  .detect-tool-btn.app-button:enabled:hover {
    border-color: var(--hk-primary);
  }

  .detect-sec-btn.app-button[data-variant='outline']:enabled:hover {
    border-color: var(--hk-primary);
    background-color: var(--hk-white);
    color: var(--hk-black);
  }

  .detect-start-btn.app-button:enabled:hover {
    border-color: var(--hk-primary);
  }

  .detect-start-btn.app-button:enabled:hover :deep(.app-icon) {
    color: var(--hk-primary);
  }

  .detect-stop-btn.app-button[data-variant='danger']:enabled:hover {
    border-color: var(--hk-danger-solid);
    background-color: var(--hk-white);
    color: var(--hk-black);
  }

  .detect-stop-btn.app-button[data-variant='danger']:enabled:hover :deep(.app-icon) {
    color: var(--hk-danger-solid);
  }
}

@media (max-width: 1024px) {
  .detect-header {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
