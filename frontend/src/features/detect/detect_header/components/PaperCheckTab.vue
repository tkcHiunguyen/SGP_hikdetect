<script setup>
import { computed, ref, watch } from 'vue'
import cameraIcon from '@/assets/icons/phosphor/camera.svg'
import frameCornersIcon from '@/assets/icons/phosphor/frame-corners.svg'
import warningIcon from '@/assets/icons/phosphor/warning.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppModal from '@/components/ui/AppModal.vue'
import AppToggle from '@/components/ui/AppToggle.vue'
import { useToast } from '@/components/ui/useToast.js'
import { useCameraStore } from '@/stores/cameraStore.js'
import { useDetectStore } from '@/stores/detectStore.js'
import PaperSampleModal from './PaperSampleModal.vue'

const props = defineProps({
  disabled: Boolean,
})
const emit = defineEmits(['navigate-stream'])
const config = defineModel('config', { type: Object, required: true })

const cameras = useCameraStore()
const detect = useDetectStore()
const toast = useToast()

const sampleModalOpen = ref(false)
const snapshot = ref(null)
const snapshotLoading = ref(false)
const snapshotError = ref('')
const refusal = ref(null)
let captureRequestToken = 0

const cameraConnected = computed(() => Boolean(cameras.connectedDeviceId && cameras.connectionId))
const enabled = computed(() => Boolean(config.value.paperCheckEnabled))
const sample = computed(() => detect.paperSample)
const refusalOpen = computed({
  get: () => Boolean(refusal.value),
  set: value => { if (!value) refusal.value = null },
})

const sampleCropOverlay = computed(() => {
  const current = sample.value
  if (!current?.crop || !current.sourceWidth || !current.sourceHeight) return null
  return {
    viewBox: `0 0 ${current.sourceWidth} ${current.sourceHeight}`,
    strokeWidth: Math.max(2, Math.max(current.sourceWidth, current.sourceHeight) / 220),
    ...current.crop,
  }
})

// Clear temporary snapshot state when the camera session disconnects.
watch(
  () => [cameras.connectedDeviceId, cameras.connectionId],
  ([deviceId, connectionId]) => {
    if (!deviceId || !connectionId) {
      snapshot.value = null
      snapshotError.value = ''
    }
  },
  { immediate: true },
)

watch(sampleModalOpen, isOpen => {
  if (!isOpen) {
    captureRequestToken += 1
    snapshotLoading.value = false
    snapshotError.value = ''
  }
})

function handleToggleEnabled(nextValue) {
  config.value = { ...config.value, paperCheckEnabled: Boolean(nextValue) }
}

function showRefusal(reason) {
  const configMap = {
    'no-camera': {
      title: 'No camera connected',
      message: 'Connect a camera before capturing a clean paper sample.',
      canGoToStream: true,
    },
    'live-running': {
      title: 'Live Detect is running',
      message: 'Stop Live Detect before changing the clean paper sample.',
      canGoToStream: false,
    },
    disconnected: {
      title: 'Camera disconnected',
      message: 'Reconnect the camera before retaking or applying a sample.',
      canGoToStream: true,
    },
  }[reason]
  if (!configMap) return
  refusal.value = configMap
  toast.warning({ title: configMap.title, message: configMap.message })
}

async function acquireSnapshot({ fresh = false } = {}) {
  const token = ++captureRequestToken
  snapshotLoading.value = true
  snapshotError.value = ''
  const result = await detect.requestCapturePaperSnapshot({ fresh })
  if (token !== captureRequestToken) return
  snapshotLoading.value = false
  if (result?.ok) {
    snapshot.value = result.snapshot
    return
  }
  if (result?.stale) return
  const message = result?.error || 'Could not acquire camera frame.'
  snapshotError.value = message
  toast.error({ title: 'Frame capture failed', message })
}

function handleOpenCapture() {
  if (detect.paperSampleBusy) return
  if (!cameraConnected.value) {
    showRefusal('no-camera')
    return
  }
  if (detect.isRunning) {
    showRefusal('live-running')
    return
  }
  snapshot.value = null
  sampleModalOpen.value = true
  void acquireSnapshot({ fresh: false })
}

function handleRetake() {
  if (!cameraConnected.value) {
    showRefusal('disconnected')
    return
  }
  if (detect.isRunning) {
    showRefusal('live-running')
    return
  }
  void acquireSnapshot({ fresh: true })
}

async function handleApplySample({ snapshot: source, crop }) {
  if (!cameraConnected.value) {
    showRefusal('disconnected')
    return
  }
  if (detect.isRunning) {
    showRefusal('live-running')
    return
  }
  const result = await detect.requestApplyPaperReference({ snapshotId: source.id, crop })
  if (result?.ok && result.sample) {
    sampleModalOpen.value = false
    toast.success({
      title: 'Clean paper sample saved',
      message: `Level ${result.sample.level} · Sigma ${result.sample.sigma} (${crop.width} × ${crop.height} px)`,
    })
    return
  }
  if (result?.busy) return
  const message = result?.error || 'Could not save clean paper sample.'
  snapshotError.value = message
  toast.error({ title: 'Save sample failed', message })
}

async function handleClearSample() {
  if (!cameraConnected.value) {
    showRefusal('no-camera')
    return
  }
  if (detect.isRunning) {
    showRefusal('live-running')
    return
  }
  const result = await detect.requestClearPaperReference()
  if (result?.ok) {
    toast.info({ title: 'Clean paper sample cleared' })
    return
  }
  if (result?.busy) return
  toast.error({ title: 'Clear sample failed', message: result?.error || 'Could not clear clean paper sample.' })
}

function handleRefuseFromModal(reason) {
  showRefusal(reason)
}

function handleSelectionStart() {
  snapshotError.value = ''
}

function handleDismissRefusal() {
  refusal.value = null
}

function handleGoToStream() {
  refusal.value = null
  sampleModalOpen.value = false
  emit('navigate-stream')
}
</script>

<template>
  <div class="paper-check-tab flex h-full min-h-0 flex-col gap-3 overflow-auto">
    <div
      class="paper-check-switch flex items-center justify-between gap-4 rounded-[var(--hk-radius)] px-4 py-2.5"
      :data-enabled="enabled || undefined"
    >
      <div class="flex min-w-0 items-center gap-2">
        <h3 class="m-0 text-sm leading-tight font-bold text-[color:var(--hk-text)] select-none">
          Enable Paper Check
        </h3>
        <span
          class="paper-check-state inline-flex items-center rounded-[3px] px-1.5 py-0.5
                 text-[0.6875rem] leading-none font-bold tracking-wider uppercase select-none"
          :data-enabled="enabled || undefined"
        >
          {{ enabled ? 'ON' : 'OFF' }}
        </span>
      </div>
      <AppToggle
        :model-value="enabled"
        :disabled="props.disabled"
        label="Enable Paper Check"
        thumb-color="var(--hk-white)"
        @update:model-value="handleToggleEnabled"
      />
    </div>

    <section
      class="paper-sample-card flex min-h-0 flex-1 flex-col gap-3 rounded-[var(--hk-radius)] p-3"
      :data-disabled="!enabled || undefined"
    >
      <header class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex items-center gap-2">
          <h4 class="m-0 text-xs font-bold tracking-wide text-[color:var(--hk-text)] uppercase select-none">
            Clean Paper Sample
          </h4>
          <span
            class="sample-status-pill inline-flex items-center rounded-[3px] px-1.5 py-0.5
                   text-[0.6875rem] leading-none font-bold tracking-wider uppercase select-none"
            :data-ready="Boolean(sample) || undefined"
          >
            {{ sample ? 'READY' : 'EMPTY' }}
          </span>
        </div>

        <div class="flex items-center gap-2">
          <AppButton
            v-if="sample"
            variant="primary"
            compact
            :loading="detect.paperSampleBusy"
            loading-label="Clearing…"
            color="var(--hk-danger-solid)"
            text-color="var(--hk-white)"
            hover-color="var(--hk-white)"
            hover-text-color="var(--hk-danger-solid)"
            @click="handleClearSample"
          >
            Clear
          </AppButton>
          <AppButton
            variant="primary"
            compact
            color="var(--hk-primary)"
            text-color="var(--hk-white)"
            hover-color="var(--hk-white)"
            hover-text-color="var(--hk-black)"
            @click="handleOpenCapture"
          >
            <AppIcon :src="cameraIcon" size="sm" hover-motion="lens" />
            Capture Sample
          </AppButton>
        </div>
      </header>

      <div
        v-if="sample"
        class="grid min-h-0 flex-1 grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] gap-3"
      >
        <div class="sample-preview-box relative flex min-h-0 items-center justify-center overflow-hidden rounded-[var(--hk-radius)] p-2">
          <div class="relative inline-flex max-h-full max-w-full">
            <img
              :src="sample.contextUrl"
              alt="Clean paper sample preview"
              class="block max-h-full max-w-full object-contain"
            />
            <svg
              v-if="sampleCropOverlay"
              class="pointer-events-none absolute inset-0 size-full"
              :viewBox="sampleCropOverlay.viewBox"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              <rect
                :x="sampleCropOverlay.x"
                :y="sampleCropOverlay.y"
                :width="sampleCropOverlay.width"
                :height="sampleCropOverlay.height"
                fill="rgb(118 185 0 / 0.18)"
                stroke="#76b900"
                :stroke-width="sampleCropOverlay.strokeWidth"
              />
            </svg>
          </div>
        </div>

        <dl class="sample-metrics m-0 grid content-start gap-2 rounded-[var(--hk-radius)] p-3 text-xs tabular-nums">
          <div class="metric-row flex items-center justify-between gap-2 pb-1.5">
            <dt class="text-[color:var(--hk-text-muted)]">Level (Median)</dt>
            <dd class="m-0 font-bold text-[color:var(--hk-text)]">{{ sample.level }}</dd>
          </div>
          <div class="metric-row flex items-center justify-between gap-2 pb-1.5">
            <dt class="text-[color:var(--hk-text-muted)]">Sigma (MAD)</dt>
            <dd class="m-0 font-bold text-[color:var(--hk-text)]">{{ sample.sigma }}</dd>
          </div>
          <div class="metric-row flex items-center justify-between gap-2 pb-1.5">
            <dt class="text-[color:var(--hk-text-muted)]">ROI</dt>
            <dd class="m-0 font-bold text-[color:var(--hk-text)]">
              {{ sample.crop.x }}, {{ sample.crop.y }} · {{ sample.crop.width }} × {{ sample.crop.height }} px
            </dd>
          </div>
          <div class="metric-row flex items-center justify-between gap-2 pb-1.5">
            <dt class="text-[color:var(--hk-text-muted)]">Source</dt>
            <dd class="m-0 font-bold text-[color:var(--hk-text)]">
              {{ sample.sourceWidth }} × {{ sample.sourceHeight }} px
            </dd>
          </div>
          <div class="flex items-center justify-between gap-2">
            <dt class="text-[color:var(--hk-text-muted)]">Frame</dt>
            <dd class="m-0 font-bold text-[color:var(--hk-text)]">#{{ sample.frameIndex }}</dd>
          </div>
        </dl>
      </div>

      <div
        v-else
        class="sample-empty flex min-h-0 flex-1 flex-col items-center justify-center gap-2
               rounded-[var(--hk-radius)] text-xs text-[color:var(--hk-text-muted)] select-none"
      >
        <AppIcon :src="frameCornersIcon" size="xl" color="var(--hk-text-muted)" />
        <span>{{ detect.paperSampleLoading ? 'Loading sample…' : 'No sample' }}</span>
      </div>
    </section>

    <PaperSampleModal
      v-model:open="sampleModalOpen"
      :snapshot="snapshot"
      :loading="snapshotLoading"
      :saving="detect.paperSampleBusy"
      :error="snapshotError"
      :camera-connected="cameraConnected"
      @retake="handleRetake"
      @apply="handleApplySample"
      @refuse="handleRefuseFromModal"
      @selection-start="handleSelectionStart"
    />

    <AppModal
      v-model:open="refusalOpen"
      :title="refusal?.title ?? 'Action Unavailable'"
      width="26rem"
    >
      <div class="flex items-start gap-3 py-1">
        <AppIcon :src="warningIcon" size="lg" color="var(--hk-danger-solid)" class="mt-0.5 shrink-0" />
        <p class="m-0 text-sm leading-snug text-[color:var(--hk-text)]" role="alert">
          {{ refusal?.message }}
        </p>
      </div>
      <template #actions>
        <AppButton
          v-if="refusal?.canGoToStream"
          variant="outline"
          compact
          color="var(--hk-hairline)"
          text-color="var(--hk-text)"
          hover-color="var(--hk-white)"
          hover-text-color="var(--hk-black)"
          @click="handleGoToStream"
        >
          Go to Stream
        </AppButton>
        <AppButton
          variant="primary"
          compact
          class="min-w-20"
          color="var(--hk-primary)"
          text-color="var(--hk-white)"
          hover-color="var(--hk-white)"
          hover-text-color="var(--hk-black)"
          @click="handleDismissRefusal"
        >
          OK
        </AppButton>
      </template>
    </AppModal>
  </div>
</template>

<style scoped>
.paper-check-switch {
  border: 1px solid var(--hk-hairline);
  border-inline-start: 3px solid var(--hk-hairline);
  background: var(--hk-panel-bg);
  transition:
    border-color var(--hk-motion-color),
    background-color var(--hk-motion-color);
}

.paper-check-switch[data-enabled] {
  border-inline-start-color: var(--hk-primary);
}

.paper-check-state {
  border: 1px solid var(--hk-danger-solid);
  background: var(--hk-danger-solid);
  color: var(--hk-white);
  transition:
    background-color var(--hk-motion-color),
    border-color var(--hk-motion-color),
    color var(--hk-motion-color);
}

.paper-check-state[data-enabled] {
  border-color: var(--hk-primary);
  background: var(--hk-primary);
  color: var(--hk-white);
}

.paper-sample-card {
  border: 1px solid var(--hk-hairline);
  background: var(--hk-panel-bg);
  transition: opacity var(--hk-motion-color);
}

.paper-sample-card[data-disabled] {
  opacity: .55;
}

.sample-status-pill {
  border: 1px solid var(--hk-hairline);
  background: var(--hk-viewport-bg);
  color: var(--hk-text-muted);
}

.sample-status-pill[data-ready] {
  border-color: var(--hk-primary);
  background: var(--hk-primary);
  color: var(--hk-white);
}

.sample-preview-box,
.sample-metrics,
.sample-empty {
  border: 1px solid var(--hk-hairline);
  background: var(--hk-viewport-bg);
}

.sample-empty {
  border-style: dashed;
}

.metric-row {
  border-block-end: 1px solid var(--hk-hairline);
}
</style>
