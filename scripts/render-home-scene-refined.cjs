/* Adult-proportion AnglrLog character, continuous mesh garment and face surfaces.
 * No screenshots, stock photos, remote assets or generated UI. Supersampled
 * ellipsoid surfaces, material lighting and projected shoreline geometry.
 * Run only with scripts/limited-task.sh. Writes a task-local PPM for encoding. */
const fs=require('node:fs');
const mobile=process.argv.includes('--mobile'), SS=2;
const width=mobile?900:1920,height=mobile?760:600,W=width*SS,H=height*SS;
const rgba=Buffer.alloc(W*H*3),depth=new Float32Array(W*H).fill(-1e6);
const clamp=(n,a=0,b=1)=>Math.max(a,Math.min(b,n));
const rgb=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const mix=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*clamp(t));
let seed=41;const rand=()=>((seed=seed*16807%2147483647)-1)/2147483646;
const noise=(x,y=0)=>{const n=Math.sin(x*127.1+y*311.7)*43758.5453;return n-Math.floor(n)};
const horizon=.49*H,sunx=W*(mobile?.20:.55),suny=H*.30;
for(let y=0;y<H;y++)for(let x=0;x<W;x++){
 const t=x/W,ny=y/H,glow=Math.exp(-Math.pow((x-sunx)/(W*.17),2)-Math.pow((y-suny)/(H*.28),2));
 let c=mix([12,39,64],[89,131,149],ny/.52);c=mix(c,[211,160,125],glow*.35);
 const ridge=(f,a,b)=>H*(b+a*(Math.sin(t*f)+.45*Math.sin(t*f*2.7+1)+.18*Math.cos(t*f*6.1)));
 const far=ridge(10,.045,.27),mid=ridge(17,.031,.36),near=ridge(26,.013,.444);
 if(y>far)c=mix([31,65,89],[71,111,131],clamp((y-far)/H*2)+glow*.3);
 if(y>mid)c=mix([20,51,69],[49,87,99],(y-mid)/H*3);
 if(y>near)c=mix([15,43,54],[33,69,72],noise(x/SS,y/SS)*.22);
 // Sunset disc just above the far ridge, small enough to preserve the deep-blue scene.
 if(Math.hypot((x-sunx)/SS,(y-suny)/SS)<18&&y<far)c=mix([255,225,168],[239,178,105],(y-suny)/SS/36+.5);
 if(y>=horizon){
  const d=(y-horizon)/(H-horizon),rip=Math.sin(y/SS*(1.15-d*.65)+2*Math.sin(x/SS*.014)+Math.sin(x/SS*.065+y/SS*.08));
  c=mix([49,100,124],[10,40,59],d);
  c=c.map((v,i)=>v+(rip*.5+.5)*[9,16,18][i]*(.25+d));
  const path=Math.exp(-Math.pow((x-sunx)/(SS*(10+90*d)),2));
  const sparkle=clamp((Math.sin(y/SS*1.55+Math.sin(x/SS*.18))+Math.sin(x/SS*.052)*.6-.3)*1.2);
  c=mix(c,[213,168,115],path*sparkle*(.55-d*.2));
 }
 const j=(y*W+x)*3,g=(noise(x/SS,y/SS)-.5)*1.2;for(let k=0;k<3;k++)rgba[j+k]=clamp(c[k]+g,0,255);
}
const scale=H*(mobile?.79:.79)/420,ox=W*(mobile?.64:.765),oy=H*.89;
const light=[-.58,-.66,.48];
function plot(x,y,z,c){const i=y*W+x;if(z<depth[i])return;depth[i]=z;for(let k=0;k<3;k++)rgba[i*3+k]=clamp(c[k],0,255)}
function solid(X,Y,Z,rx,ry,rz,hex,angle=0,mat='fabric'){
 const cx=ox+X*scale,cy=oy+Y*scale,co=Math.cos(angle),si=Math.sin(angle),bx=scale*Math.hypot(rx*co,ry*si),by=scale*Math.hypot(rx*si,ry*co),base=rgb(hex);
 for(let y=Math.max(0,Math.floor(cy-by));y<Math.min(H,Math.ceil(cy+by));y++)for(let x=Math.max(0,Math.floor(cx-bx));x<Math.min(W,Math.ceil(cx+bx));x++){
  const u=(co*(x-cx)+si*(y-cy))/(rx*scale),v=(-si*(x-cx)+co*(y-cy))/(ry*scale),r=1-u*u-v*v;if(r<0)continue;
  const w=Math.sqrt(r),z=Z+w*rz;if(z<depth[y*W+x])continue;
  let nx=co*u/rx-si*v/ry,ny=si*u/rx+co*v/ry,nz=w/rz;const len=Math.hypot(nx,ny,nz);nx/=len;ny/=len;nz/=len;
  const diffuse=clamp(nx*light[0]+ny*light[1]+nz*light[2]),fill=clamp(nx*.7-ny*.2+nz*.5),rim=Math.pow(1-w,3)*clamp(-nx*.6-ny*.5);
  const spec=Math.pow(clamp(nx*-.32+ny*-.37+nz*.87),mat==='metal'?42:mat==='skin'?24:15)*(mat==='metal'?.38:mat==='skin'?.09:.025);
  const texture=(mat==='rock'?noise(x/SS*.7,y/SS*.7)*.12:mat==='fabric'?noise(x/SS*1.5,y/SS*1.5)*.025:0);
  const lit=.53+diffuse*.51+fill*.07+texture;
  plot(x,y,z,base.map((v,k)=>v*lit+rim*[28,25,20][k]+spec*[255,236,212][k]+(1-diffuse)*[0,3,7][k]));
 }
}
function rod(a,b,r,hex,mat='fabric'){
 // Analytic capsule: continuous normal field, no bead/ring artifacts at joints.
 const ax=ox+a[0]*scale,ay=oy+a[1]*scale,bx=ox+b[0]*scale,by=oy+b[1]*scale;
 const dx=bx-ax,dy=by-ay,l2=dx*dx+dy*dy,rr=r*scale,base=rgb(hex);
 for(let y=Math.max(0,Math.floor(Math.min(ay,by)-rr));y<Math.min(H,Math.ceil(Math.max(ay,by)+rr));y++)for(let x=Math.max(0,Math.floor(Math.min(ax,bx)-rr));x<Math.min(W,Math.ceil(Math.max(ax,bx)+rr));x++){
  const t=l2?clamp(((x-ax)*dx+(y-ay)*dy)/l2):0,nx=(x-ax-dx*t)/rr,ny=(y-ay-dy*t)/rr,v=1-nx*nx-ny*ny;if(v<0)continue;
  const nz=Math.sqrt(v),z=a[2]+(b[2]-a[2])*t+nz*r;if(z<depth[y*W+x])continue;
  const diffuse=clamp(nx*light[0]+ny*light[1]+nz*light[2]),fill=clamp(nx*.7-ny*.2+nz*.5);
  const spec=Math.pow(clamp(nx*-.32+ny*-.37+nz*.87),mat==='metal'?42:20)*(mat==='metal'?.25:.025);
  plot(x,y,z,base.map((v,k)=>v*(.53+diffuse*.51+fill*.07)+spec*[255,236,212][k]+(1-diffuse)*[0,3,7][k]));
 }
}
function curve(points,r,col,mat='fabric'){
 const [a,b,c,d]=points;let old=a;
 for(let i=1;i<=40;i++){const t=i/40,q=1-t,p=a.map((v,k)=>q*q*q*v+3*q*q*t*b[k]+3*q*t*t*c[k]+t*t*t*d[k]);rod(old,p,r,col,mat);old=p;}
}
function ellipse(X,Y,Z,rx,ry,c,r=1){let last;for(let i=0;i<=80;i++){const a=i/80*Math.PI*2,p=[X+Math.cos(a)*rx,Y+Math.sin(a)*ry,Z];if(last)rod(last,p,r,c);last=p;}}
// Shore connected to the lower-right frame; coherent contact, not a floating plinth.
solid(155,62,-85,315,72,17,'#233e48',-.08,'rock');
for(let i=0;i<45;i++){
 const x=-100+rand()*390,y=8+rand()*70,r=10+rand()*31;
 solid(x,y,-50+y*.4,r,r*(.35+rand()*.28),r*.55,['#435661','#607079','#71807d','#445b62','#8b9084'][i%5],rand()*.6-.3,'rock');
}
solid(2,15,-18,79,18,11,'#66777a',-.04,'rock');
// Circular ripples at the line, subtle rather than a decorative target.
for(let i=0;i<4;i++)ellipse(-285,-16-i*2,-200,16+i*16,3+i*2,['#9fb8be','#668f9e','#4b778d','#3a6379'][i],.65);
// Tackle box with rigid rectangular faces and corner trim.
function box(X,Y,Z,w,h,d,col){
 const a=rgb(col),x0=ox+X*scale,y0=oy+Y*scale;
 for(let y=Math.max(0,Math.floor(y0));y<Math.min(H,y0+h*scale);y++)for(let x=Math.max(0,Math.floor(x0));x<Math.min(W,x0+w*scale);x++){
  const edge=Math.min(x-x0,y-y0,x0+w*scale-x,y0+h*scale-y)/scale;
  plot(x,y,Z,mix(a,[148,167,171],clamp(1-edge/2)*.35));
 }
 rod([X,Y,Z+1],[X+w,Y,Z+1],2,'#9bb0b7','metal');
 rod([X,Y+h,Z+1],[X+w,Y+h,Z+1],2,'#354e5d');
}
box(93,-53,-9,70,59,12,'#354e5d');box(89,-58,-5,78,10,10,'#97a8ad');
for(const x of [101,150]){box(x,-51,0,7,16,2,'#b5c3c4');rod([x+2,-45,3],[x+2,-39,3],1,'#3d5360','metal')}
curve([[115,-60,-1],[115,-76,-1],[140,-76,-1],[140,-60,-1]],2.8,'#253e4d');
// Net: fine diamond mesh inside an elliptical rim, behind the box and arm.
rod([130,-37,-15],[160,-149,-15],2,'#879ca2','metal');ellipse(166,-158,-13,22,32,'#c0c9bf',1.8);
for(let j=-24;j<=24;j+=7){
 for(let i=-18;i<18;i+=6){
  for(const sign of [-1,1]){const x=i,y=j,xx=i+6,yy=j+sign*8;if(x*x/484+y*y/1024<.92&&xx*xx/484+yy*yy/1024<.92)rod([166+x,-158+y,-12],[166+xx,-158+yy,-12],.4,'#7c999f')}
 }
}
// Continuous smooth mesh surfaces replace the disconnected toy primitives.
const V={sub:(a,b)=>a.map((x,i)=>x-b[i]),cross:(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],norm:a=>{const l=Math.hypot(...a)||1;return a.map(x=>x/l)}};
function lit(p,n,hex,mat){
 const base=rgb(hex),diff=clamp(n[0]*light[0]+n[1]*light[1]+n[2]*light[2]);
 const blue=clamp(n[0]*.5+n[1]*.3+n[2]*.4),rim=Math.pow(clamp(1-n[2]),3)*clamp(-n[0]-.3*n[1]);
 const rough=mat==='metal'?30:mat==='skin'?22:10,spec=Math.pow(clamp(n[0]*-.3+n[1]*-.4+n[2]*.86),rough)*(mat==='metal'?.3:mat==='skin'?.035:.012);
 return base.map((v,k)=>clamp(v*(.49+.54*diff)+blue*[1,7,11][k]+rim*[24,20,12][k]+spec*[240,224,204][k],0,255));
}
function triangle(a,b,c,mat){
 const area=(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);if(Math.abs(area)<.001)return;
 const x0=Math.max(0,Math.floor(Math.min(a.x,b.x,c.x))),x1=Math.min(W-1,Math.ceil(Math.max(a.x,b.x,c.x))),y0=Math.max(0,Math.floor(Math.min(a.y,b.y,c.y))),y1=Math.min(H-1,Math.ceil(Math.max(a.y,b.y,c.y)));
 for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++){
  const q=((b.x-x)*(c.y-y)-(b.y-y)*(c.x-x))/area,r=((c.x-x)*(a.y-y)-(c.y-y)*(a.x-x))/area,s=1-q-r;
  if(q<-.001||r<-.001||s<-.001)continue;const z=a.z*q+b.z*r+c.z*s;if(z<depth[y*W+x])continue;
  const grain=mat==='fabric'?(noise(x/SS*2,y/SS*2)-.5)*4:mat==='skin'?(noise(x/SS,y/SS)-.5)*.7:0;
  plot(x,y,z,[0,1,2].map(k=>a.c[k]*q+b.c[k]*r+c.c[k]*s+grain));
 }
}
function surface(fn,nu,nv,col,mat='fabric'){
 const vertices=[];
 for(let j=0;j<=nv;j++)for(let i=0;i<=nu;i++){
  const u=i/nu,v=j/nv,p=fn(u,v),du=V.sub(fn(u+.0001,v),fn(u-.0001,v)),dv=V.sub(fn(u,v+.0001),fn(u,v-.0001));
  const n=V.norm(V.cross(dv,du));vertices.push({x:ox+p[0]*scale,y:oy+p[1]*scale,z:p[2],c:lit(p,n,col,mat)});
 }
 for(let j=0;j<nv;j++)for(let i=0;i<nu;i++){
  const n=j*(nu+1)+i,a=vertices[n],b=vertices[n+1],c=vertices[n+nu+1],d=vertices[n+nu+2];triangle(a,b,c,mat);triangle(b,d,c,mat);
 }
}
function interpolate(rings,t){
 const pos=clamp(t)*(rings.length-1),i=Math.min(rings.length-2,Math.floor(pos)),u=pos-i;
 const a=rings[Math.max(0,i-1)],b=rings[i],c=rings[i+1],d=rings[Math.min(rings.length-1,i+2)];
 return b.map((x,k)=>.5*((2*x)+(-a[k]+c[k])*u+(2*a[k]-5*x+4*c[k]-d[k])*u*u+(-a[k]+3*x-3*c[k]+d[k])*u*u*u));
}
function loft(rings,col,mat='fabric',fold=0,transform=p=>p){
 surface((u,v)=>{const [x,y,z,rx,rz]=interpolate(rings,v),a=u*Math.PI*2,f=1+fold*Math.sin(v*38+a*2.4)*Math.sin(v*Math.PI)**2;
 return transform([x+Math.cos(a)*rx*f,y,z+Math.sin(a)*rz*f]);},48,(rings.length-1)*7,col,mat);
}
function sph(center,radii,col,mat='fabric',yaw=0){
 const co=Math.cos(yaw),si=Math.sin(yaw);surface((u,v)=>{const a=u*Math.PI*2,b=(v-.5)*Math.PI,x=Math.cos(a)*Math.cos(b)*radii[0],y=Math.sin(b)*radii[1],z=Math.sin(a)*Math.cos(b)*radii[2];return [center[0]+x*co+z*si,center[1]+y,center[2]-x*si+z*co]},36,20,col,mat);
}
// A continuous adult character with three-quarter facial anatomy and tailored cloth.
// The original scene is retained; all coordinates are in the existing model space.
const skin='#d4a88a', shirt='#326c72', pants='#394b48';
function tube(rings,col,fold=.012,mat='fabric'){
 surface((u,v)=>{
  const p=interpolate(rings,v), d=V.norm(V.sub(interpolate(rings,v+.0005),interpolate(rings,v-.0005)));
  let e=V.norm(V.cross(d,[0,0,1]));if(Math.hypot(e[0],e[1])<.1)e=[1,0,0];
  const f=V.cross(e,d),a=u*Math.PI*2;
  const wrinkle=1+fold*Math.sin(v*42+a*2)*Math.sin(v*Math.PI)**2;
  return p.slice(0,3).map((x,k)=>x+e[k]*Math.cos(a)*p[3]*wrinkle+f[k]*Math.sin(a)*p[4]*wrinkle);
 },56,(rings.length-1)*10,col,mat);
}
// Weight rests on the nearer leg; the rear knee is gently flexed.
tube([[-13,-208,-10,19,17],[-23,-178,-12,19,17],[-35,-140,-10,16,15],[-44,-105,-8,15,14],[-40,-72,-6,12,12],[-35,-29,-4,10,9]],'#33443f',.038);
tube([[15,-207,9,21,19],[22,-174,12,20,18],[25,-140,14,17,16],[23,-111,15,16,15],[21,-76,15,14,13],[20,-27,15,10,10]],pants,.032);
loft([[-2,-232,-1,27,17],[-1,-216,0,30,18],[0,-204,0,29,17]],pants);
// Articulated fabric folds follow knees, not graphic horizontal rings.
for(const [x,y,z] of [[-43,-105,9],[24,-111,31]]){
 curve([[x-11,y-5,z-2],[x-3,y-1,z+2],[x+4,y-3,z+1],[x+10,y-8,z-1]],.65,'#65736b');
 curve([[x-9,y+11,z-2],[x-2,y+6,z],[x+3,y+7,z],[x+9,y+3,z-2]],1.2,'#2d3c39');
 curve([[x-8,y+13,z-1],[x-2,y+9,z+1],[x+4,y+10,z],[x+8,y+6,z-2]],.45,'#67756c');
}
// Low-profile cargo pocket with soft corners and stitched flap.
loft([[35,-182,20,6,1],[35,-179,23,8,2],[33,-151,24,8,2],[32,-148,22,6,1]],'#34453f');
curve([[29,-175,26],[33,-173,27],[38,-174,26],[42,-176,24]],.6,'#809084');
rod([40,-172,24],[38,-153,26],.45,'#62776b');
for(const [x,z] of [[-35,-4],[20,15]]){
 solid(x-8,5,-8,31,4,1,'#23363a');
 loft([[x,-33,z,11,10],[x,-23,z+1,12,11],[x-2,-15,z+5,15,13],[x-11,-7,z+8,24,17],[x-11,-2,z+8,25,17]],'#364444');
 loft([[x-11,-2,z+8,26,18],[x-11,1,z+8,26,18],[x-11,3,z+7,25,17]],'#202e30');
 curve([[x-31,-5,z+12],[x-22,-10,z+23],[x-7,-12,z+24],[x+8,-5,z+15]],.8,'#7e8980');
 for(let i=0;i<4;i++){
  rod([x-9,-27+i*4,z+13+i],[x+3,-24+i*4,z+14+i],.7,'#adad95');
  rod([x+3,-27+i*4,z+13+i],[x-9,-24+i*4,z+14+i],.7,'#8b9a89');
 }
 for(let i=0;i<8;i++)rod([x-33+i*6,0,z+24],[x-33+i*6,2,z+24],.7,'#5c6860');
}
// Relaxed, slightly turned torso, with a curved hem and a quiet waist.
const torsoRings=[[-14,-326,-5,12,9],[-8,-316,-4,26,17],[-3,-303,-3,37,21],[0,-280,-2,38,22],[-1,-253,0,33,21],[-1,-229,0,29,19],[-1,-219,0,28,18]];
loft(torsoRings,shirt,'fabric',.035);
// Far arm comes around the body to the reel, with an actual bent tubular sleeve.
tube([[-30,-302,-8,10,11],[-38,-285,-8,13,12],[-43,-263,-4,11,10],[-50,-252,1,10,9],[-66,-254,9,8,8],[-78,-259,17,7,7]],'#28545d',.036);
// Vest panels are an open V around the collar, exposing the jacket underneath.
function vestPanel(side){
 surface((u,v)=>{
  const p=interpolate(torsoRings,v*.82+.16),t=v;
  const outer=p[3]*.86,inner=3+12*Math.exp(-t*9);
  const x=side*(inner+(outer-inner)*u),y=p[1];
  const z=p[2]+p[4]*Math.sqrt(Math.max(0,1-(x/p[3])**2))+2;
  const sag=1.1*Math.sin(t*23+u*3)*Math.sin(t*Math.PI);
  return [p[0]+x,y+u*3,z+sag+1.4];
 },36,72,side===1?'#b5a17c':'#a58e69');
}
vestPanel(-1);vestPanel(1);
// Edge binding and zipper have fabric-scale detail, not oversized silver clasps.
curve([[-23,-316,9],[-16,-297,20],[-5,-277,23],[-5,-224,21]],1.05,'#75694f');
curve([[4,-317,11],[9,-296,22],[3,-273,24],[3,-224,21]],1.05,'#d1ba8c');
rod([-1,-279,25],[-1,-225,23],.75,'#5f6557');
for(let i=0;i<21;i++)rod([-2,-277+i*2.4,25],[0,-277+i*2.4,25],.24,'#b9b49b','metal');
box(-2,-273,27,3,6,1,'#98a494');
// Slightly asymmetric, soft pockets that lie on the curved chest.
for(const [x,y,w,h,z] of [[-21,-279,10,12,21],[20,-277,10,14,23],[-18,-242,10,10,22],[17,-241,11,10,23]]){
 loft([[x,y-h,z-2,w-2,.8],[x,y-h+3,z,w,2],[x,y+h-3,z,w,2.3],[x,y+h,z-1,w-2,.8]],'#9d8b69','fabric',.025);
 curve([[x-w+1,y-h+3,z+2],[x-2,y-h+6,z+3],[x+4,y-h+6,z+3],[x+w-1,y-h+3,z+2]],.8,'#c3ac81');
 rod([x-w+1,y-h+5,z+2],[x-w+1,y+h-2,z+2],.35,'#c9b68e');
 rod([x-w+2,y+h-2,z+2],[x+w-2,y+h-2,z+2],.4,'#c9b68e');
 solid(x,y-h+4,z+4,1.35,1.3,.6,'#626d60',0,'metal');
}
curve([[-25,-222,10],[-12,-217,23],[13,-217,24],[25,-223,11]],1.3,'#687057');
// A short open collar frames the neck without the old rigid cylinder.
sph([-13,-328,1],[8,12,8],skin,'skin');
surface((u,v)=>{const a=u*Math.PI*2;return [-12+Math.cos(a)*(10+v*5),-331+v*14,Math.sin(a)*(9+v*5)];},40,12,'#244e56');
curve([[-24,-328,2],[-20,-325,10],[-15,-319,15],[-9,-314,18]],1,'#6d9390');

// Head: one anatomical surface, with integrated cheeks, eye sockets, nose and chin.
// Separate facial overlays are attached to that exact surface to avoid floating features.
const yaw=-.90,hy=-355,hx=-16,hz=1;
const face=p=>[hx+p[0]*Math.cos(yaw)+p[2]*Math.sin(yaw),hy+p[1],hz-p[0]*Math.sin(yaw)+p[2]*Math.cos(yaw)];
const headRings=[[0,-28,-1,3,4],[0,-25,-1,12,13],[0,-19,-1,17,17],[0,-11,0,18.2,18],[0,-3,0,18.4,18],[0,5,0,17.4,17],[0,12,-1,15.8,15],[0,19,0,12,12],[0,23,1,7,8],[0,25,0,1,2]];
const gauss=(x,y,cx,cy,sx,sy)=>Math.exp(-(((x-cx)/sx)**2+((y-cy)/sy)**2));
function facialRelief(x,y){
 return 3.8*gauss(x,y,0,-1,3.2,10)+5.2*gauss(x,y,0,6,3.3,3.0)
  +1.5*(gauss(x,y,-9,3,6,6)+gauss(x,y,9,3,6,6))
  -1.5*(gauss(x,y,-7,-5,5,2.7)+gauss(x,y,7,-5,5,2.7))
  +2.0*gauss(x,y,0,14.5,6,2.5)+2*gauss(x,y,0,20,7,3);
}
function headSection(y){
 let a=0,b=1;for(let i=0;i<18;i++){const m=(a+b)/2;if(interpolate(headRings,m)[1]<y)a=m;else b=m;}
 return interpolate(headRings,(a+b)/2);
}
function fz(x,y){const p=headSection(y);return p[2]+p[4]*Math.sqrt(Math.max(.001,1-(x/p[3])**2))+facialRelief(x,y)*Math.max(0,1-(x/p[3])**2)**2;}
function facialPoint(x,y,offset=.12){return face([x,y,fz(x,y)+offset]);}
function facialCurve(points,r,col,offset=.15){curve(points.map(p=>facialPoint(p[0],p[1],offset)),r,col,'skin');}
surface((u,v)=>{
 const p=interpolate(headRings,v),a=u*Math.PI*2,x=Math.cos(a)*p[3],front=Math.max(0,Math.sin(a));
 return face([x,p[1],p[2]+Math.sin(a)*p[4]+facialRelief(x,p[1])*front**4]);
},112,120,skin,'skin');
// Neat sideburn and a properly recessed ear.
sph(face([17,-1,-1]),[3.1,6.3,3.5],'#c99b7b','skin',yaw);
sph(face([18.8,-1,1]),[1.3,3.9,1.4],'#a77b63','skin',yaw);
curve([[18,-6,1],[21,-6,2],[21,3,2],[18,4,2]].map(face),.65,'#e0b392','skin');
surface((u,v)=>{const a=.02+u*3.0,p=interpolate(headRings,.1+v*.30);return face([Math.cos(a)*p[3]*1.018,p[1],p[2]-Math.sin(a)*p[4]*1.018]);},48,24,'#303b38');
curve([[17,-17,4],[18,-11,4],[17,-7,6],[17,-4,6]].map(face),.85,'#38403b');
// Almond eyelids with subdued sclera: adult scale and soft, concentrated gaze.
for(const x of [-7.4,7.4]){
 surface((u,v)=>{const xx=x+(u-.5)*6.8,yy=-5+Math.sin(u*Math.PI)*(v-.5)*1.65;return facialPoint(xx,yy,.22);},24,8,'#aeb7a9','skin');
 sph(facialPoint(x-.8,-5,.65),[.9,.82,.40],'#354841','skin',yaw);
 sph(facialPoint(x-1,-5.3,1),[.20,.22,.18],'#d8dcca','skin',yaw);
 facialCurve([[x-3.4,-5],[x-1,-6.3],[x+1.4,-6.3],[x+3.4,-5]],.46,'#635b4d',.5);
 facialCurve([[x-3,-4.6],[x-1,-3.9],[x+1.5,-4.0],[x+3,-4.9]],.28,'#b88a70',.45);
 facialCurve([[x-3.9,-9.7],[x-1.5,-10.9],[x+1.3,-10.5],[x+3.3,-9.5]],.80,'#4a4b40',.35);
}
// Nose alae and nostril shadows follow the surface; lips sit on the muzzle.
for(const s of [-1,1])facialCurve([[s*1.6,7.2],[s*2.1,8.2],[s*3.2,8.1],[s*3.7,7.3]],.35,'#946e59');
facialCurve([[-5.5,14.4],[-2,14.2],[2,14.7],[5.4,14.1]],.5,'#926a57',.18);
facialCurve([[-3.9,15.4],[-1,16.2],[1.9,16.1],[4,15.2]],.5,'#d9ae91',.2);
// Fine stubble breaks the mannequin-like smoothness without a painted beard shape.
for(let i=0;i<280;i++){
 const x=(rand()-.5)*29,y=8+rand()*15,p=headSection(y);
 if(Math.abs(x)>p[3]*.91||Math.abs(x)<6&&y<18)continue;
 const point=facialPoint(x,y,.16),end=facialPoint(x+.13,y+.24,.18);
 rod(point,end,.12,'#8b806b','skin');
}
// Outdoor cap: full curved bill extending in front, matte panels and fine stitches.
loft([[0,-36,-2,1,2],[0,-35,-2,9,11],[0,-31,-2,15,17],[0,-25,-1,19,20],[0,-21,0,19,20]],'#bb9a59','fabric',0,face);
surface((u,v)=>{
 const a=(u-.5)*2.55,rad=20+v*17;
 return face([Math.sin(a)*(19+v*2),-21+v*2+Math.sin(a)**2*2.4,Math.cos(a)*rad]);
},56,18,'#c4a268');
curve([[-18,-20,12],[-13,-17,38],[12,-17,38],[18,-20,12]].map(face),.75,'#826b44');
curve([[-17,-20,14],[-11,-18,36],[11,-18,36],[17,-20,14]].map(face),.28,'#e0c28a');
for(const s of [-1,1])curve([[s*17,-24,8],[s*16,-32,9],[s*7,-36,8],[0,-36,-2]].map(face),.35,s>0?'#99834f':'#d2b67d');
sph(face([0,-36,-2]),[1.5,.9,1.5],'#99834f','fabric',yaw);
// Small fabric badge without letters.
surface((u,v)=>face([(u-.5)*7,-28+(v-.5)*4.4,19.4]),12,8,'#496764');

// Near sleeve: smooth elbow, narrowing wrist, a deliberate diagonal forearm.
tube([[27,-303,7,10,11],[36,-288,10,13,13],[41,-267,16,12,12],[35,-256,29,11,11],[17,-258,37,10,10],[-4,-256,43,8,8],[-23,-262,46,7,7]],shirt,.04);
curve([[39,-276,26],[35,-271,31],[32,-269,36],[29,-267,39]],.7,'#6b928e');
curve([[34,-252,37],[23,-252,45],[11,-258,48],[3,-262,49]],.8,'#214b53');
curve([[32,-250,36],[23,-250,43],[12,-256,47],[5,-260,49]],.35,'#729992');
tube([[-22,-262,46,7.1,7.1],[-28,-264,47,6.6,6.6]],'#254b52',0);
// One hand holds the rod seat and the other turns the spinning reel handle.
rod([-94,-282,35],[-6,-250,50],3.1,'#aa9169');
rod([-67,-272,41],[-43,-263,45],3.3,'#293e40','metal');
for(let i=0;i<11;i++)rod([-92+i*2,-282+i*.72,38],[-92+i*2,-280+i*.72,39],.3,'#816c4f');
sph([-35,-263,49],[8,5,4.6],skin,'skin',-.35);
for(let i=0;i<4;i++){
 curve([[-43+i*3,-266,50],[-44+i*3,-263,55],[-42+i*3,-257,54],[-40+i*3,-257,50]],1.25,'#d3a284','skin');
 rod([-42+i*3,-260,55],[-41+i*3,-260,55],.22,'#a97e64','skin');
}
curve([[-29,-266,49],[-31,-269,52],[-36,-269,53],[-39,-266,53]],2,'#deb293','skin');
sph([-82,-260,24],[6.4,5.3,5],skin,'skin',-.3);
for(let i=0;i<4;i++)curve([[-88+i*2.8,-263,25],[-89+i*2.8,-260,30],[-87+i*2.8,-256,30],[-86+i*2.8,-257,26]],1.15,'#c4987a','skin');
rod([-55,-266,43],[-56,-253,44],1.7,'#879b97','metal');
sph([-58,-247,44],[6.5,8,5.5],'#2c434a','metal');
sph([-65,-255,46],[7.5,5.2,5],'#afbbb0','metal');ellipse(-65,-255,52,7,4.5,'#dbdbc3',.6);
for(let i=0;i<4;i++)rod([-70,-257+i*1.6,51],[-60,-257+i*1.6,51],.35,'#b4ad8e','metal');
curve([[-72,-253,48],[-78,-267,50],[-60,-270,53],[-58,-254,51]],.65,'#b9c7bb','metal');
rod([-58,-244,50],[-70,-241,51],1.1,'#a4b4ab','metal');rod([-70,-241,51],[-81,-257,29],1.1,'#a4b4ab','metal');
sph([-82,-259,27],[2.2,4.7,2.6],'#294046');
const rodPoints=[[-94,-282,35],[-161,-311,33],[-229,-330,29],[-289,-327,27]],guide=[];
function bez(points,t){const q=1-t;return points[0].map((v,k)=>q*q*q*v+3*q*q*t*points[1][k]+3*q*t*t*points[2][k]+t*t*t*points[3][k]);}
curve(rodPoints,1,'#233b42','metal');
for(const t of [.07,.28,.49,.7,.9]){const p=bez(rodPoints,t);ellipse(p[0],p[1]+2,p[2]+2,1.8,1.6,'#91a5a2',.35);guide.push([p[0],p[1]+3.2,p[2]+2]);}
let prev=[-65,-258,52];for(const g of guide){rod(prev,g,.23,'#bdc9be');prev=g;}rod(prev,rodPoints[3],.23,'#bdc9be');
curve([rodPoints[3],[-290,-245,27],[-286,-100,25],[-285,-15,25]],.28,'#b1c3bf');

// Reed clumps grow from the same shore plane as the character and equipment.
for(let i=0;i<24;i++){
 const x=168+rand()*100,y=30+rand()*35;
 curve([[x,y,45],[x-8,y-16,45],[x-10+rand()*20,y-28,45],[x-18+rand()*32,y-36-rand()*25,45]],.75,['#6a8370','#8e9b78','#526d65'][i%3]);
}
// Simple lantern resting on rock: warm highlight is localized to the object.
box(185,-31,35,17,28,4,'#364b4c');box(189,-27,37,9,19,2,'#e4b366');
curve([[185,-31,40],[181,-49,40],[205,-49,40],[202,-31,40]],1.2,'#91a09b','metal');
solid(194,-32,41,12,3,5,'#40534f');solid(194,-2,41,12,3,5,'#344746');
// Supersampling provides smooth edges at native display sizes.
const out=Buffer.alloc(width*height*3);
for(let y=0;y<height;y++)for(let x=0;x<width;x++)for(let k=0;k<3;k++){
 let sum=0;for(let yy=0;yy<SS;yy++)for(let xx=0;xx<SS;xx++)sum+=rgba[((y*SS+yy)*W+x*SS+xx)*3+k];out[(y*width+x)*3+k]=Math.round(sum/(SS*SS));
}
const target='.hero-refine-20261207/shore-refined-'+(mobile?'mobile':'wide')+'.ppm';
fs.writeFileSync(target,Buffer.concat([Buffer.from(`P6\n${width} ${height}\n255\n`),out]));console.log(target,width,height);
