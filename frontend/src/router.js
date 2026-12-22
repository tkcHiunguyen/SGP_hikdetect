import { createRouter, createWebHashHistory } from 'vue-router'
import StreamPage from './pages/StreamPage.vue'
import DetectPage from './pages/DetectPage.vue'
import ReportPage from './pages/ReportPage.vue'
import SettingsPage from './pages/SettingsPage.vue'

// AppHeader uses this list for navigation button labels, order and destinations.
export const PAGE_ROUTES = [
  { path: '/stream', name: 'stream', component: StreamPage, meta: { label: 'STREAM' } },
  { path: '/detect', name: 'detect', component: DetectPage, meta: { label: 'DETECT' } },
  { path: '/report', name: 'report', component: ReportPage, meta: { label: 'REPORT' } },
  { path: '/settings', name: 'settings', component: SettingsPage, meta: { label: 'SETTINGS' } },
]

export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    ...PAGE_ROUTES,
    { path: '/:pathMatch(.*)*', redirect: { name: 'stream' } },
  ],
})
