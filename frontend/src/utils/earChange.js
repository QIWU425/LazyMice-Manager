export function archiveName(mouse) {
  const code = mouse?.mouse_code || ''
  const former = [...new Set((mouse?.former_codes || []).filter(value => value && value !== code))]
  return former.length ? code + '（曾用名：' + former.join('、') + '）' : code
}

export function tagAtRecord(code, current) {
  return current && current !== code ? code + '（现 ' + current + '）' : code
}

export function sameEarNumber(a, b) {
  const normalized = value => value.trim().replace(/^([A-Za-z]{1,8})\s*0*(\d+)$/, '$1$2')
  return normalized(a) === normalized(b)
}

export function earChangeRequest(mouse, form) {
  const correction = form.reason === '原始录入错误'
  const code = form.reason === '确认原耳标' ? '' : form.new_code.trim()
  return {
    old_code: mouse.mouse_code,
    expected_updated_at: mouse.updated_at || '',
    reason: form.reason,
    new_code: code,
    on_date: form.on_date,
    note: form.note.trim(),
    release_old: correction && !sameEarNumber(mouse.mouse_code, code) && form.release_old === true,
  }
}

export function earChangeError(data) {
  if (!data.on_date) return '请选择实际日期'
  if (data.reason === '确认原耳标') return ''
  if (data.reason === '身份待确认' && !data.new_code) return ''
  if (!/^[a-zA-Z]{1,8}\s*\d+$/.test(data.new_code)) return '新耳标请填写字母前缀和数字'
  if (data.old_code === data.new_code) return '新旧耳标相同，请核对号码'
  if (data.reason !== '原始录入错误' && sameEarNumber(data.old_code, data.new_code)) {
    return '补零和空格变化属于同一个号码，请选择原始录入错误'
  }
  if (data.reason === '其他换标' && !data.note) return '请在备注中说明换标原因'
  return ''
}
