<script setup>
import { computed, nextTick, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import retakeIcon from '@/assets/icons/phosphor/arrows-clockwise.svg'
import cameraIcon from '@/assets/icons/phosphor/camera.svg'
import warningIcon from '@/assets/icons/phosphor/warning.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppModal from '@/components/ui/AppModal.vue'
import AppSpinner from '@/components/ui/AppSpinner.vue'

const MIN_CROP_PX = 8
const STAGE_PADDING_PX = 12

const props = defineProps({
  snapshot: { type: Object, default: null },
  loading: Boolean,
  saving: Boolean,
  error: { type: String, default: '' },
  cameraConnected: Boolean,
})
const emit = defineEmits(['retake', 'apply', 'refuse', 'selection-start'])
const open = defineModel('open', { type: Boolean, default: false })

const stageEl = useTemplateRef('stageEl')
const stageSize = ref({ width: 0, height: 0 })
const crop = ref(null)
const drawing = ref(null)
const imageLoadFailed = ref(false)
let resizeObserver = null

const imageBox = computed(() => {
  const snap = props.snapshot
  const { width: stageW, height: stageH } = stageSize.value
  if (!snap?.width || !snap?.height || stageW <= STAGE_PADDING_PX * 2 || stageH <= STAGE_PADDING_PX * 2) return null
  const availW = stageW - STAGE_PADDING_PX * 2
  const availH = stageH - STAGE_PADDING_PX * 2
  const scale = Math.min(availW / snap.width, availH / snap.height)
  const width = snap.width * scale
  const height = snap.height * scale
  return {
    left: (stageW - width) / 2,
    top: (stageH - height) / 2,
    width,
    height,
    scale,
  }
})

const hasSelection = computed(() => Boolean(crop.value && crop.value.width > 0 && crop.value.height > 0))
const isCropTooSmall = computed(() => hasSelection.value && (crop.value.width < MIN_CROP_PX || crop.value.height < MIN_CROP_PX))
const isCropValid = computed(() => Boolean(crop.value && crop.value.width >= MIN_CROP_PX && crop.value.height >= MIN_CROP_PX))

const strokeUnit = computed(() => {
  const snap = props.snapshot
  if (!snap?.width || !snap?.height) return 1
  return Math.max(1, Math.max(snap.width, snap.height) / 560)
})

const cornerLength = computed(() => {
  if (!crop.value) return 0
  return Math.min(18 * strokeUnit.value, crop.value.width / 3, crop.value.height / 3)
})

const dimMaskPath = computed(() => {
  const snap = props.snapshot
  const rect = crop.value
  if (!snap || !rect || !hasSelection.value) return ''
  return `M0 0 H${snap.width} V${snap.height} H0 Z M${rect.x} ${rect.y} H${rect.x + rect.width} V${rect.y + rect.height} H${rect.x} Z`
})

const footerMessage = computed(() => {
  if (props.error) return props.error
  if (imageLoadFailed.value) return 'Could not load captured frame. Click Retake to try again.'
  if (!props.cameraConnected) return 'Camera disconnected.'
  if (isCropTooSmall.value) return `Minimum ROI size is ${MIN_CROP_PX} × ${MIN_CROP_PX} px.`
  return ''
})

function syncStageSize() {
  const element = stageEl.value
  if (!element) return
  stageSize.value = { width: element.clientWidth, height: element.clientHeight }
}

function pointOnImage(event) {
  const box = imageBox.value
  const snap = props.snapshot
  const stage = stageEl.value
  if (!box || !snap || !stage) return null
  const bounds = stage.getBoundingClientRect()
  const localX = event.clientX - bounds.left
  const localY = event.clientY - bounds.top
  return {
    inside: localX >= box.left && localX <= box.left + box.width && localY >= box.top && localY <= box.top + box.height,
    x: Math.max(0, Math.min(snap.width, Math.round((localX - box.left) / box.scale))),
    y: Math.max(0, Math.min(snap.height, Math.round((localY - box.top) / box.scale))),
  }
}

function updateSelection(anchor, point) {
  const left = Math.min(anchor.x, point.x)
  const right = Math.max(anchor.x, point.x)
  const top = Math.min(anchor.y, point.y)
  const bottom = Math.max(anchor.y, point.y)
  crop.value = { x: left, y: top, width: right - left, height: bottom - top }
}

function handlePointerDown(event) {
  if (props.loading || props.saving || !props.snapshot || imageLoadFailed.value || event.button !== 0 || !event.isPrimary) return
  const point = pointOnImage(event)
  if (!point?.inside) return
  event.preventDefault()
  event.currentTarget.setPointerCapture(event.pointerId)
  emit('selection-start')
  drawing.value = { id: event.pointerId, anchor: { x: point.x, y: point.y } }
  crop.value = { x: point.x, y: point.y, width: 0, height: 0 }
}

function handlePointerMove(event) {
  if (!drawing.value || event.pointerId !== drawing.value.id) return
  const point = pointOnImage(event)
  if (point) updateSelection(drawing.value.anchor, point)
}

function handlePointerEnd(event) {
  if (!drawing.value || event.pointerId !== drawing.value.id) return
  const point = pointOnImage(event)
  if (point) updateSelection(drawing.value.anchor, point)
  drawing.value = null
}

function handleImageLoad() {
  imageLoadFailed.value = false
  syncStageSize()
}

function handleImageError() {
  imageLoadFailed.value = true
  crop.value = null
  drawing.value = null
}

function handleRetake() {
  if (props.loading || props.saving) return
  if (!props.cameraConnected) {
    emit('refuse', 'disconnected')
    return
  }
  crop.value = null
  drawing.value = null
  emit('retake')
}

function handleCancel() {
  if (props.saving) return
  open.value = false
}

function handleApply() {
  if (props.loading || props.saving) return
  if (!props.cameraConnected) {
    emit('refuse', 'disconnected')
    return
  }
  if (!props.snapshot || imageLoadFailed.value || !isCropValid.value) return
  emit('apply', { snapshot: props.snapshot, crop: { ...crop.value } })
}

watch(() => props.snapshot?.id, () => {
  crop.value = null
  drawing.value = null
  imageLoadFailed.value = false
  nextTick(syncStageSize)
})

watch(open, isOpen => {
  if (!isOpen) {
    crop.value = null
    drawing.value = null
    imageLoadFailed.value = false
    resizeObserver?.disconnect()
    resizeObserver = null
    return
  }
  nextTick(() => {
    syncStageSize()
    if (typeof ResizeObserver !== 'undefined' && stageEl.value) {
      resizeObserver?.disconnect()
      resizeObserver = new ResizeObserver(syncStageSize)
      resizeObserver.observe(stageEl.value)
    }
  })
})

onUnmounted(() => {
  resizeObserver?.disconnect()
})
</script>

<template>
  <AppModal
    v-model:open="open"
    title="Clean Paper Sample"
    width="56rem"
    height="40rem"
  >
    <div class="sample-modal flex h-full min-h-0 flex-col gap-2.5">
      <div class="sample-toolbar flex flex-wrap items-center justify-between gap-2 rounded-[var(--hk-radius)] px-3 py-2">
        <div class="flex flex-wrap items-center gap-2 text-xs tabular-nums select-none">
          <span class="sample-chip rounded-[3px] px-2 py-1 font-bold">
            {{ snapshot ? `${snapshot.width} × ${snapshot.height} px` : '—' }}
          </span>
          <span
            v-if="snapshot?.frameIndex != null"
            class="sample-chip rounded-[3px] px-2 py-1 font-bold"
          >
            Frame #{{ snapshot.frameIndex }}
          </span>
          <span
            class="sample-chip rounded-[3px] px-2 py-1 font-bold"
            :data-state="isCropValid ? 'valid' : isCropTooSmall ? 'invalid' : undefined"
          >
            {{
              hasSelection
                ? `ROI: ${crop.x}, ${crop.y} · ${crop.width} × ${crop.height} px`
                : 'Drag on image to draw ROI'
            }}
          </span>
        </div>

        <AppButton
          variant="outline"
          compact
          :disabled="saving"
          :loading="loading"
          loading-label="Capturing…"
          color="var(--hk-hairline)"
          text-color="var(--hk-text)"
          hover-color="var(--hk-white)"
          hover-text-color="var(--hk-black)"
          @click="handleRetake"
        >
          <AppIcon :src="retakeIcon" size="sm" color="var(--hk-primary)" hover-motion="spin" />
          Retake
        </AppButton>
      </div>

      <div
        ref="stageEl"
        class="sample-stage relative min-h-0 flex-1 overflow-hidden rounded-[var(--hk-radius)] select-none"
        :class="{ 'cursor-crosshair touch-none': Boolean(snapshot && !loading && !imageLoadFailed) }"
        role="region"
        aria-label="Clean paper ROI drawing canvas"
        @pointerdown="handlePointerDown"
        @pointermove="handlePointerMove"
        @pointerup="handlePointerEnd"
        @lostpointercapture="handlePointerEnd"
      >
        <template v-if="snapshot?.imageUrl && !imageLoadFailed">
          <img
            :src="snapshot.imageUrl"
            alt="Captured camera frame"
            draggable="false"
            class="pointer-events-none absolute block"
            :style="imageBox ? {
              left: `${imageBox.left}px`,
              top: `${imageBox.top}px`,
              width: `${imageBox.width}px`,
              height: `${imageBox.height}px`,
            } : { visibility: 'hidden' }"
            @load="handleImageLoad"
            @error="handleImageError"
          />

          <svg
            v-if="imageBox && hasSelection"
            class="pointer-events-none absolute"
            :style="{
              left: `${imageBox.left}px`,
              top: `${imageBox.top}px`,
              width: `${imageBox.width}px`,
              height: `${imageBox.height}px`,
            }"
            :viewBox="`0 0 ${snapshot.width} ${snapshot.height}`"
            aria-hidden="true"
          >
            <path :d="dimMaskPath" fill="rgb(0 0 0 / 0.56)" fill-rule="evenodd" />
            <rect
              :x="crop.x"
              :y="crop.y"
              :width="crop.width"
              :height="crop.height"
              :fill="isCropTooSmall ? 'rgb(229 32 32 / 0.16)' : 'rgb(118 185 0 / 0.14)'"
              :stroke="isCropTooSmall ? '#e52020' : '#76b900'"
              :stroke-width="1.6 * strokeUnit"
            />
            <g
              v-if="cornerLength > 0"
              :stroke="isCropTooSmall ? '#e52020' : '#87d10d'"
              :stroke-width="3.2 * strokeUnit"
              stroke-linecap="square"
              fill="none"
            >
              <path :d="`M${crop.x} ${crop.y + cornerLength} V${crop.y} H${crop.x + cornerLength}`" />
              <path :d="`M${crop.x + crop.width - cornerLength} ${crop.y} H${crop.x + crop.width} V${crop.y + cornerLength}`" />
              <path :d="`M${crop.x} ${crop.y + crop.height - cornerLength} V${crop.y + crop.height} H${crop.x + cornerLength}`" />
              <path :d="`M${crop.x + crop.width - cornerLength} ${crop.y + crop.height} H${crop.x + crop.width} V${crop.y + crop.height - cornerLength}`" />
            </g>
          </svg>
        </template>

        <div
          v-else-if="!loading"
          class="flex h-full flex-col items-center justify-center gap-2 text-xs text-[color:var(--hk-text-muted)]"
        >
          <AppIcon
            :src="error || imageLoadFailed ? warningIcon : cameraIcon"
            size="xl"
            :color="error || imageLoadFailed ? 'var(--hk-danger-solid)' : 'var(--hk-text-muted)'"
          />
          <span>{{ error || (imageLoadFailed ? 'Could not load captured frame. Click Retake.' : 'No frame captured') }}</span>
        </div>

        <div
          v-if="loading"
          class="sample-loading absolute inset-0 flex flex-col items-center justify-center gap-2.5 text-xs font-bold"
        >
          <AppSpinner large color="var(--hk-primary)" />
          <span>Acquiring frame…</span>
        </div>
      </div>
    </div>

    <template #actions>
      <span
        v-if="footerMessage"
        class="mr-auto self-center text-xs font-bold text-[color:var(--hk-danger-solid)]"
        role="alert"
      >
        {{ footerMessage }}
      </span>
      <AppButton
        variant="outline"
        compact
        class="min-w-20"
        :disabled="saving"
        color="var(--hk-hairline)"
        text-color="var(--hk-text)"
        hover-color="var(--hk-white)"
        hover-text-color="var(--hk-black)"
        @click="handleCancel"
      >
        Cancel
      </AppButton>
      <AppButton
        variant="primary"
        compact
        class="min-w-24"
        :disabled="loading || !snapshot || imageLoadFailed || !isCropValid"
        :loading="saving"
        loading-label="Saving…"
        color="var(--hk-primary)"
        text-color="var(--hk-white)"
        hover-color="var(--hk-white)"
        hover-text-color="var(--hk-black)"
        @click="handleApply"
      >
        Apply
      </AppButton>
    </template>
  </AppModal>
</template>

<style scoped>
.sample-toolbar {
  border: 1px solid var(--hk-hairline);
  background: var(--hk-panel-bg);
}

.sample-chip {
  border: 1px solid var(--hk-hairline);
  background: var(--hk-viewport-bg);
  color: var(--hk-text);
}

.sample-chip[data-state='valid'] {
  border-color: var(--hk-primary);
  color: var(--hk-accent-ink);
}

.sample-chip[data-state='invalid'] {
  border-color: var(--hk-danger-solid);
  color: var(--hk-danger-solid);
}

.sample-stage {
  border: 1px solid var(--hk-hairline);
  background: var(--hk-viewport-bg);
}

.sample-loading {
  background: color-mix(in srgb, var(--hk-charcoal) 72%, transparent);
  color: var(--hk-white);
}
</style>
