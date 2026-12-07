import { ref } from 'vue'
import { api } from '@/api/client'
import { useI18n } from '@/utils/i18n'

// 摘要语音的播放状态放在模块作用域，而不是 ArticleReader 组件实例里。
// 这样关闭详情、切换条目（组件卸载/重建）都不会中断播放，与旧版行为一致；
// 只有显式调用 stopSummaryAudio（离开阅读页）或播放结束才会停止。
const ttsState = ref('idle')
let audio = null
let audioUrl = ''
let sequence = 0

export const summaryAudioState = ttsState

// 切换文章时只重置按钮图标，不打断正在播放/加载的音频
export function resetSummaryAudioVisual() {
  ttsState.value = 'idle'
}

export function stopSummaryAudio() {
  sequence += 1
  if (audio) audio.pause()
  audio = null
  if (audioUrl) URL.revokeObjectURL(audioUrl)
  audioUrl = ''
  ttsState.value = 'idle'
}

export async function toggleSummaryAudio(itemId) {
  const { t } = useI18n()
  if (audio && audio.dataset.itemId === String(itemId)) {
    if (audio.paused) {
      await audio.play()
      ttsState.value = 'playing'
    } else {
      audio.pause()
      ttsState.value = 'paused'
    }
    return
  }

  stopSummaryAudio()
  const seq = ++sequence
  ttsState.value = 'loading'
  try {
    let response = await api(`/items/${itemId}/audio`, { raw: true })
    if (!response.ok) {
      await api(`/items/${itemId}/tts`, { method: 'POST' })
      for (let count = 0; count < 90; count += 1) {
        await new Promise(resolve => setTimeout(resolve, 1000))
        if (seq !== sequence) return
        response = await api(`/items/${itemId}/audio`, { raw: true })
        if (response.ok) break
      }
    }
    if (!response.ok) throw new Error(t('err_tts_timeout'))
    if (seq !== sequence) return
    const url = URL.createObjectURL(await response.blob())
    const player = new Audio(url)
    player.dataset.itemId = String(itemId)
    player.addEventListener('ended', () => {
      URL.revokeObjectURL(url)
      if (audio === player) {
        audio = null
        audioUrl = ''
        ttsState.value = 'idle'
      }
    })
    player.addEventListener('error', () => { ttsState.value = 'error' })
    audio = player
    audioUrl = url
    await player.play()
    ttsState.value = 'playing'
  } catch (error) {
    if (seq === sequence) ttsState.value = 'error'
    throw error
  }
}
