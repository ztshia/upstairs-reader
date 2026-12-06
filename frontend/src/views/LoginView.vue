<template>
  <div class="vue-login-page">
    <div class="login-container">
      <img src="/static/logo.png" alt="" class="login-logo" />
      <div class="login-title">階上悦读</div>
      <div class="login-subtitle">{{ mode === 'login' ? t('slogan_login') : t('slogan_register') }}</div>
      <div class="login-card">
        <form autocomplete="on" @submit.prevent="submit">
          <div class="form-group">
            <label for="username">{{ t('username') }}</label>
            <input id="username" v-model.trim="username" name="username" :placeholder="t('username_placeholder')" autocomplete="username" required />
          </div>
          <div class="form-group">
            <label for="password">{{ t('password') }}</label>
            <input id="password" v-model="password" type="password" name="password" :placeholder="t('password_placeholder')" :autocomplete="mode === 'login' ? 'current-password' : 'new-password'" required />
          </div>
          <div v-if="mode === 'register'" class="form-group">
            <label for="confirm-password">{{ t('confirm_password_short') }}</label>
            <input id="confirm-password" v-model="confirmation" type="password" :placeholder="t('confirm_password_placeholder')" autocomplete="new-password" />
          </div>
          <div v-if="error" class="login-error" role="alert"><i class="fas fa-circle-exclamation"></i><span>{{ error }}</span></div>
          <button type="submit" class="btn-login" :disabled="loading">{{ loading ? (mode === 'login' ? t('logging_in') : t('registering')) : (mode === 'login' ? t('login') : t('register')) }}</button>
        </form>
        <div class="switch-mode">
          <span>{{ mode === 'login' ? t('no_account') : t('has_account') }}</span>
          <a role="button" tabindex="0" @click="switchMode" @keydown.enter="switchMode">{{ mode === 'login' ? t('register_new') : t('go_login') }}</a>
        </div>
      </div>
      <div class="login-footer">階上悦读 &copy; {{ new Date().getFullYear() }}</div>
    </div>
    <button class="theme-toggle" type="button" :title="t('theme_toggle')" @click="toggleTheme"><i :class="isDark ? 'fas fa-sun' : 'fas fa-moon'"></i></button>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useTheme } from '@/composables/useTheme'
import { useI18n } from '@/utils/i18n'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { isDark, toggleTheme } = useTheme()
const { t } = useI18n()
const mode = ref('login')
const username = ref('')
const password = ref('')
const confirmation = ref('')
const error = ref('')
const loading = ref(false)

function switchMode() {
  mode.value = mode.value === 'login' ? 'register' : 'login'
  error.value = ''
  confirmation.value = ''
  document.title = `${mode.value === 'login' ? t('page_login') : t('page_register')} - 階上悦读`
}

async function submit() {
  error.value = ''
  const name = username.value.trim().toLowerCase()
  if (!name || !password.value) {
    error.value = t('err_empty_credentials')
    return
  }
  if (mode.value === 'register' && password.value !== confirmation.value) {
    error.value = t('password_mismatch')
    return
  }
  if (mode.value === 'register' && password.value.length < 4) {
    error.value = t('err_password_short')
    return
  }
  loading.value = true
  try {
    if (mode.value === 'login') await auth.login(name, password.value)
    else await auth.register(name, password.value)
    const target = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/')
      ? route.query.redirect : '/'
    await router.replace(target)
  } catch (err) {
    error.value = err.message || t('err_network')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.vue-login-page { font-family: 'Noto Sans SC', -apple-system, BlinkMacSystemFont, sans-serif; }
.login-container { width: 100%; max-width: 380px; text-align: center; }
.login-logo { width: 72px; height: 72px; border-radius: 18px; margin-bottom: 16px; box-shadow: 0 4px 20px rgba(0,0,0,.3); }
.login-title { font-size: 26px; font-weight: 600; letter-spacing: 2px; margin-bottom: 4px; }
.login-subtitle { font-size: 13px; color: var(--text3); margin-bottom: 36px; }
.login-card { background: var(--glass-bg); border: 1px solid var(--glass-border); border-radius: 16px; padding: 32px 28px; backdrop-filter: blur(20px); }
.form-group { margin-bottom: 18px; text-align: left; }
.form-group label { display: block; font-size: 12px; font-weight: 500; color: var(--text2); margin-bottom: 8px; letter-spacing: .5px; }
.form-group input { width: 100%; padding: 12px 14px; border: 1px solid var(--border); border-radius: 10px; background: var(--surface); color: var(--text); font-size: 15px; outline: none; }
.form-group input:focus { border-color: var(--primary); box-shadow: 0 0 0 3px rgba(107,142,142,.15); }
.login-error { color: var(--danger); font-size: 13px; margin-bottom: 14px; display: flex; gap: 7px; text-align: left; }
.btn-login { width: 100%; padding: 13px; border: none; border-radius: 10px; background: var(--primary); color: #fff; font-size: 15px; cursor: pointer; }
.btn-login:disabled { opacity: .5; cursor: not-allowed; }
.switch-mode { margin-top: 20px; font-size: 13px; color: var(--text3); }
.switch-mode a { color: var(--primary); cursor: pointer; margin-left: 3px; }
.login-footer { margin-top: 28px; font-size: 11px; color: var(--text3); }
.theme-toggle { position: fixed; top: 16px; right: 16px; width: 36px; height: 36px; border-radius: 50%; background: var(--glass-bg); border: 1px solid var(--glass-border); color: var(--text2); cursor: pointer; }
@media (max-width: 480px) { .login-card { padding: 24px 20px; } .login-logo { width: 60px; height: 60px; } .login-title { font-size: 22px; } }
</style>
