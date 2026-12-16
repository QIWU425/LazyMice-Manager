// Prefix suggestions must preserve typed case, including a newly introduced cohort.
export function earPrefixOptions(prefixes,query='') {
  const values=[...new Set(prefixes)].filter(value=>value.includes(query))
  if(/^[A-Za-z]{1,8}$/.test(query)&&!values.includes(query))values.unshift(query)
  return values
}

// Preserve introduction cohorts distinguished by prefix case; reject mixed ranges.
export function expandEarTags(text='') {
  const out=[]
  for(const piece of text.replace(/(\d)\s*([-~～—–－])\s*(?=[A-Za-z0-9])/g, '$1$2').split(/[,，、;；\s]+/).filter(Boolean)) {
    const m=piece.match(/^([A-Za-z]{1,8})(\d+)(?:[-~～—–－]([A-Za-z]{0,8})(\d+))?$/)
    if(!m){out.push(piece);continue}
    const prefix=m[1],width=m[2].startsWith('0')?m[2].length:0,a=Number(m[2]),b=m[4]?Number(m[4]):a
    // Limit expansion of a single malformed range to the ear registry's span.
    // Pasted ear identities have no litter-size or box-size cap.
    if((m[3]&&m[3]!==prefix)||b<a||b-a>=1_000_000||!Number.isSafeInteger(b)){out.push(piece);continue}
    for(let n=a;n<=b;n++)out.push(prefix+String(n).padStart(width,'0'))
  }
  return out
}

export function earTagProblem(codes) {
  const found=new Set()
  for(const code of codes) {
    const m=code.match(/^([A-Za-z]{1,8})(\d+)$/)
    if(!m||code.length>64)return '耳标格式有误，请使用字母加数字。号段两端前缀和大小写须相同，例如 K28-K37。'
    const key=m[1]+m[2].replace(/^0+(?=\d)/,'')
    if(found.has(key))return '耳标重复，请核对 '+code+'（同前缀忽略前导零）'
    found.add(key)
  }
  return ''
}
