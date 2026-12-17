const MODEL = window.MODEL, SITE = window.SITE;
const canvas = document.getElementById('c');
const renderer = new THREE.WebGLRenderer({canvas, antialias:true, preserveDrawingBuffer:true});
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
const scene = new THREE.Scene();
scene.background = new THREE.Color('#dfe6ec');
scene.fog = new THREE.Fog('#dfe6ec', 600, 1500);
const camera = new THREE.PerspectiveCamera(45, 1, 1, 2500);
const controls = new THREE.OrbitControls(camera, canvas);
controls.enableDamping = true; controls.maxPolarAngle = Math.PI*0.495;
scene.add(new THREE.HemisphereLight('#ffffff', '#b9b5a5', 0.55)); scene.add(new THREE.AmbientLight('#ffffff', 0.12));
const sun = new THREE.DirectionalLight('#fff6e8', 0.5); sun.position.set(-120, 200, 80); scene.add(sun);
const sun2 = new THREE.DirectionalLight('#ffffff', 0.15); sun2.position.set(150, 80, -120); scene.add(sun2);

// toa do ban ve (x, y, z len) -> three (x, z, -y)
const V = p => new THREE.Vector3(p[0], p[2], -p[1]);
const groups = {};
function addTo(g, obj){ (groups[g] = groups[g] || []).push(obj); scene.add(obj); }
const roofMats = [];

// --- bat dia hinh ---
const ground = new THREE.Mesh(new THREE.PlaneGeometry(226, 195), new THREE.MeshLambertMaterial({color:'#c4c8bc'}));
ground.rotation.x = -Math.PI/2; ground.position.set(47,-0.02,-52.5); scene.add(ground);
function area(l){let a=0;for(let i=0;i<l.length;i++){const p=l[i],q=l[(i+1)%l.length];a+=p[0]*q[1]-q[0]*p[1];}return Math.abs(a/2);}
SITE.hatch.sort((a,b)=>a.p-b.p).forEach((h,idx)=>{
  const mat=new THREE.MeshLambertMaterial({color:h.c, polygonOffset:true, polygonOffsetFactor:-1-idx, polygonOffsetUnits:-1-idx});
  if(h.c==='#ffffff'){ const pos=[]; h.s.forEach(s=>[s.o,...s.h].forEach(l=>{for(let i=0;i<l.length;i++){const a=l[i],b=l[(i+1)%l.length];pos.push(a[0],0.05,-a[1],b[0],0.05,-b[1]);}}));
    const g=new THREE.BufferGeometry(); g.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));
    addTo('boicanh', new THREE.LineSegments(g,new THREE.LineBasicMaterial({color:'#ffffff'}))); return; }
  h.s.forEach(s=>{
    const sh = new THREE.Shape(s.o.map(p=>new THREE.Vector2(p[0],p[1])));
    s.h.forEach(l=>sh.holes.push(new THREE.Path(l.map(p=>new THREE.Vector2(p[0],p[1])))));
    const g = new THREE.ShapeGeometry(sh); g.rotateX(-Math.PI/2);
    const m = new THREE.Mesh(g, mat); m.position.y = 0.002*h.p; addTo('boicanh', m);
  });
});
{
  const pos=[]; SITE.lines.forEach(l=>{for(let i=0;i<l.pts.length-1;i++){const a=l.pts[i],b=l.pts[i+1];pos.push(a[0],0.05,-a[1],b[0],0.05,-b[1]);}});
  const g=new THREE.BufferGeometry(); g.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));
  addTo('boicanh', new THREE.LineSegments(g,new THREE.LineBasicMaterial({color:'#6d7468'})));
}
{
  const trunkG=new THREE.CylinderGeometry(0.18,0.25,3,6), crownG=new THREE.IcosahedronGeometry(1,1);
  const trunkM=new THREE.MeshLambertMaterial({color:'#6b5034'}), crownM=new THREE.MeshLambertMaterial({color:'#5b8f45', flatShading:true});
  SITE.trees.forEach(t=>{
    const r=t[2]; const tr=new THREE.Mesh(trunkG,trunkM); tr.position.set(t[0],1.5,-t[1]); addTo('boicanh',tr);
    const c=new THREE.Mesh(crownG,crownM); c.scale.set(r,r*0.9,r); c.position.set(t[0],3+r*0.7,-t[1]); addTo('boicanh',c);
  });
}

// --- mo hinh ---
MODEL.meshes.forEach(m=>{
  const pos=[]; m.f.forEach(f=>f.forEach(i=>{const v=m.v[i]; pos.push(v[0],v[2],-v[1]);}));
  const g=new THREE.BufferGeometry(); g.setAttribute('position',new THREE.Float32BufferAttribute(pos,3)); g.computeVertexNormals();
  const isRoof = /^mai_[a-z]+$/.test(m.g);
  const tr = m.o!==undefined && m.o<1;
  const mat=new THREE.MeshLambertMaterial({color:m.c, side:THREE.DoubleSide, transparent:isRoof||tr, opacity:tr?m.o:1,
    depthWrite:!tr });
  if(isRoof) roofMats.push(mat);
  const mesh=new THREE.Mesh(g,mat); addTo(m.g, mesh);
});
{
  const byKey={};
  MODEL.lines.forEach(l=>{const k=l.g+'|'+l.c; const arr=byKey[k]=byKey[k]||[];
    for(let i=0;i<l.p.length-1;i++){const a=l.p[i],b=l.p[i+1]; arr.push(a[0],a[2],-a[1],b[0],b[2],-b[1]);}});
  Object.entries(byKey).forEach(([k,pos])=>{const [g,c]=k.split('|');
    const geo=new THREE.BufferGeometry(); geo.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));
    addTo(g, new THREE.LineSegments(geo,new THREE.LineBasicMaterial({color:c})));});
}


// --- decal quang cao (anh in tren khung thep) ---
function decalTex(d, w, h){
  const W=1024, H=Math.max(96, Math.min(1024, Math.round(W*h/w)));
  const c=document.createElement('canvas'); c.width=W; c.height=H; const g=c.getContext('2d');
  g.fillStyle=d.c; g.fillRect(0,0,W,H);
  g.fillStyle='rgba(255,255,255,.12)'; for(let i=-H;i<W;i+=90){ g.beginPath(); g.moveTo(i,H); g.lineTo(i+H*0.6,0); g.lineTo(i+H*0.6+36,0); g.lineTo(i+36,H); g.fill(); }
  g.strokeStyle='rgba(255,255,255,.85)'; g.lineWidth=Math.max(4,H*0.025); g.strokeRect(g.lineWidth*1.5,g.lineWidth*1.5,W-g.lineWidth*3,H-g.lineWidth*3);
  g.fillStyle='#fff'; g.textAlign='center'; g.textBaseline='middle';
  const fs=Math.min(H*0.34, W*0.085); g.font='800 '+fs+'px "Be Vietnam Pro", system-ui, sans-serif';
  const top = d.poly.length>4 ? H*0.62 : H*0.42;
  g.fillText(d.t, W/2, top);
  g.font='600 '+(fs*0.45)+'px "Be Vietnam Pro", system-ui, sans-serif'; g.fillText(d.s, W/2, top+fs*0.75);
  const t=new THREE.CanvasTexture(c); t.anisotropy=4; return t;
}
const backMat=new THREE.MeshLambertMaterial({color:'#7f8a94', side:THREE.BackSide});
(MODEL.decals||[]).forEach(d=>{
  const us=d.poly.map(p=>p[0]), vs=d.poly.map(p=>p[1]);
  const u0=Math.min(...us), u1=Math.max(...us), v0=Math.min(...vs), v1=Math.max(...vs);
  const sh=new THREE.Shape(d.poly.map(p=>new THREE.Vector2(p[0],p[1])));
  const geo=new THREE.ShapeGeometry(sh);
  const pos=geo.attributes.position, uv=geo.attributes.uv;
  for(let i=0;i<pos.count;i++){
    const u=pos.getX(i), v=pos.getY(i);
    uv.setXY(i,(u-u0)/(u1-u0),(v-v0)/(v1-v0));
    pos.setXYZ(i, d.o[0]+d.d[0]*u, v, -(d.o[1]+d.d[1]*u));
  }
  pos.needsUpdate=true; uv.needsUpdate=true; geo.computeVertexNormals();
  // dam bao mat truoc huong ra ngoai
  const nrm=new THREE.Vector3(d.n[0],0,-d.n[1]); const gn=new THREE.Vector3().fromBufferAttribute(geo.attributes.normal,0);
  if(gn.dot(nrm)<0){ const idx=geo.index; if(idx){ for(let i=0;i<idx.count;i+=3){ const a=idx.getX(i+1); idx.setX(i+1, idx.getX(i+2)); idx.setX(i+2, a);} idx.needsUpdate=true; } geo.computeVertexNormals(); }
  const m=new THREE.Mesh(geo,new THREE.MeshLambertMaterial({map:decalTex(d,u1-u0,v1-v0), side:THREE.FrontSide}));
  addTo('decal', m); addTo('decal', new THREE.Mesh(geo, backMat));
});

// --- nhan ---
const lblBox=document.getElementById('labels');
const labels = MODEL.labels.map(l=>{const d=document.createElement('div'); d.className='lbl'; d.textContent=l.t; lblBox.appendChild(d); return {d, p:V(l.p), g:l.g};});
let showLabels=true;
function placeLabels(){
  const w=canvas.clientWidth,h=canvas.clientHeight; const v=new THREE.Vector3();
  labels.forEach(l=>{
    v.copy(l.p).project(camera);
    const vis = showLabels && v.z<1 && Math.abs(v.x)<1.1 && Math.abs(v.y)<1.1 && (groups[l.g]||[]).some(o=>o.visible) !== false;
    l.d.classList.toggle('hide', !vis);
    if(vis){ l.d.style.left=((v.x+1)/2*w)+'px'; l.d.style.top=((1-v.y)/2*h)+'px'; }
  });
}

// --- goc nhin ---
const VIEWS = {
  toan:{p:[-115,150,95], t:[45,0,-35], box:[-66,0,-150,160,2,45]},
  tong:{p:[-70,95,75], t:[56,3,-45.5], box:[-1,0,-92,113,12,1.5]},
  tren:{p:[56,300,-45.4], t:[56,0,-45.5], box:[-1,0,-92,113,12,1.5]},
  nam:{p:[57,17,58], t:[57,6,-40]},
  trong:{p:[54,2.2,-71.6], t:[100,6,-71.6]},
  bongro:{p:[12.5,2.4,-58.5], t:[12.5,3.6,-84]},
  bong:{p:[-18,22,22], t:[50,0,-22]},
  qc:{p:[38,12,-22], t:[70,6,-54]},
  tay:{p:[-30,10,-60], t:[8,7,-70]},
  dong:{p:[150,12,-50], t:[112,6,-72]},
  giap:{p:[30,24,-30], t:[52,9,-70]},
  noi:{p:[95,22,-125], t:[60,8,-70]},
};
function setView(k){ lastView=k; userMoved=false; const v=VIEWS[k];
  controls.target.set(...v.t);
  const dir=new THREE.Vector3(v.p[0]-v.t[0], v.p[1]-v.t[1], v.p[2]-v.t[2]);
  let dist=dir.length();
  if(camera.aspect<1 && k!=='trong' && k!=='bongro' && !v.box){ dist*=Math.min(1.6,1.0/camera.aspect); }
  dir.setLength(dist); camera.position.copy(controls.target).add(dir); controls.update();
  if(v.box) fitBox(v.box);
  document.querySelectorAll('#views button').forEach(b=>b.classList.toggle('on', b.dataset.v===k)); }

// can khung nhin vua khit cum cong trinh trong vung man hinh con trong
function fitBox(bx){
  if(window.innerHeight<200 || window.innerWidth<200) return;
  const save=[controls.target.clone(), camera.position.clone()];
  const C=[]; for(const x of [bx[0],bx[3]]) for(const y of [bx[1],bx[4]]) for(const z of [bx[2],bx[5]]) C.push(new THREE.Vector3(x,y,z));
  const freeH=freeFrac();
  for(let it=0; it<6; it++){
    camera.updateMatrixWorld(); camera.updateProjectionMatrix();
    let x0=1e9,x1=-1e9,y0=1e9,y1=-1e9; const p=new THREE.Vector3();
    C.forEach(c=>{ p.copy(c).project(camera); x0=Math.min(x0,p.x); x1=Math.max(x1,p.x); y0=Math.min(y0,p.y); y1=Math.max(y1,p.y); });
    const dist=camera.position.distanceTo(controls.target);
    const hh=dist*Math.tan(camera.fov*Math.PI/360), hw=hh*camera.aspect;
    const right=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,0), up=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,1);
    const sh=right.multiplyScalar(((x0+x1)/2)*hw).add(up.multiplyScalar(((y0+y1)/2)*hh));
    controls.target.add(sh); camera.position.add(sh);
    const s=Math.max((x1-x0)/2/0.94, (y1-y0)/2/(freeH*0.94));
    const d=new THREE.Vector3().subVectors(camera.position,controls.target).multiplyScalar(s);
    camera.position.copy(controls.target).add(d); camera.lookAt(controls.target);
  }
  if(![controls.target.x,controls.target.z,camera.position.x,camera.position.y,camera.position.z].every(Number.isFinite)){ controls.target.copy(save[0]); camera.position.copy(save[1]); }
  controls.update();
}
// phan man hinh con trong giua thanh tren va bang dieu khien duoi
function freeTopBottom(){ const H=window.innerHeight; const top=document.getElementById('top').getBoundingClientRect().bottom+6; const bot=document.getElementById('bottom').getBoundingClientRect().top-6; return [Math.max(0,top), Math.min(H,bot)]; }
function freeFrac(){ const [a,b]=freeTopBottom(); return Math.max(0.35,(b-a)/window.innerHeight); }
function centerOffset(){ const W=window.innerWidth,H=window.innerHeight; const [a,b]=freeTopBottom(); const d=(a+b)/2-H/2; camera.setViewOffset(W,H,0,-d,W,H); camera.updateProjectionMatrix(); }
document.querySelectorAll('#views button').forEach(b=>b.onclick=()=>setView(b.dataset.v));

const TOG = {
  mai: g=>/^mai_[a-z]+$/.test(g),
  gian: g=>/_gian$|_cot$/.test(g),
  vach7: g=>g==='vach7', vach5: g=>g==='vach5',
  boicanh: g=>g==='boicanh',
  decal: g=>g==='decal'||g==='khung_qc',
  luoi: g=>/^luoi/.test(g),
};
document.querySelectorAll('#toggles button').forEach(b=>b.onclick=()=>{
  const k=b.dataset.t; const on=!b.classList.contains('on'); b.classList.toggle('on', on);
  if(k==='xuyen'){ roofMats.forEach(m=>{m.opacity=on?0.28:1; m.depthWrite=!on;}); }
  else if(k==='nhan'){ showLabels=on; }
  else Object.keys(groups).filter(TOG[k]).forEach(g=>groups[g].forEach(o=>o.visible=on));
});


// --- dieu khien de dung tren dien thoai ---
controls.rotateSpeed = 0.7; controls.zoomSpeed = 0.9; controls.panSpeed = 0.8;
controls.autoRotateSpeed = 1.5;
const sph = new THREE.Spherical(), tmp = new THREE.Vector3();
const rot = document.getElementById('rot'), rotV = document.getElementById('rotV');
function readSph(){ sph.setFromVector3(tmp.copy(camera.position).sub(controls.target)); }
function applySph(){
  sph.phi = Math.min(Math.max(sph.phi, 0.05), Math.PI*0.495);
  sph.radius = Math.min(Math.max(sph.radius, 8), 700);
  camera.position.copy(controls.target).add(tmp.setFromSpherical(sph)); camera.lookAt(controls.target); controls.update();
}
function syncRot(){ readSph(); let d=Math.round(sph.theta*180/Math.PI); rot.value=d; rotV.textContent=d+'°'; }
rot.addEventListener('input', ()=>{ userMoved=true; readSph(); sph.theta = rot.value*Math.PI/180; rotV.textContent=rot.value+'°'; applySph(); });
controls.addEventListener('change', ()=>{ if(document.activeElement!==rot) syncRot(); });
function hold(id, fn){
  const b=document.getElementById(id); let t=null;
  const stop=()=>{ if(t){clearInterval(t); t=null;} };
  b.addEventListener('pointerdown', e=>{ e.preventDefault(); userMoved=true; stop(); readSph(); fn(); applySph(); t=setInterval(()=>{ readSph(); fn(); applySph(); }, 30); });
  ['pointerup','pointerleave','pointercancel'].forEach(ev=>b.addEventListener(ev, stop));
  b.addEventListener('contextmenu', e=>e.preventDefault());
}
hold('zin', ()=>sph.radius*=0.97);
hold('zout', ()=>sph.radius*=1.03);
hold('up', ()=>sph.phi-=0.025);
hold('dn', ()=>sph.phi+=0.025);
document.getElementById('auto').onclick = e=>{ userMoved=true; controls.autoRotate=!controls.autoRotate; e.currentTarget.classList.toggle('on', controls.autoRotate); };

// chan mo hinh truot khoi tam nhin: keo tren mat dat, gioi han diem nhin
controls.screenSpacePanning = false;
const LIM = {x0:-70, x1:165, y0:0, y1:12, z0:-155, z1:50};
let lastView = 'tong';
controls.addEventListener('change', ()=>{
  const t=controls.target, c=Math.min(Math.max(t.x,LIM.x0),LIM.x1), y=Math.min(Math.max(t.y,LIM.y0),LIM.y1), z=Math.min(Math.max(t.z,LIM.z0),LIM.z1);
  if(c!==t.x||y!==t.y||z!==t.z){ const d=new THREE.Vector3(c-t.x,y-t.y,z-t.z); t.add(d); camera.position.add(d); }
  if(camera.position.y<1.2) camera.position.y=1.2;
});
document.getElementById('home').onclick = ()=>{ controls.autoRotate=false; document.getElementById('auto').classList.remove('on'); setView(lastView); syncRot(); };
document.addEventListener('touchmove', e=>{ if(!e.target.closest('#rot') && !e.target.closest('#views')) e.preventDefault(); }, {passive:false});

function resize(){ const w=window.innerWidth,h=window.innerHeight; renderer.setSize(w,h); camera.aspect=w/h; camera.updateProjectionMatrix(); centerOffset(); }
let userMoved=false, rzT=null;
controls.addEventListener('start', ()=>{ userMoved=true; });
function onResize(){ resize(); clearTimeout(rzT); rzT=setTimeout(()=>{ resize(); if(!userMoved){ setView(lastView); syncRot(); } }, 120); }
window.addEventListener('resize', onResize);
if(window.ResizeObserver) new ResizeObserver(onResize).observe(document.documentElement);
window.addEventListener('load', ()=>{ resize(); if(!userMoved){ setView(lastView); syncRot(); } });
setTimeout(()=>{ resize(); if(!userMoved){ setView(lastView); syncRot(); } }, 400);
resize();
setView(window.__VIEW__ || 'tong'); syncRot();
let running = !window.__NOLOOP__;
function frame(){ controls.update(); renderer.render(scene,camera); placeLabels(); if(running) requestAnimationFrame(frame); }
window.renderOnce = (k)=>{ if(k) setView(k); syncRot(); controls.update(); renderer.render(scene,camera); placeLabels(); };
window.toggle = (k)=>document.querySelector('#toggles button[data-t="'+k+'"]').click();
frame();
