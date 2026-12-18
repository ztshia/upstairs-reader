<template>
  <Teleport to="body">
    <div v-if="open" id="modal-settings-overlay" class="modal-overlay visible" @click.self="close">
      <div id="settings-box" class="settings-modal">
        <div class="settings-nav">
          <div class="settings-nav-user">
            <div class="settings-nav-avatar">
              <img v-if="avatar" :src="avatar" alt="" class="settings-avatar-image" />
              <span v-else>{{ (auth.displayName || '?').charAt(0).toUpperCase() }}</span>
            </div>
            <div class="settings-nav-name">{{ auth.displayName }}</div>
          </div>
          <nav class="settings-nav-list">
            <button v-for="item in panels" :key="item.id" class="settings-nav-item" :class="{ active: panel === item.id }" @click="panel = item.id">
              <i :class="item.icon"></i><span>{{ t(item.id) }}</span>
            </button>
          </nav>
        </div>

        <div class="settings-content">
          <div v-if="panel === 'personal_settings'" class="settings-panel">
            <div class="settings-section">
              <label class="settings-label"><i class="fas fa-image"></i> {{ t('avatar') }}</label>
              <div class="avatar-edit-row">
                <div class="settings-avatar-preview settings-avatar-large">
                  <img v-if="avatar" :src="avatar" alt="" class="settings-avatar-image" />
                  <span v-else>{{ (displayName || auth.displayName || '?').charAt(0).toUpperCase() }}</span>
                </div>
                <div class="avatar-edit-controls">
                  <input ref="avatarFile" type="file" accept="image/*" hidden @change="uploadAvatar" />
                  <button class="settings-upload-btn" :disabled="busy" @click="avatarFile?.click()"><i class="fas fa-upload"></i> {{ t('upload') }}</button>
                  <div class="avatar-url-label">{{ t('or') }}</div>
                  <input v-model="avatar" class="settings-input" type="url" placeholder="https://..." />
                </div>
              </div>
            </div>
            <div class="settings-section"><label class="settings-label"><i class="fas fa-user"></i> {{ t('display_name') }}</label><input v-model="displayName" class="settings-input settings-top-input" name="display-name" autocomplete="off" /></div>
            <div class="settings-section"><label class="settings-label"><i class="fas fa-at"></i> {{ t('username') }}</label><div class="settings-input settings-top-input settings-static">{{ auth.username }}</div></div>
            <div class="settings-actions"><button class="settings-btn-secondary" @click="close">{{ t('cancel') }}</button><button class="settings-btn-primary" :disabled="busy" @click="saveProfile">{{ t('save') }}</button></div>
          </div>

          <div v-else-if="panel === 'security_settings'" class="settings-panel">
            <div class="settings-section">
              <label class="settings-label"><i class="fas fa-key"></i> {{ t('change_password') }}</label>
              <input v-model="passwords.old" type="password" name="pwd-old" class="settings-input settings-top-input" :placeholder="t('old_password')" autocomplete="off" data-lpignore="true" data-1p-ignore />
              <input v-model="passwords.next" type="password" name="pwd-new" class="settings-input settings-top-input" :placeholder="t('new_password')" autocomplete="new-password" data-lpignore="true" data-1p-ignore />
              <input v-model="passwords.confirm" type="password" name="pwd-confirm" class="settings-input settings-top-input" :placeholder="t('confirm_password')" autocomplete="new-password" data-lpignore="true" data-1p-ignore />
              <button class="settings-btn-primary password-button" :disabled="busy" @click="changePassword">{{ t('update_password') }}</button>
            </div>
            <div v-if="auth.isAdmin" class="settings-section">
              <label class="settings-label admin-label"><i class="fas fa-tools"></i> {{ t('system_admin') }}</label>
              <div class="settings-row settings-top-input"><span>{{ t('open_registration') }}</span><button class="settings-toggle-btn" :class="{ active: registrationOpen }" @click="toggleRegistration">{{ registrationOpen ? t('opened') : t('closed') }}</button></div>
            </div>
            <div class="settings-section logout-section"><button class="settings-btn-secondary logout-button" @click="logout">{{ t('logout') }}</button></div>
          </div>

          <div v-else-if="panel === 'preference_settings'" class="settings-panel">
            <div class="settings-section">
              <div class="settings-row"><span><i class="fas fa-palette"></i> {{ t('theme') }}</span><button class="settings-toggle-btn" @click="toggleTheme">{{ isDark ? t('dark') : t('light') }}</button></div>
              <div class="settings-row"><span><i class="fas fa-language"></i> {{ t('language') }}</span><button class="settings-toggle-btn" @click="toggleLanguage">{{ lang === 'zh-Hans' ? t('simplified') : t('traditional') }}</button></div>
              <div class="settings-row"><span><i class="fas fa-th-large"></i> {{ t('default_view') }}</span><button class="settings-toggle-btn" @click="toggleView">{{ reader.view === 'grid' ? t('grid') : t('list') }}</button></div>
            </div>
          </div>

          <div v-else class="settings-panel">
            <div class="settings-section"><div class="settings-row"><span><img src="/static/icons/ai.svg" class="ai-inline-icon" /> {{ t('ai_summary_label') }}</span><button class="settings-toggle-btn" :class="{ active: form.ai_enabled }" @click="form.ai_enabled = !form.ai_enabled">{{ form.ai_enabled ? t('enabled') : t('disabled') }}</button></div></div>
            <div v-if="form.ai_enabled">
              <div class="ai-tabs">
                <button class="ai-tab" :class="{ active: aiTab === 'summary' }" @click="aiTab = 'summary'"><i class="fas fa-file-lines"></i> {{ t('summary_tab') }}</button>
                <button class="ai-tab" :class="{ active: aiTab === 'tts' }" @click="aiTab = 'tts'"><i class="fas fa-volume-high"></i> {{ t('tts_tab') }}</button>
              </div>
              <div v-if="aiTab === 'summary'">
                <div class="settings-section"><label class="settings-label">{{ t('api_url') }}</label><div class="provider-select-wrap"><select v-model="form.ai_provider" @change="providerChanged"><option v-for="(provider, key) in providers" :key="key" :value="key">{{ t(provider.name) }}</option></select><input v-model="form.ai_api_url" :readonly="form.ai_provider !== 'custom'" placeholder="https://api.openai.com/v1/chat/completions" /></div></div>
                <div class="settings-section"><label class="settings-label">API Key</label><div class="key-input-wrap"><input v-model="form.ai_api_key" :type="showAiKey ? 'text' : 'password'" class="settings-input" name="ai-api-key" placeholder="sk-..." autocomplete="off" data-lpignore="true" data-1p-ignore data-form-type="other" /><button class="key-toggle-btn" @click="showAiKey = !showAiKey"><i :class="showAiKey ? 'fas fa-eye-slash' : 'fas fa-eye'"></i></button></div></div>
                <ModelPicker v-model="form.ai_model" :api-url="form.ai_api_url" :api-key="form.ai_api_key" :label="t('model_name')" @error="notify($event, true)" />
                <div class="settings-section"><label class="settings-label">{{ t('char_threshold') }}</label><select v-model="form.ai_min_length" class="settings-input settings-top-input"><option v-for="n in [0, 500, 800, 1000, 2000, 3000]" :key="n" :value="n">{{ n === 0 ? t('unlimited') : t('n_chars', { n }) }}</option></select></div>
                <div class="settings-section"><button class="settings-btn-secondary full-button" :disabled="testingAi" @click="testAi"><i class="fas fa-plug"></i> {{ testingAi ? t('testing') : t('test_connection') }}</button></div>
              </div>
              <div v-else>
                <div class="settings-section"><div class="settings-row"><span><i class="fas fa-volume-high"></i> {{ t('tts_label') }}</span><button class="settings-toggle-btn" :class="{ active: form.tts_enabled }" @click="form.tts_enabled = !form.tts_enabled">{{ form.tts_enabled ? t('enabled') : t('disabled') }}</button></div></div>
                <div v-if="form.tts_enabled">
                  <div class="settings-section"><label class="settings-label">{{ t('api_url') }}</label><div class="provider-select-wrap"><select v-model="ttsProvider" @change="ttsProviderChanged"><option value="mimo">小米 MiMo</option><option value="openai">OpenAI</option><option value="custom">{{ t('provider_custom') }}</option></select><input v-model="form.tts_api_url" :readonly="ttsProvider !== 'custom'" /></div></div>
                  <div class="settings-section"><label class="settings-label">API Key</label><div class="key-input-wrap"><input v-model="form.tts_api_key" :type="showTtsKey ? 'text' : 'password'" class="settings-input" name="tts-api-key" autocomplete="off" data-lpignore="true" data-1p-ignore data-form-type="other" /><button class="key-toggle-btn" @click="showTtsKey = !showTtsKey"><i :class="showTtsKey ? 'fas fa-eye-slash' : 'fas fa-eye'"></i></button></div></div>
                  <ModelPicker v-model="form.tts_model" :api-url="form.tts_api_url" :api-key="form.tts_api_key" :label="t('model_name')" placeholder="mimo-v2.5-tts" key-type="tts" @error="notify($event, true)" />
                  <div class="settings-section"><button class="settings-btn-secondary full-button" :disabled="testingTts" @click="testTts"><i class="fas fa-plug"></i> {{ testingTts ? t('testing') : t('test_connection') }}</button></div>
                </div>
              </div>
            </div>
            <div class="settings-actions"><button class="settings-btn-secondary" @click="close">{{ t('cancel') }}</button><button class="settings-btn-primary" :disabled="busy" @click="saveAi">{{ t('save') }}</button></div>
          </div>
          <div v-if="message" class="settings-message" :class="{ error: messageError }">{{ message }}</div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useReaderStore } from '@/stores/reader'
import { useSettingsStore } from '@/stores/settings'
import { useTheme } from '@/composables/useTheme'
import { useI18n } from '@/utils/i18n'
import { api } from '@/api/client'
import ModelPicker from './ModelPicker.vue'

const props = defineProps({ open: Boolean })
const emit = defineEmits(['close'])
const auth = useAuthStore()
const reader = useReaderStore()
const settings = useSettingsStore()
const router = useRouter()
const { isDark, toggleTheme } = useTheme()
const { lang, t, toggleLanguage } = useI18n()
const panels = [
  { id: 'personal_settings', icon: 'fas fa-user' },
  { id: 'security_settings', icon: 'fas fa-shield-alt' },
  { id: 'preference_settings', icon: 'fas fa-sliders-h' },
  { id: 'ai_settings', icon: 'fas fa-wand-magic-sparkles' },
]
const providers = {
  aliyun: { name: 'provider_aliyun', url: 'https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions' },
  tencent: { name: 'provider_tencent', url: 'https://tokenhub.tencentmaas.com/v1/chat/completions' },
  volcano: { name: 'provider_volcano', url: 'https://ark.cn-beijing.volces.com/api/v3/responses/chat/completions' },
  volcano_ark: { name: 'provider_volcano_ark', url: 'https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions' },
  siliconflow: { name: 'provider_siliconflow', url: 'https://api.siliconflow.cn/v1/chat/completions' },
  deepseek: { name: 'provider_deepseek', url: 'https://api.deepseek.com/chat/completions' },
  moonshot: { name: 'provider_moonshot', url: 'https://api.moonshot.cn/v1/chat/completions' },
  zhipu: { name: 'provider_zhipu', url: 'https://open.bigmodel.cn/api/paas/v4/chat/completions' },
  stepfun: { name: 'provider_stepfun', url: 'https://api.stepfun.com/v1/chat/completions' },
  sensenova: { name: 'provider_sensenova', url: 'https://token.sensenova.cn/v1/chat/completions' },
  minimax: { name: 'provider_minimax', url: 'https://api.minimaxi.com/v1/chat/completions' },
  xiaohongshu: { name: 'provider_xiaohongshu', url: 'https://note3-prev-api.askdiandian.com/v1/chat/completions' },
  custom: { name: 'provider_custom', url: '' },
}
const ttsUrls = { mimo: 'https://api.xiaomimimo.com/v1/chat/completions', openai: 'https://api.openai.com/v1/chat/completions' }

function parseProviders(value) {
  try {
    const parsed = JSON.parse(value || '{}')
    return parsed && typeof parsed === 'object' ? parsed : {}
  } catch {
    return {}
  }
}

const panel = ref('personal_settings')
const aiTab = ref('summary')
const displayName = ref('')
const avatar = ref('')
const avatarFile = ref(null)
const passwords = reactive({ old: '', next: '', confirm: '' })
const registrationOpen = ref(false)
const form = reactive({ ai_enabled: false, ai_provider: 'aliyun', ai_api_url: '', ai_api_key: '', ai_model: '', ai_min_length: 500, tts_enabled: false, tts_api_url: '', tts_api_key: '', tts_model: 'mimo-v2.5-tts', tts_voice: 'mimo_default' })
// 后端 ai_providers_json 里按厂商存了各自的 url/key/model，切换厂商时要能从里面恢复
const providersData = ref({})
const ttsProvider = ref('mimo')
const showAiKey = ref(false)
const showTtsKey = ref(false)
const busy = ref(false)
const testingAi = ref(false)
const testingTts = ref(false)
const message = ref('')
const messageError = ref(false)

watch(() => props.open, async open => {
  if (!open) return
  panel.value = 'personal_settings'
  message.value = ''
  displayName.value = auth.profile?.display_name || auth.displayName
  avatar.value = auth.profile?.avatar || ''
  Object.assign(passwords, { old: '', next: '', confirm: '' })
  await settings.load(true)
  const c = settings.config
  providersData.value = parseProviders(c.ai_providers_json)
  const savedProvider = c.ai_provider || 'aliyun'
  // 已下线的厂商（如七牛云）回退到默认厂商，避免下拉框空白
  const provider = providers[savedProvider] ? savedProvider : 'aliyun'
  const keepLegacy = savedProvider === provider
  const config = providersData.value[provider] || {}
  Object.assign(form, {
    ai_enabled: settings.aiEnabled,
    ai_provider: provider,
    ai_api_url: config.api_url || (keepLegacy ? c.ai_api_url : '') || providers[provider]?.url || '',
    ai_api_key: config.api_key || (keepLegacy ? c.ai_api_key : ''),
    ai_model: config.model || (keepLegacy ? c.ai_model : ''),
    ai_min_length: Number(c.ai_min_length || 500),
    tts_enabled: settings.ttsEnabled, tts_api_url: c.tts_api_url, tts_api_key: c.tts_api_key,
    tts_model: c.tts_model, tts_voice: c.tts_voice,
  })
  ttsProvider.value = Object.entries(ttsUrls).find(([, url]) => url === form.tts_api_url)?.[0] || 'custom'
  if (auth.isAdmin) {
    try { registrationOpen.value = (await api('/settings/registration')).allow } catch { /* ignore */ }
  }
})
function close() { emit('close') }
function notify(text, error = false) { message.value = text; messageError.value = error }
async function run(action, success = t('saved')) {
  busy.value = true
  notify('')
  try { await action(); if (success) notify(success) } catch (err) { notify(err.message, true) } finally { busy.value = false }
}
function saveProfile() { return run(() => auth.updateProfile(displayName.value.trim(), avatar.value.trim())) }
async function uploadAvatar(event) {
  const file = event.target.files?.[0]
  if (!file) return
  if (file.size > 2 * 1024 * 1024) { notify(t('file_too_large'), true); return }
  await run(async () => { const data = await auth.uploadAvatar(file); avatar.value = data.avatar }, t('avatar_uploaded'))
  event.target.value = ''
}
function changePassword() {
  if (passwords.next.length < 4) { notify(t('new_password_short'), true); return }
  if (passwords.next !== passwords.confirm) { notify(t('password_mismatch'), true); return }
  return run(async () => { await auth.changePassword(passwords.old, passwords.next); Object.assign(passwords, { old: '', next: '', confirm: '' }) }, t('password_updated'))
}
function toggleRegistration() {
  const next = !registrationOpen.value
  return run(async () => { await api('/settings/registration', { method: 'PUT', body: { allow: next } }); registrationOpen.value = next }, t('registration_updated'))
}
function toggleView() { reader.setView(reader.view === 'grid' ? 'list' : 'grid') }
function logout() {
  if (!window.confirm(t('confirm_logout'))) return
  auth.logout()
  close()
  router.replace('/login')
}
function providerChanged() {
  const provider = form.ai_provider
  if (provider === 'custom') {
    form.ai_api_url = ''
    form.ai_api_key = ''
    form.ai_model = ''
    return
  }
  const config = providersData.value[provider] || {}
  form.ai_api_url = config.api_url || providers[provider]?.url || ''
  form.ai_api_key = config.api_key || ''
  form.ai_model = config.model || ''
}
function ttsProviderChanged() {
  if (ttsProvider.value !== 'custom') form.tts_api_url = ttsUrls[ttsProvider.value]
}
function saveAi() {
  return run(async () => {
    const payload = {
      ai_enabled: form.ai_enabled, ai_provider: form.ai_provider, ai_api_url: form.ai_api_url,
      ai_model: form.ai_model, ai_min_length: form.ai_min_length,
      tts_enabled: form.tts_enabled, tts_api_url: form.tts_api_url,
      tts_model: form.tts_model, tts_voice: form.tts_voice,
    }
    if (form.ai_api_key && !form.ai_api_key.includes('*')) payload.ai_api_key = form.ai_api_key
    if (form.tts_api_key && !form.tts_api_key.includes('*')) payload.tts_api_key = form.tts_api_key
    await settings.save(payload)
  }, t('ai_saved'))
}
async function testAi() {
  testingAi.value = true
  await run(async () => {
    const data = await api('/settings/ai/test', { method: 'POST', body: { api_url: form.ai_api_url, api_key: form.ai_api_key.includes('*') ? '' : form.ai_api_key, model: form.ai_model } })
    notify(data.message || t('connect_success'))
  }, '')
  testingAi.value = false
}
async function testTts() {
  testingTts.value = true
  await run(async () => {
    const data = await api('/settings/tts/test', { method: 'POST', body: { api_url: form.tts_api_url, api_key: form.tts_api_key.includes('*') ? '' : form.tts_api_key, model: form.tts_model } })
    notify(data.message || t('connect_success'))
  }, '')
  testingTts.value = false
}
</script>

<style scoped>
.settings-avatar-image { width: 100%; height: 100%; object-fit: cover; }
.settings-nav-name { font-size: 14px; font-weight: 600; margin-top: 8px; word-break: break-all; text-align: center; }
.avatar-edit-row { display: flex; align-items: center; gap: 16px; margin-top: 8px; }
.avatar-edit-controls { flex: 1; min-width: 0; }
.avatar-url-label { font-size: 12px; color: var(--text3); margin: 8px 0 4px; }
.settings-top-input { margin-top: 8px; }
.settings-static { display: flex; align-items: center; min-height: 40px; color: var(--text3); background: var(--surface3); cursor: default; }
.password-button { margin-top: 12px; }
.admin-label { color: var(--danger); }
.logout-section { margin-top: 24px; }
.logout-button { width: 100%; padding: 12px; font-size: 15px; color: #fff; background: var(--danger); border: 1px solid var(--danger); border-radius: 8px; }
.ai-inline-icon { width: 1em; height: 1em; vertical-align: middle; }
.full-button { width: 100%; }
.settings-message { position: absolute; left: 20px; right: 20px; bottom: 8px; text-align: center; font-size: 12px; color: var(--primary); pointer-events: none; }
.settings-message.error { color: var(--danger); }
.settings-content { position: relative; }
</style>
