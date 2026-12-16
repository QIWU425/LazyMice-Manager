<template>
  <section class="gel-root" v-loading="busy" :element-loading-text="busy">
    <div v-if="failure" class="failed"><h2>画板未能打开</h2><p>{{failure}}</p><el-button @click="router.push('/genotypes')">返回鉴定工作台</el-button><el-button type="primary" @click="load">重试</el-button></div>
    <template v-else-if="board">
      <header :inert="!!active">
        <button class="back" title="返回剪尾与基因鉴定" @click="router.push('/genotypes')"><ArrowLeft :size="18"/></button>
        <div class="identity">
          <div class="title"><PanelsTopLeft :size="19"/> 鼠尾鉴定画板 <small>{{board.archived?'已归档':'草稿'}}</small></div>
          <input aria-label="画板名称" v-model="doc.title" :disabled="board.archived" maxlength="120" @blur="normalizeTitle"/>
        </div>
        <div class="actions">
          <button class="save" v-if="!board.archived" :class="{bad:saveError}" @click="manualSave">
            <CloudCheck :size="16"/>{{saveError?'保存失败 · 重试':saving?'保存中…':dirty?'保存草稿':'草稿已保存'}}
          </button>
          <button @click="showOrder=true"><ListOrdered :size="16"/>上样顺序 <b>{{ordered.length}}</b></button>
          <template v-if="!board.archived">
            <button @click="pick"><ImagePlus :size="16"/>添加胶图</button>
            <button class="primary" @click="review=true"><CheckCheck :size="16"/>核对归档<span v-if="calls.length"> · {{calls.length}}</span></button>
          </template>
          <template v-else>
            <button @click="download('sheet','来源总图.png')"><Download :size="16"/>来源总图</button>
            <button class="primary" @click="toMice(board.strains[0])">查看小鼠列表</button>
          </template>
        </div>
      </header>
      <input hidden type="file" ref="files" accept="image/png,image/jpeg,image/webp" multiple @change="pickFiles"/>
      <div v-if="saveError" class="warning">{{saveError}} · 你的编辑仍在本页，请勿刷新。</div>
      <main class="layout" :inert="!!active">
        <div class="left">
          <GelCanvas v-if="!board.archived" ref="canvas" :pieces="loose" :sources="board.sources"
            :images="images" :undoable="!!history.length" :selected="selected"
            @select="selected=$event" @reposition="movePiece" @split="split" @assign="assign" @hover="hover=$event"
            @undo="undo" @pick="pick" @upload="upload"/>
          <div class="archive" v-else>
            <div class="archived-title"><BadgeCheck :size="21"/> 已归档 {{calls.length}} 项结果 · {{board.archive.batches.length}} 个批次</div>
            <p>小鼠列表已更新。以下总图按上传顺序排列，完整原图保留在来源图库中。</p>
            <div class="batches">
              <button v-for="b in board.archive.batches" :key="b.id" @click="toMice(b.strain)">
                {{b.strain}} · 批次 #{{b.id}} · {{b.count}} 只 <ArrowUpRight :size="14"/>
              </button>
            </div>
            <img v-if="sheetUrl" :src="sheetUrl" alt="所有上传原图的来源总图"/>
            <p class="path">{{board.archive.sheet}}</p>
          </div>
          <div class="film" v-if="board.sources.length">
            <span><Images :size="16"/>原图 {{board.sources.length}}</span>
            <button v-for="(src,i) in board.sources" :key="src.id" @click="download(src.id,src.name)" :title="'下载原图 · '+src.name">
              <span>{{i+1}}</span>{{src.name}}<Download :size="13"/>
            </button>
          </div>
        </div>
        <aside>
          <div class="side-title">
            <div><strong>品系与切片</strong><span>{{doc.targets.length}} 项 · {{assigned.length}} 块已分配</span></div>
            <p>{{board.archived?'点击切片回看泳道与判读记录':'勾选检测项，拖入胶片。点切片进行纠偏和判读。'}}</p>
          </div>
          <div class="group-scroll">
            <section v-for="(g,i) in groups" :key="g.strain" class="strain" :data-drop-strain="g.strain"
              :style="{'--tone':tones[i%tones.length]}">
              <div class="strain-head">
                <b>{{g.strain}}</b><span>{{g.samples.length}} 只</span>
                <button v-if="!board.archived" class="plain" @click="openAdd(g.strain)">＋选鼠</button>
              </div>
              <div class="sample-list" v-if="g.samples.length">
                <button v-for="m in g.samples.slice(0,6)" :key="m.id" @click="showOrder=true">{{m.mouse_code}}</button>
                <button v-if="g.samples.length>6" @click="showOrder=true">+{{g.samples.length-6}}</button>
              </div>
              <GelTargetPicker v-if="!board.archived&&g.samples.length" :group="g"
                @add="addTargets(g,$event)" @remove="removeTarget(g,$event)"/>
              <div v-if="!board.archived&&g.samples.length&&!g.sections.length" class="no-targets">
                未勾选的项目不参与本次鉴定
              </div>
              <section v-for="section in g.sections" :key="section.gene" class="gene-section">
                <div v-if="section.gene&&!board.archived" class="drop" :class="{ready:!!selected,
                     over:hover?.strain===g.strain&&hover?.gene===section.gene}">
                  <button :data-drop-gene="section.gene" :disabled="!selected||section.pieces.length>=20"
                    :aria-label="'分配到 '+g.strain+' · '+section.gene" @click="assign(selected,g.strain,section.gene)">
                    <span class="drop-slot"><ImagePlus :size="18"/></span>
                    <span class="drop-info">
                      <b>{{section.gene}}</b>
                      <span>{{section.pieces.length>=20?'已满 20 块':hover?.strain===g.strain&&hover?.gene===section.gene?'松开添加胶片':selected?'分配选中胶片':section.pieces.length?'继续拖入胶片':'拖入胶片'}}</span>
                    </span>
                    <span v-if="section.pieces.length" class="slice-count">{{section.pieces.length}} 块</span>
                  </button>
                </div>
                <div v-else class="target-label">{{section.gene||'待指定检测项'}} · {{section.pieces.length}} 块</div>
                <div v-for="(p,k) in section.pieces" :key="p.id" class="slice">
                  <button class="open" :aria-label="g.strain+' · '+(section.gene||'待指定检测项')+' · 切片 '+(k+1)" @click="openReader(p)">
                    <GelPreview :piece="p" :image="images.get(p.source)" label="切片预览"/>
                    <span><b>{{section.gene?'切片 '+(k+1):'选择检测项'}}</b>
                      <small v-if="p.lanes.length">{{p.lanes.filter(l=>l.result).length}} 项判读 · {{p.lanes.length}} 道</small>
                      <small v-else>待设置泳道</small>
                      <em>{{board.archived?'查看判读':p.locked?'继续判读':'纠偏与判读'}} ›</em>
                    </span>
                  </button>
                  <button v-if="!board.archived" title="放回画布" class="return" @click="release(p)"><CornerUpLeft :size="14"/></button>
                  <button class="locate" @click="locate(p)"><ScanSearch :size="13"/>原胶 {{board.sources.findIndex(s=>s.id===p.source)+1}} · 定位切片</button>
                </div>
              </section>
            </section>
          </div>
        </aside>
      </main>

      <el-dialog v-model="locating" title="切片在原胶中的位置" width="min(940px,95vw)" top="6vh" append-to-body @opened="drawLocation">
        <template v-if="origin">
          <p class="muted">青色区域为切片在原胶上的取图范围。此处未应用明暗调整、反色或标注。</p>
          <canvas ref="locationCanvas" class="source-location" role="img" aria-label="原胶和切片取图范围"></canvas>
          <p class="muted path">{{origin.name}} · {{images.get(origin.id).width}} × {{images.get(origin.id).height}}</p>
          <small class="path">SHA-256 · {{origin.sha256}}</small>
        </template>
        <template #footer>
          <el-button v-if="origin" @click="download(origin.id,origin.name)">下载完整原胶</el-button>
          <el-button type="primary" @click="locating=false">返回</el-button>
        </template>
      </el-dialog>
      <el-dialog v-model="showOrder" title="上样顺序" width="min(590px, 94vw)" append-to-body>
        <p class="muted">按此顺序为各品系填入空白泳道。拖动行、点击箭头或输入序号可调整，已绑定的泳道不会随排序改变。</p>
        <ol class="order">
          <li v-for="(m,i) in ordered" :key="m.id" :draggable="!board.archived" @dragstart="dragIndex=i" @dragend="dragIndex=-1"
            @dragover.prevent @drop.prevent="reorder(dragIndex,i)">
            <GripVertical :size="16"/><GelField type="number" :aria-label="m.mouse_code+' 上样位次'" min="1" :max="ordered.length" :disabled="board.archived" :value="i+1" @change="reorder(i,Number($event.target.value)-1); $event.target.value=doc.order.indexOf(m.id)+1"/>
            <strong>{{m.mouse_code}}</strong><span>{{m.strain}} · {{m.cage||'未分笼'}}</span>
            <template v-if="!board.archived">
              <button :disabled="i===0" :aria-label="'上移 '+m.mouse_code" @click="reorder(i,i-1)"><ChevronUp :size="16"/></button>
              <button :disabled="i===ordered.length-1" :aria-label="'下移 '+m.mouse_code" @click="reorder(i,i+1)"><ChevronDown :size="16"/></button>
            </template>
          </li>
        </ol>
        <template #footer><el-button type="primary" @click="showOrder=false">完成</el-button></template>
      </el-dialog>

      <el-dialog v-model="adding" :title="'添加小鼠 · '+addStrain" width="min(520px,94vw)" append-to-body>
        <el-select v-model="additional" value-key="id" multiple filterable remote :remote-method="findMice"
          :loading="finding" placeholder="搜索鼠号，可多选" style="width:100%">
          <el-option v-for="m in choices" :key="m.id" :value="m" :label="m.mouse_code+' · '+(m.cage_code||'未分笼')" :disabled="doc.order.includes(m.id)||!!m.identity_pending"/>
        </el-select>
        <template #footer><el-button @click="adding=false">取消</el-button><el-button type="primary" :disabled="!additional.length||!!busy" @click="append">加入画板</el-button></template>
      </el-dialog>

      <el-dialog v-model="review" title="核对鉴定结果" width="min(760px,95vw)" append-to-body :close-on-click-modal="false" @closed="overwrite=false">
        <p class="summary">将 {{calls.length}} 项结果写入 {{new Set(calls.map(c=>c.mouse_id)).size}} 只小鼠的档案，按品系分别建立鉴定批次。</p>
        <p v-if="unfilled.length" class="warning">尚未放入胶片：{{unfilled.map(t=>t.strain+' · '+t.gene).join('、')}}。请添加胶片，或取消勾选本次不测的项目。</p>
        <p v-if="incomplete.length" class="warning">还有 {{incomplete.length}} 块已分配切片需要补齐条带参照、锁定泳道或填写判读结果，请先判读或放回画布。</p>
        <p class="muted">空白结果不覆盖历史值。{{loose.length}} 块待分配胶片不写入批次，全部 {{board.sources.length}} 张原图仍会合成来源总图。</p>
        <div class="review-table">
          <table><thead><tr><th>品系</th><th>基因</th><th>切片 / 道</th><th>鼠号</th><th>原值</th><th>本次</th></tr></thead>
            <tbody><tr v-for="c in calls" :key="c.key" :class="{different:c.changed}">
              <td>{{c.strain}}</td><td>{{c.gene}}</td><td>{{c.piece}} / {{c.lane}}</td><td>{{c.code}}</td><td>{{c.old||'—'}}</td><td><b>{{c.result}}</b></td>
            </tr></tbody>
          </table>
        </div>
        <el-checkbox v-if="conflicts" v-model="overwrite">已核对 {{conflicts}} 项变化，允许本次复检更新原值</el-checkbox>
        <template #footer>
          <el-button @click="review=false" :disabled="!!busy">返回编辑</el-button>
          <el-button type="primary" :loading="!!busy" :disabled="!calls.length||!!unfilled.length||!!incomplete.length||!!conflicts&&!overwrite" @click="archive">确认归档并更新小鼠列表</el-button>
        </template>
      </el-dialog>
      <GelReader v-if="active" :board-id="id" :piece="active" :image="images.get(active.source)" :samples="ordered.filter(m=>m.strain===active.strain)"
        :siblings="assigned.filter(p=>p.id!==active.id && p.strain===active.strain)" :readonly="board.archived"
        :targets="doc.targets.filter(t=>t.strain===active.strain).map(t=>t.gene)"
        @close="active=null" @apply="applyReader"/>
    </template>
  </section>
</template>

<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, shallowReactive, shallowRef, watch} from 'vue'
import {useRouter, useRoute, onBeforeRouteLeave} from 'vue-router'
import {ElMessage, ElMessageBox} from 'element-plus'
import {ArrowLeft, ArrowUpRight, BadgeCheck, CheckCheck, ChevronDown, ChevronUp, CloudCheck, CornerUpLeft, Download, GripVertical, ImagePlus, Images, ListOrdered, PanelsTopLeft, ScanSearch} from 'lucide-vue-next'
import {qiwulabApi as api} from '@/api'
import {useAuthStore} from '@/stores/auth'
import {apiErrorMessage} from '@/utils/apiError'
import {prepareImage, originalSlice, sourceSheet, locateSlice} from '@/utils/gelImage'
import {acceptsImagePaste, clipboardImages, pastedName} from '@/utils/gelClipboard'
import {copy, pixelKey, missingBands} from '@/utils/gelMath'
import {targetsOf,targetsForStrain,emptyTargets,targetError} from '@/utils/gelTargets'
import GelTargetPicker from '@/components/GelTargetPicker.vue'
import GelCanvas from '@/components/GelCanvas.vue'
import GelField from '@/components/GelField.vue'
import GelPreview from '@/components/GelPreview.vue'
import GelReader from '@/components/GelReader.vue'

const router=useRouter(), id=useRoute().params.id, auth=useAuthStore()
const board=shallowRef(null), doc=ref(null), images=shallowReactive(new Map()), options=ref([])
const files=ref(), canvas=ref(), busy=ref(''), failure=ref(''), sheetUrl=ref('')
const selected=ref(''), hover=ref(null), history=shallowRef([]), active=ref(null)
const review=ref(false), overwrite=ref(false), showOrder=ref(false), dragIndex=ref(-1)
const locating=ref(false), targetPiece=shallowRef(), locationCanvas=ref()
const origin=computed(()=>board.value?.sources.find(s=>s.id===targetPiece.value?.source))
function drawLocation(){
  if(locationCanvas.value&&origin.value)locateSlice(images.get(origin.value.id).preview,targetPiece.value,locationCanvas.value)
}
function locate(piece){
  targetPiece.value=piece
  locating.value=true
  nextTick(drawLocation)
}
const adding=ref(false), addStrain=ref(''), choices=ref([]), additional=ref([]), finding=ref(false)
const tones=['#2563eb','#0f9981','#7957d4','#c46718','#277a9b']
const saved=ref(''), saving=ref(false), saveError=ref('')
const serial=computed(()=>JSON.stringify(doc.value))
const dirty=computed(()=>!!board.value&&!board.value.archived&&saved.value!==serial.value)
const loose=computed(()=>doc.value.pieces.filter(p=>!p.strain))
const assigned=computed(()=>doc.value.pieces.filter(p=>p.strain))
const ordered=computed(()=>{
  const lookup=new Map(board.value.samples.map(m=>[m.id,m]))
  return doc.value.order.map(id=>lookup.get(id))
})
const groups=computed(()=>[...new Set([...ordered.value.map(m=>m.strain),...(board.value.archived?[]:options.value)])]
  .map(strain=>targetsForStrain(strain,ordered.value.filter(s=>s.strain===strain),
    assigned.value.filter(p=>p.strain===strain),doc.value.targets)))
const unfilled=computed(()=>emptyTargets(doc.value.targets,assigned.value))
const calls=computed(()=>assigned.value.flatMap((p,k)=>p.lanes.flatMap((lane,i)=>{
  if(!lane.result)return []
  const m=ordered.value.find(m=>m.id===lane.mouse_id)
  const old=m.results[p.gene]
  return [{key:p.id+'-'+i,mouse_id:m.id,strain:p.strain,code:m.mouse_code,gene:p.gene,old,result:lane.result,
    changed:!!old&&old!==lane.result,piece:assigned.value.slice(0,k+1).filter(v=>v.strain===p.strain&&v.gene===p.gene).length,lane:i+1}]
})))
const conflicts=computed(()=>calls.value.filter(c=>c.changed).length)
const incomplete=computed(()=>assigned.value.filter(p=>!p.locked||!p.lanes.some(l=>l.result)||
  missingBands(p.bands,p.lanes.map(l=>l.result)).length))
function message(e){return apiErrorMessage(e,e.message||'操作失败，请重试')}
function reset(data) {
  board.value=data
  doc.value=copy(data.document)
  doc.value.targets=targetsOf(doc.value)
  saved.value=serial.value
  saveError.value=''
  history.value=[]
  selected.value=''
}
async function load(){
  busy.value='正在载入画板'
  failure.value=''
  try {
    const [data,opts]=await Promise.all([api.gelBoard(id),api.options()])
    options.value=(auth.isAdmin?opts.strains:opts.my_strains)||[]
    for(const s of data.sources) images.set(s.id,await prepareImage(await api.boardAsset(id,s.id)))
    if(data.archived) sheetUrl.value=URL.createObjectURL(await api.boardAsset(id,'sheet'))
    reset(data)
  } catch(e){ failure.value=message(e) }
  finally{ busy.value='' }
}

let timer, pending, disposed=false
function normalizeTitle(){doc.value.title=doc.value.title.trim()||board.value.date+' 鼠尾鉴定'}
async function saveSnapshot(){
  const snapshot=serial.value
  const data=JSON.parse(snapshot)
  const oldKeys=new Map(JSON.parse(saved.value).pieces.filter(p=>p.strain).map(p=>[p.id,pixelKey(p)]))
  const form=new FormData()
  form.append('document',snapshot)
  for(const p of data.pieces){
    if(!p.strain||pixelKey(p)===oldKeys.get(p.id))continue
    const blob=await originalSlice(images.get(p.source),p)
    form.append('slices',blob,p.id+'.png')
  }
  const result=await api.saveGelBoard(id,board.value.version,form)
  board.value={...board.value,version:result.version}
  saved.value=snapshot
  saveError.value=''
}
async function flush(){
  clearTimeout(timer)
  if(pending)await pending
  while(dirty.value&&!disposed){
    if(pending){await pending;continue}
    saving.value=true
    pending=saveSnapshot().catch(e=>{saveError.value=message(e);throw e})
      .finally(()=>{pending=null;saving.value=false})
    await pending
  }
}
watch(serial,()=>{
  clearTimeout(timer)
  if(!dirty.value||disposed||!doc.value.title.trim())return
  timer=setTimeout(()=>flush().catch(()=>{}),750)
})
async function manualSave(){
  try{ normalizeTitle();await flush();ElMessage.success('草稿和切片已保存') }
  catch(e){ElMessage.error(message(e))}
}
function pick(){if(!busy.value)files.value.click()}
function pickFiles(e){const list=[...e.target.files];e.target.value='';upload(list)}
function onImagePaste(event) {
  if(event.defaultPrevented || disposed || !board.value || board.value.archived || failure.value ||
    active.value || showOrder.value || adding.value || review.value || locating.value ||
    !acceptsImagePaste(event.target) || !acceptsImagePaste(document.activeElement) ||
    document.querySelector('.el-overlay-message-box')?.getClientRects().length) return
  const {images: pasted, unsupported}=clipboardImages(event.clipboardData)
  if(!pasted.length && !unsupported)return
  event.preventDefault()
  if(unsupported)ElMessage.warning('已跳过不支持的图片，请粘贴 PNG、JPEG 或 WebP 格式的胶图')
  if(pasted.length)upload(pasted, true)
}

// A second paste can arrive while the first image is being stored. Each upload
// must use the version returned by its predecessor.
const uploadQueue=[]
let uploading=false
async function upload(list, pasted=false) {
  if(!board.value || board.value.archived || active.value || !list.length || disposed)return
  if(busy.value && !uploading)return ElMessage.info('画板正在处理其他操作，请稍后再试')
  if(canvas.value?.dragging)return ElMessage.info('请松开鼠标后再添加胶图')
  const capacity=Math.max(0,Math.min(20-board.value.sources.length,120-doc.value.pieces.length)-uploadQueue.length)
  if(list.length>capacity)ElMessage.warning('每个画板最多 20 张原图、120 块胶片，超出部分未添加')
  for(const file of list.slice(0,capacity))uploadQueue.push({file,pasted})
  if(uploading || !uploadQueue.length)return
  uploading=true
  try {
    busy.value='准备原图'
    normalizeTitle()
    await flush()
    const errors=[]
    let processed=0
    while(uploadQueue.length && !disposed){
      const {file,pasted: fromClipboard}=uploadQueue[0]
      const label=fromClipboard?pastedName(file,board.value.sources.length+1):file.name
      try {
        busy.value='添加胶图 '+(processed+1)+' / '+(processed+uploadQueue.length)
        const img=await prepareImage(file)
        const form=new FormData()
        form.append('file',file,label)
        const data=await api.addGelSource(id,board.value.version,form)
        if(disposed)return
        images.set(data.sources.at(-1).id,img)
        reset(data)
      } catch(e){ errors.push(label+' · '+message(e)) }
      uploadQueue.shift()
      processed++
    }
    await nextTick()
    canvas.value?.fit()
    if(errors.length)ElMessage.error({message:errors.join('，'),duration:6500})
  } catch(e){ElMessage.error(message(e))}
  finally{
    uploadQueue.length=0
    uploading=false
    busy.value=''
  }
}
function remember(){
  history.value=[...history.value.slice(-19),copy(doc.value.pieces)]
}
function undo(){
  if(!history.value.length)return
  doc.value.pieces=history.value.at(-1)
  history.value=history.value.slice(0,-1)
  selected.value=''
  nextTick(()=>canvas.value?.fit())
}
function split(key,parts){
  if(doc.value.pieces.length>=120)return ElMessage.warning('画板至多容纳120块切片')
  const i=doc.value.pieces.findIndex(p=>p.id===key&&!p.strain)
  if(i<0)return
  remember()
  const remainder=parts[0],cut=parts[1]
  // Keep successive cuts side by side rather than dropping them on the prior cut.
  const occupied=loose.value.filter(p=>p.id!==key)
  for(let n=0;n<occupied.length && occupied.some(p=>Math.abs(p.x-cut.x)<330&&Math.abs(p.y-cut.y)<210);n++)cut.y+=360
  doc.value.pieces.splice(i,1,remainder,cut)
  selected.value=cut.id
}
function movePiece(key,x,y){
  const p=loose.value.find(p=>p.id===key)
  if(!p)return
  remember()
  Object.assign(p,{x,y})
}
function addTargets(group,names){
  if(board.value.archived||!group.samples.length||busy.value)return
  const added=[...new Set(names.map(n=>n.trim()))].filter(name=>!group.checked.includes(name))
  const error=added.map(targetError).find(Boolean)
  if(error)return ElMessage.warning(error)
  if(group.checked.length+added.length>20)return ElMessage.warning('每个品系最多勾选 20 个检测项')
  if(doc.value.targets.length+added.length>120)return ElMessage.warning('本画板最多可分配 120 块切片')
  doc.value.targets.push(...added.map(gene=>({strain:group.strain,gene})))
}
function returnPiece(p){
  Object.assign(p,{strain:'',gene:'',lanes:[],locked:false,marks:[],crop:[0,0,1,1],rotation:0,steps:[],
    expanded:false,brightness:100,contrast:100,invert:false,reference:'',bands:[]})
}
async function removeTarget(group,gene){
  if(board.value.archived||busy.value)return
  const pieces=group.sections.find(s=>s.gene===gene)?.pieces||[]
  if(pieces.length){
    const count=pieces.reduce((n,p)=>n+p.lanes.filter(l=>l.result).length,0)
    try{
      await ElMessageBox.confirm(
        '将 '+pieces.length+' 块切片放回画布，保留原胶和切割范围。切片的纠偏、标注、鼠号绑定和 '+count+' 项未归档判读将清除。小鼠档案保持不变。',
        '取消检测 '+group.strain+' · '+gene,
        {type:'warning',confirmButtonText:'放回并取消检测',cancelButtonText:'保留检测',autofocus:false})
    }catch{return}
    history.value=[]
    pieces.forEach(returnPiece)
    selected.value=pieces[0].id
  }
  doc.value.targets=doc.value.targets.filter(t=>t.strain!==group.strain||t.gene!==gene)
  if(pieces.length)flush().catch(()=>{})
}
function assign(key,strain,gene){
  if(board.value.archived||busy.value||active.value)return
  const p=loose.value.find(p=>p.id===key)
  if(!p||!doc.value.targets.some(t=>t.strain===strain&&t.gene===gene))return
  if(assigned.value.filter(q=>q.strain===strain&&q.gene===gene).length>=20)
    return ElMessage.warning('每个检测项最多 20 块切片')
  history.value=[]
  Object.assign(p,{strain,gene})
  selected.value=''
  flush().catch(()=>{})
}
function openReader(p){
  if(!board.value.archived&&!doc.value.targets.some(t=>t.strain===p.strain))
    return ElMessage.info('请先勾选这个品系的检测项')
  active.value=p
}
function applyReader(p){
  const i=doc.value.pieces.findIndex(s=>s.id===p.id)
  if(i<0)return
  doc.value.pieces[i]=p
  active.value=null
  history.value=[]
  flush().catch(()=>{})
}
async function release(p){
  try {
    await ElMessageBox.confirm('放回画布将清除这块切片的样本、判读、纠偏和标注，保留切割轮廓与原图。','放回画布',{type:'warning',confirmButtonText:'放回',cancelButtonText:'取消'})
    returnPiece(p)
    selected.value=p.id
    history.value=[]
    await flush()
  }catch(e){if(e!=='close'&&e!=='cancel')ElMessage.error(message(e))}
}
function reorder(from,to) {
  if(board.value.archived||from===to||from<0||!Number.isInteger(to)||to<0||to>=doc.value.order.length)return
  const [mid]=doc.value.order.splice(from,1)
  doc.value.order.splice(to,0,mid)
}
let search=0
async function findMice(keyword){
  const token=++search
  finding.value=true
  try{
    const result=await api.mice({keyword,strain:addStrain.value,lifecycle:'alive',page_size:100})
    if(token===search) choices.value=result.items
  }catch(e){ElMessage.error(message(e))}
  finally{if(token===search)finding.value=false}
}
function openAdd(strain){
  addStrain.value=strain; additional.value=[];choices.value=[];adding.value=true;findMice('')
}
async function append(){
  if(busy.value)return
  try {
    busy.value='核对已选小鼠'
    await flush()
    reset(await api.appendGelSamples(id,board.value.version,additional.value.map(({id,strain,mouse_code})=>({id,strain,mouse_code}))))
    adding.value=false
  }catch(e){ElMessage.error(message(e))}
  finally{busy.value=''}
}
async function archive(){
  if(busy.value||unfilled.value.length||incomplete.value.length||!calls.value.length||(conflicts.value&&!overwrite.value))return
  try {
    busy.value='正在生成原图总览和归档批次'
    normalizeTitle()
    await flush()
    const sheet=await sourceSheet(board.value.sources,images)
    const form=new FormData()
    form.append('sheet',sheet,'来源总图.png')
    const result=await api.archiveGelBoard(id,board.value.version,form,overwrite.value)
    reset(result)
    sheetUrl.value=URL.createObjectURL(sheet)
    review.value=false
    ElMessage.success('归档完成，小鼠列表已更新')
  }catch(e){ElMessage.error(message(e))}
  finally{busy.value=''}
}
function toMice(strain){router.push({path:'/mice',query:{strain}})}
async function download(asset,name) {
  try{
    const url=URL.createObjectURL(await api.boardAsset(id,asset))
    const a=document.createElement('a')
    a.href=url;a.download=name;a.click()
    setTimeout(()=>URL.revokeObjectURL(url),1500)
  }catch(e){ElMessage.error(message(e))}
}
function beforeUnload(e){
  if(dirty.value||saving.value||busy.value||(active.value&&!board.value.archived)){e.preventDefault();e.returnValue=''}
}
onBeforeRouteLeave(async()=>{
  if(busy.value)return false
  if(active.value&&!board.value.archived){ElMessage.warning('请先保存或取消当前切片的编辑');return false}
  try{await flush();return true}
  catch{ElMessage.error('保存未完成，请先重试');return false}
})
onMounted(()=>{
  window.addEventListener('beforeunload',beforeUnload)
  window.addEventListener('paste',onImagePaste)
  load()
})
onBeforeUnmount(()=>{
  disposed=true
  clearTimeout(timer)
  window.removeEventListener('beforeunload',beforeUnload)
  window.removeEventListener('paste',onImagePaste)
  if(sheetUrl.value)URL.revokeObjectURL(sheetUrl.value)
  images.clear()
})
</script>

<style scoped>
.gel-root{position:fixed;inset:0;z-index:1700;background:#f4f7fb;color:#18273e;display:flex;flex-direction:column;font-size:14px;line-height:1.45;overflow:auto}
.gel-root *, .order *{box-sizing:border-box}
.review-table+label{white-space:normal}
:where(.gel-root,.order) button{display:inline-flex;align-items:center;justify-content:center;gap:6px;cursor:pointer;white-space:nowrap;font-size:13px;padding:8px 12px;color:#31435e;background:white;border:1px solid #d4deeb;border-radius:8px;line-height:1.4;font-weight:550}
:where(.gel-root,.order) button:hover{background:#eff6ff;color:#1d55ba}:where(.gel-root,.order) button:disabled{cursor:default;opacity:.6}
button.primary{background:#2563dc;color:white;border-color:#2563dc}button.primary:hover{background:#184eb4}
header,.actions,.title,.side-title>div,.strain-head,.sample-list,.film,.archived-title,.batches,.order li{display:flex;align-items:center;gap:9px}
header{padding:13px 20px;border-bottom:1px solid #dce4f0;background:white;gap:14px;justify-content:space-between;flex-wrap:wrap}
.back{padding:9px}.identity{flex:1;min-width:180px}
.title{font-size:17px;font-weight:700;letter-spacing:.02em}.title svg{color:#2563db}
.title small{font-size:11px;color:#2160c6;background:#edf4ff;padding:2px 7px;border-radius:5px}
.identity input{border:none;background:transparent;width:100%;font-size:12px;color:#677b95;padding:2px 0 0}
.actions{flex-wrap:wrap}.actions b{background:#eff4fc;border-radius:6px;padding:1px 6px;font-size:11px}.save,.plain{background:transparent;border:0;font-size:12px;color:#517368}.bad,.warning{color:#a74518}
.layout{flex:1;padding:16px 20px;display:grid;grid-template-columns:minmax(0,1fr) clamp(295px,25vw,388px);gap:16px;min-height:480px;overflow:hidden}
.left{display:grid;grid-template-rows:minmax(0,1fr) auto;gap:10px;min-height:0}
.layout:has(.lift){user-select:none;cursor:grabbing}
.film{background:#fff;border:1px solid #d9e2ef;padding:9px 13px;border-radius:11px;overflow-x:auto;font-size:12px}
.film>span{white-space:nowrap;display:flex;gap:5px;align-items:center;font-weight:600}
.film button{padding:6px 9px;font-size:12px;color:#526781;max-width:245px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:none}
.film button span{color:#2563eb}
aside,.archive{background:white;display:flex;flex-direction:column;min-height:0;border-radius:14px;border:1px solid #d9e2ef;overflow:hidden}
.side-title{border-bottom:1px solid #e8edf4;padding:17px 16px 14px}
.side-title strong{font-size:16px}.side-title>div{justify-content:space-between}.side-title span,.side-title p,.strain-head>span,.slice small{font-size:12px;color:#60748c}
.side-title p{margin:6px 0 0}
.group-scroll{overflow:auto;padding:13px;display:flex;flex-direction:column;gap:12px}
.strain{background:#fcfdff;padding:12px;border:1px solid #dae4ef;border-radius:11px;min-width:0;flex:none}
.strain-head:before{content:'';background:var(--tone);width:4px;height:16px;border-radius:4px}
.strain-head b{max-width:58%;overflow-wrap:anywhere}
.strain-head .plain{margin-left:auto;color:var(--tone);padding:2px 0}
.sample-list{gap:5px;margin-top:9px;flex-wrap:wrap}
.sample-list button{background:#edf2f8;border:0;color:#53667c;font-size:11px;padding:4px 7px;border-radius:5px;max-width:100%;overflow:hidden}
.no-targets{margin-top:12px;font-size:12px;color:#718198}
.gene-section{margin-top:12px}
.gene-section+.gene-section{padding-top:12px;border-top:1px solid #e1e9f3}
.target-label{font-weight:650;font-size:13px;color:#285499;overflow-wrap:anywhere}
.drop button{display:flex;justify-content:flex-start;gap:10px;text-align:left;white-space:normal;width:100%;min-height:64px;padding:9px 12px;
  color:#607490;border:1px dashed #adc3e1;background:#f4f8ff;font-size:12px;opacity:1;transition:background .1s ease,border-color .1s ease}
.drop button:disabled{opacity:1}
.drop-slot{display:grid;place-items:center;flex:none;width:30px;height:34px;border-radius:6px;color:#4877b3;background:#e6f0fd}
.drop-info{display:grid;gap:2px;min-width:0;overflow-wrap:anywhere}
.drop-info b{font-size:14px;color:#254266}
.slice-count{background:#e4efff;border-radius:5px;font-size:11px;padding:3px 6px;flex:none;margin-left:auto}
.drop.ready button:enabled{color:#1d57c6;border-color:#73a7f5;background:#edf5ff}
.drop.over button:enabled{color:#047561;background:#def9f1;border:1px solid #109a7d;box-shadow:0 0 0 3px #24b99c30}
.drop.over .drop-slot{width:32%;height:43px;background:#c0e7de}
.drop.over .drop-slot svg{visibility:hidden}.drop.over .drop-info b{color:#026758}
.drop.over .slice-count{display:none}
.slice{position:relative;margin-top:10px}
.locate{font-size:11px;color:#42628d;border:0;margin:4px 0 0 auto;padding:3px 6px;background:none}
.source-location{display:block;max-width:100%;max-height:54vh;margin:10px auto;background:#0d1728}
.open{display:flex;width:100%;text-align:left;justify-content:start;gap:11px;padding:8px;white-space:normal}
.open canvas{width:38%;height:68px;object-fit:contain;border-radius:5px;background:#101a29}
.open span{display:grid;gap:3px;min-width:0}.open b{overflow-wrap:anywhere;padding-right:19px}.open em{color:#2463ce;font-size:12px;font-style:normal}
.return{position:absolute;right:5px;top:5px;border:0;padding:4px;color:#71839b}
.failed{margin:auto;text-align:center}.archive{padding:20px;overflow:auto}.archive img{width:100%;margin:16px 0;object-fit:contain;min-height:180px;object-position:left top}
.archived-title{font-size:17px;font-weight:bold;color:#05815f}.archive p,.muted{font-size:13px;color:#62758b;line-height:1.7}.path{overflow-wrap:anywhere}
.batches{flex-wrap:wrap}
.order{max-height:52vh;overflow:auto;margin:12px 0;padding:0}.order li{padding:9px 4px;border-bottom:1px solid #e4ebf3;cursor:grab}
.order input{width:56px;border:1px solid #dbe4f2;border-radius:6px;padding:5px}.order span{flex:1;color:#64748b;font-size:12px}
.order strong{overflow-wrap:anywhere}.order button{padding:5px}
.review-table{max-height:42vh;overflow:auto;margin:12px 0}
.review-table table{border-collapse:collapse;width:100%;font-size:13px;text-align:left}.review-table th{position:sticky;top:0;background:#f1f5fa}
.review-table td,.review-table th{padding:8px;border-bottom:1px solid #e1e8f1;overflow-wrap:anywhere}.warning,.different{background:#fff7e8;color:#984900}
.warning{padding:8px 14px;font-size:13px}
@media(max-width:900px){header{padding:10px 12px;gap:9px}.actions{gap:4px}.actions button{padding:6px 8px;font-size:12px}.layout{padding:10px;gap:10px;grid-template-columns:minmax(0,1fr) 265px}.group-scroll{padding:8px}}
@media(max-width:720px){.layout{display:flex;flex-direction:column;overflow:visible}.left{min-height:470px;flex:none}aside{flex:none}.group-scroll{overflow:visible}.actions{width:100%}.actions .save{padding-left:0}.film{flex-wrap:nowrap}.order li{gap:4px}.order li span{font-size:10px}.identity input{max-width:75vw}.archive{max-height:470px}}
</style>
