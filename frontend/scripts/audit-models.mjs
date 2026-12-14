// audit-models — systematic 151-species GLB audit (Stephen directive
// 2026-12-14: "develop and incorporate all these fixes for each and
// every model and animation").
//
// Inspects each registry model's GLB JSON chunk (skeleton, node
// transforms, mesh bounds, blendshape names, clips) at audit time.
// Models stay URL-only: binaries are fetched transiently, parsed for
// metadata, and discarded — nothing model-derived beyond measured
// numbers/names is written. Outputs:
//   src/organism3d/assets/model-audit.json  (generated data registry)
//   ../docs/MODEL_AUDIT.md                  (coverage report)
//
// Runtime consumes the JSON via model-audit.ts; hand-verified tables
// (orientation / face corrections) still win over generated entries.
//
// Usage: node scripts/audit-models.mjs [--offline-cache dir]
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const registryPath = join(here, '../../backend/data/model_registry.json')
const outJson = join(here, '../src/organism3d/assets/model-audit.json')
const outDoc = join(here, '../../docs/MODEL_AUDIT.md')
const registry = JSON.parse(readFileSync(registryPath, 'utf8')).species

// ---------------------------------------------------------------- math
const ident = () => [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1] // column-major
function mul(a, b) {
  const o = new Array(16).fill(0)
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++)
    for (let k = 0; k < 4; k++) o[c*4+r] += a[k*4+r] * b[c*4+k]
  return o
}
function trs(t = [0,0,0], q = [0,0,0,1], s = [1,1,1]) {
  const [x,y,z,w] = q
  const x2=x+x,y2=y+y,z2=z+z, xx=x*x2,xy=x*y2,xz=x*z2, yy=y*y2,yz=y*z2,zz=z*z2, wx=w*x2,wy=w*y2,wz=w*z2
  return [
    (1-(yy+zz))*s[0], (xy+wz)*s[0], (xz-wy)*s[0], 0,
    (xy-wz)*s[1], (1-(xx+zz))*s[1], (yz+wx)*s[1], 0,
    (xz+wy)*s[2], (yz-wx)*s[2], (1-(xx+yy))*s[2], 0,
    t[0], t[1], t[2], 1,
  ]
}
const applyM = (m, p) => [
  m[0]*p[0]+m[4]*p[1]+m[8]*p[2]+m[12],
  m[1]*p[0]+m[5]*p[1]+m[9]*p[2]+m[13],
  m[2]*p[0]+m[6]*p[1]+m[10]*p[2]+m[14],
]
const sub=(a,b)=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]]
const len=a=>Math.hypot(a[0],a[1],a[2])
const avg=ps=>ps.length?ps.reduce((s,p)=>[s[0]+p[0],s[1]+p[1],s[2]+p[2]],[0,0,0]).map(v=>v/ps.length):null
const clamp=(v,a,b)=>Math.min(b,Math.max(a,v))
const r3=v=>Math.round(v*1000)/1000
const r3v=v=>v?v.map(r3):null

// ------------------------------------------------- orientation (mirror
// of src/organism3d/assets/model-orientation.ts — keep in sync)
function snapAxis(v, dominance=1.45){
  const abs=[Math.abs(v[0]),Math.abs(v[1]),Math.abs(v[2])]
  const order=[0,1,2].sort((a,b)=>abs[b]-abs[a])
  const [top,second]=order
  if(abs[top]<1e-6) return null
  if(abs[second]>0 && abs[top]/abs[second]<dominance) return null
  const out=[0,0,0]; out[top]=Math.sign(v[top]); return out
}
const UPRIGHT=new Set(['bipedal','avian','plant','floating','amorphous'])
function orientationFromLandmarks(family,lm){
  const IDENTITY={nativeUp:[0,1,0],nativeForward:[0,0,1],source:'identity'}
  const top=lm.head??lm.ears
  if(!top||!lm.hips) return {...IDENTITY,ambiguous:true,reason:'missing head/hips landmarks'}
  let upVec,forwardVec
  if(UPRIGHT.has(family)){
    upVec=sub(top,lm.feet??lm.hips)
    if(lm.toes&&lm.feet) forwardVec=sub(lm.toes,lm.feet)
    else if(lm.tail&&lm.head) forwardVec=sub(lm.head,lm.tail)
    else forwardVec=[0,0,0]
  }else{
    forwardVec=lm.head?sub(lm.head,lm.hips):[0,0,1]
    upVec=lm.feet?sub(lm.hips,lm.feet):[0,1,0]
    if(snapAxis(forwardVec,1.3)?.[1]===1&&snapAxis(upVec)?.[1]===-1)
      return {...IDENTITY,ambiguous:true,reason:'segment-chain posture'}
    if(Math.abs(forwardVec[1])>Math.abs(forwardVec[2])&&Math.abs(forwardVec[1])>Math.abs(forwardVec[0])){
      forwardVec=[forwardVec[0],0,forwardVec[2]]
      if(len(forwardVec)<1e-6) forwardVec=[0,0,1]
    }
  }
  const up=snapAxis(upVec)
  if(!up) return {...IDENTITY,ambiguous:true,reason:'up axis not dominant'}
  const forwardAxis=snapAxis(forwardVec,1.3)
  if(up[1]===-1&&forwardAxis?.[1]===1) return {...IDENTITY,ambiguous:true,reason:'posture not orientation'}
  const dot=forwardVec[0]*up[0]+forwardVec[1]*up[1]+forwardVec[2]*up[2]
  const flat=[forwardVec[0]-dot*up[0],forwardVec[1]-dot*up[1],forwardVec[2]-dot*up[2]]
  let forward=len(flat)>=0.18*len(upVec)?snapAxis(flat,1.3):null
  if(!forward){
    if(up[1]===1) return IDENTITY
    forward=Math.abs(up[2])===1?[0,-up[2],0]:[0,0,1]
  }
  if(up[1]===1&&forward[2]===1) return IDENTITY
  return {nativeUp:up,nativeForward:forward,source:'skeleton-heuristic',
    reason:`landmarks up [${up}] forward [${forward}]`}
}
// Rotate a native point into corrected Y-up/+Z-forward space.
function correctedPoint(p,up,fwd){
  const right=[up[1]*fwd[2]-up[2]*fwd[1],up[2]*fwd[0]-up[0]*fwd[2],up[0]*fwd[1]-up[1]*fwd[0]]
  return [right[0]*p[0]+right[1]*p[1]+right[2]*p[2],
          up[0]*p[0]+up[1]*p[1]+up[2]*p[2],
          fwd[0]*p[0]+fwd[1]*p[1]+fwd[2]*p[2]]
}

// ------------------------------------------------ component mapping
// (mirror of upaas/rigMap.ts PATTERNS)
const PATTERNS=[
  ['jaw',/jaw|mandible|chin|beak_?lower|lower_?beak/i],
  ['eyes',/eye(?!lid)|eyeball|pupil|iris/i],
  ['ears',/ear(?!th)|pinna/i],
  ['antenna',/antenna|feeler|horn(?!s$)/i],
  ['whisker',/whisker|barbel|moustache|mustache/i],
  ['wing',/wing|pinion|feather|alula|patagium|primary_?feather/i],
  ['fin',/fin|flipper|dorsal|pectoral|caudal/i],
  ['tail',/tail|caudal_?spine/i],
  ['head',/head|skull|cranium|beak(?!_?lower)/i],
  ['neck',/neck|cervical/i],
  ['hand',/hand|wrist|finger|claw_?hand|paw_?front/i],
  ['foot',/foot|ankle|toe|talon|hoof/i],
  ['arm',/arm|shoulder|elbow|forearm|upper_?arm|humerus|upper_?limb/i],
  ['leg',/leg|thigh|knee|shin|calf|femur|tibia|fibula|hip_?leg|hind|foreleg|rear_?leg/i],
  ['spine',/spine|vertebra|back|chest|ribcage|thorax/i],
  ['torso',/torso|pelvis|hips?|waist|root|body|abdomen|belly|shell|bulb/i],
  ['appendage',/tentacle|vine|tendril|stalk|stem|leaf|petal|arm_?extra/i],
]
const SIDE_PREFIX=/(?:^|[\s_\d])([LR])(?=[A-Z])/
function sideOf(name){
  const p=SIDE_PREFIX.exec(name); if(p) return p[1]==='L'?-1:1
  if(/(^|[^a-z])(l|left)([^a-z]|$)|_l$|\.l$|[a-z]L$|left/i.test(name)) return -1
  if(/(^|[^a-z])(r|right)([^a-z]|$)|_r$|\.r$|[a-z]R$|right/i.test(name)) return 1
  return 0
}
const MULTI_HEAD=new Set(['dugtrio','doduo','dodrio','exeggcute','magneton','weezing'])
const EXPECTED={
  bipedal:['head','arm','leg'], quadrupedal:['head','leg'],
  avian:['head','wing','leg'], serpentine:['head','spine'],
  aquatic:['head','tail'], insectoid:['head','leg'],
  plant:['appendage'], floating:['torso'],
  multilimbed:['head','leg'], 'multi-limbed':['head','leg'], amorphous:['torso'],
}

// ------------------------------------------------------------- fetch
async function fetchGlbJson(url){
  let lastErr
  for(let attempt=0;attempt<3;attempt++){
    try{
      const res=await fetch(url,{signal:AbortSignal.timeout(30000)})
      if(!res.ok) throw new Error(`HTTP ${res.status}`)
      const buf=Buffer.from(await res.arrayBuffer())
      if(buf.toString('ascii',0,4)!=='glTF') throw new Error('not GLB')
      const jsonLen=buf.readUInt32LE(12)
      return JSON.parse(buf.toString('utf8',20,20+jsonLen))
    }catch(e){ lastErr=e; await new Promise(r=>setTimeout(r,600*(attempt+1))) }
  }
  throw lastErr
}

function auditSpecies(entry, gltf){
  const family=entry.locomotion.family.replace('multilimbed','multi-limbed')
  const nodes=gltf.nodes??[]
  const world=new Array(nodes.length).fill(null)
  const depth=new Array(nodes.length).fill(0)
  const visit=(i,m,d)=>{
    const n=nodes[i]
    const local=n.matrix?[...n.matrix]:trs(n.translation,n.rotation,n.scale)
    world[i]=mul(m,local); depth[i]=d
    for(const c of n.children??[]) visit(c,world[i],d+1)
  }
  const roots=gltf.scenes?.[gltf.scene??0]?.nodes??[]
  for(const r of roots) visit(r,ident(),0)
  // Orphan nodes (some exporters): identity parent.
  nodes.forEach((_,i)=>{ if(!world[i]) visit(i,ident(),0) })

  const jointSet=new Set((gltf.skins??[]).flatMap(s=>s.joints??[]))
  const bones=[...jointSet].map(i=>({
    name:nodes[i]?.name??'', pos:applyM(world[i],[0,0,0]), depth:depth[i],
  })).filter(b=>!/camera|stereo|aim|target|ik_|pole/i.test(b.name))

  const byComp={}
  for(const b of bones){
    const hit=PATTERNS.find(([,re])=>re.test(b.name))
    if(hit) (byComp[hit[0]]??=[]).push({...b,side:sideOf(b.name)})
  }
  const mapped=Object.values(byComp).reduce((s,l)=>s+l.length,0)

  // Landmarks (mirror model-orientation.ts)
  const pick=(re)=>bones.filter(b=>re.test(b.name)).map(b=>b.pos)
  const tailBones=bones.filter(b=>/tail/i.test(b.name)).sort((a,b)=>a.depth-b.depth)
  let feet=pick(/foot|talon|hoof/i)
  if(!feet.length) feet=pick(/leg|thigh|shin|calf/i)
  const lm={
    head:avg(pick(/head|skull|cranium/i).filter((_,i)=>!/ear/i.test(bones.filter(b=>/head|skull|cranium/i.test(b.name))[i]?.name??''))),
    ears:avg(pick(/ear(?!th)|pinna/i)),
    hips:avg(pick(/hips?|waist|pelvis/i)),
    feet:avg(feet), toes:avg(pick(/toe/i)),
    tail:tailBones.length?tailBones[0].pos:null,
  }
  // head landmark must exclude ear bones (HEAD_RE would not match ear
  // names anyway, but keep the runtime bucket order: ears first).
  const headBones=bones.filter(b=>/head|skull|cranium/i.test(b.name)&&!/ear(?!th)/i.test(b.name))
  lm.head=avg(headBones.map(b=>b.pos))
  const orient=orientationFromLandmarks(family,lm)
  const corr=p=>p?correctedPoint(p,orient.nativeUp,orient.nativeForward):null

  // Mesh bounds (accessor min/max through node transform; skinned
  // bind-pose approximation, labelled as such in the report).
  let mn=[1e9,1e9,1e9],mx=[-1e9,-1e9,-1e9],meshCount=0
  const blendshapes=[]
  nodes.forEach((n,i)=>{
    if(n.mesh===undefined) return
    const mesh=gltf.meshes?.[n.mesh]; if(!mesh) return
    meshCount++
    for(const name of mesh.extras?.targetNames??[]) blendshapes.push(name)
    for(const prim of mesh.primitives??[]){
      const acc=gltf.accessors?.[prim.attributes?.POSITION]
      if(!acc?.min||!acc?.max) continue
      for(const x of [acc.min[0],acc.max[0]])for(const y of [acc.min[1],acc.max[1]])for(const z of [acc.min[2],acc.max[2]]){
        const p=corr(applyM(world[i],[x,y,z]))
        for(let k=0;k<3;k++){mn[k]=Math.min(mn[k],p[k]);mx[k]=Math.max(mx[k],p[k])}
      }
    }
  })
  const hasBounds=mn[0]<1e8
  // Skinned accessor bounds live in bind space under scaled nodes, so
  // node-transformed mesh bounds are unreliable (bulbasaur 85 units
  // vs registry 0.78). Dims come from the registry bbox permuted by
  // the orientation correction; ratios use bone-space spans.
  const regDims=entry.bbox_dims_model_units
  const axisOf=v=>v.findIndex(x=>x!==0)
  const rightAxis=[orient.nativeUp[1]*orient.nativeForward[2]-orient.nativeUp[2]*orient.nativeForward[1],
    orient.nativeUp[2]*orient.nativeForward[0]-orient.nativeUp[0]*orient.nativeForward[2],
    orient.nativeUp[0]*orient.nativeForward[1]-orient.nativeUp[1]*orient.nativeForward[0]]
  const dims=[regDims[axisOf(rightAxis)],regDims[axisOf(orient.nativeUp)],regDims[axisOf(orient.nativeForward)]]
  const boneYs=bones.map(b=>corr(b.pos)[1])
  const boneSpanY=boneYs.length?Math.max(...boneYs)-Math.min(...boneYs):0
  const bodyH=Math.max(0.001,boneSpanY||dims[1])

  // Head / face metrics in corrected space.
  const headPos=corr(lm.head)
  const appendageBones=bones.filter(b=>/ear(?!th)|pinna|antenna|feeler|horn|crest|frill|mane|spike/i.test(b.name))
  const appendageTop=appendageBones.length
    ?Math.max(...appendageBones.map(b=>corr(b.pos)[1])):null
  const appendageExcess=(headPos&&appendageTop!==null)
    ?(appendageTop-headPos[1])/bodyH:null
  const headNames=headBones.map(b=>b.name)
  const multiHead=entry.name!=='kangaskhan'&&(MULTI_HEAD.has(entry.name)||headNames.length>=3
    ||headNames.some(n=>/head[abc](\b|_|$)/i.test(n))
    ||headNames.filter(n=>sideOf(n)!==0).length>=2)
  let faceMode='overlay',faceCorrection=null,faceReason=''
  if(multiHead){faceMode='suppress';faceReason='multi-head rig/species'}
  else if(!headPos){faceMode='overlay-fallback';faceReason='no head bone; family fallback anchor'}
  if(appendageExcess!==null&&appendageExcess>0.08&&faceMode==='overlay'){
    faceCorrection={
      planeScale:r3(clamp(1-appendageExcess*0.15,0.86,1)),
      eyeLineShift:r3(-clamp(appendageExcess*0.25,0,0.18)),
    }
    faceReason=`appendages rise ${r3(appendageExcess)} body-heights above head bone`
  }

  // Wing source.
  const sidedArm=(byComp.arm??[]).filter(b=>b.side!==0)
  let wingSource='none'
  if((byComp.wing??[]).length) wingSource='named'
  else if((family==='avian'||entry.locomotion.secondary_family==='avian')&&sidedArm.length>=2)
    wingSource='avian-arm-chain'
  else if(family==='avian') wingSource='structural-fallback'

  // Grounding: feet vs corrected bbox floor.
  const feetPos=corr(lm.feet)
  const lowestBoneY=boneYs.length?Math.min(...boneYs):null
  const feetAboveFloor=(feetPos&&lowestBoneY!==null)?(feetPos[1]-lowestBoneY)/bodyH:null

  const expected=EXPECTED[family]??['head']
  const movementCovered=expected.filter(c=>c==='wing'
    ? wingSource!=='none' : (byComp[c]??[]).length>0)
  const uncertain=[]
  if(orient.ambiguous) uncertain.push(`orientation: ${orient.reason}`)
  if(orient.source==='skeleton-heuristic') uncertain.push('orientation correction applied by heuristic — visual check')
  if(!headPos) uncertain.push('no head bone')
  if(!lm.hips) uncertain.push('no hips bone')
  if(wingSource==='structural-fallback') uncertain.push('avian wings structural only')
  if(feetAboveFloor!==null&&feetAboveFloor>0.18&&UPRIGHT.has(family))
    uncertain.push(`feet ${r3(feetAboveFloor)} bone-spans above lowest bone (tail/appendage below feet may lift grounding)` )
  if(dims[1]>0&&(dims[0]/dims[1]>3.2||dims[2]/dims[1]>3.2))
    uncertain.push('extreme bbox aspect — scale check')
  if(bones.length===0) uncertain.push('static model — whole-body movement only')

  // Head anchor estimate for no-head-bone species: topmost
  // non-appendage bone, as fractions of bone span (runtime fallback
  // anchor instead of a fixed 0.72 display-height guess).
  let headAnchor=null
  if(!headPos&&bones.length&&boneSpanY>0){
    const cand=bones.filter(b=>!/ear(?!th)|antenna|feeler|horn|crest|tail|wing|fin/i.test(b.name))
      .map(b=>corr(b.pos)).sort((a,b)=>b[1]-a[1])[0]
    if(cand) headAnchor={heightFrac:r3(clamp((cand[1]-Math.min(...boneYs))/boneSpanY,0.3,1)),
      forwardFrac:r3(clamp(cand[2]/bodyH,-0.6,0.6))}
  }
  return {
    dex:entry.species_id, family, headAnchor,
    secondaryFamily:entry.locomotion.secondary_family??null,
    animationStatus:entry.animation_status,
    clips:(entry.animation_clips??[]).length,
    joints:bones.length, mappedBones:mapped,
    components:Object.fromEntries(Object.entries(byComp).map(([k,v])=>[k,v.length])),
    blendshapes:blendshapes.length,
    orientation:{nativeUp:orient.nativeUp,nativeForward:orient.nativeForward,
      source:orient.source,reason:orient.reason??'native Y-up/+Z-forward'},
    headBones:headNames.length, multiHead,
    appendageExcess:appendageExcess===null?null:r3(appendageExcess),
    faceMode, faceCorrection, faceReason,
    wingSource,
    grounding:{feetAboveFloor:feetAboveFloor===null?null:r3(feetAboveFloor),
      bboxDims:r3v(dims)},
    movement:{expected,covered:movementCovered,
      coverage:r3(movementCovered.length/expected.length)},
    uncertain,
  }
}

async function main(){
  const results={}
  const queue=[...registry]
  let done=0
  async function worker(){
    while(queue.length){
      const entry=queue.shift()
      try{
        const gltf=await fetchGlbJson(entry.model_url)
        results[entry.name]=auditSpecies(entry,gltf)
      }catch(e1){
        try{
          const gltf=await fetchGlbJson(entry.model_url_fallback)
          results[entry.name]=auditSpecies(entry,gltf)
        }catch(e2){
          results[entry.name]={
            dex:entry.species_id,family:entry.locomotion.family.replace('multilimbed','multi-limbed'),
            secondaryFamily:entry.locomotion.secondary_family??null,
            animationStatus:entry.animation_status,clips:(entry.animation_clips??[]).length,
            fetchError:String(e2.message??e2),uncertain:['GLB fetch failed after retries — identity/fallback only'],
          }
        }
      }
      done++; if(done%25===0) console.log(`audited ${done}/151`)
    }
  }
  await Promise.all(Array.from({length:8},worker))
  const ordered={}
  for(const e of registry) ordered[e.name]=results[e.name]
  const payload={
    schema:'pokebio.model_audit/v1',
    generated:new Date().toISOString().slice(0,10),
    note:'Measured GLB skeleton/bounds metadata only; models URL-only, no assets stored. Hand-verified tables win over generated corrections.',
    species:ordered,
  }
  mkdirSync(dirname(outJson),{recursive:true})
  writeFileSync(outJson,JSON.stringify(payload)+'\n')

  // ---- report
  const all=Object.entries(ordered)
  const ok=all.filter(([,a])=>!a.fetchError)
  const byFamily={}
  for(const [name,a] of all){
    const f=byFamily[a.family]??={n:0,clips:0,rigged:0,static:0,faceCorr:0,orientCorr:0,uncertain:0,fetchFail:0,coverage:0}
    f.n++; if(a.fetchError)f.fetchFail++
    if(a.animationStatus==='clips')f.clips++; else if(a.animationStatus==='static')f.static++; else f.rigged++
    if(a.faceCorrection)f.faceCorr++
    if(a.orientation?.source==='skeleton-heuristic')f.orientCorr++
    if(a.uncertain?.length)f.uncertain++
    f.coverage+=a.movement?.coverage??0
  }
  const uncertainList=all.filter(([,a])=>a.uncertain?.length)
  const lines=[
    '# Model audit — all 151 species','',
    `Generated ${payload.generated} by \`frontend/scripts/audit-models.mjs\` `+
    '(Stephen directive 2026-12-14: incorporate all fixes for each and every model/animation).',
    'Geometry/skeleton audit only — not visual proof. Models remain URL-only; '+
    'this file and `model-audit.json` contain measured numbers/names, no assets.','',
    `Audited OK: **${ok.length}/151** · fetch failures: **${all.length-ok.length}** · `+
    `orientation corrections (heuristic): **${ok.filter(([,a])=>a.orientation.source==='skeleton-heuristic').length}** · `+
    `generated face corrections: **${ok.filter(([,a])=>a.faceCorrection).length}** · `+
    `multi-head suppressions: **${ok.filter(([,a])=>a.multiHead).length}** · `+
    `species flagged for visual check: **${uncertainList.length}**`,'',
    '## Per-family coverage','',
    '| Family | n | clips | rigged | static | orient corr | face corr | uncertain | fetch fail | mean movement coverage |',
    '|---|---|---|---|---|---|---|---|---|---|',
    ...Object.entries(byFamily).sort().map(([fam,f])=>
      `| ${fam} | ${f.n} | ${f.clips} | ${f.rigged} | ${f.static} | ${f.orientCorr} | ${f.faceCorr} | ${f.uncertain} | ${f.fetchFail} | ${(f.coverage/f.n).toFixed(2)} |`),
    '',
    '## How runtime consumes this','',
    '- Orientation: hand-verified table → audit registry correction → live skeleton heuristic → identity.',
    '- Face: hand correction → audit-generated correction (appendage-excess) → systematic v2 registration.',
    '- Multi-head suppression, wing source and movement coverage are recorded per species in `model-audit.json`.',
    '- Uncertain entries keep conservative identity/fallback behaviour; they are listed below for visual checks, not silently corrected.','',
    '## Species needing visual check','',
    ...uncertainList.map(([name,a])=>`- **${name}** (${a.family}): ${a.uncertain.join('; ')}`),
    '',
    '## Limits','',
    '- Mesh bounds are bind-pose accessor bounds through node transforms (Draco geometry not decoded); skinned deformation can differ.',
    '- Painted-eye positions are not detected from textures; face corrections derive from appendage geometry above the head bone.',
    '- Static models (no skeleton) get whole-body procedural movement and family-fallback face anchoring only.',
  ]
  writeFileSync(outDoc,lines.join('\n')+'\n')
  console.log(`wrote ${outJson} and ${outDoc}`)
  console.log(`ok ${ok.length}/151, orientCorr ${ok.filter(([,a])=>a.orientation.source==='skeleton-heuristic').length}, faceCorr ${ok.filter(([,a])=>a.faceCorrection).length}, uncertain ${uncertainList.length}`)
}
main()
