// Minimal renderer for the work-plan Markdown produced by the backend.
// Every piece of text is HTML-escaped before tags are added, so the output is
// safe for v-html even though locations, strains and notes are user data.
const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
const escape = text => text.replace(/[&<>"']/g, c => ESCAPES[c])
const SECTION_COLORS = {
  带出:['#9a3412','#ffedd5'], 剪尾:['#1e40af','#dbeafe'], 淘汰:['#991b1b','#fee2e2'], 分笼:['#5b21b6','#ede9fe'],
  自定义处理:['#334155','#f1f5f9'], 反馈:['#115e59','#ccfbf1'], 常规检查:['#334155','#f1f5f9'], 高脂补充:['#854d0e','#fef3c7'],
}
const EMPHASIS = {带出:SECTION_COLORS.带出,新增笼位:SECTION_COLORS.分笼}
const inline = text => escape(text).replace(/\*\*(.+?)\*\*/g, (_, value) => {
  const colors = Object.hasOwn(EMPHASIS,value) ? EMPHASIS[value] : null
  return colors ? `<strong style="color:${colors[0]};background-color:${colors[1]};padding:0 3px;">${value}</strong>` : `<strong>${value}</strong>`
})

function headingStyle(level, heading) {
  if (level !== 2) return ''
  const label = heading.match(/^\d+\.\s+([^（]+?)(?:（|$)/)?.[1]
  const colors = label && Object.hasOwn(SECTION_COLORS,label) ? SECTION_COLORS[label] : null
  return colors ? ` style="color:${colors[0]};background-color:${colors[1]};border-left:4px solid ${colors[0]};padding:4px 8px;"` : ''
}

export function renderMarkdownLite(markdown = '') {
  const out = []
  let list = null, item = false, quote = false
  const closeItem = () => { if (item) { out.push('</li>'); item = false } }
  const closeList = () => { closeItem(); if (list) { out.push(`</${list}>`); list = null } }
  const closeQuote = () => { if (quote) { out.push('</blockquote>'); quote = false } }
  const openList = tag => { closeQuote(); if (list !== tag) { closeList(); out.push(`<${tag}>`); list = tag } }

  for (const raw of markdown.split('\n')) {
    const line = raw.replace(/\s+$/, '')
    let m
    if (!line) { closeList(); closeQuote(); continue }
    if ((m = line.match(/^(#{1,3}) (.*)$/))) {
      closeList(); closeQuote()
      out.push(`<h${m[1].length}${headingStyle(m[1].length,m[2])}>${inline(m[2])}</h${m[1].length}>`)
    } else if (line === '---') {
      closeList(); closeQuote(); out.push('<hr>')
    } else if ((m = line.match(/^> ?(.*)$/))) {
      closeList()
      if (!quote) { out.push('<blockquote>'); quote = true }
      const bullet = m[1].match(/^- (.*)$/)
      out.push(bullet ? `<div class="md-bullet">${inline(bullet[1])}</div>` : `<div>${inline(m[1])}</div>`)
    } else if ((m = line.match(/^\d+\. (.*)$/))) {
      openList('ol'); closeItem()
      out.push(`<li><div class="md-head">${inline(m[1])}</div>`); item = true
    } else if ((m = line.match(/^- \[([ xX])\] (.*)$/))) {
      openList('ul'); closeItem()
      out.push(`<li class="md-task${m[1] === ' ' ? '' : ' done'}"><span class="md-box"></span>${inline(m[2])}`); item = true
    } else if (item && (m = line.match(/^ {2,}- (.*)$/))) {
      out.push(`<div class="md-note">${inline(m[1])}</div>`)
    } else if (item && (m = line.match(/^ {2,}(.*)$/))) {
      out.push(`<div class="md-body">${inline(m[1])}</div>`)
    } else {
      closeList(); closeQuote(); out.push(`<p>${inline(line)}</p>`)
    }
  }
  closeList(); closeQuote()
  return out.join('')
}

// Inline styles travel with clipboard HTML to the mail composer.
const WORD_FONT = "font-family:'Times New Roman',宋体,SimSun,serif;mso-ascii-font-family:'Times New Roman';mso-hansi-font-family:'Times New Roman';mso-fareast-font-family:宋体;font-size:16pt;line-height:150%;"
const WORD_STYLES = {
  H1: 'font-weight:bold;font-size:18pt;margin:0 0 8pt;', H2: 'font-weight:bold;font-size:18pt;margin:12pt 0 5pt;', H3: 'font-weight:bold;font-size:18pt;margin:8pt 0 4pt;',
  P: 'margin:0 0 3pt;', DIV: 'margin:0;', LI: 'margin:0 0 5pt;', OL: 'margin:0 0 4pt;padding-left:20pt;',
  UL: 'margin:0 0 3pt;padding-left:18pt;', BLOCKQUOTE: 'margin:0 0 6pt;padding-left:8pt;border-left:2pt solid #94a3b8;',
  HR: 'border:0;border-top:1px solid #cbd5e1;margin:6pt 0;', STRONG: 'font-weight:bold;', SPAN: '',
}

export function wordHtml(markdown = '') {
  const doc = new DOMParser().parseFromString(`<div>${renderMarkdownLite(markdown)}</div>`, 'text/html')
  const root = doc.body.firstElementChild
  root.querySelectorAll('.md-box').forEach(box => box.replaceWith(doc.createTextNode('☐ ')))
  for (const el of [root, ...root.querySelectorAll('*')]) {
    const accent = el.getAttribute('style') || ''
    const note = el.classList.contains('md-note') ? 'color:#475569;' : ''
    el.removeAttribute('class')
    el.setAttribute('style', WORD_FONT + (WORD_STYLES[el.tagName] || '') + note + accent)
  }
  return `<html><head><meta charset="utf-8"></head><body>${root.outerHTML}</body></html>`
}

export async function copyRich(markdown) {
  const html = wordHtml(markdown)
  if (window.ClipboardItem && navigator.clipboard?.write) {
    try {
      await navigator.clipboard.write([new ClipboardItem({
        'text/html': new Blob([html], { type: 'text/html' }),
        'text/plain': new Blob([markdown], { type: 'text/plain' }),
      })])
      return
    } catch { /* HTTP NAS and clipboard permissions need the selection fallback. */ }
  }
  try { copyWithSelection(markdown,html); return } catch (error) {
    if (!navigator.clipboard?.writeText) throw error
    try { await navigator.clipboard.writeText(markdown) } catch { throw error }
  }
}

function copyWithSelection(markdown,html) {
  // Plain HTTP LAN addresses do not expose navigator.clipboard. A user-triggered
  // legacy copy event still supports both formatted text and the Markdown source.
  const active = document.activeElement
  const selection = window.getSelection()
  const ranges = selection ? Array.from({length:selection.rangeCount}, (_,i)=>selection.getRangeAt(i).cloneRange()) : []
  const input = document.createElement('textarea')
  input.value = markdown
  input.setAttribute('readonly','')
  input.style.cssText = 'position:fixed;left:-10000px;top:0;opacity:0;'
  const onCopy = event => {
    if (!event.clipboardData) return
    event.clipboardData.setData('text/plain', markdown)
    event.clipboardData.setData('text/html', html)
    event.preventDefault()
  }
  document.body.appendChild(input)
  document.addEventListener('copy',onCopy)
  try {
    input.focus({preventScroll:true});input.select()
    if (!document.execCommand('copy')) throw new Error('浏览器未允许自动复制，请下载 MD 文件后复制内容。')
  } finally {
    document.removeEventListener('copy',onCopy);input.remove()
    if (active?.isConnected) active.focus({preventScroll:true})
    if (selection) { selection.removeAllRanges(); for (const range of ranges) selection.addRange(range) }
  }
}
