import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api } from '@/api/client'
import { useI18n } from '@/utils/i18n'
import { useAuthStore } from './auth'

export const useReaderStore = defineStore('reader', () => {
  const { t } = useI18n()
  const feeds = ref([])
  const groups = ref([])
  const items = ref([])
  const activeFeed = ref(null)
  const search = ref('')
  const page = ref(0)
  const loading = ref(false)
  const refreshing = ref(false)
  const hasMore = ref(true)
  const error = ref('')
  const view = ref(localStorage.getItem('rss_view') || 'list')
  const currentItemIndex = ref(-1)
  let requestSequence = 0

  const currentItem = computed(() => items.value[currentItemIndex.value] || null)
  const activeFeedObject = computed(() => typeof activeFeed.value === 'number'
    ? feeds.value.find(feed => feed.id === activeFeed.value) || null
    : null)
  const activeTitle = computed(() => {
    if (activeFeed.value === 'starred') return t('starred')
    if (activeFeed.value === 'notes') return t('notes')
    return activeFeedObject.value?.title || activeFeedObject.value?.url || t('all_articles')
  })

  async function loadFeeds() {
    feeds.value = await api('/feeds')
  }
  async function loadGroups() {
    groups.value = await api('/groups')
  }
  async function loadInitial() {
    await Promise.all([loadGroups(), loadFeeds()])
    await loadItems(true)
  }

  async function loadItems(reset = false) {
    if (!reset && (loading.value || !hasMore.value)) return
    if (reset) {
      page.value = 0
      items.value = []
      hasMore.value = true
      error.value = ''
    }
    const sequence = ++requestSequence
    loading.value = true
    const params = new URLSearchParams({ limit: '30', offset: String(page.value * 30) })
    if (typeof activeFeed.value === 'number') params.set('feed_id', String(activeFeed.value))
    if (search.value) params.set('q', search.value)
    const path = activeFeed.value === 'starred' ? '/items/starred'
      : activeFeed.value === 'notes' ? '/items/notes' : '/items'
    try {
      const data = await api(`${path}?${params}`)
      if (sequence !== requestSequence) return
      const existing = new Set(items.value.map(item => item.id))
      items.value.push(...(data.items || []).filter(item => !existing.has(item.id)))
      hasMore.value = (data.items || []).length === 30
      page.value += 1
    } catch (err) {
      if (sequence === requestSequence) error.value = err.message
    } finally {
      if (sequence === requestSequence) loading.value = false
    }
  }

  function selectFeed(id) {
    activeFeed.value = id
    currentItemIndex.value = -1
    return loadItems(true)
  }

  function showDetail(index) {
    if (index >= 0 && index < items.value.length) currentItemIndex.value = index
  }
  function hideDetail() {
    currentItemIndex.value = -1
  }
  function showAdjacent(direction) {
    showDetail(currentItemIndex.value + direction)
  }

  async function toggleRead(item) {
    const value = item.is_read ? 0 : 1
    await api(`/items/${item.id}/read`, { method: 'PUT', body: { is_read: value } })
    item.is_read = value
    await loadFeeds()
  }
  async function toggleStar(item) {
    const value = item.is_starred ? 0 : 1
    await api(`/items/${item.id}/star`, { method: 'PUT', body: { is_starred: value } })
    item.is_starred = value
    if (activeFeed.value === 'starred' && !value) items.value = items.value.filter(entry => entry.id !== item.id)
  }
  async function saveNote(item, notes) {
    const note = JSON.stringify(notes)
    await api(`/items/${item.id}/note`, { method: 'PUT', body: { note } })
    item.note = note
  }

  async function addFeed(url, group_id = null) {
    await api('/feeds', { method: 'POST', body: { url, group_id } })
    await Promise.all([loadFeeds(), loadGroups()])
    await loadItems(true)
  }
  async function deleteFeed(id) {
    await api(`/feeds/${id}`, { method: 'DELETE' })
    if (activeFeed.value === id) activeFeed.value = null
    await Promise.all([loadFeeds(), loadItems(true)])
  }
  async function renameFeed(id, title) {
    await api(`/feeds/${id}`, { method: 'PUT', body: { title } })
    await loadFeeds()
  }
  async function updateFeedGroup(id, group_id) {
    await api(`/feeds/${id}`, { method: 'PUT', body: { group_id } })
    await loadFeeds()
  }
  async function refreshFeed(id) {
    const data = await api(`/feeds/${id}/refresh`, { method: 'POST' })
    await loadFeeds()
    return data
  }
  async function refreshAll() {
    refreshing.value = true
    try {
      await api('/feeds/refresh-all', { method: 'POST' })
      await new Promise(resolve => setTimeout(resolve, 1000))
      await Promise.all([loadFeeds(), loadItems(true)])
    } finally {
      refreshing.value = false
    }
  }
  async function markAllRead() {
    const targets = typeof activeFeed.value === 'number'
      ? [activeFeed.value]
      : feeds.value.map(feed => feed.id)
    await Promise.all(targets.map(id => api(`/feeds/${id}/read-all`, { method: 'PUT' })))
    await Promise.all([loadFeeds(), loadItems(true)])
  }

  async function createGroup(name) {
    await api('/groups', { method: 'POST', body: { name } })
    await loadGroups()
  }
  async function renameGroup(id, name) {
    await api(`/groups/${id}`, { method: 'PUT', body: { name } })
    await loadGroups()
  }
  async function deleteGroup(id) {
    await api(`/groups/${id}`, { method: 'DELETE' })
    await Promise.all([loadGroups(), loadFeeds()])
  }

  function setView(value) {
    view.value = value === 'grid' ? 'grid' : 'list'
    localStorage.setItem('rss_view', view.value)
    const auth = useAuthStore()
    api('/user/settings', {
      method: 'PUT', body: { username: auth.username, default_view: view.value },
    }).catch(() => {})
  }

  return {
    feeds, groups, items, activeFeed, search, page, loading, refreshing, hasMore, error, view,
    currentItemIndex, currentItem, activeFeedObject, activeTitle,
    loadFeeds, loadGroups, loadInitial, loadItems, selectFeed, showDetail, hideDetail, showAdjacent,
    toggleRead, toggleStar, saveNote, addFeed, deleteFeed, renameFeed, updateFeedGroup,
    refreshFeed, refreshAll, markAllRead, createGroup, renameGroup, deleteGroup, setView,
  }
})
