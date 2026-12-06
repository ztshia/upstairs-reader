import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api } from '@/api/client'

export const useAuthStore = defineStore('auth', () => {
  const apiKey = ref(localStorage.getItem('rss_api_key') || '')
  const username = ref(localStorage.getItem('rss_username') || '')
  const profile = ref(null)
  const ready = ref(false)
  const isAuthenticated = computed(() => Boolean(apiKey.value))
  const isAdmin = computed(() => Boolean(profile.value?.is_admin))
  const displayName = computed(() => profile.value?.display_name || username.value)

  function setSession(key, name) {
    apiKey.value = key
    username.value = name
    localStorage.setItem('rss_api_key', key)
    localStorage.setItem('rss_username', name)
  }

  async function login(name, password) {
    const data = await api('/auth/login', { method: 'POST', body: { username: name, password }, auth: false })
    setSession(data.api_key, data.username || name)
    profile.value = data
    await loadUser()
    return data
  }

  async function register(name, password) {
    const data = await api('/auth/register', { method: 'POST', body: { username: name, password }, auth: false })
    setSession(data.api_key, name)
    await loadUser()
    return data
  }

  async function loadUser() {
    if (!apiKey.value) {
      ready.value = true
      return null
    }
    try {
      const data = await api('/user/me')
      profile.value = { ...profile.value, ...data }
      username.value = data.username
      localStorage.setItem('rss_username', data.username)
      return profile.value
    } catch (error) {
      if (error.status === 401 || error.status === 404) logout()
      throw error
    } finally {
      ready.value = true
    }
  }

  async function updateProfile(display_name, avatar) {
    const data = await api('/user/profile', {
      method: 'PUT',
      body: { username: username.value, display_name, avatar },
    })
    profile.value = { ...profile.value, ...data }
    return data
  }

  async function changePassword(oldPassword, newPassword) {
    const data = await api('/auth/change-password', {
      method: 'POST',
      body: { username: username.value, old_password: oldPassword, new_password: newPassword },
    })
    setSession(data.api_key, username.value)
    return data
  }

  async function uploadAvatar(file) {
    const body = new FormData()
    body.append('avatar', file)
    body.append('username', username.value)
    body.append('api_key', apiKey.value)
    const data = await api('/user/avatar', { method: 'POST', body })
    profile.value = { ...profile.value, avatar: data.avatar }
    return data
  }

  function logout() {
    apiKey.value = ''
    username.value = ''
    profile.value = null
    localStorage.removeItem('rss_api_key')
    localStorage.removeItem('rss_username')
  }

  return {
    apiKey, username, profile, ready, isAuthenticated, isAdmin, displayName,
    login, register, loadUser, updateProfile, changePassword, uploadAvatar, logout,
  }
})
