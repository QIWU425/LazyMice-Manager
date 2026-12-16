import test from 'node:test'
import assert from 'node:assert/strict'
import {cutPolygon, positions, snap, laneError, fillEmpty, setBinding, equalize, planPaste, validCall,
  missingBands, validateBands, readingKey, callKeys, translateLanes, transferMouse, pixelKey} from '../src/utils/gelMath.js'
import {geometry, fitGel, degrees, rasterSize, totalRotation, rotationAnchor, rotated} from '../src/utils/gelGeometry.js'
import {targetsForStrain,targetsOf,emptyTargets,targetError} from '../src/utils/gelTargets.js'

test('band sizes are explicit, unique and required for every manual call',()=>{
  const sizes=[{label:'WT',size:'500'},{label:'KO',size:'300'},{label:'HE',size:'500 ＋ 300 bp'}]
  const {bands}=validateBands(sizes,['WT','HE','ko'])
  assert.equal(bands[2].size,'500+300')
  assert.deepEqual(missingBands(bands,['','wt','Y/+','Y/-','Y/+']),['Y/+','Y/-'])
  assert.ok(validateBands(sizes,['Y/+']).error)
  assert.ok(validateBands([...sizes,{label:'wt',size:'100'}]).error)
  assert.ok(validateBands([]).error)
  for(const size of ['','12 34','0','1++2','3+','8b','-1','3.5'])assert.ok(validateBands([{label:'WT',size}]).error)
  const p={id:'A',strain:'s',gene:'g',bands}
  assert.equal(pixelKey(p),pixelKey({...p,bands:[]}))
})

test('only checked targets become drop areas, even when old results or custom names exist',()=>{
  const samples=[{genes:['A','B','C'],results:{A:'HE',D:'WT'}},{genes:['A','C','E']}]
  const targets=[{strain:'410',gene:'C'},{strain:'410',gene:'自定义'},{strain:'106',gene:'C'}]
  const pieces=[{strain:'410',gene:'C',id:'s1'},{strain:'410',gene:'C',id:'s2'}]
  const group=targetsForStrain('410',samples,pieces,targets)
  assert.deepEqual(group.choices,['A','B','C','E','D','自定义'])
  assert.deepEqual(group.checked,['C','自定义'])
  assert.deepEqual(group.sections,[{gene:'C',pieces},{gene:'自定义',pieces:[]}])
  assert.deepEqual(emptyTargets(targets,pieces),targets.slice(1))
  assert.deepEqual(targetsForStrain('410',samples,[],[]).sections,[])
  assert.ok(targetError('  ')&&targetError('a'.repeat(65))&&targetError('one\ntwo'))
  assert.equal(targetError('A 1 / B 2'),'')
})

test('old boards infer only allocated strain/gene pairs, while explicit empty choices stay empty',()=>{
  const pieces=[{strain:'106',gene:'A'},{strain:'410',gene:'A'},{strain:'106',gene:'A'},{strain:'410',gene:''},{strain:'',gene:''}]
  assert.deepEqual(targetsOf({pieces}),pieces.slice(0,2))
  assert.deepEqual(targetsOf({pieces,targets:[]}),[])
  assert.deepEqual(targetsForStrain('410',[],[pieces[3]],[]).sections,[{gene:'',pieces:[pieces[3]]}])
})

test('fit magnifies the whole crop without distortion and zoom does not affect source geometry',()=>{
  const original={width:3200,height:1600}
  const small={width:400,height:200}
  const fit=fitGel(original,1080,700,42),crop=fitGel(small,1080,700,42)
  assert.deepEqual(fit,{width:1000,height:500})
  assert.deepEqual(crop,fit)
  assert.equal(crop.width/(fit.width*small.width/original.width),8)
  assert.deepEqual(fitGel(small,1080,700,42,2.5),{width:2500,height:1250})
  assert.deepEqual(fitGel({width:200,height:800},900,728,128),{width:150,height:600})
  assert.deepEqual(rasterSize(original,'detail'),[3200,1600])
  const [w,h]=rasterSize({width:13500,height:8000},'detail')
  assert.ok(w<=4096&&w*h<=8000000)
  assert.deepEqual(original,{width:3200,height:1600})
})

test('cut tools accept only a rectangle and an explicitly closed, simple polygon',()=>{
  assert.equal(cutPolygon('edge',[[0,.3],[1,.4]]),null)
  assert.equal(cutPolygon('lasso',[[.2,.3],[1,.4],[.2,1]]),null)
  assert.equal(cutPolygon('polygon',[[.1,.2],[1,.4]]),null)
  assert.equal(cutPolygon('polygon',[[0,0],[1,1],[0,1],[1,.3]]),null)
  assert.equal(cutPolygon('polygon',[[0,0],[.2,0],[1,0]]),null)
  assert.equal(cutPolygon('polygon',[[0,0],[.2,.1],[.2,.1],[1,0]]),null)
  assert.equal(cutPolygon('polygon',[[0,0],[1.1,.2],[1,0]]),null)
  assert.deepEqual(snap([.007,.53],1000,600),[0,.53])
  assert.deepEqual(positions([.5,.5],[.3,.1,.4,.2]),[.5,.2])
  assert.deepEqual(cutPolygon('rect',[[.8,.9],[.2,.1]]),[[.2,.1],[.8,.1],[.8,.9],[.2,.9]])
  const path=[[.1,.1],[.7,.1],[.6,.5],[.13,.63]]
  assert.deepEqual(cutPolygon('polygon',path),path)
  const concave=[[0,0],[1,0],[1,1],[.3,.35],[0,1]]
  assert.deepEqual(cutPolygon('polygon',concave),concave)
})

test('plus/minus and keypad equivalents enter Y calls, modifiers and the retired Y key do not',()=>{
  const call=(key,code,extra)=>callKeys.find(k=>k.key===readingKey({key,code,...extra}))?.text
  for(const k of ['+','＋'])assert.equal(call(k),'Y/+')
  for(const k of ['-','－','−'])assert.equal(call(k),'Y/-')
  assert.equal(call('=','Equal',{shiftKey:true}),'Y/+')
  assert.equal(call('Add','NumpadAdd'),'Y/+')
  assert.equal(call('Subtract','NumpadSubtract'),'Y/-')
  assert.equal(call('y'),undefined)
  assert.equal(call('w'),'WT')
  for(const flag of ['isComposing','ctrlKey','metaKey','altKey','repeat']){
    assert.equal(call('+','Equal',{[flag]:true}),undefined)
  }
})

test('numeric and middle handle shifts preserve geometry and do not accumulate pointer deltas',()=>{
  const start=[{x:.13,width:.16},{x:.4,width:.22},{x:.72,width:.09}],actual=structuredClone(start)
  const all=[0,1,2]
  for(const dx of [.05,.07,.081,-1,1]){
    translateLanes(actual,start,all,dx)
    assert.equal(laneError(actual),'')
    for(let i=0;i<3;i++){
      assert.equal(actual[i].width,start[i].width)
      assert.ok(Math.abs((actual[i].x-actual[0].x)-(start[i].x-start[0].x))<1e-12)
    }
  }
  translateLanes(actual,start,all,0)
  assert.deepEqual(actual,start)
  translateLanes(actual,start,[1],.04)
  assert.equal(actual[1].x,start[1].x+.04)
  assert.deepEqual([actual[0],actual[2]],[start[0],start[2]])
})

test('mouse drag changes ID only, never moves a lane or assigns a control',()=>{
  const a={mouse_id:2,result:'Y/+',role:'mouse',x:.3},b={mouse_id:3,result:'Y/-',role:'mouse',x:.6}
  for(const role of ['Marker','PC','NC','empty'])assert.equal(transferMouse(a,{role}),false)
  assert.equal(transferMouse(a,a),false)
  assert.equal(transferMouse(a,b),true)
  assert.deepEqual([a.mouse_id,a.result,a.x,b.mouse_id,b.result,b.x],[3,'Y/+',.3,2,'Y/-',.6])
  const empty={mouse_id:null,result:'',role:'mouse'}
  assert.equal(transferMouse(b,empty),true)
  assert.equal(b.result,'')
  assert.equal(empty.mouse_id,2)
})

const image={width:1600,height:800}
const gel=()=>({rotation:0,expanded:false,steps:[],box:[0,0,1,1],crop:[0,0,1,1],
  marks:[{color:'#34d399',width:2,points:[[.25,.25],[.75,.25]]}]})

test('quarter turns keep all four edges, rotate marks and return exactly to the starting pose',()=>{
  const p=gel(),anchor=rotationAnchor(image,p)
  const right={...p,...rotated(anchor,90)}
  assert.deepEqual(rasterSize(geometry(image,right)),[800,1600])
  assert.deepEqual(right.marks[0].points,[[.75,.25],[.75,.75]])
  const reset={...right,...rotated(anchor,360)}
  assert.deepEqual(reset,p)
  assert.equal(degrees(-270),90)
  assert.equal(degrees(270),-90)
  assert.equal(pixelKey(p),pixelKey(reset))
  assert.notEqual(pixelKey(right),pixelKey(reset))
  const fine={...p,...rotated(anchor,5)}
  const {width,height}=geometry(image,fine)
  assert.ok(width>1600&&height>800)
  assert.ok(rasterSize({width:12500,height:12500}).reduce((a,b)=>a*b)<=32000000)
})

test('rotating after crop keeps cropped-out pixels excluded and beta 1 uses the old frame',()=>{
  const p={...gel(),rotation:5,crop:[.25,.05,.5,.7]}
  assert.deepEqual(rasterSize(geometry(image,p)),[800,560])
  const result={...p,...rotated(rotationAnchor(image,p),95)}
  assert.equal(result.steps.length,1)
  assert.equal(totalRotation(result),95)
  assert.deepEqual(rasterSize(geometry(image,result)),[560,800])
  assert.deepEqual(result.steps[0].crop,p.crop)
  const changed=structuredClone(result)
  changed.steps[0].rotation=0
  assert.notEqual(pixelKey(changed),pixelKey(result))
})
test('custom order fills only blank sample lanes and never copies a prior call',()=>{
  const lanes=[{role:'Marker'},{role:'mouse',mouse_id:2,result:'WT'},{role:'mouse'},{role:'PC'},{role:'mouse'}]
  equalize(lanes)
  const coords=lanes.map(l=>l.x)
  assert.equal(laneError(lanes),'')
  assert.deepEqual(fillEmpty(lanes,[4,1,2,3],[{mouse_id:1}]),{count:2,left:0})
  assert.deepEqual(lanes.map(l=>l.mouse_id),[undefined,2,4,undefined,3])
  assert.deepEqual(coords,lanes.map(l=>l.x))
  assert.equal(lanes[1].result,'WT')
  setBinding(lanes[1],'mouse',5)
  assert.equal(lanes[1].result,'')
  setBinding(lanes[1],'PC')
  assert.equal(lanes[1].mouse_id,null)
  lanes[2].x=lanes[1].x
  assert.match(laneError(lanes),/重叠/)
})

test('Excel results align in either direction with internal blanks and controls',()=>{
  const lanes=[{role:'Marker'},{role:'mouse',mouse_id:5},{role:'NC'},{role:'mouse'},
    {role:'mouse',mouse_id:3,result:'HO'},{role:'mouse',mouse_id:1,result:'HE'}]
  const paste=planPaste('WT\t\tY/+\r\n',lanes,0)
  assert.deepEqual(paste,planPaste('WT\r\n\r\nY/+\r\n',lanes,1))
  assert.deepEqual(paste.rows.map(r=>[r.i,r.id,r.value]),[[1,5,'WT'],[4,3,''],[5,1,'Y/+']])
  assert.equal(paste.changes,1)
  assert.equal(paste.count,2)
  assert.equal(paste.error,'')
  assert.equal(lanes[5].result,'HE')
  assert.equal(planPaste('WT\nKO',lanes,3).rows[0].id,3)
  assert.match(planPaste('WT\nKO',lanes,5).error,/只剩/)
  assert.match(planPaste('WT\tKO\nHO\tWT',lanes,1).error,/一行或一列/)
  assert.match(planPaste('WT\n待测',lanes,1).error,/第 2 格/)
  assert.equal(validCall('Y/+'),true)
  assert.equal(validCall('PC'),false)
})
