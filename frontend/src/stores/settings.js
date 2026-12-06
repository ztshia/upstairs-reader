import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api } from '@/api/client'

const defaults = {
  ai_enabled: '0', ai_api_url: '', ai_api_key: '', ai_model: '', ai_min_length: '500',
  ai_provider: 'aliyun', ai_providers_json: '{}',
  tts_enabled: '0', tts_api_url: '', tts_api_key: '', tts_model: 'mimo-v2.5-tts', tts_voice: 'mimo_default',
}

export const useSettingsStore = defineStore('settings', () => {
  const config = ref({ ...defaults })
  const loaded = ref(false)
  const loading = ref(false)
  const aiEnabled = computed(() => config.value.ai_enabled === '1' || config.value.ai_enabled === 1)
  const ttsEnabled = computed(() => config.value.tts_enabled === '1' || config.value.tts_enabled === 1)
  const minLength = computed(() => Number(config.value.ai_min_length || 500))

  async function load(force = false) {
    if ((loaded.value && !force) || loading.value) return config.value
    loading.value = true
    try {
      const data = await api('/settings/ai')
      config.value = { ...defaults, ...data }
      loaded.value = true
      return config.value
    } finally {
      loading.value = false
    }
  }

  async function save(payload) {
    await api('/settings/ai', { method: 'PUT', body: payload })
    return load(true)
  }

  return { config, loaded, loading, aiEnabled, ttsEnabled, minLength, load, save }
})
