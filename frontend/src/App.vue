<template>
  <RouterView />
</template>

<script setup>
import { watch } from 'vue'
import { RouterView, useRoute } from 'vue-router'

const route = useRoute()
watch(() => route.meta.layout, layout => {
  const flowing = layout === 'flow'
  document.body.classList.toggle('vue-flow-page', flowing)
  document.getElementById('app')?.classList.toggle('vue-flow-page', flowing)
}, { immediate: true })
</script>
