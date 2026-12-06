<template>
  <div id="content" :class="[`view-${reader.view}`, { 'vue-list-loading': reader.loading && reader.items.length }]" @scroll.passive="handleScroll">
    <div v-if="reader.error" class="article-error">{{ reader.error }}</div>
    <div v-if="!reader.items.length && !reader.loading && !reader.error" id="empty-state">
      <div class="icon"><i class="fas fa-inbox"></i></div>
      <h3>{{ reader.search ? t('no_results') : t('no_articles') }}</h3>
      <p v-if="reader.search">{{ t('searching_for', { q: reader.search }) }} · <button class="clear-search-btn" @click="emit('clear-search')">{{ t('clear_search') }}</button></p>
      <p v-else>{{ t('start_using') }}</p>
    </div>

    <template v-if="reader.view === 'grid'">
      <div v-for="(item, index) in reader.items" :key="item.id" class="card" :class="{ read: item.is_read }" :data-id="item.id" @click="reader.showDetail(index)">
        <div class="card-header">
          <Favicon :feed="faviconFeed(item)" />
          <div class="card-meta"><div class="card-feed-title">{{ item.feed_title }}</div></div>
          <div class="card-date">{{ timeAgo(itemTime(item), lang) }}</div>
        </div>
        <div class="card-title" :class="{ unread: !item.is_read }">{{ item.title || t('untitled') }}</div>
        <div v-if="summary(item)" class="card-summary">{{ summary(item) }}</div>
      </div>
    </template>
    <template v-else>
      <div v-for="(item, index) in reader.items" :key="item.id" class="list-item" :class="{ read: item.is_read }" :data-id="item.id" @click="reader.showDetail(index)">
        <Favicon :feed="faviconFeed(item)" />
        <button v-if="showAudio(item)" class="audio-btn" :class="audioClass(item)" :title="audioTitle(item)" @click.stop="audioAction(item)">
          <i :class="audioIcon(item)"></i>
        </button>
        <div class="list-item-title" :class="{ unread: !item.is_read }">{{ item.title || t('untitled') }}</div>
        <div class="list-item-meta">
          <div class="list-item-feed">{{ item.feed_title }}</div>
          <div class="list-item-date">{{ timeAgo(itemTime(item), lang) }}</div>
        </div>
      </div>
    </template>
    <div v-if="reader.loading" class="loading-sentinel"><i class="fas fa-circle-notch fa-spin"></i></div>
    <div v-else-if="reader.hasMore && reader.items.length" ref="sentinel" class="loading-sentinel">...</div>
  </div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useReaderStore } from '@/stores/reader'
import { useSettingsStore } from '@/stores/settings'
import { api } from '@/api/client'
import { timeAgo, itemTime, stripHtml } from '@/utils/format'
import { useI18n } from '@/utils/i18n'
import Favicon from './Favicon.vue'

const reader = useReaderStore()
const settings = useSettingsStore()
const emit = defineEmits(['clear-search'])
const { lang, t } = useI18n()
const sentinel = ref(null)
let observer = null
let audio = null
const playingId = ref(null)
const loadingId = ref(null)
const failedId = ref(null)

function faviconFeed(item) {
  return { icon_url: item.feed_icon, site_url: item.feed_site_url, url: item.feed_url }
}
function summary(item) {
  return stripHtml(item.content || item.summary || '').slice(0, 120)
}
function showAudio(item) {
  return reader.activeFeed === 'starred' && settings.aiEnabled && settings.ttsEnabled &&
    (item.content || item.summary || '').length >= settings.minLength && item.audio_status
}
function audioClass(item) {
  return { playing: playingId.value === item.id, 'audio-loading': loadingId.value === item.id || item.audio_status === 'pending', 'audio-ready': item.audio_status === 'ready', 'audio-error': item.audio_status === 'error' || failedId.value === item.id }
}
function audioIcon(item) {
  if (loadingId.value === item.id || item.audio_status === 'pending') return 'fas fa-spinner fa-spin'
  if (playingId.value === item.id) return 'fas fa-pause'
  if (item.audio_status === 'error' || failedId.value === item.id) return 'fas fa-exclamation-circle'
  return 'fas fa-volume-up'
}
function audioTitle(item) {
  return item.audio_status === 'error' ? t('resynth') : t('play_tts')
}
async function audioAction(item) {
  if (item.audio_status === 'error') {
    item.audio_status = 'pending'
    await api(`/items/${item.id}/star`, { method: 'PUT', body: { is_starred: 1 } })
    return
  }
  if (item.audio_status !== 'ready') return
  if (audio && playingId.value === item.id) {
    if (audio.paused) { await audio.play(); playingId.value = item.id }
    else { audio.pause(); playingId.value = null }
    return
  }
  stopAudio()
  loadingId.value = item.id
  failedId.value = null
  try {
    const response = await api(`/items/${item.id}/audio`, { raw: true })
    if (!response.ok) throw new Error(t('audio_unavailable'))
    const url = URL.createObjectURL(await response.blob())
    audio = new Audio(url)
    audio.addEventListener('ended', () => { URL.revokeObjectURL(url); playingId.value = null; audio = null })
    audio.addEventListener('error', () => { URL.revokeObjectURL(url); failedId.value = item.id; playingId.value = null; audio = null })
    await audio.play()
    playingId.value = item.id
  } catch {
    failedId.value = item.id
  } finally {
    loadingId.value = null
  }
}
function stopAudio() {
  if (audio) audio.pause()
  audio = null
  playingId.value = null
}
function handleScroll(event) {
  const el = event.target
  if (reader.hasMore && !reader.loading && el.scrollTop + el.clientHeight >= el.scrollHeight - 240) reader.loadItems()
}
async function installObserver() {
  await nextTick()
  observer?.disconnect()
  if (sentinel.value) {
    observer = new IntersectionObserver(entries => {
      if (entries[0].isIntersecting) reader.loadItems()
    }, { root: document.getElementById('content'), rootMargin: '200px' })
    observer.observe(sentinel.value)
  }
}
watch(() => [reader.items.length, reader.hasMore, reader.view], installObserver)
onMounted(installObserver)
onBeforeUnmount(() => { observer?.disconnect(); stopAudio() })
</script>

<style scoped>
.loading-sentinel { min-height: 44px; display: flex; align-items: center; justify-content: center; color: var(--text3); grid-column: 1 / -1; }
.audio-btn { border: 0; background: transparent; }
</style>
