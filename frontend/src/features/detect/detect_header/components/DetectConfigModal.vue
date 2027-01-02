<script setup>
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import cameraIcon from '@/assets/icons/phosphor/camera.svg'
import fileCheckIcon from '@/assets/icons/phosphor/file-check.svg'
import flowDiagramIcon from '@/assets/icons/phosphor/flow-diagram.svg'
import slidersIcon from '@/assets/icons/phosphor/sliders-horizontal.svg'
import AppModal from '@/components/ui/AppModal.vue'
import AppTabs from '@/components/ui/AppTabs.vue'
import { useCameraStore } from '@/stores/cameraStore.js'
import { useDetectStore } from '@/stores/detectStore.js'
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
const activeTab = ref('paper')
const paperCheckEnabled = ref(true)

watch(open, isOpen => {
  if (isOpen && cameras.connectedDeviceId && cameras.connectionId) {
    void detect.requestLoadPaperReference(cameras.connectedDeviceId, cameras.connectionId)
  }
})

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
    show-cancel
    show-ok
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
          v-model:enabled="paperCheckEnabled"
          @navigate-stream="handleNavigateStream"
        />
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
  </AppModal>
</template>
