// All persisted mask points use the original image, never screen pixels.
export const clamp = (n, min=0, max=1) => Math.max(min, Math.min(max, n))
export const copy = value => JSON.parse(JSON.stringify(value))
export const round = n => Math.round(n * 1e6) / 1e6
export const fullBox = () => [0,0,1,1]
export const positions = (point, box) => [round(box[0]+point[0]*box[2]),round(box[1]+point[1]*box[3])]
export const rectBetween = ([x,y],[u,v]) => [Math.min(x,u),Math.min(y,v),Math.abs(x-u),Math.abs(y-v)]

export function missingBands(bands, values) {
  const seen = new Set((bands||[]).map(b=>b.label.trim().toLowerCase()))
  return values.filter(value=>{
    if(!value||seen.has(value.toLowerCase()))return false
    seen.add(value.toLowerCase())
    return true
  })
}

export function validateBands(input, required=[]) {
  if(!input.length || input.length>100)return {error:'请填写 1 至 100 个基因型'}
  const bands=[], labels=new Set()
  for(const [i,row] of input.entries()){
    const label=row.label.trim()
    const size=row.size.trim().replace(/＋/g,'+').replace(/\s*\+\s*/g,'+').replace(/\s*bp$/i,'')
    if(!validCall(label))return {error:'请填写第 '+(i+1)+' 行的基因型'}
    if(labels.has(label.toLowerCase()))return {error:'基因型 '+label+' 重复，请合并为一行'}
    if(size.length>100||!/^[1-9]\d*(?:\+[1-9]\d*)*$/.test(size))
      return {error:'请填写 '+label+' 的条带大小，使用正整数，多条带用 + 连接'}
    labels.add(label.toLowerCase())
    bands.push({label,size})
  }
  const missing=missingBands(bands,required)
  return missing.length ? {error:'请补充 '+missing.join('、')+' 的条带大小'} : {bands}
}

export function samplePath(points, limit=400) {
  if (points.length <= limit) return points
  return Array.from({length:limit}, (_,i)=>points[Math.round(i*(points.length-1)/(limit-1))])
}

export function snap([x,y],w,h,tolerance=9) {
  x=clamp(x); y=clamp(y)
  return [x*w<tolerance ? 0 : (1-x)*w<tolerance ? 1 : x,
          y*h<tolerance ? 0 : (1-y)*h<tolerance ? 1 : y]
}

function intersects(a,b,c,d) {
  const side=([x,y],[u,v],[w,h])=>Math.sign((u-x)*(h-y)-(v-y)*(w-x))
  for(let i=0;i<2;i++){
    if(Math.max(a[i],b[i])<Math.min(c[i],d[i])||Math.max(c[i],d[i])<Math.min(a[i],b[i]))return false
  }
  return side(a,b,c)*side(a,b,d)<=0 && side(c,d,a)*side(c,d,b)<=0
}

// Points are clicks relative to exactly one tile. Never extend a line to an edge.
export function cutPolygon(mode, points) {
  if(points.length<2)return null
  if(mode==='rect'){
    const [x,y,w,h]=rectBetween(points[0],points[1])
    return w&&h?[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]:null
  }
  if(mode!=='polygon'||points.length<3||points.length>512)return null
  const n=points.length
  let area=0
  for(let i=0;i<n;i++){
    const a=points[i],b=points[(i+1)%n],c=points[(i+2)%n]
    if(a.some(x=>!Number.isFinite(x)||x<0||x>1)||(a[0]===b[0]&&a[1]===b[1]))return null
    if((a[0]-b[0])*(c[1]-b[1])===(a[1]-b[1])*(c[0]-b[0]) &&
       (a[0]-b[0])*(c[0]-b[0])+(a[1]-b[1])*(c[1]-b[1])>0)return null
    area+=a[0]*b[1]-a[1]*b[0]
    for(let j=i+2;j<n;j++){
      if(i===0 && j===n-1)continue
      if(intersects(a,b,points[j],points[(j+1)%n]))return null
    }
  }
  return Math.abs(area)>1e-10?points:null
}

export const callKeys=[
  {key:'W',text:'WT'},{key:'H',text:'HE'},{key:'K',text:'KO'},{key:'O',text:'HO'},
  {key:'+',text:'Y/+'},{key:'-',text:'Y/-'}
]
export function readingKey(event) {
  const {key,code}=event
  if(event.isComposing||event.repeat||event.ctrlKey||event.metaKey||event.altKey)return ''
  if(code==='NumpadAdd'||key==='＋'||key==='+'||(code==='Equal'&&event.shiftKey))return '+'
  if(code==='NumpadSubtract'||key==='－'||key==='−'||key==='-')return '-'
  return key.toUpperCase()
}

export function translateLanes(lanes, start, indices, dx) {
  const left=Math.min(...indices.map(i=>start[i].x-start[i].width/2))
  const right=Math.max(...indices.map(i=>start[i].x+start[i].width/2))
  const offset=clamp(dx,Math.min(-left,0),Math.max(0,1-right))
  for(const i of indices)lanes[i].x=start[i].x+offset
}

// Only the two mouse IDs move. The operator must confirm any existing calls.
export function transferMouse(from,to) {
  if(from===to||from.role!=='mouse'||to.role!=='mouse'||!from.mouse_id)return false
  const moving=from.mouse_id
  from.mouse_id=to.mouse_id||null
  to.mouse_id=moving
  if(!from.mouse_id)from.result=''
  return true
}

export function laneError(lanes) {
  if (!lanes.length) return '至少保留一个泳道'
  let last=0
  for(const [i,lane] of lanes.entries()) {
    if(lane.width<=0 || lane.x-lane.width/2 < last-1e-6 || lane.x+lane.width/2>1.000001)
      return '第 '+(i+1)+' 道重叠或越界，请调整或点击等距排列'
    last=lane.x+lane.width/2
  }
  return ''
}
export function equalize(lanes) {
  const n=lanes.length
  lanes.forEach((l,i)=>{ l.x=(i+.5)/n; l.width=.82/n })
}
export function setBinding(lane,role,mouseId=null) {
  if(lane.mouse_id!==mouseId || lane.role!==role) lane.result=''
  lane.role=role
  lane.mouse_id=role==='mouse'?mouseId:null
}
export function fillEmpty(lanes,ordered,others=[]) {
  const used=new Set([...others,...lanes].map(l=>l.mouse_id).filter(Boolean))
  const free=ordered.filter(id=>!used.has(id))
  let count=0
  for (const lane of lanes) {
    if(lane.role!=='mouse'||lane.mouse_id||!free.length)continue
    setBinding(lane,'mouse',free.shift())
    count++
  }
  return {count,left:free.length}
}

const noCalls=new Set(['?','？','-','/','待测','待检验','未检测','待鉴定','未测','未鉴定','未知','无','None','nan','Marker','PC','NC','empty'])
export function validCall(text) {
  return !!text && text.length<=64 && !noCalls.has(text) && !/[\0-\x1f]/.test(text)
}

// Never flatten a spreadsheet rectangle or collapse internal blanks.
export function planPaste(text,lanes,start) {
  const empty={rows:[],count:0,changes:0,error:''}
  if(!text.trim())return empty
  const clean=text.replace(/\r\n?/g,'\n').replace(/\n$/,'')
  if(clean.includes('\t')&&clean.includes('\n'))return {...empty,error:'请一次只粘贴一行或一列，避免错位'}
  const values=clean.split(/[\t\n]/).map(v=>v.trim())
  const targets=lanes.map((l,i)=>({l,i})).filter(({l,i})=>i>=start&&l.role==='mouse'&&l.mouse_id)
  if(values.length>targets.length)return {...empty,error:'从当前道起只剩 '+targets.length+' 个已绑定鼠号，粘贴了 '+values.length+' 格'}
  const rows=values.map((value,j)=>{
    const {l,i}=targets[j]
    const old=l.result||''
    return {i,id:l.mouse_id,value,old,changed:!!old&&!!value&&old!==value}
  })
  const invalid=values.findIndex(v=>v&&!validCall(v))
  return {
    rows,count:values.filter(Boolean).length,changes:rows.filter(r=>r.changed).length,
    error:invalid<0?'':'第 '+(invalid+1)+' 格无效，请填明确结果或留空'
  }
}
export function pixelKey({id,source,box,masks,strain,rotation,expanded=false,steps=[],brightness,contrast,invert,crop,marks}) {
  return JSON.stringify([id,source,box,masks,strain,rotation,expanded,steps,brightness,contrast,invert,crop,marks])
}
export function colorClass(result) {
  const colors={WT:'wt',HE:'he',HET:'he',KO:'mut',HO:'mut',HOM:'mut','Y/+':'y-plus','Y/-':'y-minus'}
  const key=result?.toUpperCase()
  return Object.hasOwn(colors,key)?colors[key]:(result?'custom':'')
}
