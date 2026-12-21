import { defineStore } from 'pinia'

export const useSettingsStore = defineStore('settings', {
  state: () => ({ selectedSection: null }),
})
