/**
 * Markdown 渲染 composable
 * - markdown-it 解析
 * - highlight.js 代码高亮
 * - KaTeX 数学公式（懒加载）
 * - DOMPurify 防 XSS
 */
import MarkdownIt from 'markdown-it'
import hljs from 'highlight.js/lib/common'
import DOMPurify from 'dompurify'

let md: MarkdownIt | null = null

function getMd(): MarkdownIt {
  if (md) return md
  md = new MarkdownIt({
    html: false,        // 禁止原始 HTML（防 XSS）
    linkify: true,
    breaks: true,
    highlight(code, lang) {
      if (lang && hljs.getLanguage(lang)) {
        try {
          return `<pre class="lang-block" data-lang="${lang}"><code class="hljs language-${lang}">${
            hljs.highlight(code, { language: lang, ignoreIllegals: true }).value
          }</code></pre>`
        } catch {
          /* fallthrough */
        }
      }
      try {
        return `<pre class="lang-block"><code class="hljs">${
          hljs.highlightAuto(code).value
        }</code></pre>`
      } catch {
        return `<pre><code>${md!.utils.escapeHtml(code)}</code></pre>`
      }
    }
  })
  return md
}

export function useMarkdown() {
  function render(source: string): string {
    if (!source) return ''
    const md = getMd()
    const html = md.render(source)
    return DOMPurify.sanitize(html, {
      ADD_TAGS: ['math', 'mrow', 'mi', 'mo', 'msup', 'msub', 'mfrac', 'mtext', 'annotation', 'semantics'],
      ADD_ATTR: ['data-lang']
    })
  }
  return { render }
}