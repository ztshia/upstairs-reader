<template>
  <div class="vue-newspaper-page" :class="{ light: !isDark }">
    <div class="atmosphere" aria-hidden="true">
      <div class="blob blob-1"></div>
      <div class="blob blob-2"></div>
    </div>

    <header>
      <div class="logo">
        <div class="logo-icon"><i class="fas fa-podcast"></i></div>
        <div>
          <div class="logo-text">{{ t('brand_voice_news') }}</div>
          <div class="logo-sub">VOICE NEWS</div>
        </div>
      </div>
      <ul class="nav-links">
        <li><RouterLink to="/">{{ t('nav_subscriptions') }}</RouterLink></li>
        <li><RouterLink to="/newspaper" class="active" aria-current="page">{{ t('nav_newspaper') }}</RouterLink></li>
      </ul>
      <div class="header-actions">
        <button class="theme-toggle" type="button" :title="t('theme_toggle')" @click="toggleTheme">
          <i :class="isDark ? 'fas fa-moon' : 'fas fa-sun'"></i>
        </button>
        <button class="np-refresh-btn" type="button" :disabled="loading" @click="loadItems">
          <i class="fas fa-arrow-rotate-right" :class="{ 'fa-spin': loading }"></i>{{ t('refresh_batch') }}
        </button>
      </div>
    </header>

    <main>
      <section class="news-panel" :aria-label="t('news_list')">
        <div class="panel-header">
          <h2>{{ dateTitle }}</h2>
          <p>{{ lunarSub }}</p>
        </div>
        <div v-if="loading" class="np-loading" role="status">
          <i class="fas fa-circle-notch"></i>{{ t('loading_news') }}
        </div>
        <div v-else-if="error" class="np-empty" role="alert">
          <i class="fas fa-exclamation-triangle"></i>
          <div>{{ t('load_failed') }}{{ error }}</div>
          <button class="np-refresh-btn" type="button" @click="loadItems">{{ t('retry') }}</button>
        </div>
        <div v-else-if="!groupedItems.length" class="np-empty">
          <i class="fas fa-newspaper"></i>
          <div>{{ t('no_news') }}<br>{{ t('no_news_hint') }}</div>
        </div>
        <div v-else id="newsList">
          <section v-for="group in groupedItems" :key="group.key" class="day-section">
            <div class="day-header">
              <span class="day-date">{{ group.dateLabel }}</span>
              <span class="day-weekday">{{ group.weekday }}</span>
              <span class="day-count">{{ t('articles_count', { n: group.items.length }) }}</span>
            </div>
            <article
              v-for="item in group.items"
              :key="item.id"
              class="news-item"
              :class="{ active: currentItem?.id === item.id }"
              tabindex="0"
              role="button"
              :aria-pressed="currentItem?.id === item.id"
              @click="selectItem(item.id)"
              @keydown.enter.prevent="selectItem(item.id)"
              @keydown.space.prevent="selectItem(item.id)"
            >
              <div class="news-item-top">
                <span class="news-feed">{{ item.feed_title || '' }}</span>
                <i v-if="item.has_audio" class="fas fa-volume-up news-audio-icon" :title="t('has_audio')"></i>
                <i v-else-if="item.summary && textLength(item) >= 500" class="fas fa-file-lines news-audio-icon news-summary-icon" :title="t('has_summary')"></i>
              </div>
              <h3>{{ item.title || t('untitled') }}</h3>
              <p>{{ (item.summary || '').substring(0, 80) }}</p>
              <div class="play-hint" aria-hidden="true"><i class="fas fa-play"></i></div>
            </article>
          </section>
        </div>
      </section>

      <section class="player-panel" :aria-label="t('news_player')">
        <div class="vinyl-container">
          <div class="vinyl-glow" :class="{ paused: !isPlaying }"></div>
          <div class="vinyl-disc" :class="{ playing: isPlaying }">
            <div class="vinyl-outer"></div>
            <div class="vinyl-grooves"></div>
            <div class="vinyl-label">
              <img
                v-if="currentItem?.cover_url && !coverFailed"
                class="vinyl-cover"
                :src="currentItem.cover_url"
                alt=""
                @error="coverFailed = true"
              >
              <template v-else>
                <i class="fas fa-microphone-lines"></i>
                <span>AI SUMMARY</span>
              </template>
            </div>
            <div class="vinyl-center"></div>
          </div>
          <div class="tonearm" :class="{ playing: isPlaying }" aria-hidden="true">
            <div class="tonearm-arm"></div>
            <div class="tonearm-head"></div>
            <div class="tonearm-pivot"></div>
          </div>
        </div>

        <div :key="currentItem?.id || 'empty'" class="now-playing fade-switch" aria-live="polite">
          <div class="now-playing-label">{{ currentItem ? t('now_playing') : t('podcast') }}</div>
          <h2 :class="{ 'now-playing-placeholder': !currentItem }">{{ currentItem?.title || t('select_news') }}</h2>
          <div class="subtitle">{{ currentSubtitle }}</div>
        </div>

        <div class="np-status" :class="status.type" role="status" aria-live="polite">
          <i class="fas" :class="statusIcon"></i>
          <span>{{ status.key ? t(status.key) : status.text }}</span>
        </div>

        <div class="progress-container">
          <div
            ref="progressBar"
            class="progress-bar-wrapper"
            role="slider"
            tabindex="0"
            :aria-label="t('progress_label')"
            aria-valuemin="0"
            :aria-valuemax="Math.round(duration)"
            :aria-valuenow="Math.round(currentTime)"
            @pointerdown="startSeek"
            @pointermove="dragSeek"
            @pointerup="endSeek"
            @pointercancel="endSeek"
            @keydown.left.prevent="skip(-15)"
            @keydown.right.prevent="skip(15)"
          >
            <div class="progress-fill" :style="{ width: `${progressPercent}%` }">
              <div class="progress-thumb"></div>
            </div>
          </div>
          <div class="progress-times">
            <span>{{ formatAudioTime(currentTime) }}</span>
            <span>{{ formatAudioTime(duration) }}</span>
          </div>
        </div>

        <div class="controls">
          <button class="ctrl-btn fav-btn" type="button" :disabled="!currentItem || starSaving" :title="auth.isAuthenticated ? t('favorite') : t('favorite_login')" @click="toggleFavorite">
            <i :class="starred ? 'fas fa-heart' : 'far fa-heart'"></i>
          </button>
          <button class="ctrl-btn" type="button" :disabled="!canPrevious" :title="t('prev_track')" @click="selectAdjacent(-1)"><i class="fas fa-backward-step"></i></button>
          <button class="ctrl-btn ctrl-play" type="button" :disabled="!currentItem || preparing" :title="isPlaying ? t('pause') : t('play')" @click="togglePlay">
            <i :class="preparing ? 'fas fa-spinner fa-spin' : (isPlaying ? 'fas fa-pause' : 'fas fa-play')"></i>
          </button>
          <button class="ctrl-btn" type="button" :disabled="!canNext" :title="t('next_track')" @click="selectAdjacent(1)"><i class="fas fa-forward-step"></i></button>
          <button class="ctrl-btn" type="button" :disabled="!duration" :title="t('back_15')" @click="skip(-15)"><i class="fas fa-rotate-left"></i></button>
          <button class="ctrl-btn" type="button" :disabled="!duration" :title="t('forward_15')" @click="skip(15)"><i class="fas fa-rotate-right"></i></button>
        </div>
      </section>
    </main>

    <audio ref="audioElement" preload="auto" @play="handlePlay" @pause="handlePause" @timeupdate="handleTimeUpdate" @loadedmetadata="handleMetadata" @durationchange="handleMetadata" @ended="handleEnded" @error="handleAudioError"></audio>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { api } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { useTheme } from '@/composables/useTheme'
import { useI18n } from '@/utils/i18n'
import { formatAudioTime } from '@/utils/format'

const WEEKDAY_KEYS = ['weekday_sun', 'weekday_mon', 'weekday_tue', 'weekday_wed', 'weekday_thu', 'weekday_fri', 'weekday_sat']
const DAY_CHARS = ['日', '一', '二', '三', '四', '五', '六']
const auth = useAuthStore()
const router = useRouter()
const { isDark, toggleTheme } = useTheme()
const { lang, t } = useI18n()
const items = ref([])
const loading = ref(false)
const error = ref('')
const currentItem = ref(null)
const audioElement = ref(null)
const progressBar = ref(null)
const isPlaying = ref(false)
const preparing = ref(false)
const currentTime = ref(0)
const duration = ref(0)
const status = ref({ type: 'none', key: 'status_waiting' })
const starred = ref(false)
const starSaving = ref(false)
const coverFailed = ref(false)
let selectionGeneration = 0
let loadGeneration = 0
let autoSelectTimer = null
let autoNextTimer = null
let activeObjectUrl = ''
let seeking = false
const preparationPromises = new Map()

const now = new Date()
function formatDate(date) {
  return t('date_pattern', { y: date.getFullYear(), m: date.getMonth() + 1, d: date.getDate() })
}
const dateTitle = computed(() => `${formatDate(now)} ${t('weekday_prefix')}${DAY_CHARS[now.getDay()]}`)
const lunarSub = computed(() => formatLunarDate(now))

const groupedItems = computed(() => {
  const groups = new Map()
  for (const item of items.value) {
    const date = new Date(itemTimestamp(item))
    if (Number.isNaN(date.getTime())) continue
    const key = `${date.getFullYear()}-${date.getMonth() + 1}-${date.getDate()}`
    if (!groups.has(key)) groups.set(key, { key, date, items: [] })
    groups.get(key).items.push(item)
  }
  return [...groups.values()].map(group => ({
    ...group,
    items: group.items.sort((a, b) => itemTimestamp(b) - itemTimestamp(a)).slice(0, 5),
    dateLabel: formatDate(group.date),
    weekday: t(WEEKDAY_KEYS[group.date.getDay()]),
  })).sort((a, b) => b.date - a.date)
})
const playlist = computed(() => groupedItems.value.flatMap(group => group.items))
const currentIndex = computed(() => playlist.value.findIndex(item => item.id === currentItem.value?.id))
const canPrevious = computed(() => currentIndex.value > 0)
const canNext = computed(() => currentIndex.value >= 0 && currentIndex.value < playlist.value.length - 1)
const currentSubtitle = computed(() => {
  if (!currentItem.value) return ''
  const date = new Date(itemTimestamp(currentItem.value))
  if (Number.isNaN(date.getTime())) return currentItem.value.feed_title || ''
  return `${formatDate(date)} · ${t(WEEKDAY_KEYS[date.getDay()])}`
})
const progressPercent = computed(() => duration.value > 0 ? Math.min(100, currentTime.value / duration.value * 100) : 0)
const statusIcon = computed(() => {
  if (preparing.value) return 'fa-circle-notch fa-spin'
  return { ready: 'fa-circle', pending: 'fa-circle-notch fa-spin', none: 'fa-circle' }[status.value.type] || 'fa-circle'
})

function textLength(item) {
  return (item?.content || item?.summary || '').replace(/<[^>]+>/g, '').replace(/\s+/g, '').length
}

function itemTimestamp(item) {
  const published = item?.published ? new Date(item.published).getTime() : NaN
  if (Number.isFinite(published)) return published
  const created = Number(item?.created_on_time || 0)
  if (created > 0) return created < 1000000000000 ? created * 1000 : created
  return 0
}

function formatLunarDate(date) {
  try {
    const parts = new Intl.DateTimeFormat('zh-CN-u-ca-chinese', {
      year: 'numeric', month: 'long', day: 'numeric',
    }).formatToParts(date)
    const value = type => parts.find(part => part.type === type)?.value || ''
    const month = value('month')
    const day = value('day')
    const yearName = value('yearName')
    const relatedYear = Number(value('relatedYear'))
    if (!month || !day) return ''
    const animals = lang.value === 'zh-Hant'
      ? ['鼠', '牛', '虎', '兔', '龍', '蛇', '馬', '羊', '猴', '雞', '狗', '豬']
      : ['鼠', '牛', '虎', '兔', '龙', '蛇', '马', '羊', '猴', '鸡', '狗', '猪']
    const animal = Number.isInteger(relatedYear) && relatedYear > 0 ? animals[(relatedYear - 4) % 12] : ''
    return `${t('lunar_prefix')}${month}${day}${yearName ? ` · ${yearName}${animal ? `【${animal}】` : ''}年` : ''}`
  } catch {
    return ''
  }
}

async function loadItems() {
  const generation = ++loadGeneration
  selectionGeneration += 1
  clearTimeout(autoSelectTimer)
  clearTimeout(autoNextTimer)
  stopPlayback()
  currentItem.value = null
  items.value = []
  starred.value = false
  preparing.value = false
  currentTime.value = 0
  duration.value = 0
  status.value = { type: 'none', key: 'status_waiting' }
  preparationPromises.clear()
  loading.value = true
  error.value = ''
  try {
    const data = await api('/newspaper/random-items?limit=200', { auth: false })
    if (generation !== loadGeneration) return
    const todayStart = new Date().setHours(0, 0, 0, 0)
    const cutoff = todayStart - 2 * 86400000
    items.value = (data.items || []).filter(item => {
      const created = Number(item.created_on_time || 0) * 1000
      return !created || created >= cutoff
    }).sort((a, b) => itemTimestamp(b) - itemTimestamp(a)).slice(0, 8)
    if (playlist.value.length) {
      autoSelectTimer = setTimeout(() => {
        if (generation === loadGeneration && !currentItem.value) selectItem(playlist.value[0].id)
      }, 300)
    }
  } catch (err) {
    if (generation === loadGeneration) error.value = err.message || t('err_network_short')
  } finally {
    if (generation === loadGeneration) loading.value = false
  }
}

async function selectItem(id) {
  const item = items.value.find(entry => entry.id === Number(id))
  if (!item) return
  const generation = ++selectionGeneration
  clearTimeout(autoSelectTimer)
  clearTimeout(autoNextTimer)
  stopPlayback()
  currentItem.value = item
  starred.value = false
  coverFailed.value = false
  currentTime.value = 0
  duration.value = 0
  status.value = item.has_audio
    ? { type: 'ready', key: 'status_ready' }
    : { type: 'pending', key: item.summary ? 'status_preparing_audio' : 'status_generating_summary' }
  preparing.value = !item.has_audio
  loadFavoriteState(item, generation)
  preloadNext(item.id)

  try {
    if (!item.has_audio) await prepareAudio(item)
    if (!isCurrent(item, generation)) return
    if (item.has_audio) {
      await playItemAudio(item, generation)
      return
    }
    status.value = { type: 'pending', key: 'status_synthesizing' }
    const response = await waitForAudio(item, generation)
    if (response) await playItemAudio(item, generation, response)
  } catch (err) {
    if (!isCurrent(item, generation)) return
    const notLoggedIn = err.status === 401
    status.value = notLoggedIn
      ? { type: 'none', key: 'status_login_required' }
      : { type: 'none', text: err.message || t('status_cannot_play') }
  } finally {
    if (isCurrent(item, generation)) preparing.value = false
  }
}

function prepareAudio(item) {
  if (item.has_audio) return Promise.resolve(true)
  if (preparationPromises.has(item.id)) return preparationPromises.get(item.id)
  const promise = (async () => {
    if (!item.summary) {
      const data = await api(`/ai/summarize/${item.id}`, { method: 'POST', body: {} })
      if (!data.ok || !data.summary) throw new Error(data.error || t('err_summary_failed'))
      item.summary = data.summary
    }
    if (!item._ttsTriggered) {
      const data = await api(`/items/${item.id}/tts`, { method: 'POST', auth: false })
      if (!data.ok) throw new Error(data.error || t('err_tts_start_failed'))
      item._ttsTriggered = true
      if (data.status === 'ready') item.has_audio = true
    }
    return true
  })()
  preparationPromises.set(item.id, promise)
  promise.finally(() => {
    if (preparationPromises.get(item.id) === promise) preparationPromises.delete(item.id)
  }).catch(() => {})
  return promise
}

async function waitForAudio(item, generation) {
  for (let count = 0; count < 90; count += 1) {
    await new Promise(resolve => setTimeout(resolve, 1000))
    if (!isCurrent(item, generation)) return null
    const response = await api(`/items/${item.id}/audio`, { raw: true, auth: false })
    if (!isCurrent(item, generation)) {
      response.body?.cancel().catch(() => {})
      return null
    }
    if (response.ok) {
      item.has_audio = true
      item._ttsTriggered = false
      return response
    }
  }
  item._ttsTriggered = false
  throw new Error(t('err_tts_timeout'))
}

async function playItemAudio(item, generation, response = null) {
  const audio = audioElement.value
  if (!audio || !isCurrent(item, generation)) {
    response?.body?.cancel().catch(() => {})
    return
  }
  clearTimeout(autoNextTimer)
  status.value = { type: 'pending', key: 'status_loading_audio' }
  let objectUrl = ''
  try {
    if (response) objectUrl = URL.createObjectURL(await response.blob())
    if (!isCurrent(item, generation)) {
      if (objectUrl) URL.revokeObjectURL(objectUrl)
      return
    }
    stopAudioSource()
    activeObjectUrl = objectUrl
    objectUrl = ''
    audio.src = activeObjectUrl || `/api/items/${item.id}/audio?t=${Date.now()}`
    audio.dataset.itemId = String(item.id)
    audio.load()
    await audio.play()
  } catch (err) {
    if (objectUrl) URL.revokeObjectURL(objectUrl)
    if (!isCurrent(item, generation)) return
    if (err?.name === 'NotAllowedError') status.value = { type: 'ready', key: 'status_tap_play' }
    else status.value = { type: 'none', key: 'status_audio_failed' }
  }
}

function preloadNext(currentId) {
  const index = playlist.value.findIndex(item => item.id === currentId)
  const next = index >= 0 ? playlist.value[index + 1] : null
  if (!next || next.has_audio || textLength(next) < 500) return
  prepareAudio(next).catch(() => {})
}

async function loadFavoriteState(item, generation) {
  if (!auth.isAuthenticated) return
  try {
    const data = await api(`/items/${item.id}`)
    if (isCurrent(item, generation)) starred.value = Boolean(data.is_starred)
  } catch {
    // 收藏状态读取失败不影响公开新闻播放。
  }
}

function isCurrent(item, generation) {
  return generation === selectionGeneration && currentItem.value?.id === item.id
}

function selectAdjacent(direction) {
  const next = playlist.value[currentIndex.value + direction]
  if (next) selectItem(next.id)
}

async function togglePlay() {
  const audio = audioElement.value
  if (!audio || !currentItem.value || preparing.value) return
  clearTimeout(autoNextTimer)
  if (!audio.getAttribute('src')) {
    await selectItem(currentItem.value.id)
    return
  }
  if (!audio.paused) {
    audio.pause()
    return
  }
  try {
    await audio.play()
  } catch {
    status.value = { type: 'none', key: 'status_play_failed' }
  }
}

function stopAudioSource() {
  const audio = audioElement.value
  if (audio) {
    audio.pause()
    audio.removeAttribute('src')
    delete audio.dataset.itemId
    audio.load()
  }
  if (activeObjectUrl) URL.revokeObjectURL(activeObjectUrl)
  activeObjectUrl = ''
  isPlaying.value = false
}

function stopPlayback() {
  stopAudioSource()
  currentTime.value = 0
  duration.value = 0
}

function handlePlay() {
  isPlaying.value = true
  status.value = { type: 'ready', key: 'status_playing' }
}
function handlePause() {
  isPlaying.value = false
  const audio = audioElement.value
  if (!audio?.getAttribute('src') || audio.ended || !currentItem.value) return
  if (audio.currentTime > 0) status.value = { type: 'ready', key: 'status_paused' }
}
function handleTimeUpdate() {
  const audio = audioElement.value
  if (!audio) return
  currentTime.value = Number.isFinite(audio.currentTime) ? audio.currentTime : 0
}
function handleMetadata() {
  const audio = audioElement.value
  duration.value = Number.isFinite(audio?.duration) ? audio.duration : 0
}
function handleEnded() {
  const audio = audioElement.value
  if (!currentItem.value || audio?.dataset.itemId !== String(currentItem.value.id)) return
  isPlaying.value = false
  currentTime.value = 0
  const next = playlist.value[currentIndex.value + 1]
  if (!next) {
    status.value = { type: 'ready', key: 'status_finished' }
    return
  }
  const generation = selectionGeneration
  const currentId = currentItem.value.id
  status.value = { type: 'pending', key: 'status_next_in' }
  autoNextTimer = setTimeout(() => {
    if (generation === selectionGeneration && currentItem.value?.id === currentId) selectItem(next.id)
  }, 5000)
}
function handleAudioError() {
  const audio = audioElement.value
  if (!audio?.getAttribute('src')) return
  isPlaying.value = false
  status.value = { type: 'none', key: 'status_play_error' }
}

function skip(seconds) {
  const audio = audioElement.value
  if (!audio || !Number.isFinite(audio.duration)) return
  clearTimeout(autoNextTimer)
  audio.currentTime = Math.max(0, Math.min(audio.duration, audio.currentTime + seconds))
  currentTime.value = audio.currentTime
}
function seek(event) {
  const audio = audioElement.value
  const bar = progressBar.value
  if (!audio || !bar || !Number.isFinite(audio.duration)) return
  const bounds = bar.getBoundingClientRect()
  const percent = Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width))
  audio.currentTime = percent * audio.duration
  currentTime.value = audio.currentTime
}
function startSeek(event) {
  if (!duration.value) return
  clearTimeout(autoNextTimer)
  seeking = true
  progressBar.value?.setPointerCapture(event.pointerId)
  seek(event)
}
function dragSeek(event) {
  if (seeking) seek(event)
}
function endSeek(event) {
  if (!seeking) return
  seek(event)
  seeking = false
  if (progressBar.value?.hasPointerCapture(event.pointerId)) progressBar.value.releasePointerCapture(event.pointerId)
}

async function toggleFavorite() {
  if (!currentItem.value || starSaving.value) return
  if (!auth.isAuthenticated) {
    await router.push({ name: 'login', query: { redirect: '/newspaper' } })
    return
  }
  const item = currentItem.value
  const next = !starred.value
  starSaving.value = true
  try {
    await api(`/items/${item.id}/star`, { method: 'PUT', body: { is_starred: next ? 1 : 0 } })
    if (currentItem.value?.id === item.id) starred.value = next
  } catch (err) {
    if (err.status === 401) await router.push({ name: 'login', query: { redirect: '/newspaper' } })
    else status.value = { type: 'none', text: err.message || t('status_favorite_failed') }
  } finally {
    starSaving.value = false
  }
}

onMounted(loadItems)
onBeforeUnmount(() => {
  selectionGeneration += 1
  loadGeneration += 1
  clearTimeout(autoSelectTimer)
  clearTimeout(autoNextTimer)
  stopPlayback()
})
</script>

<style scoped src="../assets/newspaper.css"></style>

<style scoped>
.np-refresh-btn { display: inline-flex; align-items: center; gap: 6px; }
.np-refresh-btn:disabled, .ctrl-btn:disabled { opacity: .4; cursor: not-allowed; }
.news-item:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.news-summary-icon { opacity: .3; }
.play-hint .fa-play { margin-left: 2px; }
.vinyl-label .vinyl-cover { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; border-radius: 50%; }
.now-playing-placeholder { color: var(--fg-muted); font-size: 16px; font-weight: 400; }
.progress-bar-wrapper { touch-action: none; }
.progress-bar-wrapper:focus-visible { outline: 2px solid var(--accent); outline-offset: 8px; }
</style>
