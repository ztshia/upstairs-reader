<template>
  <div class="reader-view">
    <FeedSidebar :open="sidebarOpen" @close="sidebarOpen = false" @open-subscriptions="subscriptionOpen = true" @open-settings="settingsOpen = true" @feed-detail="showFeedDetail" @rename-feed="startTopbarRename" />
    <main id="main" @touchstart.passive="touchStart" @touchend.passive="touchEnd">
      <div id="topbar">
        <span v-if="reader.activeFeedObject" id="topbar-favicon" @click="sidebarOpen = !sidebarOpen"><Favicon :feed="reader.activeFeedObject" /></span>
        <button v-else id="menu-btn" @click="sidebarOpen = !sidebarOpen"><i class="fas fa-bars"></i></button>
        <input v-if="renaming" ref="renameInput" id="topbar-title-input" v-model="renameDraft" @blur="saveTopbarRename" @keydown.enter="$event.target.blur()" @keydown.esc="cancelRename" />
        <span v-else id="topbar-title" @dblclick="startTopbarRename(reader.activeFeedObject)">{{ reader.activeTitle }}</span>
        <RouterLink to="/newspaper" id="podcast-btn" :title="t('podcast')"><i class="fas fa-podcast"></i></RouterLink>
        <div id="search-box">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>
          <input
            id="search-input"
            v-model="searchDraft"
            type="search"
            name="q"
            :placeholder="t('search')"
            autocomplete="off"
            autocapitalize="off"
            spellcheck="false"
            data-lpignore="true"
            data-1p-ignore
            data-bwignore
            data-form-type="other"
            :readonly="!searchArmed"
            @pointerdown="armSearch"
            @focus="armSearch"
            @blur="searchFocused = false"
          />
        </div>
        <div id="topbar-center">
          <button id="refresh-btn" :class="{ spinning: reader.refreshing }" :disabled="reader.refreshing" :title="t('refresh')" @click="reader.refreshAll"><i class="fas fa-sync-alt"></i></button>
          <button id="mark-read-btn" :disabled="['starred', 'notes'].includes(reader.activeFeed)" :title="t('mark_all_read')" @click="markAllRead"><i class="fas fa-check-double"></i></button>
        </div>
        <div id="view-toggle">
          <button class="view-btn" :class="{ active: reader.view === 'grid' }" :title="t('view_grid')" @click="reader.setView('grid')"><i class="fas fa-th-large"></i></button>
          <button class="view-btn" :class="{ active: reader.view === 'list' }" :title="t('view_list')" @click="reader.setView('list')"><i class="fas fa-list"></i></button>
        </div>
      </div>
      <div v-if="pulling" id="pull-hint"><i class="fas fa-arrow-down"></i> {{ t('release_refresh') }}</div>
      <ArticleList v-show="!reader.currentItem" @clear-search="clearSearch" />
      <ArticleReader v-if="reader.currentItem" />
    </main>

    <SubscriptionModal :open="subscriptionOpen" @close="subscriptionOpen = false" />
    <SettingsModal :open="settingsOpen" @close="settingsOpen = false" />

    <Teleport to="body">
      <div v-if="feedDetail" id="modal-feed-detail-overlay" class="modal-overlay visible" @click.self="feedDetail = null">
        <div class="modal-box feed-detail-modal">
          <div class="feed-detail-header"><span>{{ t('feed_detail') }}</span><button @click="feedDetail = null">×</button></div>
          <div class="feed-detail-title"><Favicon :feed="feedDetail" /><strong>{{ feedDetail.title || feedDetail.url }}</strong></div>
          <dl>
            <dt>{{ t('feed_url') }}</dt><dd>{{ feedDetail.url }}</dd>
            <dt>{{ t('site_url') }}</dt><dd><a v-if="feedDetail.site_url" :href="feedDetail.site_url" target="_blank" rel="noopener">{{ feedDetail.site_url }}</a><span v-else>{{ t('none') }}</span></dd>
            <dt>{{ t('icon_url') }}</dt><dd class="feed-detail-url">{{ feedDetail.icon_url || t('none') }}</dd>
            <dt>{{ t('group_label') }}</dt><dd>{{ groupName(feedDetail.group_id) }}</dd>
            <dt>{{ t('description') }}</dt><dd>{{ feedDetail.description || t('none') }}</dd>
            <dt>{{ t('last_updated') }}</dt><dd>{{ feedDetail.updated_at ? timeAgo(feedDetail.updated_at, lang) : t('none') }}</dd>
          </dl>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useReaderStore } from '@/stores/reader'
import { useSettingsStore } from '@/stores/settings'
import { api } from '@/api/client'
import { useI18n } from '@/utils/i18n'
import { timeAgo } from '@/utils/format'
import { stopSummaryAudio } from '@/composables/useSummaryAudio'
import FeedSidebar from '@/components/FeedSidebar.vue'
import ArticleList from '@/components/ArticleList.vue'
import ArticleReader from '@/components/ArticleReader.vue'
import SubscriptionModal from '@/components/SubscriptionModal.vue'
import SettingsModal from '@/components/SettingsModal.vue'
import Favicon from '@/components/Favicon.vue'

const auth = useAuthStore()
const reader = useReaderStore()
const settings = useSettingsStore()
const router = useRouter()
const { lang, t } = useI18n()
const sidebarOpen = ref(false)
const subscriptionOpen = ref(false)
const settingsOpen = ref(false)
const feedDetail = ref(null)
const searchDraft = ref('')
const searchFocused = ref(false)
const searchArmed = ref(false)
const renaming = ref(false)
const renameDraft = ref('')
const renameInput = ref(null)
const pulling = ref(false)
let searchTimer = null
let lastUserSearch = ''
let touchOrigin = null
let cancellingRename = false

// 搜索框默认 readonly，避免浏览器密码管理器把它当成用户名栏自动填充
// （设置里的安全设置 tab 有密码框，会触发这个误判）。用户一旦点击/聚焦就解除。
function armSearch() {
  searchFocused.value = true
  searchArmed.value = true
}

watch(searchDraft, value => {
  clearTimeout(searchTimer)
  // 只有搜索框处于焦点时产生的变化才算用户输入；浏览器自动填充一律丢弃并还原
  if (!searchFocused.value) {
    if (value !== lastUserSearch) searchDraft.value = lastUserSearch
    return
  }
  lastUserSearch = value
  searchTimer = setTimeout(() => { reader.search = value.trim(); reader.hideDetail(); reader.loadItems(true) }, 400)
})

function clearSearch() {
  clearTimeout(searchTimer)
  searchFocused.value = false
  lastUserSearch = ''
  searchDraft.value = ''
  reader.search = ''
  reader.loadItems(true)
}
watch(() => reader.activeFeed, () => { renaming.value = false })

onMounted(async () => {
  try {
    await auth.loadUser()
    if (!auth.isAuthenticated) { router.replace('/login'); return }
    if (!localStorage.getItem('rss_view') && auth.profile?.default_view) reader.view = auth.profile.default_view
    await Promise.all([settings.load(), reader.loadInitial()])
  } catch (error) {
    if (!auth.isAuthenticated) {
      await router.replace('/login')
      return
    }
    reader.error = error.message
  }
})
onBeforeUnmount(() => clearTimeout(searchTimer))

async function markAllRead() {
  const label = reader.activeFeed === null ? t('all_articles') : reader.activeTitle
  if (!window.confirm(t('confirm_mark_read', { label }))) return
  await reader.markAllRead()
}
function startTopbarRename(feed) {
  if (!feed || typeof reader.activeFeed !== 'number') return
  cancellingRename = false
  renameDraft.value = feed.title || feed.url
  renaming.value = true
  nextTick(() => { renameInput.value?.focus(); renameInput.value?.select() })
}
function cancelRename() { cancellingRename = true; renaming.value = false }
async function saveTopbarRename() {
  const feed = reader.activeFeedObject
  renaming.value = false
  if (!cancellingRename && feed && renameDraft.value.trim() && renameDraft.value.trim() !== feed.title) await reader.renameFeed(feed.id, renameDraft.value.trim())
}
async function showFeedDetail(feed) {
  try { feedDetail.value = await api(`/feeds/${feed.id}`) } catch { feedDetail.value = feed }
}
function groupName(id) { return reader.groups.find(group => group.id === id)?.name || t('ungrouped') }
function closeSidebar(event) {
  if (window.innerWidth >= 768 || !sidebarOpen.value) return
  if (!event.target.closest('#sidebar') && !event.target.closest('#menu-btn') && !event.target.closest('#topbar-favicon')) sidebarOpen.value = false
}
function escape(event) {
  if (event.key !== 'Escape') return
  subscriptionOpen.value = false
  settingsOpen.value = false
  feedDetail.value = null
}
function touchStart(event) {
  const touch = event.touches[0]
  const content = document.getElementById('content')
  // pull 表示这次触摸可能是下拉刷新：列表页且已经滚到顶部、没打开详情
  touchOrigin = { x: touch.clientX, y: touch.clientY, pull: !reader.currentItem && content?.scrollTop <= 0 }
}
async function touchEnd(event) {
  if (!touchOrigin) return
  const touch = event.changedTouches[0]
  const origin = touchOrigin
  touchOrigin = null
  const dx = touch.clientX - origin.x
  const dy = touch.clientY - origin.y
  // 横向滑动：左边缘右滑唤出侧栏，侧栏打开时左滑收起
  if (Math.abs(dx) > Math.abs(dy) * 1.5 && Math.abs(dx) > 60) {
    if (dx > 0 && origin.x < 30 && !sidebarOpen.value) sidebarOpen.value = true
    else if (dx < 0 && sidebarOpen.value) sidebarOpen.value = false
    return
  }
  if (!origin.pull || dy < 60) return
  pulling.value = true
  await reader.refreshAll()
  pulling.value = false
}
onMounted(() => { document.addEventListener('click', closeSidebar); document.addEventListener('keydown', escape) })
onBeforeUnmount(() => {
  document.removeEventListener('click', closeSidebar)
  document.removeEventListener('keydown', escape)
  // 离开阅读页（如切到声闻页/退出）时才停止摘要语音，关闭详情或切文章不打断
  stopSummaryAudio()
})
</script>

<style scoped>
#topbar-favicon { cursor: pointer; }
.feed-detail-modal { width: 440px; }
.feed-detail-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; color: var(--text); font-size: 14px; }
.feed-detail-header button { background: none; border: none; color: var(--text3); font-size: 22px; cursor: pointer; }
.feed-detail-title { display: flex; align-items: center; gap: 8px; color: var(--text); margin-bottom: 12px; }
.feed-detail-modal dl { font-size: 13px; line-height: 1.8; }
.feed-detail-modal dt { color: var(--text3); margin-top: 8px; }
.feed-detail-modal dd { margin: 0; color: var(--text2); overflow-wrap: anywhere; }
.feed-detail-modal a { color: var(--accent); }
.feed-detail-url { word-break: break-all; }
</style>
