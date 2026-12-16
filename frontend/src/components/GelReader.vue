<template>
  <div class="reader" role="dialog" aria-modal="true" aria-label="胶片人工判读" ref="reader" tabindex="-1">
    <header>
      <div class="source"><span class="strain-tag">{{draft.strain}}</span>
        <select v-if="!readonly&&!draft.locked" :value="draft.gene" aria-label="检测基因" :title="draft.gene" @change="setGene">
          <option v-if="!draft.gene" disabled value="">选择检测项</option>
          <option v-for="gene in targets" :key="gene" :value="gene" :disabled="isFull(gene)">{{gene}}</option>
        </select>
        <strong v-else>{{draft.gene}}</strong>
      </div>
      <div class="switch">
        <button :class="{on:tab==='lanes'}" @click="tab='lanes'"><Columns3 :size="15"/>泳道判读</button>
        <button v-if="!readonly" :class="{on:tab==='edit'}" @click="tab='edit'"><SlidersHorizontal :size="15"/>纠偏与标注</button>
      </div>
      <div class="end">
        <button @click="exportReading" :disabled="!called || exporting"><Download :size="15"/>导出判读图</button>
        <button @click="close">{{ readonly?'返回画板':'取消' }}</button>
        <button v-if="!readonly" class="confirm" @click="finish"><Check :size="16"/>保存并返回</button>
      </div>
    </header>
    <div class="reader-tools" :class="{reading:tab==='lanes'}">
      <div class="controls">
    <div v-if="tab==='lanes' && !readonly" class="bar">
      <template v-if="!draft.locked">
        <label>泳道数 <GelField aria-label="泳道数" type="number" min="1" max="100" :value="draft.lanes.length" @change="resizeCount"/></label>
        <button @click="insert(-1)">＋前</button><button @click="insert(1)">＋后</button>
        <button @click="remove"><Trash2 :size="14"/>删除</button>
        <button @click="equalize(draft.lanes)">等距排列</button>
        <label>选中宽度 <GelField aria-label="选中宽度" type="number" min="1" :value="Math.round(lane.width*frameWidth)" @change="widthTo($event,false)"/> px</label>
        <label>全局宽度 <GelField aria-label="全局宽度" type="number" min="1" :value="Math.round(draft.lanes[0].width*frameWidth)" @change="widthTo($event,true)"/> px</label>
      </template>
      <template v-else>
        <div class="locked"><LockKeyhole :size="15"/>已锁定 {{draft.lanes.length}} 个泳道 · 已绑定 {{bound}} 只 · 已判 {{called}} 只</div>
        <button :class="{on:refine}" @click="toggleRefine">{{refine?'完成微调':'微调位置'}}</button>
      </template>
      <button v-if="adjustable" :class="{on:multi}" :aria-pressed="multi" title="按住编号横向划过多个泳道，或用 Shift 拖选"
        @click="multi=!multi"><ListChecks :size="15"/>{{multi?'结束滑选':'滑选多道'}}</button>
      <span v-if="adjustable&&selection.length>1" class="selection-count">选中 {{selection.length}} 道</span>
      <span class="grow"></span>
      <button :class="{primary:!draft.locked}" @click="toggleLock"><LockKeyhole :size="15"/>{{draft.locked?'解锁调整':'锁定泳道'}}</button>
      <button class="confirm" :disabled="!draft.locked" @click="fill"><ListOrdered :size="16"/>按上样顺序填鼠号</button>
      <button v-if="draft.locked" :disabled="!bound" @click="openPaste"><ClipboardList :size="15"/>批量粘贴</button>
    </div>
    <div v-if="tab==='edit'" class="bar edit-tools">
      <GelRotation :angle="angle" :active="tool==='rotate'" v-model:grid="grid" @rotate="rotate" @activate="hand=false;tool='rotate';cropRect=null"/>
      <span class="grow"></span>
      <label>亮度<input v-model.number="draft.brightness" type="range" min="10" max="250"/></label>
      <label>对比度<input v-model.number="draft.contrast" type="range" min="10" max="250"/></label>
      <button :class="{on:draft.invert}" @click="draft.invert=!draft.invert">反色</button>
      <button @click="resetDisplay">重置明暗</button>
    </div>
    <div v-if="tab==='edit'" class="bar edit-tools secondary">
      <button v-for="t in editTools" :key="t.key" :class="{on:tool===t.key}" :disabled="t.key==='crop'&&geometryFixed"
        @click="hand=false;tool=t.key;cropRect=null"><component :is="t.icon" :size="14"/>{{t.text}}</button>
      <button v-if="cropRect" class="primary" @click="applyCrop">确认裁剪</button>
      <button v-if="!draft.locked" @click="resetGeometry">重置几何</button>
      <div class="colors"><button v-for="color in colors" :key="color" :style="{background:color}" :aria-label="color" :class="{picked:color===ink}" @click="chooseInk(color)"></button></div>
      <input type="color" aria-label="自选颜色" :value="ink" @input="chooseInk($event.target.value)"/>
      <label>线宽 <input type="range" min="1" max="14" step=".5" :value="thickness" @input="setThickness(Number($event.target.value))"/>{{thickness}}</label>
      <button :disabled="selectedMark<0" @click="deleteMark">删除选线</button>
      <button :disabled="!markUndo.length" @click="undoMark">撤销标注</button>
    </div>
    <div class="hint">
      <span v-if="canPan">按住图片拖动查看细节，按 Esc 退出平移。滚轮可在指针位置缩放。</span>
      <span v-else-if="readonly">已归档 · 只读</span>
      <span v-else-if="tab==='edit'">{{tool==='rotate'?'按住图片绕中心拖动，或输入旋转角度。网格仅供对齐，不会写入图片。':geometryFixed?'标注会随图旋转。裁剪前请解锁并移除标注。':'先旋转和裁剪，再画线。选中线条可拖动或调整端点。'}}</span>
      <span v-else-if="adjustable" :class="{caution:refine}">{{multi?'在数字行按住并划过要选择的泳道，松开后拖动选区。':refine?'拖动数字重新对齐，鼠号和结果保留在原泳道。拖动下方鼠号可换道。':'拖数字移动泳道，Shift 拖选多道。两端缩放，中间平移。M / P / N / E 标记特殊孔。'}}</span>
      <span v-else>拖动下方鼠号调整对应泳道。快捷判读后自动前进，← → 切换，退格清空。</span>
      <div class="zoom-tools" role="group" aria-label="胶片缩放">
        <button :class="{on:hand}" :aria-pressed="hand" title="拖动查看局部，也可按住空格或鼠标中键拖动" @click="hand=!hand"><Hand :size="14"/>平移</button>
        <button class="text" title="缩小胶片" aria-label="缩小胶片" :disabled="zoom<=.25" @click="setZoom(zoom/1.25)">−</button>
        <button class="text zoom-value" title="还原为适应窗口大小" @click="fit">{{Math.round(zoom*100)}}%</button>
        <button class="text" title="放大胶片" aria-label="放大胶片" :disabled="zoom>=8" @click="setZoom(zoom*1.25)">＋</button>
        <button title="完整显示胶片并居中" @click="fit"><Scan :size="14"/>适应窗口</button>
      </div>
    </div>
      </div>
      <GelBandGuide v-show="tab==='lanes'" ref="guide" :key="draft.gene" :board-id="boardId"
        :strain="draft.strain" :gene="draft.gene" :readonly="readonly" :legacy="draft.reference"
        :calls="calledValues" v-model="draft.bands" @editing="editingBands=$event"/>
    </div>
    <div class="stage" ref="stage" :class="{hand:canPan,panning:pan}" @wheel="wheel" @scroll="pinLabels"
      @pointerdown.capture="panStart" @pointermove="panMove" @pointerup="panEnd"
      @pointercancel="panEnd" @lostpointercapture="panEnd">
      <div class="pad" :class="{handles:extraHandles}">
        <div class="frame" ref="frame" :style="frameStyle" @pointermove="pointerMove" @pointerup="pointerUp"
          @pointercancel="pointerUp" @lostpointercapture="pointerUp">
          <GelPreview :image="image" :piece="draft" detailed hide-marks label="当前胶片" class="photo"/>
          <div v-if="grid && tab==='edit'" class="grid" aria-hidden="true"></div>
          <div v-if="tab==='edit'&&tool==='rotate'" class="pivot" aria-hidden="true"></div>
          <svg :class="{drawing:tab==='edit',turning:tool==='rotate'}" class="marks" viewBox="0 0 1000 1000" preserveAspectRatio="none" @pointerdown="drawStart">
            <polyline v-for="(m,i) in draft.marks" :key="i" :data-mark="i"
              :points="m.points.map(([x,y])=>[1000*x,1000*y]).join(' ')" :stroke="m.color" :stroke-width="m.width"
              fill="none" stroke-linecap="round" stroke-linejoin="round" :class="{highlight:i===selectedMark&&tool==='move'&&tab==='edit'}"/>
            <template v-if="tab==='edit' && tool==='move' && currentMark?.points.length===2">
              <circle v-for="([x,y],k) in currentMark.points" :key="k" :cx="x*1000" :cy="y*1000" r="9"
                fill="#fff" stroke="#14b8ff" stroke-width="3" :data-mark="selectedMark" :data-end="k"/>
            </template>
          </svg>
          <div v-if="cropRect && tab==='edit'" class="crop" :style="boxStyle(cropRect)"></div>
          <template v-if="tab==='lanes'">
            <div v-if="adjustable" class="lane-controls" :class="{tight:controlSpan<150,mini:controlSpan<78}"
              :style="{left:rangeLeft*100+'%', width:(rangeRight-rangeLeft)*100+'%'}">
              <button v-if="draft.lanes.length>1" class="handle scale-all from-left" title="从左侧整体缩放泳道" aria-label="从左侧整体缩放泳道"
                @pointerdown.stop.prevent="startScale($event,'scaleLeft')"><MoveHorizontal :size="17"/></button>
              <button class="handle shift-all" title="整体平移，保持宽度和间距" aria-label="整体平移泳道"
                @pointerdown.stop.prevent="startScale($event,'shiftAll')">
                <GripVertical :size="14"/><span>整体平移</span><GripVertical :size="14"/>
              </button>
              <button v-if="draft.lanes.length>1" class="handle scale-all from-right" title="从右侧整体缩放泳道" aria-label="从右侧整体缩放泳道"
                @pointerdown.stop.prevent="startScale($event,'scaleRight')"><MoveHorizontal :size="17"/></button>
            </div>
            <div v-for="(l,i) in draft.lanes" :key="l.id" class="lane" :data-lane-index="i" :title="badge(l)"
              :class="{active:i===index,sel:selection.includes(i),frozen:!adjustable,grouped:selection.length>1&&selection.includes(i),
                target:dragMouse?.to===i,blocked:dragMouse?.to===i&&l.role!=='mouse'}"
              :style="{left:(l.x-l.width/2)*100+'%',width:l.width*100+'%'}" @pointerdown.stop.prevent="startLane($event,i,'move')">
              <button class="num" :class="{sliding:multi}" :aria-label="'选择泳道 '+(i+1)" :title="adjustable?'拖动编号平移泳道，Shift 拖选多道':'选择泳道'"
                @click="keyboardSelect($event,i)" @pointerdown.stop.prevent="startLane($event,i,'number')">{{i+1}}</button>
              <i v-if="adjustable" class="edge l" @pointerdown.stop.prevent="startLane($event,i,'left')"></i>
              <i v-if="adjustable" class="edge r" @pointerdown.stop.prevent="startLane($event,i,'right')"></i>
              <span class="lane-badge" :class="colorClass(l.result)" :title="badge(l)">
                <GelFittedText v-if="badge(l)" :value="badge(l)"/>
              </span>
              <button v-if="l.mouse_id&&!readonly" class="tag mouse-tag" :aria-label="'拖动鼠号 '+code(l)" :title="code(l)+' · 拖到目标泳道调整对应鼠号'"
                @click="keyboardSelect($event,i)" @pointerdown.stop.prevent="startMouse($event,i)"><GelFittedText :value="code(l)"/></button>
              <span v-else class="tag" :title="code(l)"><GelFittedText v-if="code(l)" :value="code(l)"/></span>
            </div>
          </template>
        </div>
      </div>
    </div>
    <div v-if="dragMouse" class="mouse-ghost" :style="{left:dragMouse.x+'px',top:dragMouse.y+'px'}">
      {{code(draft.lanes[dragMouse.from])}} · {{dropHint}}
    </div>
    <footer v-if="tab==='lanes'">
      <div class="bind">
        <b>第 {{index+1}} 道</b>
        <select v-if="!readonly" aria-label="绑定小鼠或孔类型" :value="lane.mouse_id||lane.role" @change="binding($event.target.value);$event.target.blur()">
          <option value="mouse">未绑定小鼠</option>
          <option v-for="r in roles" :value="r.value" :key="r.value">{{r.text}}</option>
          <option v-for="m in samples" :key="m.id" :value="m.id" :disabled="!draft.locked||taken(m.id)">{{m.mouse_code}} {{m.results[draft.gene]?'· 原 '+m.results[draft.gene]:''}}</option>
        </select>
        <span v-if="lane.mouse_id" class="previous">{{code(lane)}} · 原值 {{mouseMap.get(lane.mouse_id)?.results[draft.gene]||'未测'}}</span>
        <template v-if="!readonly">
          <button v-for="k in hotkeys" :key="k.key" :disabled="k.role?draft.locked:!canCall" :title="k.text" @click="shortcut(k)">
            <kbd>{{k.key}}</kbd>{{k.text}}
          </button>
          <input :disabled="!canCall" aria-label="自定义结果" v-model="custom" placeholder="自定义 + 回车" maxlength="64" @keydown.enter.prevent="!$event.isComposing && call(custom)"/>
          <button :disabled="!lane.result" @click="lane.result=''">清空</button>
        </template>
      </div>
      <div class="strip">
        <button v-for="(l,i) in draft.lanes" :key="l.id" :data-mouse-strip="i"
          :class="[{active:i===index,draggable:!readonly&&l.mouse_id,target:dragMouse?.to===i,blocked:dragMouse?.to===i&&l.role!=='mouse'},colorClass(l.result)]"
          @click="keyboardSelect($event,i)" @pointerdown="startMouse($event,i)">
          <small>{{i+1}} · {{code(l)||'—'}}</small><b>{{l.role==='mouse'?(l.result||'待判'):roleText(l.role)}}</b>
        </button>
      </div>
    </footer>
    <el-dialog v-if="!readonly" v-model="pasting" append-to-body title="批量粘贴判读结果" width="min(600px,94vw)" top="7vh"
      :close-on-click-modal="false" @opened="pasteBox?.focus()" @closed="reader?.focus()">
      <div class="paste">
        <p>{{draft.strain}} · {{draft.gene}}　从第 {{index+1}} 道开始，依次对应已绑定的鼠号，跳过特殊孔和未绑定道。</p>
        <textarea ref="pasteBox" v-model="pasteText" aria-label="粘贴判读结果" rows="3"
          placeholder="从 Excel 复制一行或一列，或每行手工输入一个结果"></textarea>
        <p>空单元格保留位置和原值。按原文录入，快捷键字母不会自动展开。</p>
        <p v-if="preview.error" class="invalid" role="alert">{{preview.error}}</p>
        <div v-if="preview.rows.length" class="paste-list">
          <table>
            <thead><tr><th>泳道</th><th>鼠号</th><th>当前判读</th><th>粘贴内容</th></tr></thead>
            <tbody><tr v-for="row in preview.rows" :key="row.i" :class="{changed:row.changed}">
              <td>{{row.i+1}}</td><td>{{mouseMap.get(row.id)?.mouse_code}}</td><td>{{row.old||'—'}}</td><td>{{row.value||'保留原值'}}</td>
            </tr></tbody>
          </table>
        </div>
        <el-checkbox v-if="preview.changes" v-model="replaceCalls">允许替换 {{preview.changes}} 项已有判读</el-checkbox>
      </div>
      <template #footer>
        <el-button @click="pasting=false">取消</el-button>
        <el-button type="primary" :disabled="!canPaste" @click="applyPaste">填入 {{preview.count}} 项</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import {computed,ref,shallowRef,watch,onMounted,onBeforeUnmount,nextTick} from 'vue'
import {Hand,Scan,Check,GripVertical,ListChecks,MoveHorizontal,ClipboardList,Columns3,Crop,Download,ListOrdered,LockKeyhole,MousePointer2,PenLine,Minus,SlidersHorizontal,Trash2} from 'lucide-vue-next'
import {ElMessage,ElMessageBox} from 'element-plus'
import {createClientId} from '@/utils/clientId'
import {clamp,readingKey,callKeys,translateLanes,transferMouse,copy,equalize,laneError,fillEmpty,setBinding,fullBox,rectBetween,positions,samplePath,colorClass,planPaste,validCall} from '@/utils/gelMath'
import {degrees,geometry,totalRotation,rotationAnchor,rotated} from '@/utils/gelGeometry'
import {useGelViewport} from '@/composables/useGelViewport'
import GelRotation from './GelRotation.vue'
import GelPreview from './GelPreview.vue'
import GelField from './GelField.vue'
import {readingPng} from '@/utils/gelImage'
import GelBandGuide from './GelBandGuide.vue'
import GelFittedText from './GelFittedText.vue'
const props=defineProps({boardId:String,piece:Object,image:Object,samples:Array,siblings:Array,targets:Array,readonly:Boolean})
const emit=defineEmits(['close','apply'])
const draft=ref(copy(props.piece))
const tab=ref('lanes'),tool=ref('rotate'),grid=ref(true)
const angle=computed(()=>totalRotation(draft.value))
const refine=ref(false),multi=ref(false),dragMouse=shallowRef(null)
const adjustable=computed(()=>!props.readonly&&(!draft.value.locked||refine.value))
const dropHint=computed(()=>{
  const {from,to}=dragMouse.value
  if(to<0||to===from)return '拖到目标泳道'
  const target=draft.value.lanes[to]
  if(target.role!=='mouse')return '不能放到'+roleText(target)
  return target.mouse_id?'与 '+code(target)+' 交换':'移到第 '+(to+1)+' 道'
})
const stage=ref(),frame=ref(),reader=ref()
const guide=ref(null),editingBands=ref(false)
const calledValues=computed(()=>draft.value.lanes.map(l=>l.result).filter(Boolean))
function badge(l){return l.role==='mouse'?l.result:roleText(l.role)}
watch(editingBands,v=>{if(!v)nextTick(()=>reader.value?.focus({preventScroll:true}))})
const index=ref(0),selection=ref([0]),custom=ref('')
const lane=computed(()=>draft.value.lanes[index.value])
const mouseMap=computed(()=>new Map(props.samples.map(m=>[m.id,m])))
const bound=computed(()=>draft.value.lanes.filter(l=>l.mouse_id).length)
const called=computed(()=>draft.value.lanes.filter(l=>l.result).length)
const others=computed(()=>props.siblings.filter(p=>p.gene===draft.value.gene).flatMap(p=>p.lanes))
const canCall=computed(()=>!props.readonly&&draft.value.locked&&!!lane.value.mouse_id)
const pasting=ref(false), pasteText=ref(''), replaceCalls=ref(false), pasteBox=ref()
const preview=computed(()=>planPaste(pasteText.value,draft.value.lanes,index.value))
const canPaste=computed(()=>!props.readonly&&draft.value.locked&&preview.value.count>0&&!preview.value.error&&(!preview.value.changes||replaceCalls.value))
watch(pasteText,()=>{replaceCalls.value=false})
function openPaste(){
  pasteText.value=''
  replaceCalls.value=false
  pasting.value=true
}
async function applyPaste(){
  if(!canPaste.value)return
  const rows=preview.value.rows
  if(!await guide.value.ensure(rows.map(r=>r.value)))return
  for(const row of rows)if(row.value)draft.value.lanes[row.i].result=row.value
  const next=draft.value.lanes.findIndex((l,i)=>i>=index.value&&l.mouse_id&&!l.result)
  select(next>=0?next:rows.at(-1).i)
  pasting.value=false
}
const roles=[{key:'M',text:'Marker',value:'Marker'},{key:'P',text:'PC',value:'PC'},{key:'N',text:'NC',value:'NC'},{key:'E',text:'空孔',value:'empty'}]
const hotkeys=[...callKeys,...roles.map(r=>({...r,role:true}))]
const editTools=[{key:'move',text:'选线 / 移动',icon:MousePointer2},{key:'crop',text:'框选裁剪',icon:Crop},{key:'line',text:'直线',icon:Minus},{key:'pen',text:'画笔',icon:PenLine}]
const colors=['#facc15','#f97316','#f43f5e','#34d399','#22d3ee','#ffffff']
const ink=ref(colors[0]),thickness=ref(3),selectedMark=ref(-1),cropRect=ref(null),markUndo=shallowRef([])
const currentMark=computed(()=>draft.value.marks[selectedMark.value])
const exporting=ref(false)
const rangeLeft=computed(()=>Math.min(...draft.value.lanes.map(l=>l.x-l.width/2)))
const rangeRight=computed(()=>Math.max(...draft.value.lanes.map(l=>l.x+l.width/2)))
const geometryFixed=computed(()=>draft.value.locked||draft.value.marks.length>0)
const controlSpan=computed(()=>(rangeRight.value-rangeLeft.value)*frameWidth.value)
const shape=computed(()=>geometry(props.image,draft.value))
const extraHandles=computed(()=>adjustable.value&&tab.value==='lanes'&&draft.value.locked)
const {zoom,setZoom,fit,wheel,hand,canPan,pan,panStart,panMove,panEnd,panKeys,
  frameStyle,frameWidth,pinLabels,showLane}=useGelViewport({
  stage,frame,reader,tab,shape,extraHandles,busy:()=>!!gesture||editingBands.value||pasting.value
})
function newLane(){return {id:createClientId(),x:.5,width:.8,role:'mouse',mouse_id:null,result:''}}
if(!draft.value.lanes.length) {
  const n=clamp(props.samples.length-others.value.filter(l=>l.mouse_id).length,1,100)
  draft.value.lanes=Array.from({length:n},newLane)
  equalize(draft.value.lanes)
  draft.value.reference=props.piece.reference||''
}
const baseline=JSON.stringify(draft.value)
function code(l){return mouseMap.value.get(l.mouse_id)?.mouse_code||''}
function roleText(role){return role==='empty'?'空孔':role}
async function exportReading(){
  if(exporting.value)return
  exporting.value=true
  try{
    const p=copy(draft.value)
    const url=URL.createObjectURL(await readingPng(props.image,p,code))
    const link=document.createElement('a')
    link.href=url
    link.download=p.strain+'_'+p.gene+'_人工判读_'+p.id.slice(0,6)+'.png'
    link.click()
    setTimeout(()=>URL.revokeObjectURL(url),2000)
  }catch(e){ElMessage.error(e.message||'判读图导出失败')}
  finally{exporting.value=false}
}
function select(i){
  index.value=clamp(i,0,draft.value.lanes.length-1)
  selection.value=[index.value]
  custom.value=''
  if(!gesture)nextTick(()=>showLane(lane.value))
}
watch(index,()=>nextTick(()=>{
  const item=reader.value?.querySelector('.strip .active')
  item?.scrollIntoView({block:'nearest',inline:'nearest'})
}))
function resizeCount(e){
  const ls=draft.value.lanes,n=clamp(Math.trunc(Number(e.target.value)),1,100)
  if(draft.value.locked||!n)return
  if(n<ls.length)ls.splice(n)
  while(ls.length<n)ls.push(newLane())
  equalize(ls);select(0);e.target.value=n
}
function insert(dir){
  if(draft.value.locked||draft.value.lanes.length>=100)return
  const i=index.value+(dir>0?1:0)
  draft.value.lanes.splice(i,0,newLane());equalize(draft.value.lanes);select(i)
}
function remove(){
  if(draft.value.locked)return
  if(selection.value.length>=draft.value.lanes.length)return ElMessage.info('请保留至少一个泳道')
  draft.value.lanes=draft.value.lanes.filter((_,i)=>!selection.value.includes(i))
  select(index.value)
}
function widthTo(e,all){
  if(draft.value.locked)return
  const w=clamp(Number(e.target.value)/frameWidth.value,.002,1)
  draft.value.lanes.forEach((l,i)=>{if(all||selection.value.includes(i))l.width=w})
  e.target.blur()
}
function isFull(gene){return props.siblings.filter(p=>p.gene===gene).length>=20}
function setGene(e){
  const gene=e.target.value
  e.target.blur()
  if(draft.value.locked||!props.targets.includes(gene)||isFull(gene)||gene===draft.value.gene)return
  draft.value.gene=gene
  draft.value.reference=''
  draft.value.bands=[]
  draft.value.lanes.forEach(l=>{l.mouse_id=null;l.result=''})
}
async function confirmReset(message){
  try {
    await ElMessageBox.confirm(message,'请确认',{type:'warning',confirmButtonText:'继续',cancelButtonText:'取消'})
    return true
  } catch {return false}
}
function toggleRefine(){
  if(refine.value&&laneError(draft.value.lanes))return ElMessage.warning(laneError(draft.value.lanes))
  refine.value=!refine.value
  multi.value=false
  select(index.value)
  reader.value.focus()
}
async function toggleLock(){
  const p=draft.value
  if(p.locked){
    if(bound.value && !await confirmReset('调整泳道会清空当前切片的鼠号绑定和判读结果，保留对照孔位置。'))return
    p.lanes.forEach(l=>{l.mouse_id=null;l.result=''})
    p.locked=false
  }else{
    if(!props.targets.includes(p.gene))return ElMessage.warning('请在左上角选择已勾选的检测项')
    const error=laneError(p.lanes)
    if(error)return ElMessage.warning(error)
    if(!await guide.value.ensure())return
    p.locked=true
  }
  refine.value=false;multi.value=false
  select(0);reader.value.focus()
}
function taken(id) {
  return others.value.some(l=>l.mouse_id===id)||draft.value.lanes.some(l=>l.id!==lane.value.id&&l.mouse_id===id)
}
function fill(){
  if(!draft.value.locked||props.readonly)return
  const {count,left}=fillEmpty(draft.value.lanes,props.samples.map(m=>m.id),others.value)
  const first=draft.value.lanes.findIndex(l=>l.mouse_id&&!l.result)
  if(first!==-1)select(first)
  reader.value.focus()
  ElMessage.info('已填入 '+count+' 只'+(left?'，仍有 '+left+' 只未绑定':'，已保留原有判读'))
}
async function binding(value){
  if(props.readonly)return
  const target=lane.value, mid=Number(value)||null
  if(mid&&(!draft.value.locked||taken(mid)))return
  if(target.result&&!await confirmReset('更改鼠号或孔类型将清除这道已有的判读。')){
    const sel=reader.value.querySelector('.bind select')
    if(sel)sel.value=String(target.mouse_id||target.role)
    return
  }
  setBinding(target,mid?'mouse':value,mid)
  reader.value.focus()
}
async function call(value){
  if(!canCall.value)return
  const result=value.trim()
  if(!validCall(result))
    return ElMessage.warning('请填写明确结果，未测项可留空')
  const target=lane.value
  if(!await guide.value.ensure([result])||lane.value!==target||!canCall.value)return
  target.result=result
  custom.value=''
  const next=draft.value.lanes.findIndex((l,i)=>i>index.value&&l.mouse_id&&!l.result)
  if(next>=0)select(next)
  else reader.value.focus()
}
function shortcut(k){
  if(k.role){
    if(draft.value.locked)return
    binding(k.value)
    select(index.value+1)
  }else if(canCall.value)call(k.text)
  else ElMessage.info('请先锁定泳道并绑定小鼠')
}
function keydown(e){
  if(gesture&&e.key==='Escape'){e.preventDefault();cancelGesture();return}
  if(editingBands.value||pasting.value||gesture||e.isComposing||e.repeat||e.ctrlKey||e.metaKey||e.altKey)return
  if(!reader.value?.contains(e.target)&&e.target!==document.body)return
  if(document.querySelector('.el-message-box__wrapper, .el-overlay-message-box'))return
  if(e.target.closest('input,select,textarea,[contenteditable]'))return
  if(panKeys(e)||props.readonly)return
  if(tab.value==='edit'){
    if(e.key==='Delete'||e.key==='Backspace'){e.preventDefault();deleteMark()}
    return
  }
  const key=readingKey(e)
  const k=hotkeys.find(k=>k.key===key)
  if(k){e.preventDefault();shortcut(k)}
  else if(['ArrowLeft','ArrowRight','Enter'].includes(e.key)){
    e.preventDefault();select(index.value+(e.key==='ArrowLeft'?-1:1))
  }else if(e.key==='Backspace'||e.key==='Delete'){
    e.preventDefault()
    if(draft.value.locked)lane.value.result=''
    else remove()
  }
}

let gesture=null
function point(e,rect){return [clamp((e.clientX-rect.left)/rect.width),clamp((e.clientY-rect.top)/rect.height)]}
function begin(e,kind,extra={}){
  if(gesture)return
  frame.value.setPointerCapture(e.pointerId)
  const rect=frame.value.getBoundingClientRect()
  gesture={pointer:e.pointerId,kind,rect,start:point(e,rect),x:e.clientX,y:e.clientY,...extra}
}
function keyboardSelect(e,i){
  if(!e.detail)select(i)
}
function startLane(e,i,kind){
  if(e.button!==0||gesture)return
  reader.value.focus({preventScroll:true})
  if(!adjustable.value){select(i);return}
  if((multi.value||e.shiftKey||e.ctrlKey)&&!['left','right'].includes(kind)){
    const anchor=e.shiftKey||e.ctrlKey?index.value:i
    select(anchor)
    selection.value=range(anchor,i)
    begin(e,'select',{i:anchor,down:i})
    return
  }
  if(kind==='left'||kind==='right'||!selection.value.includes(i))select(i)
  else index.value=i
  begin(e,kind==='number'?'move':kind,{i,prev:copy(draft.value.lanes),indices:[...selection.value]})
}
function range(a,b){return Array.from({length:Math.abs(a-b)+1},(_,i)=>i+Math.min(a,b))}
function startScale(e,kind){
  if(!adjustable.value||e.button!==0||gesture)return
  reader.value.focus({preventScroll:true})
  begin(e,kind,{prev:copy(draft.value.lanes),left:rangeLeft.value,right:rangeRight.value,
    indices:draft.value.lanes.map((_,i)=>i)})
}
function startMouse(e,i){
  if(e.button!==0||gesture)return
  const l=draft.value.lanes[i]
  select(i)
  if(props.readonly||!draft.value.locked||!l.mouse_id)return
  e.preventDefault()
  reader.value.focus({preventScroll:true})
  begin(e,'mouse',{i})
}
function mouseTarget(e,g){
  const hit=document.elementFromPoint(e.clientX,e.clientY)
  const direct=hit?.closest('[data-mouse-strip],[data-lane-index]')
  if(direct&&reader.value.contains(direct))return Number(direct.dataset.mouseStrip??direct.dataset.laneIndex)
  if(!hit||!stage.value.contains(hit))return -1
  const r=g.rect
  const top=frame.value.querySelector('.num').getBoundingClientRect().top
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<top||e.clientY>r.bottom+34)return -1
  const x=(e.clientX-r.left)/r.width
  let target=-1, distance=Infinity
  draft.value.lanes.forEach((l,i)=>{
    const d=Math.abs(x-l.x)
    if(d<distance&&d<=l.width/2+6/r.width){target=i;distance=d}
  })
  return target
}
async function moveMouse(from,to){
  if(props.readonly||!draft.value.locked||to<0||to===from)return
  const a=draft.value.lanes[from],b=draft.value.lanes[to]
  if(b.role!=='mouse')return ElMessage.info('对照和空孔不能放置鼠号')
  const old=code(a),other=code(b)
  if(a.result||b.result){
    const message=other
      ? '交换 '+old+' 和 '+other+' 的鼠号。判读留在原泳道。第 '+(from+1)+' 道 '+(a.result||'待判')+' 将对应 '+other+'，第 '+(to+1)+' 道 '+(b.result||'待判')+' 将对应 '+old+'。'
      : old+' 将移到第 '+(to+1)+' 道。第 '+(from+1)+' 道将不再绑定鼠号，已有判读 '+a.result+' 会清空。'
    if(!await confirmReset(message))return
  }
  if(transferMouse(a,b)){
    select(to)
    reader.value.focus({preventScroll:true})
    ElMessage.success(other?old+' 与 '+other+' 已交换':old+' 已移到第 '+(to+1)+' 道')
  }
}
function pointerMove(e){
  const g=gesture
  if(!g||g.pointer!==e.pointerId)return
  const pt=point(e,g.rect),dx=pt[0]-g.start[0],dy=pt[1]-g.start[1]
  const p=draft.value
  if(g.kind==='mouse'){
    if(!dragMouse.value&&Math.hypot(e.clientX-g.x,e.clientY-g.y)<5)return
    dragMouse.value={from:g.i,to:mouseTarget(e,g),x:e.clientX,y:e.clientY}
  }else if(g.kind==='rotate'){
    const dx=e.clientX-g.cx,dy=e.clientY-g.cy
    if(Math.hypot(dx,dy)<12)return
    const direction=Math.atan2(dy,dx)
    rotate(g.angle+(direction-g.direction)*180/Math.PI)
  }else if(g.kind==='select'){
    if(Math.abs(e.clientX-g.x)>4&&g.i!==g.down){
      g.i=g.down
      index.value=g.down
    }
    let closest=g.i
    p.lanes.forEach((l,i)=>{if(Math.abs(l.x-pt[0])<Math.abs(p.lanes[closest].x-pt[0]))closest=i})
    selection.value=range(g.i,closest)
  }else if(g.kind==='scaleLeft'||g.kind==='scaleRight'){
    const span=g.right-g.left
    const minimum=Math.min(span,Math.max(.04,Math.min(.6,80/g.rect.width)))
    const a=g.kind==='scaleLeft'?clamp(g.left+dx,0,g.right-minimum):g.left
    const b=g.kind==='scaleRight'?clamp(g.right+dx,g.left+minimum,1):g.right
    const scale=(b-a)/span
    p.lanes.forEach((l,i)=>{
      l.x=a+(g.prev[i].x-g.left)*scale
      l.width=g.prev[i].width*scale
    })
  }else if(g.kind==='move'||g.kind==='shiftAll'){
    translateLanes(p.lanes,g.prev,g.indices,dx)
  }else if(g.kind==='left'||g.kind==='right'){
    const l=g.prev[g.i]
    let a=l.x-l.width/2,b=l.x+l.width/2
    if(g.kind==='left')a=clamp(a+dx,0,b-.003)
    else b=clamp(b+dx,a+.003,1)
    Object.assign(p.lanes[g.i],{x:(a+b)/2,width:b-a})
  }else if(g.kind==='crop')cropRect.value=rectBetween(g.start,pt)
  else if(g.kind==='line')currentMark.value.points[1]=pt
  else if(g.kind==='pen'){
    currentMark.value.points.push(pt)
    if(currentMark.value.points.length>512)currentMark.value.points=samplePath(currentMark.value.points,300)
  }else if(g.kind==='mark'){
    if(g.end!==undefined)currentMark.value.points[Number(g.end)]=pt
    else currentMark.value.points=g.prev.map(([x,y])=>[clamp(x+dx),clamp(y+dy)])
  }
}
function cancelGesture(){
  const g=gesture
  if(!g)return
  gesture=null
  dragMouse.value=null
  if(['move','left','right','scaleLeft','scaleRight','shiftAll'].includes(g.kind))draft.value.lanes=g.prev
  else if(g.kind==='rotate')rotate(g.angle)
  else if(g.kind==='crop')cropRect.value=null
  else if(['pen','line','mark'].includes(g.kind))undoMark()
  if(frame.value.hasPointerCapture(g.pointer))frame.value.releasePointerCapture(g.pointer)
}
function pointerUp(e){
  const g=gesture
  if(!g||e.pointerId!==g.pointer)return
  if(e.type!=='pointerup')return cancelGesture()
  pointerMove(e)
  gesture=null
  if(g.kind==='mouse'){
    const target=dragMouse.value?.to??-1
    dragMouse.value=null
    moveMouse(g.i,target)
  }else if(g.kind==='select'){
    multi.value=false
  }else if(g.kind==='move'&&Math.abs(e.clientX-g.x)<2)select(g.i)
}
function boxStyle([x,y,w,h]){return{left:x*100+'%',top:y*100+'%',width:w*100+'%',height:h*100+'%'}}
let turnBase=null
function rotate(deg){
  if(props.readonly||!Number.isFinite(deg)||degrees(deg)===angle.value)return
  if(!turnBase)turnBase=rotationAnchor(props.image,draft.value)
  if(turnBase.steps.length>32)return ElMessage.warning('连续裁剪与旋转次数已达上限，请重置几何或使用新的切片')
  const next=rotated(turnBase,deg)
  cropRect.value=null
  Object.assign(draft.value,next)
  if(draft.value.locked)refine.value=true
  if(markUndo.value.length)markUndo.value=[]
  selectedMark.value=-1
}
function resetDisplay(){Object.assign(draft.value,{brightness:100,contrast:100,invert:false})}
async function resetGeometry(){
  if(draft.value.locked)return
  if(draft.value.marks.length&&!await confirmReset('重置几何将同时清除切片上的标注。'))return
  turnBase=null
  Object.assign(draft.value,{rotation:0,expanded:false,steps:[],crop:fullBox(),marks:[]})
  markUndo.value=[];cropRect.value=null;selectedMark.value=-1
  equalize(draft.value.lanes)
  fit()
}
function applyCrop(){
  if(!cropRect.value||geometryFixed.value)return
  const [x,y,w,h]=cropRect.value,prev=draft.value.crop
  if(w*frameWidth.value<12||h*frame.value.clientHeight<12)return ElMessage.warning('请扩大裁剪范围')
  turnBase=null
  draft.value.crop=[...positions([x,y],prev),w*prev[2],h*prev[3]]
  cropRect.value=null;tool.value='move'
  equalize(draft.value.lanes)
  fit()
}
function rememberMarks(){
  turnBase=null
  markUndo.value=[...markUndo.value.slice(-14),copy(draft.value.marks)]
}
function undoMark(){
  turnBase=null
  if(!markUndo.value.length)return
  draft.value.marks=markUndo.value.at(-1)
  markUndo.value=markUndo.value.slice(0,-1);selectedMark.value=-1
}
function deleteMark(){if(selectedMark.value>=0){rememberMarks();draft.value.marks.splice(selectedMark.value,1);selectedMark.value=-1}}
function chooseInk(v){
  ink.value=v
  if(currentMark.value&&tool.value==='move'){turnBase=null;currentMark.value.color=v}
}
function setThickness(v){
  thickness.value=v
  if(currentMark.value&&tool.value==='move'){turnBase=null;currentMark.value.width=v}
}
function drawStart(e){
  if(tab.value!=='edit'||props.readonly||e.button!==0||gesture)return
  if(tool.value==='rotate'){
    const r=frame.value.getBoundingClientRect(),cx=r.left+r.width/2,cy=r.top+r.height/2
    if(Math.hypot(e.clientX-cx,e.clientY-cy)<12)return
    begin(e,'rotate',{cx,cy,direction:Math.atan2(e.clientY-cy,e.clientX-cx),angle:angle.value})
    return
  }
  if(tool.value==='crop'){if(!geometryFixed.value)begin(e,'crop');return}
  if(tool.value==='move'){
    const i=e.target.dataset.mark
    if(i===undefined){selectedMark.value=-1;return}
    rememberMarks()
    selectedMark.value=Number(i);ink.value=currentMark.value.color;thickness.value=currentMark.value.width
    begin(e,'mark',{prev:copy(currentMark.value.points),end:e.target.dataset.end})
    return
  }
  if(draft.value.marks.length>=100)return ElMessage.warning('每块切片最多100笔标注')
  rememberMarks()
  begin(e,tool.value)
  draft.value.marks.push({color:ink.value,width:thickness.value,points:[gesture.start,gesture.start]})
  selectedMark.value=draft.value.marks.length-1
}
async function finish(){
  if(gesture||props.readonly)return
  if(cropRect.value)return ElMessage.warning('请确认裁剪或切换标注工具取消选区')
  if(!props.targets.includes(draft.value.gene))return ElMessage.warning('请选择已勾选的检测项')
  if(draft.value.locked){
    if(!await guide.value.ensure())return
    const error=laneError(draft.value.lanes)
    if(error){tab.value='lanes';refine.value=true;return ElMessage.warning(error)}
    if(refine.value&&bound.value){
      tab.value='lanes'
      await nextTick()
      if(!await confirmReset('已调整图像或泳道位置，鼠号和判读仍在原泳道。请核对位置后保存，或点取消继续微调。'))return
    }
  }
  emit('apply',copy(draft.value))
}
async function close(){
  if(props.readonly||baseline===JSON.stringify(draft.value)||await confirmReset('这次打开切片后的更改还未保存。确定取消编辑？'))emit('close')
}
onMounted(()=>{
  reader.value.focus()
  window.addEventListener('keydown',keydown)
})
onBeforeUnmount(()=>window.removeEventListener('keydown',keydown))
</script>

<style scoped>
.reader{position:fixed;inset:0;display:flex;flex-direction:column;overflow:auto;z-index:30;color:#dbe7f6;background:#0d1422;outline:none;--border:#2d3d53;font-size:13px}
.reader *{box-sizing:border-box}
header,.source,.switch,.end,.bar,.bar label,.locked,.hint,.bind,.strip,.colors,:where(.reader) button{display:flex;gap:8px;align-items:center}
header{padding:13px 18px;background:#101b2c;justify-content:space-between;flex-wrap:wrap;border-bottom:1px solid var(--border)}
input,select,:where(.reader) button{border:1px solid #354761;border-radius:6px;padding:7px 9px;color:#e1eaf9;background:#1c2b40;font:inherit;min-width:0}
input::placeholder{color:#8fa3bd}input:focus,select:focus{outline:2px solid #22b9dc;outline-offset:1px}input[type=range]{padding:0;width:86px;accent-color:#38bdf8}
input[type=color]{padding:2px;width:28px;height:26px}input[type=number]{width:60px;padding:5px}
:where(.reader) button{white-space:nowrap;font-size:12px;cursor:pointer;gap:5px;justify-content:center;font-weight:550}
:where(.reader) button:hover,:where(.reader) button.on{background:#254568;color:#90dfff;border-color:#4176a4}:where(.reader) button:disabled{opacity:.43;cursor:default}
button.primary{background:#2563d8;border-color:#3785f5;color:#fff}button.confirm{background:#047765;color:#eafff9;border-color:#0c967f}
button.confirm:hover:not(:disabled){background:#079582}.strain-tag,.locked{color:#65e2c3;font-weight:650}
.strain-tag{padding:6px 10px;background:#144137;border-radius:6px;max-width:180px;overflow-wrap:anywhere}
.source{min-width:0;max-width:100%}.source select{max-width:min(210px,48vw)}.source strong{overflow-wrap:anywhere;max-width:min(250px,50vw)}.switch{background:#0b1321;padding:3px;border:1px solid var(--border);border-radius:9px}
.switch button{background:transparent;border:0;color:#acbcd2;font-size:13px;padding:7px 13px}.switch button.on{color:white;background:#245ec8}
.bar{padding:10px 18px;flex-wrap:wrap;border-bottom:1px solid var(--border);background:#142135;font-size:12px;color:#b7c9dd}
.edit-tools{gap:12px}.secondary{background:#111d2e}.bar label{gap:6px}.grow{flex:1}
.colors button{height:19px;width:19px;border-radius:50%;padding:0;border:0}.colors button.picked{outline:2px solid white;outline-offset:2px}
.hint{padding:6px 18px;color:#a1b6d0;font-size:12px;gap:8px;flex-wrap:wrap}
.hint>span{flex:1 1 320px;line-height:1.55}
.zoom-tools{display:flex;align-items:center;gap:3px;margin-left:auto}
.zoom-tools button{padding:5px 8px;min-height:29px}
.zoom-tools .text{background:#1c2b40;border:1px solid #354761;color:#c4defe;font-size:15px;padding:3px 7px;min-width:29px}
.zoom-tools .zoom-value{font-variant-numeric:tabular-nums;min-width:51px;font-size:12px}
.zoom-tools .text:enabled:hover{background:#254568;border-color:#4176a4}
.hint .caution,.selection-count{color:#f9ca76}
.reader-tools{flex:none;display:grid;grid-template-columns:minmax(0,1fr);background:#111d30;border-bottom:1px solid var(--border)}
.reader-tools.reading{grid-template-columns:minmax(0,1fr) minmax(195px,16%);padding-right:16px}
.reader-tools .band-guide{margin:7px 0;align-self:center}
@media(min-width:801px){.reader-tools.reading:has(.many-bands){grid-template-columns:minmax(0,1fr) minmax(290px,21%)}}
.reader-tools .controls{min-width:0}
.reader-tools.reading .bar{border-bottom:0;background:transparent}
.reader-tools.reading .hint{padding-top:2px}
.reader-tools.reading .hint span{line-height:1.55}
.reader-tools.reading .hint button{flex-shrink:0}
.stage{flex:1;min-height:265px;overflow:auto;position:relative;overflow-anchor:none;overscroll-behavior:contain;background:radial-gradient(ellipse at center,#19283c66,transparent 80%)}
.stage.hand{touch-action:none}
.stage.hand,.stage.hand *{cursor:grab!important}
.stage.panning,.stage.panning *{cursor:grabbing!important}
.pad{display:flex;width:max-content;min-width:100%;min-height:100%;align-items:center;justify-content:center;padding:66px 38px 57px}
.pad.handles{padding-bottom:85px}
.pad:has(.marks.drawing){padding-block:18px}
.frame{position:relative;flex:none;isolation:isolate;user-select:none;touch-action:none;box-shadow:0 15px 38px #0005;outline:1px solid #3d546d}
.photo{display:block;width:100%;height:100%;pointer-events:none}
.grid,.marks,.crop{pointer-events:none;position:absolute;inset:0;width:100%;height:100%}
.grid{background-image:linear-gradient(to bottom,rgba(34,211,238,.28) 1px,transparent 1px),linear-gradient(to right,rgba(34,211,238,.12) 1px,transparent 1px);background-size:32px 32px}
.marks.drawing{pointer-events:auto;cursor:crosshair}
.marks.drawing.turning{cursor:grab}.marks.drawing.turning:active{cursor:grabbing}
.pivot{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:10px;height:10px;border-radius:50%;box-shadow:0 0 0 1px #04293280;border:1px solid #7cefff;pointer-events:none}
.highlight{filter:drop-shadow(0 0 3px #00eaff)}
.crop{outline:2px solid #42d4ff;background:#21c6ff20}
.lane{position:absolute;top:0;bottom:0;cursor:grab}
.lane::before{content:'';position:absolute;inset:0;pointer-events:none;border-inline:1px dashed #e2e8f055}
.lane.frozen{cursor:pointer}.lane.sel{background:#0ea5e922}.lane.sel::before{border-color:#38bdf8}
.lane.active{z-index:2;background:#00c9ff14}.lane.active::before{border-inline:2px solid #67e8f9}
.num,.tag,.lane-badge{position:absolute;left:50%;transform:translateX(-50%);display:block;white-space:nowrap;text-align:center;border:0}
.num{z-index:2;top:calc(var(--lane-top,0px) - 55px);background:#20324b;color:#bbcee7;width:100%;min-width:0;height:24px;padding:0;font-size:11px;border-radius:5px;cursor:ew-resize;touch-action:none}
.frozen .num{cursor:pointer}.num.sliding{cursor:crosshair}
.active .num,.sel .num{background:#0d869e;color:white}.num:hover{background:#147dbd}
.lane.grouped{background:#f59e0b1a}.lane.grouped::before{border-color:#fbbf24}.grouped .num{background:#a66513;color:#fff7d2}
.tag{z-index:2;bottom:calc(var(--lane-bottom,0px) - 31px);font-size:11px;color:#ced9eb;width:100%;max-width:128px;height:22px;line-height:22px;pointer-events:none}.active .tag{font-weight:bold;color:#67e8f9}
.tag.mouse-tag{height:23px;max-width:128px;width:100%;padding:0;background:#192d43;border:1px solid #324b64;color:#b3d9fe;display:block;pointer-events:auto;cursor:grab;touch-action:none;font:600 11px ui-monospace,monospace}
.active .mouse-tag,.mouse-tag:hover{border-color:#0895aa;background:#14425a;color:#a5f3fc}
.lane.target,.strip button.target{background:#14b8a644;outline:2px solid #2dd4bf}
.lane.target.blocked,.strip button.target.blocked{background:#7f1d1d77;outline-color:#f87171}
.mouse-ghost{position:fixed;z-index:20;pointer-events:none;transform:translate(-50%,-140%);background:#e1fbff;color:#12314c;border:1px solid #22d3ee;border-radius:7px;padding:6px 10px;box-shadow:0 5px 20px #001d;text-align:center;font-size:12px}
.strip button.draggable{cursor:grab;touch-action:pan-y;user-select:none}
.lane-badge{z-index:1;top:calc(var(--lane-top,0px) - 27px);width:100%;height:23px;color:#d6e9ff;background:#20324b;border-radius:4px;pointer-events:none}
.lane-badge:empty{display:none}.edge{position:absolute;top:0;bottom:0;width:8px;cursor:ew-resize}.edge.l{left:-4px}.edge.r{right:-4px}.edge:hover{background:#7dd3fc90}
.lane-controls{position:absolute;bottom:calc(var(--lane-bottom,0px) - 43px);height:27px;z-index:5;pointer-events:none}
.handles .lane-controls{bottom:calc(var(--lane-bottom,0px) - 73px)}
.lane-controls:before{content:"";position:absolute;top:50%;left:0;right:0;border-top:1px dashed #295069}
.lane-controls button.handle{position:absolute;top:50%;transform:translate(-50%,-50%);display:flex;justify-content:center;align-items:center;line-height:1;height:27px;padding:0;gap:4px;color:#a5f3fc;background:#204759;border:1px solid #326d83;border-radius:8px;cursor:ew-resize;pointer-events:auto;touch-action:none}
.handle svg{display:block;flex:none}
.handle.scale-all{width:39px}.from-left{left:0}.from-right{left:100%}
.lane-controls button.shift-all{left:50%;width:95px;font-size:11px;color:#b9eaff;background:#18364e}
.lane-controls button.handle:hover,.lane-controls button.handle:active{background:#0e7490;border-color:#22d3ee;color:white}
.tight .shift-all span,.tight .shift-all svg:last-child{display:none}.tight button.shift-all{width:30px}.tight .scale-all{width:28px}
.mini .from-left{left:calc(50% - 34px)}.mini .from-right{left:calc(50% + 34px)}
footer{padding:12px 18px;background:#111d30;border-top:1px solid var(--border)}
.bind{gap:5px;flex-wrap:wrap}.bind>b{font-size:13px;color:#7dd3fc;margin-right:5px}.bind input,.bind select{padding:6px;font-size:12px}
.bind input{width:118px}.bind select{max-width:190px}.bind button{padding:5px 7px;font-size:11px}
.previous{color:#a5b8d1;font-size:12px;margin:0 6px}.bind kbd{font:600 11px monospace;color:#dbeafe;border-radius:4px;background:#31465f;padding:2px 4px}
.strip{overflow:auto;gap:6px;padding:10px 2px 4px}
.strip button{flex-direction:column;flex-shrink:0;min-width:76px;gap:4px;padding:6px 10px}
.strip button.active{outline:2px solid #4adcf9;outline-offset:0}.strip small{color:#d2ddec;font-size:11px}
.wt{background:#075c49;color:#9cf4cd}.he{background:#174b8c;color:#b9e2ff}.mut{background:#513577;color:#e2c6ff}.custom{background:#814415;color:#fde5b9}
.y-plus{background:#0b5465;color:#adf6ff}.y-minus{background:#752948;color:#ffd8e7}
@media(max-width:800px){header,.bar,footer{padding:8px;gap:6px}.bar button{padding:6px}.switch button{padding:6px}.hint{padding:5px 9px}.reader-tools.reading{grid-template-columns:minmax(0,1fr);padding:0}.reader-tools .band-guide{justify-self:end;margin:0 8px 6px;width:calc(100% - 16px)}.stage{min-height:290px}.pad{padding:64px 26px 52px}.pad.handles{padding-bottom:82px}.source{flex:1}.bind{gap:6px}}
.paste p{font-size:13px;line-height:1.65;margin:8px 0}.paste .invalid{color:#b42318}
.paste textarea{box-sizing:border-box;width:100%;border:1px solid #ccd7e6;border-radius:8px;padding:9px;font:inherit;resize:vertical}
.paste-list{max-height:32vh;overflow:auto}.paste table{border-collapse:collapse;width:100%;text-align:left;font-size:13px}
.paste td,.paste th{padding:7px 10px;border-bottom:1px solid #e7edf4;overflow-wrap:anywhere}.paste th{position:sticky;top:0;background:#f3f7fb}
.paste .changed{background:#fff3df;color:#984900}
</style>
