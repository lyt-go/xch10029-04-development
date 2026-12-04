import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import RainAlertView from '@/views/RainAlertView.vue'
import RiskDashboard from '@/views/RiskDashboard.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/risk', name: 'risk', component: RiskDashboard },
    { path: '/rain-alert', name: 'rain-alert', component: RainAlertView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router