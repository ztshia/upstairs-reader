import { useI18n } from '@/utils/i18n'

export class ApiError extends Error {
  constructor(message, status, data) {
    super(message)
    this.status = status
    this.data = data
  }
}

export async function api(path, options = {}) {
  const { body, auth = true, raw = false, ...rest } = options
  const headers = { ...(rest.headers || {}) }
  const key = localStorage.getItem('rss_api_key') || ''
  if (auth && key) headers['X-API-Key'] = key

  let payload = body
  if (body && !(body instanceof FormData) && !(body instanceof Blob) && typeof body !== 'string') {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  } else if (typeof body === 'string' && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json'
  }

  const response = await fetch(path.startsWith('/api') ? path : `/api${path}`, {
    ...rest,
    headers,
    body: payload,
  })
  if (raw) return response

  const contentType = response.headers.get('content-type') || ''
  const data = contentType.includes('application/json') ? await response.json() : await response.text()
  if (!response.ok) {
    const message = typeof data === 'object' && data?.error ? data.error : useI18n().t('request_failed', { status: response.status })
    throw new ApiError(message, response.status, data)
  }
  return data
}

export function download(path) {
  window.location.assign(path.startsWith('/api') ? path : `/api${path}`)
}
