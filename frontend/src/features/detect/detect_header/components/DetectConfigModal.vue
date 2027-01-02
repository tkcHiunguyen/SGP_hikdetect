<script setup>
import { ref } from 'vue'
import cameraIcon from '@/assets/icons/phosphor/camera.svg'
import fileCheckIcon from '@/assets/icons/phosphor/file-check.svg'
import flowDiagramIcon from '@/assets/icons/phosphor/flow-diagram.svg'
import slidersIcon from '@/assets/icons/phosphor/sliders-horizontal.svg'
import AppModal from '@/components/ui/AppModal.vue'
import AppTabs from '@/components/ui/AppTabs.vue'

const CONFIG_TABS = [
  { id: 'flow', label: 'Flow Diagram', icon: flowDiagramIcon, hoverMotion: 'flow' },
  { id: 'paper', label: 'Paper Check', icon: fileCheckIcon, hoverMotion: 'check' },
  { id: 'parameters', label: 'Parameters', icon: slidersIcon, hoverMotion: 'sliders' },
  { id: 'devices', label: 'Devices', icon: cameraIcon, hoverMotion: 'lens' },
]

const open = defineModel('open', { type: Boolean, default: false })
const activeTab = ref('paper')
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
        <div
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
