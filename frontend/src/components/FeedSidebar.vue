<template>
  <aside id="sidebar" :class="{ open }">
    <div id="sidebar-header">
      <h2><img src="/static/logo.png" alt="" class="site-logo" /> 階上悦读</h2>
      <button id="plus-btn" :title="t('add_feed_tip')" @click="$emit('open-subscriptions')"><i class="fas fa-plus"></i></button>
    </div>
    <div id="feed-list">
      <div class="feed-item all-feeds" :class="{ active: reader.activeFeed === null }" @click="select(null)" @dragover.prevent @drop.prevent="onDrop($event, null)">
        <span class="favicon-wrap"><div class="favicon-placeholder"><i class="fas fa-inbox"></i></div></span>
        <div class="feed-info"><div class="feed-name">{{ t('all_articles') }}</div></div>
      </div>
      <div class="feed-item starred-feed" :class="{ active: reader.activeFeed === 'starred' }" @click="select('starred')">
        <span class="favicon-wrap"><div class="favicon-placeholder"><i class="fas fa-star"></i></div></span>
        <div class="feed-info"><div class="feed-name">{{ t('starred') }}</div></div>
      </div>
      <div class="feed-item notes-feed" :class="{ active: reader.activeFeed === 'notes' }" @click="select('notes')">
        <span class="favicon-wrap"><div class="favicon-placeholder"><i class="fas fa-pen"></i></div></span>
        <div class="feed-info"><div class="feed-name">{{ t('notes') }}</div></div>
      </div>

      <template v-for="group in reader.groups" :key="group.id">
        <div class="group-header" :class="{ collapsed: collapsed.has(group.id) }" @click="toggleGroup(group.id)" @dragover.prevent @drop.prevent="onDrop($event, group.id)">
          <span class="group-arrow"><i class="fas fa-caret-down"></i></span> {{ group.name }}
        </div>
        <div class="group-feeds" :class="{ collapsed: collapsed.has(group.id) }">
          <FeedItem v-for="feed in feedsFor(group.id)" :key="feed.id" :feed="feed" :active="reader.activeFeed === feed.id" :editing="editingId === feed.id" @select="select" @context="openContext" @renamed="finishRename" />
        </div>
      </template>
      <FeedItem v-for="feed in feedsFor(null)" :key="feed.id" :feed="feed" :active="reader.activeFeed === feed.id" :editing="editingId === feed.id" @select="select" @context="openContext" @renamed="finishRename" />
    </div>
    <div id="sidebar-footer">
      <div id="user-info" :title="auth.displayName" @click="openProfile">
        <img v-if="auth.profile?.avatar" :src="auth.profile.avatar" alt="" />
        <span v-else class="user-avatar">{{ (auth.displayName || '?').charAt(0).toUpperCase() }}</span>
        <span class="user-display-name">{{ auth.displayName }}</span>
      </div>
      <button id="settings-btn" :title="t('settings_title')" @click="$emit('open-settings')"><i class="fas fa-cog"></i></button>
      <button id="theme-btn" :title="t('theme_toggle')" @click="toggleTheme"><i :class="isDark ? 'fas fa-sun' : 'fas fa-moon'"></i></button>
    </div>
  </aside>

  <Teleport to="body">
    <div id="feed-context-menu" :style="contextStyle" @click.stop>
      <div class="ctx-item" @click="contextAction('rename')"><i class="fas fa-pen"></i><span>{{ t('rename') }}</span></div>
      <div class="ctx-item" @click="contextAction('refresh')"><i class="fas fa-sync-alt"></i><span>{{ t('refresh_icon') }}</span></div>
      <div class="ctx-item" @click="contextAction('detail')"><i class="fas fa-info-circle"></i><span>{{ t('detail') }}</span></div>
      <div class="ctx-sep"></div>
      <div class="ctx-item" @click="contextAction('delete')"><i class="fas fa-times"></i><span>{{ t('unsubscribe') }}</span></div>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, defineComponent, h, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useReaderStore } from '@/stores/reader'
import { useAuthStore } from '@/stores/auth'
import { useTheme } from '@/composables/useTheme'
import { useI18n } from '@/utils/i18n'
import Favicon from './Favicon.vue'

const props = defineProps({ open: Boolean })
const emit = defineEmits(['close', 'open-settings', 'open-subscriptions', 'feed-detail', 'rename-feed'])
const reader = useReaderStore()
const auth = useAuthStore()
const { isDark, toggleTheme } = useTheme()
const { t } = useI18n()
const collapsed = reactive(new Set())
const contextFeed = ref(null)
const contextPosition = reactive({ x: 0, y: 0, visible: false })
const editingId = ref(null)
const contextStyle = computed(() => ({
  display: contextPosition.visible ? 'block' : 'none',
  left: `${contextPosition.x}px`, top: `${contextPosition.y}px`,
}))

const FeedItem = defineComponent({
  props: ['feed', 'active', 'editing'],
  emits: ['select', 'context', 'renamed'],
  setup(props, { emit: localEmit }) {
    const draft = ref('')
    const startEdit = () => { draft.value = props.feed.title || props.feed.url }
    return () => h('div', {
      class: ['feed-item', { active: props.active }], draggable: true,
      onClick: () => localEmit('select', props.feed.id),
      onContextmenu: event => { event.preventDefault(); localEmit('context', { event, feed: props.feed }) },
      onDragstart: event => { event.dataTransfer.setData('text/plain', String(props.feed.id)) },
    }, [
      h(Favicon, { feed: props.feed }),
      props.editing
        ? h('input', {
            class: 'feed-name-input inline-editing', value: draft.value || props.feed.title,
            autofocus: true, onClick: event => event.stopPropagation(),
            onVnodeMounted: vnode => { startEdit(); vnode.el.focus(); vnode.el.select() },
            onKeydown: event => {
              if (event.key === 'Enter') event.target.blur()
              if (event.key === 'Escape') { event.target.dataset.cancelled = '1'; event.target.blur() }
            },
            onBlur: event => localEmit('renamed', { feed: props.feed, value: event.target.value, cancelled: event.target.dataset.cancelled === '1' }),
          })
        : h('div', { class: 'feed-name' }, props.feed.title || props.feed.url),
      (props.feed.item_count - (props.feed.read_count || 0)) > 0
        ? h('span', { class: 'feed-unread' }, props.feed.item_count - (props.feed.read_count || 0)) : null,
    ])
  },
})

function feedsFor(groupId) {
  return reader.feeds.filter(feed => (feed.group_id || null) === groupId)
}
function select(id) {
  reader.selectFeed(id)
  if (window.innerWidth < 768) emit('close')
}
function toggleGroup(id) {
  if (collapsed.has(id)) collapsed.delete(id)
  else collapsed.add(id)
}
function onDrop(event, groupId) {
  const id = Number(event.dataTransfer.getData('text/plain'))
  if (id) reader.updateFeedGroup(id, groupId)
}
function openContext({ event, feed }) {
  contextFeed.value = feed
  contextPosition.x = Math.min(event.clientX, window.innerWidth - 150)
  contextPosition.y = Math.min(event.clientY, window.innerHeight - 170)
  contextPosition.visible = true
}
function closeContext() { contextPosition.visible = false }
async function contextAction(action) {
  const feed = contextFeed.value
  contextPosition.visible = false
  if (!feed) return
  if (action === 'rename') {
    if (reader.activeFeed === feed.id) emit('rename-feed', feed)
    else editingId.value = feed.id
  }
  if (action === 'detail') emit('feed-detail', feed)
  if (action === 'refresh') await reader.refreshFeed(feed.id)
  if (action === 'delete' && window.confirm(t('unsubscribe_confirm', { name: feed.title || feed.url }))) await reader.deleteFeed(feed.id)
}
async function finishRename({ feed, value, cancelled }) {
  editingId.value = null
  if (!cancelled && value.trim() && value.trim() !== feed.title) await reader.renameFeed(feed.id, value.trim())
}
function openProfile() {
  if (auth.username) window.location.href = `/people/${encodeURIComponent(auth.username)}`
}
onMounted(() => document.addEventListener('click', closeContext))
onBeforeUnmount(() => document.removeEventListener('click', closeContext))
</script>

<style scoped>
#user-info img { width: 28px; height: 28px; border-radius: 50%; object-fit: cover; flex-shrink: 0; }
.user-display-name { color: var(--text); font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
#plus-btn { font-size: 13px; }
</style>
