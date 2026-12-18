import { computed, ref } from 'vue'

const lang = ref(localStorage.getItem('rss_lang') || 'zh-Hans')

// 简繁两份字典必须保持键完全一致；模板里统一用 t('key')，插值用 t('key', { n: 3 })。
// 品牌名「階上悦读」是固定写法，不进字典，也不随语言切换。
const messages = {
  'zh-Hans': {
    // 通用
    all_articles: '全部文章', starred: '收藏文章', notes: '文章笔记', search: '搜索...',
    add_subscription: '添加订阅', manage_groups: '管理分组', import_export: '导入导出',
    no_group: '（无分组）', ungrouped: '（未分组）', new_group: '新建分组', group_name: '分组名称',
    confirm_add: '确认添加', cancel: '取消', close: '关闭', save: '保存', rename: '重命名',
    refresh_icon: '刷新图标', detail: '详情', unsubscribe: '取消订阅', add_note: '添加笔记',
    unsubscribe_confirm: '确定取消订阅「{name}」？',
    article_notes: '文章笔记', note_placeholder: '写下你的笔记...', save_note: '保存笔记',
    no_results: '没有找到相关文章', no_articles: '暂无文章', try_other: '试试其他关键词',
    searching_for: '搜索「{q}」', clear_search: '清除搜索',
    start_using: '点击「添加订阅」开始使用', toc: '文章导览', hide: '隐藏', show_toc: '显示大纲',
    untitled: '(无标题)', no_content: '无内容', or: '或', none: '（无）', edit: '编辑', delete: '删除',
    retry: '重试', back: '返回', settings_title: '设置', theme_toggle: '切换主题',
    request_failed: '请求失败（{status}）',

    // AI / TTS
    ai_summary: 'AI摘要', ai_summarizing: '正在总结...', ai_regenerating: '正在重新总结...',
    ai_regenerate: '重新总结', ai_retry: '重试', article_too_short: '文章字数不足，无需总结',
    ai_summary_label: 'AI总结', tts_label: '语音合成', summary_tab: '摘要总结', tts_tab: '语音合成',
    test_connection: '测试连接', read_summary: '朗读摘要',
    fetch_models: '获取可用模型', fetching_models: '获取中...', filter_models: '搜索模型...',
    select_all: '全选', only_selected: '只看已选', n_selected: '已选 {n} 个', n_models: '共 {n} 个模型',
    no_models_found: '未获取到模型', no_selected_models: '还没有勾选候选模型', collapse: '收起',

    // 设置
    personal_settings: '个人设置', security_settings: '安全设置', preference_settings: '偏好设置',
    ai_settings: 'AI设置', avatar: '头像', upload: '上传头像', display_name: '昵称', username: '用户名',
    change_password: '修改密码', old_password: '旧密码', new_password: '新密码', confirm_password: '确认新密码',
    update_password: '更新密码', logout: '退出登录', theme: '明暗主题', language: '界面语言', default_view: '默认视图',
    light: '浅色', dark: '深色', list: '列表', grid: '卡片', system_admin: '系统管理',
    open_registration: '开放注册', enabled: '开启', disabled: '关闭', opened: '已开放', closed: '已关闭',
    simplified: '简体', traditional: '繁體', api_url: 'API 接口地址', model_name: '模型名称',
    char_threshold: '字数阈值', unlimited: '不限制', n_chars: '{n} 字', testing: '测试中...',
    saved: '已保存', avatar_uploaded: '头像已上传', file_too_large: '文件不能超过 2MB',
    password_updated: '密码已更新', registration_updated: '注册设置已更新', ai_saved: 'AI 设置已保存',
    connect_success: '连接成功', new_password_short: '新密码至少 4 位', password_mismatch: '两次输入的密码不一致',
    confirm_logout: '确定退出登录？',

    // OPML
    export_opml: '导出 OPML', export_opml_desc: '导出所有订阅源与分组为 OPML 文件',
    import_opml: '导入 OPML', import_opml_desc: '从 OPML 文件批量导入订阅源',
    choose_file: '选择', export: '导出', importing: '正在导入...',
    import_done: '导入完成：新增 {n} 个订阅', import_skipped: '，{n} 个已跳过',

    // 登录 / 注册
    slogan_login: '阅读是进步的阶梯', slogan_register: '创建你的阅读空间',
    password: '密码', confirm_password_short: '确认密码',
    username_placeholder: '输入用户名', password_placeholder: '输入密码', confirm_password_placeholder: '再次输入密码',
    login: '登录', register: '注册', logging_in: '登录中...', registering: '注册中...',
    no_account: '还没有账号？', has_account: '已有账号？', register_new: '注册新账号', go_login: '去登录',
    err_empty_credentials: '用户名和密码不能为空', err_password_short: '密码至少 4 位',
    err_network: '网络错误，请稍后重试', page_login: '登录', page_register: '注册',

    // 声闻 / 新闻播客
    brand_voice_news: '声闻', nav_subscriptions: '订阅列表', nav_newspaper: '新闻播客',
    refresh_batch: '换一批', loading_news: '正在加载新闻...', load_failed: '加载失败：',
    no_news: '暂无符合条件的新闻', no_news_hint: '（正文需超过 2000 字）',
    has_audio: '已有音频', has_summary: '已有摘要', articles_count: '{n} 篇',
    now_playing: '正在播放', select_news: '从左侧选择一篇新闻',
    favorite: '收藏', favorite_login: '登录后收藏', prev_track: '上一曲', next_track: '下一曲',
    play: '播放', pause: '暂停', back_15: '后退 15 秒', forward_15: '前进 15 秒',
    progress_label: '播放进度', news_list: '新闻列表', news_player: '新闻播放器',
    status_waiting: '等待选择', status_ready: '可播放', status_preparing_audio: '正在准备音频...',
    status_generating_summary: '正在生成 AI 摘要...', status_synthesizing: '合成中，请稍候...',
    status_login_required: '登录后可生成摘要并朗读', status_cannot_play: '无法朗读此篇',
    status_loading_audio: '正在加载音频...', status_tap_play: '点击播放按钮开始',
    status_audio_failed: '音频加载失败，请重试', status_play_failed: '播放失败，请重试',
    status_playing: '正在播放', status_paused: '已暂停', status_finished: '播完了',
    status_next_in: '5 秒后播放下一篇...', status_play_error: '播放出错', status_favorite_failed: '收藏失败',
    err_summary_failed: '摘要生成失败', err_tts_start_failed: '语音合成启动失败',
    err_tts_timeout: '语音合成超时，请稍后重试', err_network_short: '网络错误',
    weekday_sun: '周日', weekday_mon: '周一', weekday_tue: '周二', weekday_wed: '周三',
    weekday_thu: '周四', weekday_fri: '周五', weekday_sat: '周六',
    lunar_prefix: '农历', date_pattern: '{y}年{m}月{d}日', weekday_prefix: '星期',

    // 阅读器
    podcast: '声闻播客', refresh: '刷新', mark_all_read: '全部已读',
    view_grid: '卡片', view_list: '列表', release_refresh: '松开刷新',
    feed_detail: '订阅源详情', feed_url: '订阅地址', site_url: '源站地址', icon_url: '图标地址',
    group_label: '所属分组', description: '描述', last_updated: '上次更新',
    confirm_mark_read: '确定将「{label}」标记为已读？', add_feed_tip: '添加订阅 / 管理分组',
    read_unread: '已读 / 未读', convert_continue: '继续转换 / 还原', zh_convert: '繁简转换',
    prev_article: '上一篇', next_article: '下一篇', delete_note: '删除笔记',
    play_tts: '播放朗读', resynth: '重新合成语音', audio_unavailable: '音频不可用',
    feed_address: 'Feed 地址', join_group: '加入分组（可选）', no_groups: '暂无分组',
    n_subscriptions: '{n} 个订阅', new_group_placeholder: '输入名称，回车确认',
    err_feed_required: '请输入 Feed 地址', confirm_delete_group: '确定删除分组「{name}」？其中订阅会移至未分组。',

    // AI 服务商
    provider_aliyun: '阿里云', provider_tencent: '腾讯云', provider_volcano: '火山引擎',
    provider_volcano_ark: '火山方舟', provider_siliconflow: '硅基流动',
    provider_deepseek: 'DeepSeek', provider_moonshot: '月之暗面', provider_zhipu: '智谱',
    provider_stepfun: '阶跃星辰', provider_sensenova: '商汤', provider_minimax: 'MiniMax',
    provider_xiaohongshu: '小红书', provider_custom: '自定义',
  },
  'zh-Hant': {
    // 通用
    all_articles: '全部文章', starred: '收藏文章', notes: '文章筆記', search: '搜尋...',
    add_subscription: '添加訂閱', manage_groups: '管理分組', import_export: '導入導出',
    no_group: '（無分組）', ungrouped: '（未分組）', new_group: '新建分組', group_name: '分組名稱',
    confirm_add: '確認添加', cancel: '取消', close: '關閉', save: '保存', rename: '重命名',
    refresh_icon: '刷新圖標', detail: '詳情', unsubscribe: '取消訂閱', add_note: '添加筆記',
    unsubscribe_confirm: '確定取消訂閱「{name}」？',
    article_notes: '文章筆記', note_placeholder: '寫下你的筆記...', save_note: '保存筆記',
    no_results: '沒有找到相關文章', no_articles: '暫無文章', try_other: '試試其他關鍵詞',
    searching_for: '搜尋「{q}」', clear_search: '清除搜尋',
    start_using: '點擊「添加訂閱」開始使用', toc: '文章導覽', hide: '隱藏', show_toc: '顯示大綱',
    untitled: '(無標題)', no_content: '無內容', or: '或', none: '（無）', edit: '編輯', delete: '刪除',
    retry: '重試', back: '返回', settings_title: '設置', theme_toggle: '切換主題',
    request_failed: '請求失敗（{status}）',

    // AI / TTS
    ai_summary: 'AI摘要', ai_summarizing: '正在總結...', ai_regenerating: '正在重新總結...',
    ai_regenerate: '重新總結', ai_retry: '重試', article_too_short: '文章字數不足，無需總結',
    ai_summary_label: 'AI總結', tts_label: '語音合成', summary_tab: '摘要總結', tts_tab: '語音合成',
    test_connection: '測試連接', read_summary: '朗讀摘要',
    fetch_models: '獲取可用模型', fetching_models: '獲取中...', filter_models: '搜尋模型...',
    select_all: '全選', only_selected: '只看已選', n_selected: '已選 {n} 個', n_models: '共 {n} 個模型',
    no_models_found: '未獲取到模型', no_selected_models: '還沒有勾選候選模型', collapse: '收起',

    // 设置
    personal_settings: '個人設置', security_settings: '安全設置', preference_settings: '偏好設置',
    ai_settings: 'AI設置', avatar: '頭像', upload: '上傳頭像', display_name: '暱稱', username: '用戶名',
    change_password: '修改密碼', old_password: '舊密碼', new_password: '新密碼', confirm_password: '確認新密碼',
    update_password: '更新密碼', logout: '退出登錄', theme: '明暗主題', language: '界面語言', default_view: '預設視圖',
    light: '淺色', dark: '深色', list: '列表', grid: '卡片', system_admin: '系統管理',
    open_registration: '開放註冊', enabled: '開啟', disabled: '關閉', opened: '已開放', closed: '已關閉',
    simplified: '簡體', traditional: '繁體', api_url: 'API 接口地址', model_name: '模型名稱',
    char_threshold: '字數閾值', unlimited: '不限制', n_chars: '{n} 字', testing: '測試中...',
    saved: '已保存', avatar_uploaded: '頭像已上傳', file_too_large: '文件不能超過 2MB',
    password_updated: '密碼已更新', registration_updated: '註冊設置已更新', ai_saved: 'AI 設置已保存',
    connect_success: '連接成功', new_password_short: '新密碼至少 4 位', password_mismatch: '兩次輸入的密碼不一致',
    confirm_logout: '確定退出登錄？',

    // OPML
    export_opml: '導出 OPML', export_opml_desc: '導出所有訂閱源與分組為 OPML 文件',
    import_opml: '導入 OPML', import_opml_desc: '從 OPML 文件批量導入訂閱源',
    choose_file: '選擇', export: '導出', importing: '正在導入...',
    import_done: '導入完成：新增 {n} 個訂閱', import_skipped: '，{n} 個已跳過',

    // 登录 / 注册
    slogan_login: '閱讀是進步的階梯', slogan_register: '建立你的閱讀空間',
    password: '密碼', confirm_password_short: '確認密碼',
    username_placeholder: '輸入用戶名', password_placeholder: '輸入密碼', confirm_password_placeholder: '再次輸入密碼',
    login: '登錄', register: '註冊', logging_in: '登錄中...', registering: '註冊中...',
    no_account: '還沒有賬號？', has_account: '已有賬號？', register_new: '註冊新賬號', go_login: '去登錄',
    err_empty_credentials: '用戶名和密碼不能為空', err_password_short: '密碼至少 4 位',
    err_network: '網絡錯誤，請稍後重試', page_login: '登錄', page_register: '註冊',

    // 声闻 / 新闻播客
    brand_voice_news: '聲聞', nav_subscriptions: '訂閱列表', nav_newspaper: '新聞播客',
    refresh_batch: '換一批', loading_news: '正在加載新聞...', load_failed: '加載失敗：',
    no_news: '暫無符合條件的新聞', no_news_hint: '（正文需超過 2000 字）',
    has_audio: '已有音頻', has_summary: '已有摘要', articles_count: '{n} 篇',
    now_playing: '正在播放', select_news: '從左側選擇一篇新聞',
    favorite: '收藏', favorite_login: '登錄後收藏', prev_track: '上一曲', next_track: '下一曲',
    play: '播放', pause: '暫停', back_15: '後退 15 秒', forward_15: '前進 15 秒',
    progress_label: '播放進度', news_list: '新聞列表', news_player: '新聞播放器',
    status_waiting: '等待選擇', status_ready: '可播放', status_preparing_audio: '正在準備音頻...',
    status_generating_summary: '正在生成 AI 摘要...', status_synthesizing: '合成中，請稍候...',
    status_login_required: '登錄後可生成摘要並朗讀', status_cannot_play: '無法朗讀此篇',
    status_loading_audio: '正在加載音頻...', status_tap_play: '點擊播放按鈕開始',
    status_audio_failed: '音頻加載失敗，請重試', status_play_failed: '播放失敗，請重試',
    status_playing: '正在播放', status_paused: '已暫停', status_finished: '播完了',
    status_next_in: '5 秒後播放下一篇...', status_play_error: '播放出錯', status_favorite_failed: '收藏失敗',
    err_summary_failed: '摘要生成失敗', err_tts_start_failed: '語音合成啟動失敗',
    err_tts_timeout: '語音合成超時，請稍後重試', err_network_short: '網絡錯誤',
    weekday_sun: '週日', weekday_mon: '週一', weekday_tue: '週二', weekday_wed: '週三',
    weekday_thu: '週四', weekday_fri: '週五', weekday_sat: '週六',
    lunar_prefix: '農曆', date_pattern: '{y}年{m}月{d}日', weekday_prefix: '星期',

    // 阅读器
    podcast: '聲聞播客', refresh: '刷新', mark_all_read: '全部已讀',
    view_grid: '卡片', view_list: '列表', release_refresh: '鬆開刷新',
    feed_detail: '訂閱源詳情', feed_url: '訂閱地址', site_url: '源站地址', icon_url: '圖標地址',
    group_label: '所屬分組', description: '描述', last_updated: '上次更新',
    confirm_mark_read: '確定將「{label}」標記為已讀？', add_feed_tip: '添加訂閱 / 管理分組',
    read_unread: '已讀 / 未讀', convert_continue: '繼續轉換 / 還原', zh_convert: '繁簡轉換',
    prev_article: '上一篇', next_article: '下一篇', delete_note: '刪除筆記',
    play_tts: '播放朗讀', resynth: '重新合成語音', audio_unavailable: '音頻不可用',
    feed_address: 'Feed 地址', join_group: '加入分組（可選）', no_groups: '暫無分組',
    n_subscriptions: '{n} 個訂閱', new_group_placeholder: '輸入名稱，回車確認',
    err_feed_required: '請輸入 Feed 地址', confirm_delete_group: '確定刪除分組「{name}」？其中訂閱會移至未分組。',

    // AI 服务商
    provider_aliyun: '阿里雲', provider_tencent: '騰訊雲', provider_volcano: '火山引擎',
    provider_volcano_ark: '火山方舟', provider_siliconflow: '硅基流動',
    provider_deepseek: 'DeepSeek', provider_moonshot: '月之暗面', provider_zhipu: '智譜',
    provider_stepfun: '階躍星辰', provider_sensenova: '商湯', provider_minimax: 'MiniMax',
    provider_xiaohongshu: '小紅書', provider_custom: '自定義',
  },
}

export function useI18n() {
  function t(key, params) {
    const table = messages[lang.value] || messages['zh-Hans']
    let text = table[key] ?? messages['zh-Hans'][key] ?? key
    if (params && typeof params === 'object') {
      for (const [name, value] of Object.entries(params)) text = text.replaceAll(`{${name}}`, String(value))
    }
    return text
  }
  return {
    lang: computed(() => lang.value),
    t,
    toggleLanguage() {
      lang.value = lang.value === 'zh-Hans' ? 'zh-Hant' : 'zh-Hans'
      localStorage.setItem('rss_lang', lang.value)
    },
  }
}
