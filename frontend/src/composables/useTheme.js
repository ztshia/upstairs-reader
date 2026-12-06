import { computed, ref } from 'vue'

const theme = ref(localStorage.getItem('rss_theme') || localStorage.getItem('theme') || 'dark')

function apply() {
  document.documentElement.classList.remove('light', 'dark')
  document.documentElement.classList.add(theme.value)
  localStorage.setItem('rss_theme', theme.value)
  localStorage.setItem('theme', theme.value)
}

export function useTheme() {
  return {
    theme: computed(() => theme.value),
    isDark: computed(() => theme.value === 'dark'),
    initTheme: apply,
    toggleTheme() {
      theme.value = theme.value === 'dark' ? 'light' : 'dark'
      apply()
    },
    setTheme(value) {
      theme.value = value === 'dark' ? 'dark' : 'light'
      apply()
    },
  }
}
