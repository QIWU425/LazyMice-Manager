import {computed,ref,shallowRef,watch,onMounted,onBeforeUnmount,nextTick} from 'vue'
import {clamp} from '@/utils/gelMath'
import {fitGel} from '@/utils/gelGeometry'

export function useGelViewport({stage,frame,reader,tab,shape,extraHandles,busy}) {
  const zoom=ref(1),hand=ref(false),space=ref(false),pan=shallowRef(null)
  const stageSize=shallowRef([900,430]),frameWidth=ref(700)
  const canPan=computed(()=>hand.value||space.value||!!pan.value)
  const frameStyle=computed(()=>{
    const reserve=tab.value==='edit'?42:extraHandles.value?157:128
    const {width,height}=fitGel(shape.value,...stageSize.value,reserve,zoom.value)
    return {width:width+'px',height:height+'px'}
  })
  // Keep the controls on the visible part of a tall image, even at 800%.
  function pinLabels(){
    const el=stage.value,photo=frame.value
    if(!el||!photo||tab.value!=='lanes')return
    const r=photo.getBoundingClientRect(),top=el.getBoundingClientRect().top
    const bottom=top+el.clientHeight
    const offset=extraHandles.value?82:51
    photo.style.setProperty('--lane-top',Math.max(0,top+62-r.top)+'px')
    photo.style.setProperty('--lane-bottom',Math.max(0,r.bottom+offset-bottom)+'px')
  }
  // Use the cursor for wheel zoom and the visible center for toolbar zoom.
  function anchor(event){
    const el=stage.value,photo=frame.value
    if(!el||!photo)return null
    const box=el.getBoundingClientRect(),r=photo.getBoundingClientRect()
    const x=event?.clientX??box.left+el.clientWidth/2
    const y=event?.clientY??box.top+el.clientHeight/2
    return {u:clamp((x-r.left)/r.width),v:clamp((y-r.top)/r.height),
      x:event?x-box.left:null,y:event?y-box.top:null}
  }
  function recenter(at){
    const el=stage.value,photo=frame.value
    if(!el||!photo)return
    const box=el.getBoundingClientRect(),r=photo.getBoundingClientRect()
    el.scrollLeft+=r.left-box.left+r.width*(at?.u??.5)-(at?.x??el.clientWidth/2)
    el.scrollTop+=r.top-box.top+r.height*(at?.v??.5)-(at?.y??el.clientHeight/2)
    pinLabels()
  }
  function setZoom(factor,event){
    if(busy()||pan.value||!Number.isFinite(factor))return
    const next=clamp(Math.round(factor*100)/100,.25,8)
    if(zoom.value===next)return
    const at=anchor(event)
    zoom.value=next
    nextTick(()=>recenter(at))
  }
  function wheel(e){
    if(e.ctrlKey||e.metaKey||!e.deltaY)return
    e.preventDefault()
    setZoom(zoom.value*(e.deltaY<0?1.15:1/1.15),e)
  }
  function fit(){
    if(busy()||pan.value)return
    zoom.value=1
    hand.value=false
    nextTick(()=>recenter())
  }
  function panStart(e){
    if(busy()||pan.value||!(e.button===1||e.button===0&&canPan.value))return
    e.preventDefault()
    e.stopPropagation()
    reader.value.focus({preventScroll:true})
    const el=stage.value
    el.setPointerCapture(e.pointerId)
    pan.value={pointer:e.pointerId,x:e.clientX,y:e.clientY,left:el.scrollLeft,top:el.scrollTop}
  }
  function panMove(e){
    const p=pan.value
    if(!p||p.pointer!==e.pointerId)return
    stage.value.scrollLeft=p.left+p.x-e.clientX
    stage.value.scrollTop=p.top+p.y-e.clientY
  }
  function panEnd(e){
    const p=pan.value
    if(!p||e?.pointerId!=null&&p.pointer!==e.pointerId)return
    pan.value=null
    if(stage.value?.hasPointerCapture(p.pointer))stage.value.releasePointerCapture(p.pointer)
  }
  function panKeys(e){
    if(e.key==='Escape'&&(pan.value||canPan.value)){
      panEnd()
      hand.value=space.value=false
      e.preventDefault()
      return true
    }
    if(e.code==='Space'){
      e.preventDefault()
      space.value=true
      return true
    }
    return !!pan.value
  }
  function keyUp(e){if(e.code==='Space')space.value=false}
  function blur(){space.value=false;panEnd()}
  function showLane(lane){
    const el=stage.value
    if(!el||!frame.value||tab.value!=='lanes'||!lane||busy()||pan.value)return
    const r=frame.value.getBoundingClientRect()
    const x=r.left+r.width*lane.x-el.getBoundingClientRect().left
    const margin=Math.min(el.clientWidth/3,Math.max(28,r.width*lane.width/2+10))
    if(x<margin||x>el.clientWidth-margin)el.scrollLeft+=x-el.clientWidth/2
  }
  function measure(){
    if(!stage.value||!frame.value)return
    const {offsetWidth:w,offsetHeight:h}=stage.value
    if(w!==stageSize.value[0]||h!==stageSize.value[1])stageSize.value=[w,h]
    frameWidth.value=Math.max(1,frame.value.getBoundingClientRect().width)
    pinLabels()
  }
  watch(tab,()=>{
    const at=anchor()
    hand.value=false
    nextTick(()=>{
      measure()
      nextTick(()=>recenter(at))
    })
  })
  let observer
  onMounted(()=>{
    measure()
    observer=new ResizeObserver(measure)
    observer.observe(stage.value)
    observer.observe(frame.value)
    window.addEventListener('keyup',keyUp)
    window.addEventListener('blur',blur)
  })
  onBeforeUnmount(()=>{
    blur()
    observer?.disconnect()
    window.removeEventListener('keyup',keyUp)
    window.removeEventListener('blur',blur)
  })
  return {zoom,setZoom,fit,wheel,hand,canPan,pan,panStart,panMove,panEnd,panKeys,
    frameStyle,frameWidth,pinLabels,showLane}
}
