export function timeAgo(value, lang = 'zh-Hans') {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  const seconds = (Date.now() - date.getTime()) / 1000
  const traditional = lang === 'zh-Hant'
  if (seconds < 60) return traditional ? '剛剛' : '刚刚'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}${traditional ? '分鐘前' : '分钟前'}`
  const hours = Math.floor(seconds / 3600)
  if (hours < 24) return `${hours}${traditional ? '小時前' : '小时前'}`
  const days = Math.floor(seconds / 86400)
  if (days < 30) return `${days}${traditional ? '天前' : '天前'}`
  return date.toLocaleDateString('zh-CN')
}

export function itemTime(item) {
  return item.created_on_time ? item.created_on_time * 1000 : item.published
}

export function stripHtml(html = '') {
  const node = document.createElement('div')
  node.innerHTML = html
  return node.textContent || ''
}

export function parseNotes(value) {
  if (!value) return []
  try {
    const parsed = JSON.parse(value)
    if (Array.isArray(parsed)) return parsed
    return parsed && typeof parsed === 'object' ? [parsed] : []
  } catch {
    return [{ note: String(value), text: '' }]
  }
}

export function formatAudioTime(value) {
  if (!Number.isFinite(value) || value < 0) return '0:00'
  const minutes = Math.floor(value / 60)
  const seconds = Math.floor(value % 60).toString().padStart(2, '0')
  return `${minutes}:${seconds}`
}
