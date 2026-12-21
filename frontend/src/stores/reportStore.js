import { defineStore } from 'pinia'

export const useReportStore = defineStore('report', {
  state: () => ({ selectedReportId: null }),
})
