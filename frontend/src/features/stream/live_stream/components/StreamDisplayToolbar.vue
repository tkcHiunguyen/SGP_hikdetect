<script setup>
import { computed, reactive } from 'vue'
import { useCameraStore } from '@/stores/cameraStore.js'
import resetImage from '@/assets/icons/material/reset_image.svg'
import rotateLeft from '@/assets/icons/material/rotate_left.svg'
import rotateRight from '@/assets/icons/material/rotate_right.svg'
import stopCircle from '@/assets/icons/material/stop_circle.svg'
import eye from '@/assets/icons/phosphor/eye.svg'
import eyeClosed from '@/assets/icons/phosphor/eye-closed.svg'
import actualSize from '@/assets/icons/mvs/ActualSize.png'
import capture from '@/assets/icons/mvs/capture.png'
import crossHelperLine from '@/assets/icons/mvs/crossHelperLine.png'
import fitToWindow from '@/assets/icons/mvs/FitToWindow.png'
import gridNormal from '@/assets/icons/mvs/ic_grid_normal.png'
import histogram from '@/assets/icons/mvs/ic_histogram_normal.png'
import oneClickAdjustment from '@/assets/icons/mvs/ic_oneclickadjustment_normal.png'
import record from '@/assets/icons/mvs/record.png'
import renderContinuously from '@/assets/icons/mvs/render_tool_run_continuously.png'
import sharpness from '@/assets/icons/mvs/Sharpness.png'
import stop from '@/assets/icons/mvs/stop.png'
import zoomIn from '@/assets/icons/mvs/ZoomIn.png'
import zoomOut from '@/assets/icons/mvs/ZoomOut.png'

import AppButton from '@/components/ui/AppButton.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppToolbar from '@/components/ui/AppToolbar.vue'
import AppTooltip from '@/components/ui/AppTooltip.vue'

const cameras = useCameraStore()
const hidden = defineModel('hidden', { type: Boolean, default: false })

const toolGroups = reactive([
  {
    label: 'Acquisition',
    tools: [
      {
        active: computed(() => cameras.streaming),
        disabled: computed(() => !cameras.connectedDeviceId || cameras.connectionBusy),
        run: cameras.requestStreamToggle,
        label: 'Start acquisition', icon: renderContinuously, motion: 'play',
        alternate: { label: 'Stop acquisition', icon: stop, motion: 'stop' },
      },
      {
        active: hidden,
        label: 'Hide image', icon: eyeClosed, motion: 'blink',
        alternate: { label: 'Show image', icon: eye, motion: 'blink' },
      },
      { label: 'Save frame', icon: capture, motion: 'shutter' },
      {
        label: 'Start recording', icon: record, motion: 'pulse',
        alternate: { label: 'Stop recording', icon: stopCircle, motion: 'stop', color: 'var(--hk-danger-border)' },
      },
    ],
  },
  {
    label: 'Overlays and analysis',
    tools: [
      { label: 'Show crosshair', icon: crossHelperLine, motion: 'focus' },
      { label: 'Show grid', icon: gridNormal, motion: 'grid' },
      { label: 'Show histogram', icon: histogram, motion: 'trace' },
      { label: 'Show sharpness', icon: sharpness, motion: 'sharpen' },
    ],
  },
  {
    label: 'Image adjustment',
    tools: [{ label: 'One-click adjust', icon: oneClickAdjustment, motion: 'adjust' }],
  },
  {
    label: 'Orientation',
    tools: [
      { label: 'Reset view', icon: resetImage, motion: 'reset' },
      { label: 'Rotate left 90°', icon: rotateLeft, motion: 'rotate-left' },
      { label: 'Rotate right 90°', icon: rotateRight, motion: 'rotate-right' },
    ],
  },
  {
    label: 'Zoom',
    tools: [
      { label: 'Fit window', icon: fitToWindow, color: 'var(--hk-accent-ink)', motion: 'fit' },
      { label: 'Zoom out', icon: zoomOut, motion: 'zoom-out' },
      { label: 'Fit' },
      { label: 'Zoom in', icon: zoomIn, motion: 'zoom-in' },
      { label: 'Actual size (1:1)', icon: actualSize, motion: 'focus' },
    ],
  },
])

function handleToolClick(tool) {
  if (tool.run) return tool.run()
  if (tool.alternate) tool.active = !tool.active
}
</script>

<template>
  <AppToolbar label="Stream display toolbar" role="toolbar" class="min-h-[var(--hk-control-height)]">
    <div
      v-for="group in toolGroups"
      :key="group.label"
      role="group"
      :aria-label="group.label"
      class="flex max-w-full flex-wrap items-center gap-1 border-e border-[var(--hk-hairline)] pe-2 last:ms-auto last:border-0 last:pe-0"
    >
      <template v-for="tool in group.tools" :key="tool.label">
        <AppTooltip v-if="tool.icon" v-slot="{ descriptionId }" :text="tool.active ? tool.alternate.label : tool.label">
          <AppButton
            variant="ghost"
            icon-only
            :disabled="tool.disabled"
            :text-color="tool.active ? (tool.alternate.color ?? 'var(--hk-accent-ink)') : (tool.color ?? 'var(--hk-text)')"
            hover-color="var(--hk-green-light)"
            hover-text-color="var(--hk-black)"
            :aria-labelledby="descriptionId"
            :aria-pressed="tool.alternate ? Boolean(tool.active) : undefined"
            @click="handleToolClick(tool)"
          >
            <AppIcon
              :src="tool.active ? tool.alternate.icon : tool.icon"
              :hover-motion="tool.active ? tool.alternate.motion : tool.motion"
              size="md"
            />
          </AppButton>
        </AppTooltip>
        <span v-else class="min-w-9 cursor-default text-center text-[length:var(--hk-font-size-panel-body)] font-bold select-none">
          {{ tool.label }}
        </span>
      </template>
    </div>
  </AppToolbar>
</template>
