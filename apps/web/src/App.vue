<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { errorMessage } from './api/errors'
import { useAuthStore } from './stores/authStore'
import { useChannelStore } from './stores/channelStore'

const auth = useAuthStore()
const channels = useChannelStore()
const route = useRoute()
const router = useRouter()
const email = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')
const activeChannel = computed(() => typeof route.params.channelId === 'string' ? route.params.channelId : '')
const selectedChannel = computed(() => channels.channels.find((channel) => channel.id === activeChannel.value))
const isSettingsPage = computed(() => ['/brand', '/content', '/voice', '/templates', '/platforms']
  .some((suffix) => route.path.endsWith(suffix)))

onMounted(async () => {
  await auth.initialize()
  if (auth.user) await channels.load()
})

async function signIn(): Promise<void> {
  busy.value = true
  error.value = ''
  try {
    await auth.signIn(email.value, password.value)
    password.value = ''
    await channels.load()
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

async function signOut(): Promise<void> {
  error.value = ''
  try {
    await auth.signOut()
  } catch (reason) {
    error.value = `Không thể thu hồi phiên trên máy chủ: ${errorMessage(reason)}`
  } finally {
    channels.reset()
    await router.push('/channels')
  }
}

async function selectChannel(event: Event): Promise<void> {
  const target = event.target
  if (target instanceof HTMLSelectElement && target.value) {
    await router.push(`/c/${target.value}`)
  }
}

function sessionExpired(): void {
  auth.clear()
  channels.reset()
  error.value = 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.'
}
window.addEventListener('session-expired', sessionExpired)
onUnmounted(() => window.removeEventListener('session-expired', sessionExpired))
</script>

<template>
  <div
    v-if="auth.initializing"
    class="login-shell"
  >
    Đang kiểm tra phiên đăng nhập…
  </div>
  <main
    v-else-if="!auth.user"
    class="login-shell"
  >
    <div class="login-frame">
      <header class="login-brand">
        <RouterLink
          class="brand-lockup"
          to="/channels"
        >
          <span
            class="brand-mark"
            aria-hidden="true"
          >✦</span>
          <span>Content Studio</span>
        </RouterLink>
        <span class="login-edition">Multi-Channel SaaS</span>
      </header>
      <form
        class="card login form"
        @submit.prevent="signIn"
      >
        <p class="eyebrow">
          Chào mừng trở lại
        </p>
        <h1>Đăng nhập</h1>
        <p>Đăng nhập vào hệ thống quản lý nội dung và quy trình sản xuất video AI.</p>
        <p
          v-if="error || auth.initializationError"
          class="error"
          role="alert"
        >
          {{ error || auth.initializationError }}
        </p>
        <label>Email <input
          v-model="email"
          type="email"
          required
          autocomplete="username"
          placeholder="name@example.com"
        ></label>
        <label>Mật khẩu <input
          v-model="password"
          type="password"
          required
          autocomplete="current-password"
          placeholder="Nhập mật khẩu"
        ></label>
        <button :disabled="busy">
          {{ busy ? 'Đang đăng nhập…' : 'Đăng nhập' }}
        </button>
      </form>
      <p class="login-support">
        Chỉ hỗ trợ tài khoản nội bộ được cấp quyền.
      </p>
    </div>
  </main>
  <div
    v-else
    class="app"
  >
    <header class="topbar">
      <RouterLink
        class="brand-lockup"
        to="/channels"
        aria-label="Content Studio - danh sách kênh"
      >
        <span
          class="brand-mark"
          aria-hidden="true"
        >✦</span>
        <span class="brand-name">Content Studio</span>
      </RouterLink>
      <span
        v-if="activeChannel"
        class="header-divider"
        aria-hidden="true"
      >/</span>
      <label
        v-if="activeChannel"
        class="selector"
      >
        <span class="visually-hidden">Chọn kênh nội dung</span>
        <select
          :value="activeChannel"
          :disabled="channels.loading"
          @change="selectChannel"
        >
          <option
            value=""
            disabled
          >Chọn kênh</option>
          <option
            v-for="channel in channels.channels"
            :key="channel.id"
            :value="channel.id"
          >{{ channel.name }}</option>
        </select>
      </label>
      <RouterLink
        v-else
        class="header-context"
        to="/channels"
      >Channels</RouterLink>
      <div class="top-actions">
        <div class="user-profile">
          <span
            class="user-avatar"
            aria-hidden="true"
          >{{ auth.user.displayName.slice(0, 2).toUpperCase() }}</span>
          <span class="user-details">
            <strong>{{ auth.user.displayName }}</strong>
            <small>{{ selectedChannel?.role ?? 'Workspace' }}</small>
          </span>
        </div>
        <button
          class="secondary small"
          @click="signOut"
        >
          Đăng xuất
        </button>
      </div>
    </header>
    <div
      class="layout"
      :class="{ 'layout-with-sidebar': activeChannel }"
    >
      <nav
        v-if="activeChannel"
        class="sidebar"
        aria-label="Điều hướng chính"
      >
        <div class="sidebar-links">
          <RouterLink
            :to="`/c/${activeChannel}`"
            exact-active-class="nav-active"
          >
            <span
              class="nav-icon"
              aria-hidden="true"
            >▦</span>Dashboard
          </RouterLink>
          <RouterLink :to="`/c/${activeChannel}/content-studio`">
            <span
              class="nav-icon"
              aria-hidden="true"
            >⌘</span>Content Workflow
          </RouterLink>
          <RouterLink :to="`/c/${activeChannel}/assets`">
            <span
              class="nav-icon"
              aria-hidden="true"
            >▧</span>Asset &amp; Voice
          </RouterLink>
          <RouterLink :to="`/c/${activeChannel}/video`">
            <span
              class="nav-icon"
              aria-hidden="true"
            >▣</span>Video Studio
          </RouterLink>
        </div>
        <div class="sidebar-footer">
          <RouterLink
            :to="`/c/${activeChannel}/brand`"
            :class="{ 'nav-active': isSettingsPage }"
          >
            <span
              class="nav-icon"
              aria-hidden="true"
            >⚙</span>Settings
          </RouterLink>
        </div>
      </nav>
      <main class="content">
        <p
          v-if="channels.error"
          role="alert"
          class="error channel-load-error"
        >
          {{ channels.error }}
          <button
            class="small secondary"
            @click="channels.load"
          >
            Thử lại
          </button>
        </p>
        <RouterView v-slot="{ Component }">
          <component
            :is="Component"
            :key="route.fullPath"
          />
        </RouterView>
      </main>
    </div>
  </div>
</template>
