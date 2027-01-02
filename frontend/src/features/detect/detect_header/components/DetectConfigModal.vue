<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import cameraIcon from '@/assets/icons/phosphor/camera.svg'
import fileCheckIcon from '@/assets/icons/phosphor/file-check.svg'
import flowDiagramIcon from '@/assets/icons/phosphor/flow-diagram.svg'
import slidersIcon from '@/assets/icons/phosphor/sliders-horizontal.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppModal from '@/components/ui/AppModal.vue'
import AppTabs from '@/components/ui/AppTabs.vue'
import { useToast } from '@/components/ui/useToast.js'
import { useCameraStore } from '@/stores/cameraStore.js'
import { useDetectStore } from '@/stores/detectStore.js'
import PaperCheckParams from './PaperCheckParams.vue'
import PaperCheckTab from './PaperCheckTab.vue'

const CONFIG_TABS = [
  { id: 'flow', label: 'Flow Diagram', icon: flowDiagramIcon, hoverMotion: 'flow' },
  { id: 'paper', label: 'Paper Check', icon: fileCheckIcon, hoverMotion: 'check' },
  { id: 'parameters', label: 'Parameters', icon: slidersIcon, hoverMotion: 'sliders' },
  { id: 'devices', label: 'Devices', icon: cameraIcon, hoverMotion: 'lens' },
]

const open = defineModel('open', { type: Boolean, default: false })
const router = useRouter()
const cameras = useCameraStore()
const detect = useDetectStore()
const toast = useToast()

const activeTab = ref('paper')
const paperCheckDraft = ref({ ...detect.paperCheckConfig })
const hasLocalEdits = ref(false)

const cameraConnected = computed(() => Boolean(cameras.connectedDeviceId && cameras.connectionId))
const isConfigDirty = computed(() => Object.keys(detect.paperCheckConfig).some(
  key => paperCheckDraft.value[key] !== detect.paperCheckConfig[key],
))
const isLoadBlocked = computed(() => (
  cameraConnected.value && !detect.configLoaded && (detect.configLoading || Boolean(detect.configError))
))
const isConfigDisabled = computed(() => !cameraConnected.value || detect.configSaving || isLoadBlocked.value)

function syncDraftFromStore() {
  paperCheckDraft.value = { ...detect.paperCheckConfig }
  hasLocalEdits.value = false
}

function handleUpdatePaperDraft(nextConfig) {
  paperCheckDraft.value = nextConfig
  hasLocalEdits.value = Object.keys(detect.paperCheckConfig).some(
    key => nextConfig[key] !== detect.paperCheckConfig[key],
  )
}

async function loadSessionData(deviceId, connectionId) {
  if (!deviceId || !connectionId) return
  const [sampleResult, configResult] = await Promise.all([
    detect.requestLoadPaperReference(deviceId, connectionId),
    detect.requestLoadConfig(deviceId, connectionId),
  ])
  if (sampleResult?.error) {
    toast.error({ title: 'Could not load clean paper sample', message: sampleResult.error })
  }
  if (configResult?.error) {
    toast.error({ title: 'Could not load Paper Check settings', message: configResult.error })
    return
  }
  if (configResult?.ok && open.value && !hasLocalEdits.value) syncDraftFromStore()
}

// Refresh persisted config and sample whenever the modal opens.
watch(open, isOpen => {
  if (!isOpen) return
  syncDraftFromStore()
  if (cameras.connectedDeviceId && cameras.connectionId) {
    void loadSessionData(cameras.connectedDeviceId, cameras.connectionId)
  }
})

// Reset draft and reload persisted data on camera switches even when PaperCheckTab is unmounted.
watch(
  () => [cameras.connectedDeviceId, cameras.connectionId],
  ([deviceId, connectionId]) => {
    syncDraftFromStore()
    if (open.value && deviceId && connectionId) {
      void loadSessionData(deviceId, connectionId)
    }
  },
)

// Keep draft synced with DB loads and Socket.IO updates when there are no local edits.
watch(
  () => detect.paperCheckConfig,
  () => {
    if (!open.value || !hasLocalEdits.value) syncDraftFromStore()
  },
  { deep: true },
)

async function saveDraft() {
  if (!cameraConnected.value) {
    toast.warning({
      title: 'No camera connected',
      message: 'Connect a camera before saving detection parameters.',
    })
    return false
  }
  if (isLoadBlocked.value) {
    toast.warning({
      title: 'Settings unavailable',
      message: detect.configError || 'Wait for saved Paper Check settings to finish loading.',
    })
    return false
  }
  const result = await detect.requestSaveConfig(paperCheckDraft.value)
  if (result?.stale || result?.busy) return false
  if (result?.ok) {
    syncDraftFromStore()
    toast.success({ title: 'Paper Check settings saved' })
    return true
  }
  toast.error({
    title: 'Save settings failed',
    message: result?.error || 'Could not save Paper Check settings.',
  })
  return false
}

function handleCancel() {
  if (detect.configSaving) return
  syncDraftFromStore()
  open.value = false
}

async function handleApply() {
  if (!isConfigDirty.value || isConfigDisabled.value) return
  await saveDraft()
}

async function handleOk() {
  if (detect.configSaving) return
  if (!isConfigDirty.value) {
    open.value = false
    return
  }
  if (isConfigDisabled.value) return
  const saved = await saveDraft()
  if (saved) open.value = false
}

function handleRetryLoad() {
  if (cameras.connectedDeviceId && cameras.connectionId) {
    void loadSessionData(cameras.connectedDeviceId, cameras.connectionId)
  }
}

function handleNavigateStream() {
  open.value = false
  router.push({ name: 'stream' })
}
</script>

<template>
  <AppModal
    v-model:open="open"
    title="Detection Config"
    width="56rem"
    height="38rem"
    :disable-close="detect.configSaving"
    @cancel="handleCancel"
  >
    <AppTabs
      v-model="activeTab"
      class="h-full"
      :tabs="CONFIG_TABS"
      label="Detection Config sections"
    >
      <template #default="{ active }">
        <PaperCheckTab
          v-if="active === 'paper'"
          :config="paperCheckDraft"
          :disabled="isConfigDisabled"
          @update:config="handleUpdatePaperDraft"
          @navigate-stream="handleNavigateStream"
        />
        <div v-else-if="active === 'parameters'" class="flex h-full min-h-0 flex-col gap-3 overflow-auto pr-0.5">
          <PaperCheckParams
            :model-value="paperCheckDraft"
            :disabled="!paperCheckDraft.paperCheckEnabled || isConfigDisabled"
            @update:model-value="handleUpdatePaperDraft"
          />
        </div>
        <div
          v-else
          class="flex h-full items-center justify-center rounded-[var(--hk-radius)]
                 border border-dashed border-[var(--hk-hairline)] bg-[var(--hk-panel-bg)]
                 text-xs text-[color:var(--hk-text-muted)]"
        >
          {{ CONFIG_TABS.find(tab => tab.id === active)?.label }}
        </div>
      </template>
    </AppTabs>

    <template #actions>
      <div v-if="detect.configError && !detect.configLoaded" class="mr-auto flex items-center gap-2">
        <span class="config-error-pill rounded-[3px] px-2 py-0.5 text-xs font-bold select-none" role="alert">
          {{ detect.configError }}
        </span>
        <AppButton
          variant="outline"
          compact
          :disabled="detect.configLoading"
          color="var(--hk-hairline)"
          text-color="var(--hk-text)"
          hover-color="var(--hk-white)"
          hover-text-color="var(--hk-black)"
          @click="handleRetryLoad"
        >
          Retry
        </AppButton>
      </div>
      <span
        v-else-if="isConfigDirty"
        class="unsaved-pill mr-auto self-center rounded-[3px] px-2 py-0.5 text-xs font-bold select-none"
      >
        Unsaved changes
      </span>
      <AppButton
        variant="outline"
        compact
        class="min-w-20"
        :disabled="detect.configSaving"
        color="var(--hk-hairline)"
        text-color="var(--hk-text)"
        hover-color="var(--hk-white)"
        hover-text-color="var(--hk-black)"
        @click="handleCancel"
      >
        Cancel
      </AppButton>
      <AppButton
        variant="outline"
        compact
        class="min-w-20"
        :disabled="!isConfigDirty || isConfigDisabled"
        :loading="detect.configSaving"
        loading-label="Saving…"
        color="var(--hk-primary)"
        text-color="var(--hk-accent-ink)"
        hover-color="var(--hk-white)"
        hover-text-color="var(--hk-black)"
        @click="handleApply"
      >
        Apply
      </AppButton>
      <AppButton
        variant="primary"
        compact
        class="min-w-20"
        :disabled="isConfigDirty && isConfigDisabled"
        :loading="detect.configSaving"
        loading-label="Saving…"
        color="var(--hk-primary)"
        text-color="var(--hk-white)"
        hover-color="var(--hk-white)"
        hover-text-color="var(--hk-black)"
        @click="handleOk"
      >
        OK
      </AppButton>
    </template>
  </AppModal>
</template>

<style scoped>
.unsaved-pill {
  background: var(--hk-toast-warning);
  color: var(--hk-black);
}

.config-error-pill {
  background: var(--hk-danger-solid);
  color: var(--hk-white);
}
</style>
