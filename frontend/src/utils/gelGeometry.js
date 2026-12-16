import {clamp,copy,fullBox,round} from './gelMath.js'

export function degrees(angle) {
  const n=Number(angle.toFixed(1))%360
  const value=n>180?n-360:n< -180?n+360:n
  return Number(value.toFixed(1))||0
}
export const totalRotation=p=>degrees((p.steps||[]).reduce((sum,step)=>sum+step.rotation,p.rotation))

// Calculate the same transform for preview, original-resolution export and
// locating a slice in the source. Each crop clips only its own image plane.
function frame(width,height,{rotation,crop,expanded}) {
  const radians=rotation*Math.PI/180
  const c=Math.cos(radians),s=Math.sin(radians)
  const w=expanded?Math.abs(width*c)+Math.abs(height*s):width
  const h=expanded?Math.abs(width*s)+Math.abs(height*c):height
  return {width:w*crop[2],height:h*crop[3],beforeW:width,beforeH:height,
    cx:(.5-crop[0])*w,cy:(.5-crop[1])*h,radians,c,s}
}
export function geometry(image,p) {
  let width=image.width*p.box[2],height=image.height*p.box[3]
  const frames=[]
  for(const step of [...(p.steps||[]),p]){
    const next=frame(width,height,step)
    frames.push(next)
    width=next.width
    height=next.height
  }
  return {width,height,frames}
}
// Fit the complete selection, even for a small crop. Zoom is a display-only
// multiplier so neither changing tabs nor panning rewrites image coordinates.
export function fitGel({width,height},stageWidth,stageHeight,bottomAndTop,zoom=1) {
  const scale=Math.min(Math.max(1,stageWidth-80)/width,Math.max(1,stageHeight-bottomAndTop)/height)*zoom
  return {width:width*scale,height:height*scale}
}
export function rasterSize({width,height},preview=false) {
  const detail=preview==='detail'
  const edge=detail?4096:preview?2048:16384
  const budget=detail?8000000:preview?3200000:32000000
  const scale=Math.min(1,edge/Math.max(width,height),Math.sqrt(budget/(width*height)))
  const pixel=n=>Math.max(1,scale<1?Math.floor(n*scale):Math.round(n))
  return [pixel(width),pixel(height)]
}

function toBase(f,[x,y]) {
  const dx=x*f.width-f.cx,dy=y*f.height-f.cy
  return [(f.c*dx+f.s*dy)/f.beforeW+.5,(-f.s*dx+f.c*dy)/f.beforeH+.5]
}
function toFrame(f,[x,y]) {
  const dx=(x-.5)*f.beforeW,dy=(y-.5)*f.beforeH
  return [round(clamp((f.c*dx-f.s*dy+f.cx)/f.width)),round(clamp((f.s*dx+f.c*dy+f.cy)/f.height))]
}

// Start each drag from a stable coordinate system. Rotating a cropped image
// must neither resurrect the excluded pixels nor repeatedly resample the gel.
export function rotationAnchor(image,p) {
  const {width,height,frames}=geometry(image,p)
  const prior=frames.at(-1)
  const steps=copy(p.steps||[])
  const marks=copy(p.marks)
  const nextMarks=marks.map(m=>({...m,points:m.points.map(q=>toBase(prior,q))}))
  const useCurrent=(!p.expanded&&p.rotation!==0)||p.crop.some((v,i)=>v!==fullBox()[i])||
    nextMarks.some(m=>m.points.some(pt=>pt.some(x=>x< -1e-6||x>1.000001)))
  const original={steps,marks,crop:[...p.crop],rotation:p.rotation,expanded:!!p.expanded}
  const degreesNow=totalRotation(p)
  if(useCurrent){
    return {original,degreesNow,steps:[...steps,{rotation:p.rotation,crop:[...p.crop],expanded:!!p.expanded}],
      marks,width,height,base:degreesNow}
  }
  return {original,degreesNow,steps,marks:nextMarks,width:prior.beforeW,height:prior.beforeH,base:degreesNow-p.rotation}
}
export function rotated(anchor,angle) {
  const current=degrees(angle)
  if(current===anchor.degreesNow)return copy(anchor.original)
  const next={rotation:degrees(current-anchor.base),crop:fullBox(),expanded:true,steps:anchor.steps}
  const f=frame(anchor.width,anchor.height,next)
  next.marks=anchor.marks.map(m=>({...m,points:m.points.map(pt=>toFrame(f,pt))}))
  return next
}
