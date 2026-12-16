<template>
  <section class="bench">
    <div class="tools">
      <button v-for="t in tools" :key="t.key" :class="{active:tool===t.key}" :aria-pressed="tool===t.key"
          :title="t.help" @click="switchTool(t.key)"><component :is="t.icon" :size="16"/>{{ t.label }}</button>
      <i/>
      <template v-if="tool==='polygon'">
        <button :disabled="!points.length" title="退回上一个顶点 · Backspace" @click="removeVertex"><Undo2 :size="15"/>退一点</button>
        <button class="finish" :disabled="points.length<3" title="连接首尾并切下选区 · Enter" @click="closePath"><Check :size="15"/>闭合切割</button>
        <button title="取消当前折线 · Esc" @click="switchTool('move')">取消</button>
      </template>
      <button v-else title="撤销上次切割或移动" :disabled="!undoable||!!gesture" @click="emit('undo')"><Undo2 :size="16"/>撤销</button>
      <span class="spacer"></span>
      <button title="缩小" @click="zoomBy(.85)"><Minus :size="15"/></button>
      <span v-if="pieces.length" class="paste-tip"><kbd>{{ pasteShortcut }}</kbd> 粘贴胶图</span>
      <button title="适应画布" @click="fit">{{ Math.round(scale*100) }}%</button>
      <button title="放大" @click="zoomBy(1.18)"><Plus :size="15"/></button>
      <button title="居中显示全部胶图" @click="fit"><Scan :size="16"/></button>
    </div>
    <div ref="viewport" class="viewport" tabindex="-1" @keydown="onKey" @wheel.prevent="wheel" @pointerdown="panStart"
      @pointermove="move" @pointerup="end" @pointercancel="cancel" @lostpointercapture="cancel"
      @dragover.prevent @drop.prevent="emit('upload', [...$event.dataTransfer.files])"
      :style="{backgroundPosition:pan.x+'px '+pan.y+'px'}">
      <div v-if="!pieces.length" class="empty">
        <div class="stack"><Layers :size="34" :stroke-width="1.6"/></div>
        <h2>{{ sourceCount ? '已分配全部胶片' : '把原始胶图拖到这里' }}</h2>
        <p>{{sourceCount?'可从右侧打开切片继续判读，或添加其他胶图。':'支持多张 PNG、JPEG 或 WebP，每张最多 20 MB'}}</p>
        <div class="paste-tip">按 <kbd>{{ pasteShortcut }}</kbd> 直接粘贴胶图</div>
        <button @click.stop="emit('pick')"><ImagePlus :size="17"/>添加胶图</button>
      </div>
      <div class="plane" :style="{transform:'translate('+pan.x+'px,'+pan.y+'px) scale('+scale+')'}">
        <article v-for="p in pieces" :key="p.id" class="tile" :class="{chosen:p.id===selected||p.id===pathId,lift:drag.id===p.id,cut:tool!=='move'}"
          :style="position(p)" @pointerdown.stop="begin($event,p)" @pointermove="previewPoint($event,p)"
          @pointerleave="cursor=null" @dblclick.stop="doubleClick(p)">
          <span class="name" :style="{transform:'scale('+1/scale+')'}">{{ nameOf(p) }}</span>
          <GelPreview class="image" :image="images.get(p.source)" :piece="p" :label="nameOf(p)"/>
          <svg v-if="(gesture?.kind==='cut' && gesture.id===p.id)||pathId===p.id" class="trace" viewBox="0 0 1 1" preserveAspectRatio="none">
            <polygon v-if="polygon" :points="polygon.join(' ')" fill="#22d3ee36"/>
            <polyline :points="(tool==='rect' && polygon ? [...polygon,polygon[0]] : points).join(' ')"
              fill="none" stroke="#22d3ee" stroke-width="2" vector-effect="non-scaling-stroke"/>
            <template v-if="pathId===p.id">
              <line v-if="cursor" :x1="points.at(-1)[0]" :y1="points.at(-1)[1]" :x2="cursor[0]" :y2="cursor[1]"
                stroke="#22d3ee" stroke-width="1.5" vector-effect="non-scaling-stroke"/>
              <line v-if="points.length>=3" :x1="points.at(-1)[0]" :y1="points.at(-1)[1]"
                :x2="points[0][0]" :y2="points[0][1]" stroke="#f8fafc" stroke-dasharray="4,4" vector-effect="non-scaling-stroke" stroke-width="1.5"/>
              <ellipse v-for="([x,y],j) in points" :key="j" :cx="x" :cy="y" :rx="(j?3.4:5.8)/(scale*size(p).w)"
                :ry="(j?3.4:5.8)/(scale*size(p).h)" :fill="j?'#fff':'#2dd4bf'" stroke="#0c4a6e" stroke-width="1.5" vector-effect="non-scaling-stroke"/>
            </template>
          </svg>
        </article>
      </div>
    </div>
    <div class="foot">
      <span><MousePointer2 :size="15"/> {{ toolHint }}</span>
      <b>{{pathId?points.length+' 个顶点':pieces.length+' 块待分配'}}</b>
    </div>
    <Teleport to="body">
      <div v-if="drag.id && gesture?.kind==='move'" class="gel-drag-ghost" aria-hidden="true"
        :class="{docked:!!drag.target}" :style="drag.style">
        <GelPreview :image="images.get(gesture.p.source)" :piece="gesture.p" label="拖动胶片"/>
      </div>
    </Teleport>
  </section>
</template>

<script setup>
import {computed,nextTick,onBeforeUnmount,onMounted,ref,shallowRef,watch} from 'vue'
import {Check, ImagePlus, Layers, Pentagon, Minus, MousePointer2, Plus, Scan, SquareDashed, Undo2} from 'lucide-vue-next'
import {ElMessage} from 'element-plus'
import GelPreview from './GelPreview.vue'
import {cutPolygon,clamp,snap} from '@/utils/gelMath'
import {splitPiece} from '@/utils/gelImage'

const props=defineProps({pieces:Array,images:Map,sources:Array,undoable:Boolean,selected:String})
const emit=defineEmits(['select','split','assign','reposition','undo','pick','upload','hover'])
const pasteShortcut=/Mac|iPad|iPhone/.test(navigator.platform)?'⌘V':'Ctrl+V'
const viewport=ref(), pan=ref({x:0,y:0}), scale=ref(1), tool=ref('move')
const gesture=shallowRef(null), drag=shallowRef({}), points=ref([])
const pathId=ref(''), cursor=ref(null)
const tools=[
  {key:'move',icon:MousePointer2,label:'移动',help:'拖入右侧已勾选的检测框，或先选中胶片再点击检测框'},
  {key:'rect',icon:SquareDashed,label:'框选',help:'在同一张胶图上拖出矩形，仅切下框内区域'},
  {key:'polygon',icon:Pentagon,label:'折线圈选',help:'单击加点，回点首个青色顶点、双击或按 Enter 闭合，Esc 取消'}
]
const toolHint=computed(()=>tools.find(t=>t.key===tool.value).help)
const polygon=computed(()=>cutPolygon(tool.value,points.value))
const sourceCount=computed(()=>props.sources.length)
function nameOf(p){
  const i=props.sources.findIndex(s=>s.id===p.source)
  return '原胶 '+(i+1)+(p.masks.length?' · 切片':'')+'   '+(props.sources[i]?.name||'')
}
function size(p) {
  const img=props.images.get(p.source)
  if(!img)return {w:460,h:280}
  const k=Math.min(670/img.width,330/img.height)
  return {w:Math.max(1,img.width*k*p.box[2]),h:Math.max(1,img.height*k*p.box[3])}
}
function position(p) {
  const {w,h}=size(p)
  return {left:p.x+'px',top:p.y+'px',width:w+'px',height:h+'px'}
}
function fit() {
  const vp=viewport.value, list=props.pieces
  if(!vp||!list.length)return
  const l=Math.min(...list.map(p=>p.x)),r=Math.max(...list.map(p=>p.x+size(p).w))
  const t=Math.min(...list.map(p=>p.y)),b=Math.max(...list.map(p=>p.y+size(p).h))
  scale.value=clamp(Math.min((vp.clientWidth-62)/(r-l),(vp.clientHeight-88)/(b-t)),.045,2.8)
  pan.value={x:(vp.clientWidth-(r+l)*scale.value)/2,y:10+(vp.clientHeight-(b+t)*scale.value)/2}
}
function zoomBy(f,x=viewport.value.clientWidth/2,y=viewport.value.clientHeight/2) {
  if(gesture.value)return
  const next=clamp(scale.value*f,.04,10)
  pan.value={x:x-(x-pan.value.x)*next/scale.value,y:y-(y-pan.value.y)*next/scale.value}
  scale.value=next
}
function wheel(e){
  const r=viewport.value.getBoundingClientRect()
  zoomBy(e.deltaY>0?.90:1.11,e.clientX-r.left,e.clientY-r.top)
}
function capture(e,data){
  e.preventDefault()
  viewport.value.focus({preventScroll:true})
  viewport.value.setPointerCapture(e.pointerId)
  gesture.value={...data,pointer:e.pointerId,startX:e.clientX,startY:e.clientY}
}
function panStart(e){
  if(gesture.value||e.button!==0||e.target.closest('button')||!props.pieces.length)return
  capture(e,{kind:'pan',...pan.value})
}
function local(e,r){
  return snap([(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height],r.width,r.height,4)
}
function switchTool(key){
  cancel()
  clearPath()
  emit('select','')
  tool.value=key
}
function clearPath(){
  points.value=[]
  cursor.value=null
  pathId.value=''
}
function removeVertex(){
  points.value.pop()
  if(!points.value.length)clearPath()
  viewport.value.focus({preventScroll:true})
}
function near(a,b,r,tolerance){
  return Math.hypot((a[0]-b[0])*r.width,(a[1]-b[1])*r.height)<=tolerance
}
function previewPoint(e,p){
  if(!pathId.value||p.id!==pathId.value||gesture.value)return
  const r=e.currentTarget.getBoundingClientRect(), pt=local(e,r)
  cursor.value=points.value.length>=3&&near(pt,points.value[0],r,10)?points.value[0]:pt
}
function addVertex(e,p){
  e.preventDefault()
  viewport.value.focus({preventScroll:true})
  if(pathId.value && p.id!==pathId.value)return ElMessage.info('请先闭合或取消当前胶片上的折线')
  const r=e.currentTarget.getBoundingClientRect(), pt=local(e,r), pts=points.value
  if(pts.length>=3&&near(pt,pts[0],r,10))return closePath()
  if(pts.length&&(near(pt,pts.at(-1),r,3)||near(pt,pts[0],r,3)))return
  if(pts.length>=512)return ElMessage.warning('已达 512 个顶点，请先闭合选区')
  pathId.value=p.id
  pts.push(pt)
  cursor.value=null
}
function doubleClick(p){
  if(p.id===pathId.value&&points.value.length>=3)closePath()
}
function closePath(){
  const p=props.pieces.find(p=>p.id===pathId.value)
  if(!p)return
  if(!polygon.value)return ElMessage.warning('请至少点三个不共线的顶点，折线不能交叉或重叠')
  cut(p,polygon.value)
}
function onKey(e){
  if(tool.value!=='polygon'||e.isComposing||e.repeat||e.altKey||e.target!==viewport.value)return
  if(e.key==='Escape'){e.preventDefault();switchTool('move')}
  else if(e.key==='Enter'&&points.value.length){e.preventDefault();closePath()}
  else if(e.key==='Backspace'||((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z')){
    e.preventDefault();removeVertex()
  }
}
function begin(e,p){
  if(e.button!==0||gesture.value)return
  if(tool.value==='polygon')return addVertex(e,p)
  emit('select',p.id)
  const rect=e.currentTarget.getBoundingClientRect()
  if(tool.value==='move')return capture(e,{kind:'move',id:p.id,p,rect,bounds:viewport.value.getBoundingClientRect()})
  const pt=local(e,rect)
  points.value=[pt]
  capture(e,{kind:'cut',id:p.id,p,rect})
}
function inside(r,x,y){
  return x>=r.left&&x<=r.right&&y>=r.top&&y<=r.bottom
}
function ghostStyle(left,top,width,height){
  return {transform:'translate3d('+left+'px,'+top+'px,0)',width:width+'px',height:height+'px'}
}
let scrollFrame=0
function previewDrag(g,x,y){
  const el=document.elementFromPoint(x,y)
  const button=el?.closest('[data-drop-gene]:enabled')
  const target=button?{strain:button.closest('[data-drop-strain]').dataset.dropStrain,gene:button.dataset.dropGene}:null
  const r=g.rect,bounds=viewport.value.getBoundingClientRect()
  const dx=x-g.startX+g.bounds.left-bounds.left,dy=y-g.startY+g.bounds.top-bounds.top
  const onCanvas=inside(bounds,x,y)
  const scaleDown=onCanvas?1:Math.min(1,176/r.width,104/r.height)
  const w=r.width*scaleDown,h=r.height*scaleDown
  const left=onCanvas?r.left+x-g.startX:clamp(x-w/2,0,window.innerWidth-w)
  const top=onCanvas?r.top+y-g.startY:clamp(y-h/2,0,window.innerHeight-h)
  drag.value={id:g.id,x:g.p.x+dx/scale.value,y:g.p.y+dy/scale.value,onCanvas,target,style:ghostStyle(left,top,w,h)}
  emit('hover',target)
  // Measure the actual slot once Vue has applied the hover style, including at narrow widths.
  if(button)nextTick(()=>{
    if(gesture.value!==g||drag.value.target!==target||!button.isConnected)return
    const slot=button.querySelector('.drop-slot').getBoundingClientRect()
    drag.value={...drag.value,style:ghostStyle(slot.left,slot.top,slot.width,slot.height)}
  })
  cancelAnimationFrame(scrollFrame)
  const list=el?.closest('.group-scroll'),root=el?.closest('.gel-root')
  const scroller=list&&list.scrollHeight>list.clientHeight?list:root
  if(!scroller||scroller.scrollHeight<=scroller.clientHeight)return
  const scrollBounds=scroller.getBoundingClientRect()
  const gap=button?12:36
  const speed=y<scrollBounds.top+gap?-7:y>scrollBounds.bottom-gap?7:0
  if(speed)scrollFrame=requestAnimationFrame(()=>{
    if(gesture.value!==g)return
    const old=scroller.scrollTop
    scroller.scrollTop+=speed
    if(old!==scroller.scrollTop)previewDrag(g,x,y)
  })
}
function move(e) {
  const g=gesture.value
  if(!g||g.pointer!==e.pointerId)return
  const dx=e.clientX-g.startX,dy=e.clientY-g.startY
  if(g.kind==='pan') pan.value={x:g.x+dx,y:g.y+dy}
  if(g.kind==='move'&&(drag.value.id||Math.hypot(dx,dy)>3))previewDrag(g,e.clientX,e.clientY)
  if(g.kind==='cut')points.value=[points.value[0],local(e,g.rect)]
}
function end(e) {
  const g=gesture.value
  if(!g||g.pointer!==e.pointerId)return
  move(e)
  if(g.kind==='move'){
    const {id,target,onCanvas,x,y}=drag.value
    if(target)emit('assign',g.id,target.strain,target.gene)
    else if(id&&onCanvas)emit('reposition',id,x,y)
  } else if(g.kind==='cut')cut(g.p,polygon.value)
  cancel()
}
function cut(p,outline){
  if(props.pieces.length>=120)return ElMessage.warning('画板至多容纳 120 块切片')
  const parts=splitPiece(props.images.get(p.source),p,outline)
  if(!parts)return ElMessage.warning('选区过小或没有切开有效区域，请调整后再切')
  const {w,h}=size(p)
  const [rest,cut]=parts
  rest.x=p.x+w*(rest.box[0]-p.box[0])/p.box[2]
  rest.y=p.y+h*(rest.box[1]-p.box[1])/p.box[3]
  cut.x=p.x+w+44/scale.value
  cut.y=p.y
  emit('split',p.id,parts)
  clearPath()
  tool.value='move'
  nextTick(fit)
}
function cancel(e){
  const g=gesture.value
  if(!g||(e?.pointerId!=null&&g.pointer!==e.pointerId))return
  if(g.kind==='cut')points.value=[]
  cancelAnimationFrame(scrollFrame)
  gesture.value=null
  if(viewport.value?.hasPointerCapture(g.pointer))viewport.value.releasePointerCapture(g.pointer)
  drag.value={}
  emit('hover',null)
}
function escapeDrag(e){
  if(e.key==='Escape'&&gesture.value?.kind==='move')cancel()
}
let observer
onMounted(()=>{
  window.addEventListener('blur',cancel)
  window.addEventListener('keydown',escapeDrag)
  fit()
  observer=new ResizeObserver(()=>{if(!gesture.value)fit()})
  observer.observe(viewport.value)
})
onBeforeUnmount(()=>{
  cancel()
  window.removeEventListener('blur',cancel)
  window.removeEventListener('keydown',escapeDrag)
  observer?.disconnect()
})
watch(()=>props.pieces.map(p=>p.id),ids=>{
  if(pathId.value&&!ids.includes(pathId.value))clearPath()
})
watch(()=>props.pieces.length,()=>nextTick(fit))
defineExpose({fit,dragging:computed(()=>!!gesture.value)})
</script>

<style scoped>
.bench{min-height:0;display:flex;flex-direction:column;overflow:hidden;border:1px solid #d9e2ef;border-radius:14px;background:#fff}
.tools,.foot,.foot span,.tools button,.empty button{display:flex;align-items:center;gap:6px}
.tools{padding:9px 12px;border-bottom:1px solid #dae3ef;gap:4px;flex-wrap:wrap;z-index:2}
.tools button,.empty button{border:none;cursor:pointer;font-size:13px;font-weight:550;white-space:nowrap;border-radius:7px;background:transparent;color:#43546a;padding:7px 9px}
.tools button:hover{background:#f1f5f9}.tools button.active{background:#e4efff;color:#1d5bc7}
.tools .finish:not(:disabled){background:#087a72;color:white}
.trace{overflow:visible}
.viewport:focus{outline:0}
.tools button:disabled{opacity:.4;cursor:default}.tools i{width:1px;height:18px;background:#dce4ee;margin:0 6px}.spacer{flex:1}
.viewport{flex:1;position:relative;isolation:isolate;overflow:hidden;touch-action:none;user-select:none;cursor:grab;background-color:#edf2f8;background-image:radial-gradient(#bdccdd 1px,transparent 1.15px);background-size:18px 18px}
.plane{position:absolute;inset:0;transform-origin:0 0;pointer-events:none}
.tile{position:absolute;pointer-events:auto;background:repeating-conic-gradient(#edf2f8 0 25%,#d9e3ed 0 50%) 50% / 16px 16px;border-radius:4px;box-shadow:0 2px 0 #93a8c1,0 4px 0 #cad5e3,0 16px 24px -10px #15263d55,0 2px 5px #15263d30}
.tile.cut{cursor:crosshair}.tile.chosen{outline:2px solid #2784ff;outline-offset:3px;z-index:2}
.tile.lift{opacity:.25;cursor:grabbing}
.gel-drag-ghost{position:fixed;top:0;left:0;pointer-events:none;user-select:none;z-index:6000;opacity:.86;
  border-radius:5px;box-shadow:0 18px 35px -9px #0b213888,0 0 0 2px #448ff2;overflow:hidden;background:#132139}
.gel-drag-ghost canvas{display:block;width:100%;height:100%;object-fit:contain;pointer-events:none}
.gel-drag-ghost.docked{opacity:.97;box-shadow:0 0 0 2px #16977d,0 4px 11px #003f3429}
.image,.trace{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.name{position:absolute;bottom:calc(100% + 6px);left:0;max-width:220px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;transform-origin:bottom left;color:#334155;font-size:11px;font-weight:600;pointer-events:none;padding:2px 4px;background:#edf2f8e6;border-radius:4px}
.empty{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;cursor:default;padding:14px;background:radial-gradient(ellipse at center,#f7faff 8%,transparent 80%)}
.empty h2{margin:16px 0 6px;font-size:18px;color:#22324c}.empty p{font-size:13px;color:#5b6e85;margin:0 0 18px}
.paste-tip{display:inline-flex;align-items:center;gap:5px;color:#516783;font-size:12px;white-space:nowrap}
.paste-tip kbd{border:1px solid #cbd9ec;border-bottom-width:2px;border-radius:5px;line-height:18px;font-family:inherit;font-size:12px;font-weight:600;padding:1px 6px;background:#f7faff;color:#305181}
.empty .paste-tip{margin:0 0 16px;font-size:13px}.tools .paste-tip{padding:0 8px}
@media(max-width:1080px){.tools .paste-tip{display:none}}
.stack{width:68px;height:68px;display:grid;place-items:center;color:#2563eb;background:#fff;box-shadow:0 5px 0 #d6e6fc,0 14px 24px #1e3a8a19;border:1px solid #dbeafe;border-radius:18px}
.empty button{background:#2463da;color:white;padding:10px 18px}.empty button:hover{background:#1e52bb}
.foot{justify-content:space-between;flex-wrap:wrap;color:#566980;font-size:12px;padding:11px 14px;border-top:1px solid #dbe2ec}.foot b{white-space:nowrap}
@media(max-width:760px){.tools button{padding:6px;font-size:12px}.foot{font-size:11px}.spacer,.tools i{display:none}}
</style>
