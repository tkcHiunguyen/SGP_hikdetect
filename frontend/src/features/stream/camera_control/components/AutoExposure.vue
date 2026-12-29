<script setup>
import { computed, onActivated, onDeactivated, ref, watch } from 'vue'
import AppColorInput from '@/components/ui/AppColorInput.vue'
import AppModal from '@/components/ui/AppModal.vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import AppSlider from '@/components/ui/AppSlider.vue'
import AppToggle from '@/components/ui/AppToggle.vue'
import { useCameraStore } from '@/stores/cameraStore.js'

const STATUS_INTERVAL_MS = 1000
const FAILURE_MESSAGES = {
  unsupported_format: 'Auto Exposure requires Mono8.',
  error: 'Auto Exposure stopped after a camera error.',
}
const STATUS_TITLES = {
  limit: 'Exposure limit reached',
  unchanged: 'The camera kept the same exposure time after adjustment.',
}

const cameras = useCameraStore()
const pageActive = ref(true)
const warning = ref('')
const targetDraft = ref(null)

onActivated(() => { pageActive.value = true })
onDeactivated(() => { pageActive.value = false })
const status = computed(() => cameras.appAutoExposure)
const targetGray = computed(() => targetDraft.value ?? status.value?.targetGray ?? null)
const disabled = computed(() => !status.value || !cameras.canToggleStream || cameras.imageQualityLoading)
const mean = computed(() => cameras.streaming ? status.value?.meanGray : null)

// Drop a local slider draft when another tab changes the confirmed control state.
watch(() => [status.value?.targetGray, status.value?.enabled], ([target, enabled], previous = []) => {
  if (targetDraft.value !== null && (target !== targetDraft.value || enabled !== previous[1])) targetDraft.value = null
})

// Show Auto Exposure failures in the warning dialog.
watch(() => status.value?.status, state => {
  if (FAILURE_MESSAGES[state]) warning.value = FAILURE_MESSAGES[state]
})

function handleDismissWarning() {
  warning.value = ''
}

// Reset local dialog and draft only when the camera session or acquisition changes.
watch([() => cameras.connectionId, () => cameras.streaming], () => {
  warning.value = ''
  targetDraft.value = null
})

// Poll Mean Gray while Stream is active, even when the preview is hidden.
watch([() => cameras.connectionId, () => cameras.streaming, pageActive], ([connectionId, streaming, active], previous = [], onCleanup) => {
  if (!connectionId || !streaming || !active) return
  const read = new AbortController()
  let timer
  async function refreshStatus() {
    await cameras.requestAutoExposureStatus(read.signal)
    if (!read.signal.aborted) timer = setTimeout(refreshStatus, STATUS_INTERVAL_MS)
  }
  const returned = previous[2] === false && connectionId === previous[0] && streaming === previous[1]
  if (returned) void refreshStatus()
  else timer = setTimeout(refreshStatus, STATUS_INTERVAL_MS)
  onCleanup(() => {
    clearTimeout(timer)
    read.abort()
  })
}, { immediate: true })

// Auto Exposure switch and Target Gray edits share the session-aware write.
async function configure(changes) {
  if (disabled.value) return
  warning.value = ''
  const connectionId = cameras.connectionId
  const result = await cameras.requestAutoExposure(changes)
  if (connectionId === cameras.connectionId && typeof result === 'string') warning.value = result
}

function handleToggle(enabled) {
  return configure({ enabled })
}

// Target Gray slider and picker share a draft until the edit is committed.
function handleTargetPreview(value) {
  targetDraft.value = value
}

async function handleTargetCommit() {
  const value = targetDraft.value
  if (value === null || disabled.value) return
  if (value !== status.value?.targetGray) await configure({ targetGray: value })
  if (targetDraft.value === value) targetDraft.value = null
}

function handleTargetPick(value) {
  handleTargetPreview(value)
  return handleTargetCommit()
}

function handleTargetCancel() {
  targetDraft.value = null
}
</script>

<template>
  <AppPanel title="Auto Exposure">
    <template #actions>
      <AppToggle
        label="Auto Exposure"
        compact
        :model-value="status?.enabled ?? false"
        :disabled="disabled"
        @update:model-value="handleToggle"
      />
    </template>
    <div class="grid gap-1.5">
      <div class="flex items-center justify-between gap-2">
        <span class="font-semibold">Target Gray</span>
        <AppColorInput
          label="Target Gray"
          grayscale
          :model-value="targetGray"
          :disabled="disabled"
          @update:model-value="handleTargetPick"
        />
      </div>
      <div>
        <AppSlider
          label="Target Gray"
          grayscale
          :model-value="targetGray ?? 0"
          :min="0"
          :max="255"
          :disabled="disabled"
          @update:model-value="handleTargetPreview"
          @commit="handleTargetCommit"
          @blur="handleTargetCommit"
          @pointercancel="handleTargetCancel"
        />
        <div class="flex justify-between text-[var(--hk-text-muted)] tabular-nums" aria-hidden="true">
          <span>0</span>
          <span>255</span>
        </div>
      </div>
      <div class="flex justify-between gap-2">
        <span>Mean Gray</span>
        <span aria-label="Mean Gray" class="font-bold tabular-nums"
          :title="STATUS_TITLES[status?.status]"
        >{{ mean == null ? '—' : mean.toFixed(1) }}</span>
      </div>
    </div>
  </AppPanel>
  <AppModal :open="!!warning" title="Auto Exposure" :width="400" show-ok @update:open="handleDismissWarning">
    <p role="alert">{{ warning }}</p>
  </AppModal>
</template>
