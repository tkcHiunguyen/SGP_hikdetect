<script setup>
import AppButton from '@/components/ui/AppButton.vue'
import AppNumberInput from '@/components/ui/AppNumberInput.vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import AppSlider from '@/components/ui/AppSlider.vue'
import AppToggle from '@/components/ui/AppToggle.vue'
import { useToast } from '@/components/ui/useToast.js'
import { useRoi } from '@/composables/useRoi.js'

const toast = useToast()

const {
  frameSize, enabled, editing, saving, locked, draft, ready, canEdit,
  minSize, widthMax, heightMax, offsetXMax, offsetYMax,
  setEnabled, toggleEditing, updateDraft, center, fullFrame, save,
} = useRoi()

function isDraftDisabled() {
  return !ready.value || !editing.value || locked.value || saving.value
}

// ROI panel toggle, draft edits and MySQL save actions.
async function handleEnabled(value) {
  const result = await setEnabled(value)
  if (result?.error) toast.error({ title: 'ROI update failed', message: result.error })
}

function handleEdit() { toggleEditing() }
function handleWidth(value) { updateDraft('width', value) }
function handleHeight(value) { updateDraft('height', value) }
function handleOffsetX(value) { updateDraft('x', value) }
function handleOffsetY(value) { updateDraft('y', value) }
function handleCenter() { center() }
function handleFullFrame() { fullFrame() }

async function handleSave() {
  const result = await save()
  if (result?.ok && result.rect) {
    toast.success({ title: 'ROI saved', message: `${result.rect.width} × ${result.rect.height} px` })
  } else if (result?.error) {
    toast.error({ title: 'Save ROI failed', message: result.error })
  }
}
</script>

<template>
  <AppPanel title="ROI">
    <template #actions>
      <AppToggle
        label="Use ROI for inspection"
        compact
        :model-value="enabled"
        :disabled="!ready || locked || saving"
        @update:model-value="handleEnabled"
      />
      <AppButton
        variant="parameter"
        compact
        :selected="editing"
        :disabled="!canEdit"
        :aria-pressed="editing"
        @click="handleEdit"
      >
        {{ editing ? 'Cancel' : 'Edit' }}
      </AppButton>
    </template>

    <div v-if="ready" class="grid gap-1.5">
      <div class="grid grid-cols-2 gap-1.5">
        <div class="min-w-0 text-[length:var(--hk-font-size-panel-body)]">
          <span class="mb-1 block font-semibold">Width</span>
          <AppNumberInput
            label="ROI width"
            compact
            :model-value="draft.width"
            :min="minSize"
            :max="widthMax"
            :disabled="isDraftDisabled()"
            @update:model-value="handleWidth"
          />
          <AppSlider
            label="ROI width"
            :model-value="draft.width"
            :min="minSize"
            :max="widthMax"
            :disabled="isDraftDisabled()"
            @update:model-value="handleWidth"
          />
        </div>
        <div class="min-w-0 text-[length:var(--hk-font-size-panel-body)]">
          <span class="mb-1 block font-semibold">Height</span>
          <AppNumberInput
            label="ROI height"
            compact
            :model-value="draft.height"
            :min="minSize"
            :max="heightMax"
            :disabled="isDraftDisabled()"
            @update:model-value="handleHeight"
          />
          <AppSlider
            label="ROI height"
            :model-value="draft.height"
            :min="minSize"
            :max="heightMax"
            :disabled="isDraftDisabled()"
            @update:model-value="handleHeight"
          />
        </div>
        <div class="min-w-0 text-[length:var(--hk-font-size-panel-body)]">
          <span class="mb-1 block font-semibold">Offset X</span>
          <AppNumberInput
            label="ROI offset X"
            compact
            :model-value="draft.x"
            :min="0"
            :max="offsetXMax"
            :disabled="isDraftDisabled()"
            @update:model-value="handleOffsetX"
          />
          <AppSlider
            label="ROI offset X"
            :model-value="draft.x"
            :min="0"
            :max="offsetXMax"
            :disabled="isDraftDisabled()"
            @update:model-value="handleOffsetX"
          />
        </div>
        <div class="min-w-0 text-[length:var(--hk-font-size-panel-body)]">
          <span class="mb-1 block font-semibold">Offset Y</span>
          <AppNumberInput
            label="ROI offset Y"
            compact
            :model-value="draft.y"
            :min="0"
            :max="offsetYMax"
            :disabled="isDraftDisabled()"
            @update:model-value="handleOffsetY"
          />
          <AppSlider
            label="ROI offset Y"
            :model-value="draft.y"
            :min="0"
            :max="offsetYMax"
            :disabled="isDraftDisabled()"
            @update:model-value="handleOffsetY"
          />
        </div>
      </div>
      <div class="flex gap-1.5">
        <AppButton variant="outline" compact class="min-w-0 flex-1" :disabled="isDraftDisabled()" @click="handleCenter">Center</AppButton>
        <AppButton variant="outline" compact class="min-w-0 flex-1" :disabled="isDraftDisabled()" @click="handleFullFrame">Full Frame</AppButton>
      </div>
      <AppButton
        variant="primary"
        compact
        :disabled="isDraftDisabled()"
        :loading="saving"
        loading-label="Saving…"
        @click="handleSave"
      >
        Save ROI
      </AppButton>
      <p v-if="locked" class="m-0 text-[color:var(--hk-text-muted)]">
        ROI is locked while Live Detect is running.
      </p>
      <span class="text-[color:var(--hk-text-muted)] tabular-nums" aria-live="polite">
        {{ frameSize.width }} × {{ frameSize.height }} px frame
      </span>
    </div>
    <p v-else class="m-0 text-[color:var(--hk-text-muted)]">Start acquisition to configure the inspection region.</p>
  </AppPanel>
</template>
