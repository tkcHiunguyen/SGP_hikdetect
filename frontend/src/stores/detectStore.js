import { defineStore } from 'pinia'

export const useDetectStore = defineStore('detect', {
  state: () => ({ selectedStepId: null }),
})
