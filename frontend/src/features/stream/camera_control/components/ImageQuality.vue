<script setup>
import AppButton from '@/components/ui/AppButton.vue'
import AppModal from '@/components/ui/AppModal.vue'
import AppNumberInput from '@/components/ui/AppNumberInput.vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import AppSlider from '@/components/ui/AppSlider.vue'
import { useCameraStore } from '@/stores/cameraStore.js'
import { useDetectStore } from '@/stores/detectStore.js'
import { useImageQuality } from '../useImageQuality.js'

const cameras = useCameraStore()
const detect = useDetectStore()
const {
  fields, canSetValue, handleValue, handleStep, handlePreset, handleCommit, warning,
  canApply, saveTarget, handleApply, handleDismiss, handleConfirmApply,
} = useImageQuality(cameras)
</script>

<template>
  <AppPanel title="Image Quality">
    <div class="grid gap-1.5">
      <div v-for="field in fields" :key="field.key" role="group" :aria-label="field.label"
        class="image-quality-control grid min-w-0 gap-0.5">
        <div class="flex min-w-0 flex-wrap items-center gap-x-1 gap-y-0.5">
          <span class="w-19 text-[.6875rem] font-bold tracking-wider uppercase">{{ field.label }}</span>
          <AppNumberInput
            :model-value="field.value"
            compact
            class="flex-[1_1_7.5rem]"
            :label="field.label"
            :unit="field.unit"
            :min="field.min"
            :max="field.max"
            :display-max="field.displayMax"
            :step="field.step"
            :increment="field.increment"
            :precision="field.step === null ? 2 : undefined"
            :disabled="!field.canEdit"
            @update:model-value="handleStep(field, $event)"
            @commit="handleCommit(field.key)"
          />
        </div>
        <AppSlider
          :model-value="field.sliderValue"
          :label="field.label + ' (' + field.unit + ')'"
          :aria-valuetext="field.value === null ? 'Unavailable' : undefined"
          :min="field.sliderMin"
          :max="field.sliderMax"
          :step="field.step"
          :increment="field.increment"
          :disabled="!field.canEdit || field.sliderMin === field.sliderMax"
          @update:model-value="handleValue(field, $event)"
          @commit="handleCommit(field.key)"
        />
        <div class="presets flex flex-wrap gap-[3px]">
          <AppButton
            v-for="preset in field.presets"
            :key="preset"
            variant="parameter"
            :aria-label="field.label + ' preset ' + preset + ' ' + field.unit"
            :disabled="!canSetValue(field, preset)"
            @click="handlePreset(field, preset)"
          >
            {{ preset }}
          </AppButton>
        </div>
      </div>
      <AppButton
        compact
        class="w-full"
        aria-haspopup="dialog"
        :disabled="!canApply || detect.isRunning"
        :loading="cameras.savingUserSet"
        loading-label="Saving…"
        @click="handleApply"
      >Apply</AppButton>
    </div>
  </AppPanel>
  <AppModal
    :open="!!saveTarget || !!warning"
    :title="saveTarget ? 'Overwrite UserSet1?' : 'Image Quality'"
    :width="400"
    :show-ok="!saveTarget"
    @update:open="handleDismiss"
  >
    <p v-if="saveTarget" class="wrap-anywhere">
      Save the current settings of
      <strong>{{ cameras.connectedDeviceSnapshot?.model }} {{ cameras.connectedDeviceSnapshot?.serial || saveTarget.deviceId }}</strong>
      to <strong>UserSet1</strong> and load them at every power-on?
      <span v-if="saveTarget.streaming">The stream will pause and restart automatically.</span>
    </p>
    <p v-else role="alert">{{ warning }}</p>
    <template v-if="saveTarget" #actions>
      <AppButton compact variant="outline" autofocus @click="handleDismiss">Cancel</AppButton>
      <AppButton compact :disabled="!canApply" @click="handleConfirmApply">Save</AppButton>
    </template>
  </AppModal>
</template>

<style scoped>
.image-quality-control {
  container-type: inline-size;
  padding: 5px 6px;
  border: 1px solid var(--hk-hairline);
  border-radius: var(--hk-radius);
  background: var(--hk-page-bg);
}

@container (width < 11rem) {
  .presets:has(:nth-child(4)) { display: grid; grid-template-columns: 1fr 1fr; }
}
</style>
