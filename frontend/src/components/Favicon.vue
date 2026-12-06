<template>
  <span class="favicon-wrap">
    <img v-if="src && !failed" :src="src" alt="" loading="lazy" @error="failed = true" />
    <div v-else class="favicon-placeholder"><i :class="placeholderIcon"></i></div>
  </span>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  feed: { type: Object, default: null },
  placeholderIcon: { type: String, default: 'fas fa-rss' },
})
const failed = ref(false)
const src = computed(() => props.feed?.icon_url || props.feed?.feed_icon || '/static/logo.png')
watch(src, () => { failed.value = false })
</script>
