<template>
  <div class="settings-section">
    <div class="model-label-row">
      <label class="settings-label">{{ label }}</label>
      <button class="model-fetch-btn" :disabled="fetching || !apiUrl || !apiKey" @click="fetchModels">
        <i class="fas" :class="fetching ? 'fa-spinner fa-spin' : 'fa-list'"></i>
        {{ fetching ? t('fetching_models') : t('fetch_models') }}
      </button>
    </div>
    <div class="model-input-wrap">
      <input
        v-model="model"
        class="settings-input settings-top-input"
        :placeholder="placeholder || label"
        @click="openPanel"
        @keydown.esc="panelOpen = false"
      />
      <div v-if="panelOpen" class="model-picker">
        <div class="model-picker-head">
          <span>{{ t('n_models', { n: modelOptions.length }) }}</span>
          <button class="model-picker-close" @click="panelOpen = false">{{ t('collapse') }}</button>
        </div>
        <input v-model="query" class="settings-input" :placeholder="t('filter_models')" />
        <div class="model-list-head">
          <label><input type="checkbox" :checked="allVisibleChecked" @change="toggleAllVisible" /> {{ t('select_all') }}</label>
          <label class="model-only-selected"><input v-model="onlySelected" type="checkbox" /> {{ t('only_selected') }}</label>
          <span class="model-selected-count">{{ t('n_selected', { n: selectedModels.length }) }}</span>
        </div>
        <div class="model-list">
          <div
            v-for="m in filteredModels"
            :key="m"
            class="model-item"
            :class="{ active: m === model }"
            @click="chooseModel(m)"
          >
            <input v-model="selectedModels" type="checkbox" :value="m" @click.stop />
            <span>{{ m }}</span>
            <i v-if="m === model" class="fas fa-check"></i>
          </div>
          <div v-if="!filteredModels.length" class="model-empty">{{ filteredEmptyText }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '@/api/client'
import { useI18n } from '@/utils/i18n'

const props = defineProps({
  modelValue: { type: String, default: '' },
  apiUrl: { type: String, default: '' },
  apiKey: { type: String, default: '' },
  label: { type: String, default: '' },
  placeholder: { type: String, default: '' },
  keyType: { type: String, default: 'ai' },
})
const emit = defineEmits(['update:modelValue', 'error'])
const { t } = useI18n()

const model = computed({
  get: () => props.modelValue,
  set: value => emit('update:modelValue', value),
})

const fetching = ref(false)
const panelOpen = ref(false)
const query = ref('')
const onlySelected = ref(false)
const modelOptions = ref([])
const selectedModels = ref([])

const filteredModels = computed(() => {
  let list = modelOptions.value
  if (onlySelected.value) list = list.filter(m => selectedModels.value.includes(m))
  const q = query.value.trim().toLowerCase()
  return q ? list.filter(m => m.toLowerCase().includes(q)) : list
})
const allVisibleChecked = computed(() =>
  filteredModels.value.length > 0 && filteredModels.value.every(m => selectedModels.value.includes(m))
)
const filteredEmptyText = computed(() =>
  onlySelected.value && !selectedModels.value.length ? t('no_selected_models') : t('no_models_found')
)

watch(() => [props.apiUrl, props.apiKey], resetPicker)

function resetPicker() {
  panelOpen.value = false
  query.value = ''
  onlySelected.value = false
  modelOptions.value = []
  selectedModels.value = []
}
function openPanel() {
  if (modelOptions.value.length) panelOpen.value = true
}
function chooseModel(value) {
  model.value = value
  if (!selectedModels.value.includes(value)) selectedModels.value.push(value)
  panelOpen.value = false
}
function toggleAllVisible() {
  if (allVisibleChecked.value) {
    selectedModels.value = selectedModels.value.filter(m => !filteredModels.value.includes(m))
  } else {
    selectedModels.value = [...new Set([...selectedModels.value, ...filteredModels.value])]
  }
}
async function fetchModels() {
  if (fetching.value) return
  fetching.value = true
  try {
    const data = await api('/settings/ai/models', {
      method: 'POST',
      body: {
        api_url: props.apiUrl,
        api_key: props.apiKey.includes('*') ? '' : props.apiKey,
        key_type: props.keyType,
      },
    })
    modelOptions.value = data.models || []
    query.value = ''
    onlySelected.value = false
    selectedModels.value = modelOptions.value.includes(model.value) ? [model.value] : []
    panelOpen.value = true
    if (!modelOptions.value.length) emit('error', t('no_models_found'))
  } catch (err) {
    emit('error', err.message)
  } finally {
    fetching.value = false
  }
}
</script>

<style scoped>
.model-label-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.model-fetch-btn { display: flex; align-items: center; gap: 5px; padding: 4px 10px; border: 1px solid var(--border); border-radius: 6px; background: var(--surface2); color: var(--text2); font-size: 12px; cursor: pointer; transition: color .15s, border-color .15s; }
.model-fetch-btn:hover:not(:disabled) { color: var(--primary); border-color: var(--primary); }
.model-fetch-btn:disabled { opacity: .5; cursor: not-allowed; }
.model-input-wrap { position: relative; }
.model-picker { position: absolute; top: calc(100% + 4px); left: 0; right: 0; z-index: 30; padding: 10px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface2); box-shadow: 0 10px 28px rgba(0, 0, 0, .18); }
.model-picker-head { display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: var(--text3); margin-bottom: 8px; }
.model-picker-close { border: none; background: none; color: var(--text3); font-size: 12px; cursor: pointer; }
.model-picker-close:hover { color: var(--primary); }
.model-list-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; font-size: 12px; color: var(--text3); margin-top: 8px; }
.model-list-head label { display: flex; align-items: center; gap: 6px; cursor: pointer; }
.model-only-selected { white-space: nowrap; }
.model-selected-count { margin-left: auto; white-space: nowrap; }
.model-list { max-height: 200px; overflow-y: auto; margin-top: 6px; border: 1px solid var(--border); border-radius: 6px; background: var(--surface3); }
.model-item { display: flex; align-items: center; gap: 8px; padding: 6px 10px; font-size: 13px; color: var(--text2); cursor: pointer; border-bottom: 1px solid var(--border); }
.model-item:last-child { border-bottom: none; }
.model-item:hover { background: color-mix(in srgb, var(--primary) 6%, transparent); }
.model-item.active { color: var(--primary); background: color-mix(in srgb, var(--primary) 10%, transparent); }
.model-item input { flex-shrink: 0; margin: 0; }
.model-item span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.model-item .fa-check { margin-left: auto; flex-shrink: 0; font-size: 12px; color: var(--primary); }
.model-empty { padding: 12px; text-align: center; font-size: 12px; color: var(--text3); }
</style>
