import DOMPurify from 'dompurify'

// RSS 正文大量依赖内联 style（图片宽度、表格布局），全禁会让约三分之一的文章排版走样。
// 这里保留 style，但挡掉几种真正有风险的写法：CSS 表达式、脚本协议、行为绑定，
// 以及能盖住整页的固定/粘性定位（可被用来做点击劫持式的假界面）。
const UNSAFE_STYLE = /expression\s*\(|javascript:|vbscript:|behavior\s*:|position\s*:\s*(fixed|sticky)|@import/i

DOMPurify.addHook('uponSanitizeAttribute', (node, data) => {
  if (data.attrName !== 'style') return
  if (UNSAFE_STYLE.test(data.attrValue)) data.keepAttr = false
})

export function sanitizeArticleHtml(html) {
  return DOMPurify.sanitize(html || '<p>无内容</p>', {
    USE_PROFILES: { html: true },
    ADD_TAGS: ['audio', 'source'],
    ADD_ATTR: ['controls', 'preload', 'playsinline'],
    FORBID_TAGS: ['script', 'style', 'form', 'input', 'button', 'object', 'embed'],
  })
}
