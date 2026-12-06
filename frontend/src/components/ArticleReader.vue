<template>
  <section v-if="item" id="item-detail" class="vue-detail" @scroll.passive="onScroll" @touchstart.passive="touchStart" @touchend.passive="touchEnd">
    <div id="detail-wrapper">
      <div id="detail-meta">
        <Favicon :feed="faviconFeed" />
        <span>{{ item.feed_title }}</span><span>·</span><span>{{ timeAgo(itemTime(item), lang) }}</span>
      </div>
      <div id="detail-title-row">
        <h1 id="detail-title">
          <a v-if="item.link" :href="item.link" target="_blank" rel="noopener noreferrer" class="title-link">{{ displayTitle }}</a>
          <template v-else>{{ displayTitle }}</template>
        </h1>
        <button v-if="canUseAi" class="detail-ai-button" :class="{ 'ai-icon-animating': summaryLoading }" :title="t('ai_summary')" @click="loadSummary(false)"><img src="/static/icons/ai.svg" alt="AI" /></button>
      </div>

      <div v-if="summaryVisible" id="ai-summary-container">
        <div v-if="summaryLoading" class="ai-summary-loading"><span class="ai-dot-bar"><span></span><span></span><span></span></span>{{ summary ? t('ai_regenerating') : t('ai_summarizing') }}</div>
        <div v-else-if="summaryError" class="ai-summary-box ai-summary-box--err"><i class="fas fa-circle-exclamation"></i><span>{{ summaryError }}</span><button class="ai-summary-icon-btn" @click="loadSummary(true)"><i class="fas fa-rotate-right"></i>{{ t('ai_retry') }}</button></div>
        <div v-else-if="summary" class="ai-summary-box">
          <div class="ai-summary-box-header">
            <span><img src="/static/icons/ai.svg" class="ai-inline-icon" /> {{ t('ai_summary') }}</span>
            <div class="ai-summary-actions">
              <button v-if="settings.ttsEnabled" class="ai-summary-icon-btn" :title="t('read_summary')" @click="playSummaryTts"><i :class="ttsIcon"></i></button>
              <button class="ai-summary-icon-btn" :title="t('ai_regenerate')" @click="loadSummary(true)"><i class="fas fa-rotate-right"></i></button>
            </div>
          </div>
          <div class="ai-summary-box-body">{{ summary }}</div>
        </div>
        <div v-else-if="summaryNotice" class="ai-summary-box"><i class="fas fa-info-circle"></i>{{ summaryNotice }}</div>
      </div>

      <div :key="contentKey" id="detail-content" ref="contentElement" v-html="contentHtml" @contextmenu="openNoteMenu"></div>
      <div v-if="notes.length" class="article-notes">
        <div class="notes-title"><i class="fas fa-pen"></i>{{ t('article_notes') }}</div>
        <div v-for="(note, index) in notes" :key="index" class="note-item">
          <span class="note-num">{{ index + 1 }}.</span><span class="note-text">{{ note.note }}</span>
          <a v-if="note.text" class="note-back" @click.prevent="scrollToAnnotation(index + 1)">↑</a>
          <button class="note-delete" :title="t('delete_note')" @click="deleteNote(index)">×</button>
        </div>
      </div>
    </div>

    <div v-if="toc.length > 1" id="article-toc" :class="{ visible: !tocHidden, hidden: tocHidden }">
      <div class="toc-header"><div class="toc-title">{{ t('toc') }}</div><button class="toc-hide-btn" @click="tocHidden = true">{{ t('hide') }}</button></div>
      <ul class="toc-list"><li v-for="heading in toc" :key="heading.id" :class="[`toc-${heading.level}`, { active: activeHeading === heading.id }]"><a :href="`#${heading.id}`" @click.prevent="scrollToHeading(heading.id)">{{ heading.text }}</a></li></ul>
    </div>
  </section>

  <nav v-if="item" id="floating-toolbar" class="vue-toolbar" :class="{ 'toolbar-hidden': toolbarHidden }">
    <button id="toolbar-star" :class="{ starred: item.is_starred }" :title="t('favorite')" @click="reader.toggleStar(item)"><i :class="item.is_starred ? 'fas fa-star' : 'far fa-star'"></i></button>
    <button id="toolbar-unread" :title="t('read_unread')" @click="reader.toggleRead(item)"><i :class="item.is_read ? 'fas fa-check-circle' : 'far fa-check-circle'"></i></button>
    <button id="toolbar-zhconv" :class="{ active: conversion }" :title="conversion ? t('convert_continue') : t('zh_convert')" @click="convertArticle"><i class="fas fa-language"></i></button>
    <button v-if="toc.length > 1 && tocHidden" id="toolbar-toc" :title="t('show_toc')" @click="tocHidden = false"><i class="fas fa-list"></i></button>
    <button v-if="canUseAi" id="toolbar-ai" :title="t('ai_summary')" @click="loadSummary(false)"><img src="/static/icons/ai.svg" alt="AI" /></button>
    <button id="toolbar-back" :title="t('back')" @click="reader.hideDetail"><i class="fas fa-times"></i></button>
    <div class="toolbar-divider"></div>
    <button id="toolbar-prev" :disabled="reader.currentItemIndex <= 0" :title="t('prev_article')" @click="reader.showAdjacent(-1)"><i class="fas fa-chevron-left"></i></button>
    <button id="toolbar-next" :disabled="reader.currentItemIndex >= reader.items.length - 1" :title="t('next_article')" @click="reader.showAdjacent(1)"><i class="fas fa-chevron-right"></i></button>
  </nav>

  <Teleport to="body">
    <div id="note-context-menu" :style="noteMenuStyle" @click.stop>
      <div class="ctx-item" @click="openNoteEditor"><i class="fas fa-pen"></i><span>{{ t('add_note') }}</span></div>
    </div>
    <div v-if="noteEditorOpen" id="modal-note-overlay" class="modal-overlay visible" @click.self="closeNoteEditor">
      <div class="modal-box note-modal-box">
        <div class="note-modal-header"><span>{{ t('article_notes') }}</span><button class="note-modal-close" @click="closeNoteEditor">×</button></div>
        <div v-if="selectedText" id="note-selected-text">「{{ selectedText }}」</div>
        <textarea id="note-input" ref="noteInput" v-model="noteDraft" :placeholder="t('note_placeholder')"></textarea>
        <div class="note-article-title">{{ item?.title }}</div>
        <div class="modal-actions"><button @click="closeNoteEditor">{{ t('cancel') }}</button><button id="modal-note-save" :disabled="!noteDraft.trim() || noteSaving" @click="saveNote">{{ t('save_note') }}</button></div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useReaderStore } from '@/stores/reader'
import { useSettingsStore } from '@/stores/settings'
import { api } from '@/api/client'
import { sanitizeArticleHtml } from '@/utils/html'
import { itemTime, parseNotes, timeAgo } from '@/utils/format'
import { useI18n } from '@/utils/i18n'
import { createAnnotation, restoreAnnotations } from '@/composables/useAnnotations'
import Favicon from './Favicon.vue'

const reader = useReaderStore()
const settings = useSettingsStore()
const { lang, t } = useI18n()
const item = computed(() => reader.currentItem)
const contentElement = ref(null)
const contentKey = ref(0)
const convertedTitle = ref('')
const convertedContent = ref('')
const conversion = ref(null)
const converting = ref(false)
const summary = ref('')
const summaryLoading = ref(false)
const summaryError = ref('')
const summaryNotice = ref('')
const summaryVisible = ref(false)
let summarySequence = 0
const toc = ref([])
const activeHeading = ref('')
const tocHidden = ref(false)
let tocObserver = null
const toolbarHidden = ref(false)
let lastScrollY = 0
let toolbarTimer = null
let markingRead = false
const noteMenu = reactive({ visible: false, x: 0, y: 0 })
const selectedRange = ref(null)
const noteEditorOpen = ref(false)
const noteDraft = ref('')
const noteSaving = ref(false)
const noteInput = ref(null)
let touchOrigin = null
let detailAudio = null
let detailAudioUrl = ''
const ttsState = ref('idle')
let ttsSequence = 0

const faviconFeed = computed(() => ({ icon_url: item.value?.feed_icon, site_url: item.value?.feed_site_url, url: item.value?.feed_url }))
const displayTitle = computed(() => convertedTitle.value || item.value?.title || t('untitled'))
const contentHtml = computed(() => sanitizeArticleHtml(convertedContent.value || item.value?.content || item.value?.summary || `<p>${t('no_content')}</p>`))
const notes = computed(() => parseNotes(item.value?.note).filter(note => note && note.note))
const canUseAi = computed(() => settings.aiEnabled && (item.value?.content || item.value?.summary || '').length >= settings.minLength)
const selectedText = computed(() => selectedRange.value?.toString() || '')
const noteMenuStyle = computed(() => ({ display: noteMenu.visible ? 'block' : 'none', left: `${noteMenu.x}px`, top: `${noteMenu.y}px` }))
const ttsIcon = computed(() => ({ loading: 'fas fa-spinner fa-spin', playing: 'fas fa-pause', paused: 'fas fa-play', error: 'fas fa-exclamation-circle', idle: 'fas fa-volume-up' }[ttsState.value]))

async function initialize() {
  stopSummaryAudio()
  summarySequence += 1
  summary.value = ''
  summaryLoading.value = false
  summaryError.value = ''
  summaryNotice.value = ''
  summaryVisible.value = false
  convertedTitle.value = ''
  convertedContent.value = ''
  conversion.value = null
  toc.value = []
  tocHidden.value = false
  activeHeading.value = ''
  toolbarHidden.value = false
  markingRead = false
  noteMenu.visible = false
  contentKey.value += 1
  await nextTick()
  const element = document.getElementById('item-detail')
  if (element) element.scrollTop = 0
  restoreAnnotations(contentElement.value, item.value?.note)
  generateToc()
  initAudioPlayers()
  setTimeout(markReadWhenAppropriate, 120)
}

watch(() => item.value?.id, initialize, { immediate: true })

function generateToc() {
  tocObserver?.disconnect()
  const root = contentElement.value
  if (!root) return
  const hasH2 = root.querySelector('h2')
  const elements = [...root.querySelectorAll(hasH2 ? 'h2, h3' : 'h3, h4')]
  toc.value = elements.map((heading, index) => {
    if (!heading.id) heading.id = `heading-${index}`
    const text = (heading.textContent || '').replace(/[​-‏﻿⁠᠎]/g, '').trim()
    return { id: heading.id, text, level: ['H2', 'H3'].includes(heading.tagName) ? 'l1' : 'l2', element: heading }
  }).filter(heading => heading.text)
  if (toc.value.length > 1) {
    tocObserver = new IntersectionObserver(entries => {
      const visible = entries.find(entry => entry.isIntersecting)
      if (visible) activeHeading.value = visible.target.id
    }, { root: document.getElementById('item-detail'), rootMargin: '-10% 0px -80% 0px' })
    elements.forEach(heading => tocObserver.observe(heading))
  }
}
function scrollToHeading(id) { document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }
function scrollToAnnotation(number) { document.getElementById(`annotation-${number}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }) }

function initAudioPlayers() {
  contentElement.value?.querySelectorAll('audio').forEach(audio => {
    if (audio.dataset.replaced) return
    audio.dataset.replaced = '1'
    const wrapper = document.createElement('div')
    wrapper.className = 'audio-player'
    const play = document.createElement('button')
    play.className = 'ap-play'
    play.innerHTML = '<i class="fas fa-play"></i>'
    const body = document.createElement('div')
    body.className = 'ap-body'
    const bar = document.createElement('div')
    bar.className = 'ap-bar'
    const fill = document.createElement('div')
    fill.className = 'ap-bar-fill'
    const time = document.createElement('div')
    time.className = 'ap-time'
    const current = document.createElement('span')
    current.textContent = '0:00'
    const duration = document.createElement('span')
    duration.textContent = '0:00'
    time.append(current, duration)
    bar.append(fill)
    body.append(bar, time)
    wrapper.append(play, body)
    audio.after(wrapper)
    const format = seconds => Number.isFinite(seconds) ? `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}` : '0:00'
    audio.addEventListener('loadedmetadata', () => { duration.textContent = format(audio.duration) })
    audio.addEventListener('timeupdate', () => { fill.style.width = `${audio.duration ? audio.currentTime / audio.duration * 100 : 0}%`; current.textContent = format(audio.currentTime) })
    audio.addEventListener('ended', () => { play.innerHTML = '<i class="fas fa-play"></i>' })
    play.addEventListener('click', async () => {
      if (audio.paused) { await audio.play(); play.innerHTML = '<i class="fas fa-pause"></i>' }
      else { audio.pause(); play.innerHTML = '<i class="fas fa-play"></i>' }
    })
    bar.addEventListener('click', event => {
      if (!audio.duration) return
      const bounds = bar.getBoundingClientRect()
      audio.currentTime = ((event.clientX - bounds.left) / bounds.width) * audio.duration
    })
  })
}

function onScroll(event) {
  const element = event.target
  const difference = element.scrollTop - lastScrollY
  if (difference > 4) toolbarHidden.value = true
  else if (difference < -4) toolbarHidden.value = false
  lastScrollY = element.scrollTop
  clearTimeout(toolbarTimer)
  toolbarTimer = setTimeout(() => { toolbarHidden.value = false }, 1500)
  if (!item.value?.is_read && !markingRead && element.scrollHeight > element.clientHeight + 20 && element.scrollTop + element.clientHeight >= element.scrollHeight * 0.8) markRead()
}
function markReadWhenAppropriate() {
  const element = document.getElementById('item-detail')
  if (!element || item.value?.is_read || markingRead) return
  if (element.scrollHeight <= element.clientHeight + 20) markRead()
}
async function markRead() {
  if (!item.value || item.value.is_read || markingRead) return
  markingRead = true
  try { await reader.toggleRead(item.value) } catch { markingRead = false }
}

async function loadSummary(force) {
  if (!item.value || summaryLoading.value) return
  summaryVisible.value = true
  summaryNotice.value = ''
  summaryError.value = ''
  if (!force && (item.value.content || item.value.summary || '').length < settings.minLength) {
    summaryNotice.value = t('article_too_short')
    return
  }
  const sequence = ++summarySequence
  const itemId = item.value.id
  summaryLoading.value = true
  try {
    const data = await api(`/ai/summarize/${itemId}`, { method: 'POST', body: { force: Boolean(force) } })
    if (sequence !== summarySequence || item.value?.id !== itemId) return
    if (data.ok && data.summary) summary.value = data.summary
    else summaryError.value = data.error || t('err_summary_failed')
  } catch (error) {
    if (sequence === summarySequence) summaryError.value = error.message
  } finally {
    if (sequence === summarySequence) summaryLoading.value = false
  }
}

async function convertArticle() {
  if (!item.value || converting.value) return
  if (conversion.value === 's2t') {
    convertedTitle.value = ''
    convertedContent.value = ''
    conversion.value = null
    contentKey.value += 1
    await nextTick()
    restoreAnnotations(contentElement.value, item.value.note)
    generateToc()
    initAudioPlayers()
    return
  }
  converting.value = true
  const direction = conversion.value === 't2s' ? 's2t' : 't2s'
  try {
    const [titleResult, contentResult] = await Promise.all([
      api('/translate', { method: 'POST', body: { text: displayTitle.value, direction } }),
      api('/translate', { method: 'POST', body: { text: contentHtml.value, direction } }),
    ])
    convertedTitle.value = titleResult.result || displayTitle.value
    convertedContent.value = contentResult.result || contentHtml.value
    conversion.value = direction
    contentKey.value += 1
    await nextTick()
    restoreAnnotations(contentElement.value, item.value.note)
    generateToc()
    initAudioPlayers()
  } finally {
    converting.value = false
  }
}

function openNoteMenu(event) {
  const selection = window.getSelection()
  if (!selection || selection.isCollapsed || !contentElement.value?.contains(selection.anchorNode)) return
  event.preventDefault()
  selectedRange.value = selection.getRangeAt(0).cloneRange()
  noteMenu.x = Math.min(event.clientX, window.innerWidth - 150)
  noteMenu.y = Math.min(event.clientY, window.innerHeight - 80)
  noteMenu.visible = true
}
function openNoteEditor() {
  if (!selectedRange.value) return
  noteMenu.visible = false
  noteDraft.value = ''
  noteEditorOpen.value = true
  nextTick(() => { noteInput.value?.focus() })
}
function closeNoteEditor() { noteEditorOpen.value = false; noteInput.value?.blur() }
async function saveNote() {
  if (!item.value || !selectedRange.value || !noteDraft.value.trim()) return
  noteSaving.value = true
  try {
    const annotation = createAnnotation(selectedRange.value, contentElement.value, noteDraft.value.trim())
    await reader.saveNote(item.value, [...parseNotes(item.value.note), annotation])
    closeNoteEditor()
    await refreshContent()
  } finally {
    noteSaving.value = false
  }
}
async function deleteNote(index) {
  const next = parseNotes(item.value.note)
  next.splice(index, 1)
  await reader.saveNote(item.value, next)
  await refreshContent()
}
async function refreshContent() {
  contentKey.value += 1
  await nextTick()
  restoreAnnotations(contentElement.value, item.value?.note)
  generateToc()
  initAudioPlayers()
}

function stopSummaryAudio() {
  ttsSequence += 1
  if (detailAudio) detailAudio.pause()
  detailAudio = null
  if (detailAudioUrl) URL.revokeObjectURL(detailAudioUrl)
  detailAudioUrl = ''
  ttsState.value = 'idle'
}
async function playSummaryTts() {
  if (!item.value) return
  const itemId = item.value.id
  if (detailAudio && detailAudio.dataset.itemId === String(itemId)) {
    if (detailAudio.paused) { await detailAudio.play(); ttsState.value = 'playing' }
    else { detailAudio.pause(); ttsState.value = 'paused' }
    return
  }
  stopSummaryAudio()
  const sequence = ++ttsSequence
  ttsState.value = 'loading'
  try {
    let response = await api(`/items/${itemId}/audio`, { raw: true })
    if (!response.ok) {
      await api(`/items/${itemId}/tts`, { method: 'POST' })
      for (let count = 0; count < 90; count += 1) {
        await new Promise(resolve => setTimeout(resolve, 1000))
        if (sequence !== ttsSequence) return
        response = await api(`/items/${itemId}/audio`, { raw: true })
        if (response.ok) break
      }
    }
    if (!response.ok) throw new Error(t('err_tts_timeout'))
    if (sequence !== ttsSequence) return
    const url = URL.createObjectURL(await response.blob())
    const audio = new Audio(url)
    audio.dataset.itemId = String(itemId)
    audio.addEventListener('ended', () => { URL.revokeObjectURL(url); if (detailAudio === audio) { detailAudio = null; detailAudioUrl = ''; ttsState.value = 'idle' } })
    audio.addEventListener('error', () => { ttsState.value = 'error' })
    detailAudio = audio
    detailAudioUrl = url
    await audio.play()
    ttsState.value = 'playing'
  } catch (error) {
    if (sequence === ttsSequence) { ttsState.value = 'error'; summaryError.value = error.message; summaryVisible.value = true }
  }
}

function isTyping(element) {
  return ['INPUT', 'TEXTAREA', 'SELECT'].includes(element?.tagName) || element?.isContentEditable
}
function onKeydown(event) {
  if (event.key === 'Escape') {
    if (noteMenu.visible) { noteMenu.visible = false; return }
    if (noteEditorOpen.value) { closeNoteEditor(); return }
    if (!document.querySelector('.modal-overlay.visible')) reader.hideDetail()
    return
  }
  if (document.querySelector('.modal-overlay.visible') || isTyping(event.target) || event.isComposing) return
  if (event.key === 'ArrowLeft') reader.showAdjacent(-1)
  if (event.key === 'ArrowRight') reader.showAdjacent(1)
}
function closeMenus() { noteMenu.visible = false }
function touchStart(event) { const touch = event.touches[0]; touchOrigin = { x: touch.clientX, y: touch.clientY } }
function touchEnd(event) {
  if (!touchOrigin) return
  const touch = event.changedTouches[0]
  const dx = touch.clientX - touchOrigin.x
  const dy = touch.clientY - touchOrigin.y
  touchOrigin = null
  if (Math.abs(dy) > Math.abs(dx) * 1.5) return
  if (dx < -80) reader.showAdjacent(1)
  if (dx > 80) reader.showAdjacent(-1)
}

document.addEventListener('keydown', onKeydown)
document.addEventListener('click', closeMenus)
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown)
  document.removeEventListener('click', closeMenus)
  tocObserver?.disconnect()
  clearTimeout(toolbarTimer)
  stopSummaryAudio()
})
</script>

<style scoped>
.detail-ai-button { background: none; border: none; cursor: pointer; font-size: 18px; color: var(--primary); border-radius: 8px; flex-shrink: 0; }
.detail-ai-button img, #toolbar-ai img { width: 1em; height: 1em; vertical-align: middle; }
.ai-inline-icon { width: 1em; height: 1em; vertical-align: middle; }
#ai-summary-container { display: block; }
.note-modal-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; color: var(--text); font-size: 14px; font-weight: 500; }
.note-modal-close { background: none; border: none; font-size: 20px; color: var(--text3); cursor: pointer; }
#note-input { width: 100%; min-height: 120px; resize: vertical; }
.note-article-title { font-size: 12px; color: var(--text3); margin: -4px 0 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
</style>
