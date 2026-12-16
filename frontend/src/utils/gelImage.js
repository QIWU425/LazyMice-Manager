import { positions, round } from './gelMath.js'
import { geometry, rasterSize } from './gelGeometry.js'
import { createClientId } from './clientId.js'

function canvas(w,h) {
  const el=document.createElement('canvas')
  el.width=Math.max(1,Math.round(w))
  el.height=Math.max(1,Math.round(h))
  return el
}
export function png(el) {
  return new Promise((resolve,reject)=>el.toBlob(blob=>blob?resolve(blob):reject(Error('图片导出失败，请检查尺寸')),'image/png'))
}
export async function prepareImage(blob) {
  if(blob.size>20*1024*1024) throw Error('每张原图最多20 MB')
  const img=await createImageBitmap(blob)
  try {
    const {width:w,height:h}=img
    if(Math.max(w,h)>16384 || w*h>32000000) throw Error('单张图片最长边不超过16384像素，总像素不超过3200万')
    const scale=Math.min(1,1500/Math.max(w,h))
    const preview=canvas(w*scale,h*scale)
    preview.getContext('2d').drawImage(img,0,0,preview.width,preview.height)
    return {blob,preview,width:w,height:h}
  } finally { img.close() }
}

// Use exactly the same source geometry for export and the provenance overlay.
function clipSource(ctx,img,p) {
  const [x,y,w,h]=p.box, W=w*img.width,H=h*img.height
  ctx.beginPath()
  ctx.rect(x*img.width,y*img.height,W,H)
  ctx.clip()
  for(const mask of p.masks) {
    ctx.beginPath()
    if(!mask.keep) ctx.rect(0,0,img.width,img.height)
    mask.points.forEach(([a,b],i)=>i===0?ctx.moveTo(a*img.width,b*img.height):ctx.lineTo(a*img.width,b*img.height))
    ctx.closePath()
    ctx.clip('evenodd')
  }
}

export function locateSlice(preview,p,target) {
  const iw=target.width=preview.width, ih=target.height=preview.height
  const ctx=target.getContext('2d')
  ctx.drawImage(preview,0,0)
  ctx.fillStyle='rgba(5,13,26,.8)'
  ctx.fillRect(0,0,iw,ih)
  ctx.save()
  clipSource(ctx,preview,p)
  ctx.translate(p.box[0]*iw,p.box[1]*ih)
  for(const f of geometry(preview,p).frames){
    ctx.translate(f.beforeW/2,f.beforeH/2)
    ctx.rotate(-f.radians)
    ctx.translate(-f.cx,-f.cy)
    ctx.beginPath()
    ctx.rect(0,0,f.width,f.height)
    ctx.clip()
  }
  ctx.resetTransform()
  ctx.drawImage(preview,0,0)
  ctx.fillStyle='rgba(0,205,189,.18)'
  ctx.fillRect(0,0,iw,ih)
  ctx.restore()
}

// Move the source, every mask and the crop through the same transform.
// The originals are never edited and ruler graphics stay separate.
export function renderSlice(img,p,target,withMarks=true,detailed=false) {
  const shape=geometry(img,p)
  const [w,h]=rasterSize(shape,detailed?'detail':!!target)
  const out=target||canvas(w,h)
  if(target){ out.width=w;out.height=h }
  const ctx=out.getContext('2d')
  ctx.save()
  ctx.scale(w/shape.width,h/shape.height)
  for(const f of shape.frames.slice().reverse()){
    ctx.beginPath()
    ctx.rect(0,0,f.width,f.height)
    ctx.clip()
    ctx.translate(f.cx,f.cy)
    ctx.rotate(f.radians)
    ctx.translate(-f.beforeW/2,-f.beforeH/2)
  }
  ctx.translate(-p.box[0]*img.width,-p.box[1]*img.height)
  clipSource(ctx,img,p)
  ctx.filter='brightness('+p.brightness+'%) contrast('+p.contrast+'%) invert('+(p.invert?100:0)+'%)'
  ctx.drawImage(img,0,0)
  ctx.restore()
  if(withMarks) for(const mark of p.marks) {
    ctx.beginPath()
    ctx.lineCap=ctx.lineJoin='round'
    ctx.lineWidth=mark.width*out.width/1000
    ctx.strokeStyle=mark.color
    mark.points.forEach(([a,b],i)=>i===0?ctx.moveTo(a*out.width,b*out.height):ctx.lineTo(a*out.width,b*out.height))
    ctx.stroke()
  }
  return out
}

export async function originalSlice(image,p) {
  const bitmap=await createImageBitmap(image.blob)
  try {
    const output=renderSlice(bitmap,p)
    try { return await png(output) }
    finally { output.width=output.height=1 }
  } finally { bitmap.close() }
}

function trim(bitmap,p) {
  const c=renderSlice(bitmap,p)
  const w=c.width,h=c.height
  const data=c.getContext('2d').getImageData(0,0,w,h).data
  let left=w,top=h,right=-1,bottom=-1,n=0
  for(let i=3;i<data.length;i+=4) {
    if(data[i]<32) continue
    n++
    const pos=(i-3)/4, x=pos%w, y=Math.floor(pos/w)
    left=Math.min(left,x); right=Math.max(right,x)
    top=Math.min(top,y); bottom=Math.max(bottom,y)
  }
  c.width=c.height=1
  if(n<12||right-left<2||bottom-top<2) return null
  const start=positions([left/w,top/h],p.box)
  const end=positions([(right+1)/w,(bottom+1)/h],p.box)
  return [...start,round(end[0]-start[0]),round(end[1]-start[1])]
}

export function splitPiece(image,p,polygon) {
  if(!polygon || p.strain || p.masks.length>=64) return null
  const points=polygon.map(point=>positions(point,p.box))
  const parts=[false,true].map(keep=>{
    const part={...p,id:createClientId(),masks:[...p.masks,{keep,points}]}
    part.box=trim(image.preview,part)
    return part
  })
  if(!parts.every(x=>x.box)) return null
  return parts
}

// Export separately from the original: put the call and mouse code in margins.
export async function readingPng(image,p,code) {
  const bitmap=await createImageBitmap(image.blob)
  let crop, result
  try{
    crop=renderSlice(bitmap,p)
    const ratio=crop.height/crop.width
    const width=Math.round(Math.min(Math.max(1200,crop.width,p.lanes.length*92),8400,
      Math.sqrt(22000000/ratio),14000/ratio))
    const height=Math.round(width*ratio)
    const margin=Math.max(24,Math.floor(width/55))
    const scale=Math.max(16,Math.floor(Math.min(width/48,width/(Math.max(1,p.lanes.length)*4))))
    result=canvas(width+margin*2,height+scale*10.5)
    const ctx=result.getContext('2d')
    ctx.fillStyle='#0d1627'
    ctx.fillRect(0,0,result.width,result.height)
    ctx.drawImage(crop,margin,scale*5.5,width,height)
    ctx.fillStyle='#f8fafc'
    ctx.font='bold '+scale+'px "Microsoft YaHei", sans-serif'
    const reference=p.bands?.map(b=>b.label+' '+b.size+' bp').join('   ·   ')||p.reference||''
    ctx.fillText(p.strain+'   /   '+p.gene+'    ·    人工判读    '+reference,margin,scale*1.5,width)
    ctx.textAlign='center'
    for(const [i,l] of p.lanes.entries()){
      const x=margin+width*l.x,limit=Math.max(2,width*l.width)
      ctx.fillStyle='#a5c4df'
      ctx.fillText(String(i+1),x,scale*3.4,limit)
      ctx.fillText(code(l)||'—',x,height+scale*7,limit)
      ctx.fillStyle='#96ebd4'
      ctx.fillText(l.role==='mouse'?(l.result||'待判'):(l.role==='empty'?'空孔':l.role),x,scale*4.9,limit)
    }
    ctx.textAlign='left'
    ctx.fillStyle='#b3c5da'
    ctx.font=(scale*.7)+'px "Microsoft YaHei", sans-serif'
    ctx.fillText('原图编号 '+p.source+'     切片编号 '+p.id,margin,height+scale*9.5,width)
    return await png(result)
  }finally{
    bitmap.close()
    if(crop)crop.width=crop.height=1
    if(result)result.width=result.height=1
  }
}

// Source contact sheet follows upload order; raw files and their digests are also retained.
export async function sourceSheet(sources,images) {
  const cols=Math.min(3,Math.ceil(Math.sqrt(sources.length)))
  const rows=Math.ceil(sources.length/cols)
  const tile=Math.min(1600,Math.floor(Math.sqrt(19000000/(rows*cols))))
  const heights=Array(rows).fill(0)
  const tiles=sources.map((s,i)=>{
    const {preview,width, height:originalH}=images.get(s.id)
    const k=Math.min((tile-28)/preview.width,(tile-20)/preview.height)
    const w=preview.width*k,h=preview.height*k,row=Math.floor(i/cols)
    heights[row]=Math.max(heights[row],Math.ceil(h)+68)
    return {s,preview,width,originalH,w,h,row}
  })
  const sheet=canvas(cols*tile,heights.reduce((n,h)=>n+h,0))
  const ctx=sheet.getContext('2d')
  ctx.fillStyle='#101826'
  ctx.fillRect(0,0,sheet.width,sheet.height)
  tiles.forEach(({s,preview,width,originalH,w,h,row},i)=>{
    const x=(i%cols)*tile,y=heights.slice(0,row).reduce((n,h)=>n+h,0)
    ctx.drawImage(preview,x+(tile-w)/2,y+12,w,h)
    ctx.font='24px "Microsoft YaHei", sans-serif'
    ctx.fillStyle='#e2e8f0'
    ctx.fillText((i+1)+'   '+s.name+'  ·  '+width+' × '+originalH,x+16,y+heights[row]-20,tile-32)
  })
  try { return await png(sheet) }
  finally { sheet.width=sheet.height=1 }
}
