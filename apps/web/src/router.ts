import { createRouter, createWebHistory } from 'vue-router'
import ChannelList from './views/ChannelList.vue'
import ChannelForm from './views/ChannelForm.vue'
import ChannelDashboard from './views/ChannelDashboard.vue'
import BrandSettings from './views/BrandSettings.vue'
import ContentSettings from './views/ContentSettings.vue'
import ResourceSettings from './views/ResourceSettings.vue'
import ContentStudio from './views/ContentStudio.vue'
import AssetStudio from './views/AssetStudio.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/channels' },
    { path: '/channels', component: ChannelList },
    { path: '/channels/new', component: ChannelForm },
    { path: '/c/:channelId', component: ChannelDashboard },
    { path: '/c/:channelId/content-studio', component: ContentStudio },
    { path: '/c/:channelId/assets', component: AssetStudio },
    { path: '/c/:channelId/video', component: () => import('./views/VideoStudio.vue') },
    { path: '/c/:channelId/edit', component: ChannelForm },
    { path: '/c/:channelId/brand', component: BrandSettings },
    { path: '/c/:channelId/content', component: ContentSettings },
    { path: '/c/:channelId/voice', component: ResourceSettings, props: { kind: 'voice-profiles' } },
    { path: '/c/:channelId/platforms', component: ResourceSettings, props: { kind: 'social-accounts' } },
    { path: '/c/:channelId/templates', component: ResourceSettings, props: { kind: 'templates' } },
    { path: '/:pathMatch(.*)*', redirect: '/channels' },
  ],
})
