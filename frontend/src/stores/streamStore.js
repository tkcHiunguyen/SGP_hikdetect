import { defineStore } from 'pinia'

const DEFAULT_SIDEBAR_WIDTH_PX = 270

export const useStreamStore = defineStore('stream', {
  state: () => ({
    sourcesWidth: DEFAULT_SIDEBAR_WIDTH_PX,
    sourcesCollapsed: false,
    controlWidth: DEFAULT_SIDEBAR_WIDTH_PX,
    controlCollapsed: false,
  }),
})
