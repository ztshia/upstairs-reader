<template>
  <Teleport to="body">
    <div v-if="open" id="modal-combined-overlay" class="modal-overlay visible" @click.self="close">
      <div class="modal-box subscription-modal">
        <div class="modal-tabs">
          <button class="modal-tab" :class="{ active: tab === 'subscribe' }" @click="tab = 'subscribe'">{{ t('add_subscription') }}</button>
          <button class="modal-tab" :class="{ active: tab === 'groups' }" @click="tab = 'groups'">{{ t('manage_groups') }}</button>
          <button class="modal-tab" :class="{ active: tab === 'opml' }" @click="tab = 'opml'">{{ t('import_export') }}</button>
        </div>

        <div v-if="tab === 'subscribe'" class="modal-tab-content active">
          <label for="modal-url">{{ t('feed_address') }}</label>
          <input id="modal-url" v-model="url" type="url" placeholder="https://example.com/feed.xml" @keydown.enter="add" />
          <label for="modal-group">{{ t('join_group') }}</label>
          <select id="modal-group" v-model="groupId">
            <option value="">{{ t('no_group') }}</option>
            <option v-for="group in reader.groups" :key="group.id" :value="group.id">{{ group.name }}</option>
          </select>
          <div v-if="error" id="modal-error" class="visible">{{ error }}</div>
          <div class="modal-actions">
            <button @click="close">{{ t('cancel') }}</button>
            <button id="modal-feed-confirm" :disabled="adding" @click="add"><i v-if="adding" class="fas fa-spinner fa-spin"></i>{{ t('confirm_add') }}</button>
          </div>
        </div>

        <div v-else-if="tab === 'groups'" class="modal-tab-content active">
          <div class="group-list-container">
            <div v-if="!reader.groups.length" class="group-list-empty">{{ t('no_groups') }}</div>
            <div v-for="group in reader.groups" :key="group.id" class="group-list-item">
              <input v-if="editingGroup === group.id" v-model="editingName" class="group-list-name" @keydown.enter="saveGroup(group)" @keydown.esc="editingGroup = null" />
              <span v-else class="group-list-name">{{ group.name }}</span>
              <span class="group-list-count">{{ t('n_subscriptions', { n: feedCount(group.id) }) }}</span>
              <button v-if="editingGroup === group.id" class="group-edit-btn" :title="t('save')" @click="saveGroup(group)"><i class="fas fa-check"></i></button>
              <button v-else class="group-edit-btn" :title="t('edit')" @click="editGroup(group)"><i class="fas fa-edit"></i></button>
              <button class="group-del-btn" :title="t('delete')" @click="removeGroup(group)"><i class="fas fa-trash-alt"></i></button>
            </div>
          </div>
          <label for="new-group-name">{{ t('new_group') }}</label>
          <input id="new-group-name" v-model="newGroup" :placeholder="t('new_group_placeholder')" @keydown.enter="createGroup" />
          <div v-if="error" id="modal-error" class="visible">{{ error }}</div>
          <div class="modal-actions"><button @click="close">{{ t('close') }}</button></div>
        </div>

        <div v-else class="modal-tab-content active">
          <div class="opml-cards">
            <div class="opml-card opml-card-spaced">
              <div class="opml-card-icon"><i class="fas fa-file-export"></i></div>
              <div class="opml-card-body"><div class="opml-card-title">{{ t('export_opml') }}</div><div class="opml-card-desc">{{ t('export_opml_desc') }}</div></div>
              <button class="opml-card-btn" @click="download('/opml/export')"><i class="fas fa-download"></i>{{ t('export') }}</button>
            </div>
            <div class="opml-card">
              <div class="opml-card-icon"><i class="fas fa-file-import"></i></div>
              <div class="opml-card-body"><div class="opml-card-title">{{ t('import_opml') }}</div><div class="opml-card-desc">{{ t('import_opml_desc') }}</div></div>
              <button class="opml-card-btn" @click="fileInput?.click()"><i class="fas fa-upload"></i>{{ t('choose_file') }}</button>
              <input ref="fileInput" type="file" accept=".opml,.xml" hidden @change="importOpml" />
            </div>
          </div>
          <div v-if="opmlResult" id="opml-result" :class="opmlError ? 'err' : 'ok'">{{ opmlResult }}</div>
          <div class="modal-actions"><button @click="close">{{ t('close') }}</button></div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { nextTick, ref, watch } from 'vue'
import { useReaderStore } from '@/stores/reader'
import { api, download } from '@/api/client'
import { useI18n } from '@/utils/i18n'

const props = defineProps({ open: Boolean })
const emit = defineEmits(['close'])
const reader = useReaderStore()
const { t } = useI18n()
const tab = ref('subscribe')
const url = ref('')
const groupId = ref('')
const adding = ref(false)
const error = ref('')
const newGroup = ref('')
const editingGroup = ref(null)
const editingName = ref('')
const fileInput = ref(null)
const opmlResult = ref('')
const opmlError = ref(false)

watch(() => props.open, async value => {
  if (value) {
    tab.value = 'subscribe'
    url.value = ''
    groupId.value = ''
    error.value = ''
    opmlResult.value = ''
    await nextTick()
    document.getElementById('modal-url')?.focus()
  }
})
function close() { emit('close') }
async function run(action) {
  error.value = ''
  try { await action() } catch (err) { error.value = err.message }
}
async function add() {
  if (!url.value.trim()) { error.value = t('err_feed_required'); return }
  adding.value = true
  await run(async () => {
    await reader.addFeed(url.value.trim(), groupId.value || null)
    close()
  })
  adding.value = false
}
function feedCount(id) { return reader.feeds.filter(feed => feed.group_id === id).length }
async function createGroup() {
  if (!newGroup.value.trim()) return
  await run(async () => { await reader.createGroup(newGroup.value.trim()); newGroup.value = '' })
}
function editGroup(group) { editingGroup.value = group.id; editingName.value = group.name }
async function saveGroup(group) {
  if (!editingName.value.trim()) return
  await run(async () => { await reader.renameGroup(group.id, editingName.value.trim()); editingGroup.value = null })
}
async function removeGroup(group) {
  if (!window.confirm(t('confirm_delete_group', { name: group.name }))) return
  await run(() => reader.deleteGroup(group.id))
}
async function importOpml(event) {
  const file = event.target.files?.[0]
  if (!file) return
  opmlResult.value = t('importing')
  opmlError.value = false
  const body = new FormData()
  body.append('file', file)
  try {
    const data = await api('/opml/import', { method: 'POST', body })
    const imported = data.imported || 0
    const skipped = data.skipped || 0
    const head = t('import_done', { n: imported }) + (skipped ? t('import_skipped', { n: skipped }) : '')
    opmlResult.value = head + (data.errors?.length ? `\n${data.errors.join('\n')}` : '')
    if (data.imported) await Promise.all([reader.loadFeeds(), reader.loadGroups(), reader.loadItems(true)])
  } catch (err) {
    opmlError.value = true
    opmlResult.value = err.message
  } finally {
    event.target.value = ''
  }
}
</script>

<style scoped>
.subscription-modal { width: 440px; }
.opml-card-spaced { margin-bottom: 24px; }
.opml-card-btn { display: flex; gap: 5px; align-items: center; }
#modal-feed-confirm { display: flex; gap: 6px; align-items: center; }
.group-list-item input { margin: 0; }
</style>
