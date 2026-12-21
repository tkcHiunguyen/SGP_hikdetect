import { createApp } from 'vue'
import { createPinia, disposePinia } from 'pinia'
import './styles/tailwind.css'
import './styles/tokens.css'
import './styles/base.css'
import App from './App.vue'
import { router } from './router.js'

const pinia = createPinia()
const app = createApp(App).use(pinia).use(router)
app.onUnmount(() => disposePinia(pinia))
app.mount('#app')
