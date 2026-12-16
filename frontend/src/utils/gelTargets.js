// Selection belongs to this board, not to the strain's global defaults.
// The pair is kept as two strings to support arbitrary gene or strain names.
export function targetsOf(doc) {
  if(Array.isArray(doc.targets))return doc.targets
  const pairs=[]
  for(const {strain,gene} of doc.pieces||[]){
    if(strain&&gene&&!pairs.some(t=>t.strain===strain&&t.gene===gene))pairs.push({strain,gene})
  }
  return pairs
}

export function targetsForStrain(strain,samples,pieces,targets) {
  const checked=targets.filter(t=>t.strain===strain).map(t=>t.gene)
  const configured=samples.flatMap(s=>s.genes||[])
  const previous=samples.flatMap(s=>Object.keys(s.results||{}))
  const choices=[...new Set([...configured,...previous,...checked].map(v=>v.trim()).filter(v=>v&&v.length<=64))]
  const sections=checked.map(gene=>({gene,pieces:pieces.filter(p=>p.gene===gene)}))
  const unlabelled=pieces.filter(p=>!p.gene)
  if(unlabelled.length)sections.push({gene:'',pieces:unlabelled})
  return {strain,samples,checked,choices,sections}
}

export function emptyTargets(targets,pieces){
  return targets.filter(t=>!pieces.some(p=>p.strain===t.strain&&p.gene===t.gene))
}

export function targetError(gene) {
  if(!gene.trim())return '请填写检测项名称'
  if(gene.trim().length>64||/[\0-\x1f\x7f]/.test(gene))return '检测项名称限 1 至 64 个字符，不能换行'
  return ''
}
