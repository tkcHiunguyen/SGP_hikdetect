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
import sharpnessIcon from '@/assets/icons/mvs/Sharpness.png'
import stop from '@/assets/icons/mvs/stop.png'
import zoomIn from '@/assets/icons/mvs/ZoomIn.png'
import zoomOut from '@/assets/icons/mvs/ZoomOut.png'

import AppButton from '@/components/ui/AppButton.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppToolbar from '@/components/ui/AppToolbar.vue'
import AppTooltip from '@/components/ui/AppTooltip.vue'
import { useToast } from '@/components/ui/useToast.js'

const props = defineProps({ captureDisabled: Boolean, zoom: { type: Object, required: true } })
const emit = defineEmits(['capture', 'histogram', 'zoom', 'rotate'])
const cameras = useCameraStore()
const toast = useToast()
const hidden = defineModel('hidden', { type: Boolean, default: false })
const crosshair = defineModel('crosshair', { type: Boolean, default: false })
const grid = defineModel('grid', { type: Boolean, default: false })
const sharpness = defineModel('sharpness', { type: Boolean, default: false })
const viewDisabled = computed(() => props.zoom.disabled)

// Zoom toolbar actions. useViewportZoom handles both button and viewport commands.
function handleFitZoom() {
  emit('zoom', 'fit')
}

function handleZoomOut() {
  emit('zoom', 'out')
}

function handleZoomIn() {
  emit('zoom', 'in')
}

function handleActualZoom() {
  emit('zoom', 'actual')
}

// Rotate left and Rotate right by one quarter turn.
function handleRotateLeft() {
  emit('rotate', -1)
}

function handleRotateRight() {
  emit('rotate', 1)
}

// Save frame downloads the current camera canvas at its original resolution.
function handleCaptureFrame() {
  emit('capture')
}

// Show histogram opens the Live View dialog.
function handleShowHistogram() {
  emit('histogram')
}

// Start or stop acquisition and report failures without blocking the toolbar.
async function handleStreamToggle() {
  const starting = !cameras.streaming
  const result = await cameras.requestStreamToggle()
  if (result?.error) {
    toast.error({ title: starting ? 'Start stream failed' : 'Stop stream failed', message: result.error })
  }
}

// Button labels and icons. Tools without run or alternate only display a tooltip and icon.
const toolGroups = reactive([
  {
    label: 'Acquisition',
    tools: [
      // Start acquisition and Stop acquisition change the camera's streaming state.
      {
        active: computed(() => cameras.streaming),
        disabled: computed(() => !cameras.canToggleStream),
        run: handleStreamToggle,
        label: 'Start acquisition', icon: renderContinuously, motion: 'play',
        alternate: { label: 'Stop acquisition', icon: stop, motion: 'stop' },
      },
      // Hide image and Show image only toggle the local preview.
      {
        active: hidden,
        label: 'Hide image', icon: eyeClosed, motion: 'blink',
        alternate: { label: 'Show image', icon: eye, motion: 'blink' },
      },
      {
        label: 'Save frame', icon: capture, motion: 'shutter', run: handleCaptureFrame,
        disabled: computed(() => props.captureDisabled || cameras.connectionBusy),
      },
      {
        active: computed(() => cameras.isRecording),
        disabled: computed(() => !cameras.canToggleRecording),
        run: cameras.requestRecordingToggle,
        label: 'Start recording', icon: record, motion: 'pulse',
        alternate: { label: 'Stop recording', icon: stopCircle, motion: 'stop', color: 'var(--hk-danger-border)' },
      },
    ],
  },
  {
    label: 'Overlays and analysis',
    tools: [
      // Show crosshair and Show grid toggle independent viewport guides.
      {
        active: crosshair, label: 'Show crosshair', icon: crossHelperLine, motion: 'focus', disabled: viewDisabled,
        alternate: { label: 'Hide crosshair', icon: crossHelperLine, motion: 'focus' },
      },
      {
        active: grid, label: 'Show grid', icon: gridNormal, motion: 'grid', disabled: viewDisabled,
        alternate: { label: 'Hide grid', icon: gridNormal, motion: 'grid' },
      },
      {
        label: 'Show histogram', icon: histogram, motion: 'trace', disabled: viewDisabled,
        run: handleShowHistogram, popup: 'dialog',
      },
      // Show sharpness and Hide sharpness control local frame analysis.
      {
        active: sharpness, label: 'Show sharpness', icon: sharpnessIcon, motion: 'sharpen', disabled: viewDisabled,
        alternate: { label: 'Hide sharpness', icon: sharpnessIcon, motion: 'sharpen' },
      },
    ],
  },
  {
    label: 'Image adjustment',
    tools: [{ label: 'One-click adjust', icon: oneClickAdjustment, motion: 'adjust' }],
  },
  {
    label: 'Orientation',
    tools: [
      // Reset view uses the same Fit command and clears the pan offset.
      { label: 'Reset view', icon: resetImage, motion: 'reset', disabled: viewDisabled, run: handleFitZoom },
      { label: 'Rotate left 90°', icon: rotateLeft, motion: 'rotate-left', disabled: viewDisabled, run: handleRotateLeft },
      { label: 'Rotate right 90°', icon: rotateRight, motion: 'rotate-right', disabled: viewDisabled, run: handleRotateRight },
    ],
  },
  {
    label: 'Zoom',
    tools: [
      {
        label: 'Fit window', icon: fitToWindow, motion: 'fit',
        pressed: computed(() => props.zoom.isFit),
        disabled: viewDisabled, run: handleFitZoom,
      },
      {
        label: 'Zoom out', icon: zoomOut, motion: 'zoom-out',
        disabled: computed(() => !props.zoom.canZoomOut), run: handleZoomOut,
      },
      { label: 'Fit' },
      {
        label: 'Zoom in', icon: zoomIn, motion: 'zoom-in',
        disabled: computed(() => !props.zoom.canZoomIn), run: handleZoomIn,
      },
      {
        label: 'Actual size (1:1)', icon: actualSize, motion: 'focus',
        pressed: computed(() => props.zoom.isActual),
        disabled: viewDisabled, run: handleActualZoom,
      },
    ],
  },
])

// Toolbar clicks run the configured action or switch to the alternate icon and label.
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
            :text-color="tool.active || tool.pressed ? (tool.alternate?.color ?? 'var(--hk-accent-ink)') : 'var(--hk-text)'"
            hover-color="var(--hk-green-light)"
            hover-text-color="var(--hk-black)"
            :aria-labelledby="descriptionId"
            :aria-haspopup="tool.popup"
            :aria-pressed="tool.alternate ? Boolean(tool.active) : tool.pressed"
            @click="handleToolClick(tool)"
          >
            <AppIcon
              :src="tool.active ? tool.alternate.icon : tool.icon"
              :hover-motion="tool.active ? tool.alternate.motion : tool.motion"
              size="md"
            />
          </AppButton>
        </AppTooltip>
        <output v-else aria-label="Zoom level" class="min-w-10 cursor-default text-center text-[length:var(--hk-font-size-panel-body)] font-bold tabular-nums select-none">
          {{ zoom.label }}
        </output>
      </template>
    </div>
  </AppToolbar>
</template>
