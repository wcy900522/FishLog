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
const pants='#414e43',shirt='#285c63',skin='#c99b7b',vest='#aa946b',seam='#c4b080';
// Stable weight-bearing stance: uninterrupted leg shape, articulated knee and ankle.
loft([[-17,-209,-7,19,17],[-21,-186,-8,21,19],[-26,-150,-9,18,17],[-32,-112,-5,15,15],[-36,-92,-2,16,14],[-37,-66,0,13,12],[-39,-33,1,11,10]],pants,'fabric',.018);
loft([[16,-209,1,20,18],[22,-180,0,21,19],[24,-145,4,18,16],[21,-111,7,16,14],[24,-91,7,17,14],[29,-62,7,13,12],[31,-30,8,11,10]],'#485346','fabric',.022);
// Side cargo pockets, knee seams and quiet fabric folds.
for(const [x,y,z] of [[-38,-166,8],[32,-167,15]]){
 loft([[x,y-16,z,9,1],[x,y-13,z+2,10,3],[x,y+12,z+2,10,3],[x,y+15,z,8,1]],'#3b473b','fabric');
 rod([x-8,y-10,z+6],[x+8,y-10,z+6],.65,'#68705a');rod([x-8,y+12,z+4],[x+8,y+12,z+4],.45,'#65705c');
 box(x-2,y-13,z+7,4,3,1,'#81806a');
}
for(const [x,y,z] of [[-31,-113,10],[22,-112,22]]){
 curve([[x-12,y-7,z],[x-6,y-4,z+3],[x+4,y-3,z+3],[x+12,y-6,z]],.65,'#65715c');
 curve([[x-11,y+7,z],[x-2,y+3,z+3],[x+5,y+5,z+2],[x+13,y+3,z]],.8,'#323f37');
}
for(const [x,z] of [[-39,0],[31,8]]){
 // Soft contact shadow without a pedestal.
 solid(x-4,5,-8,29,4,1,'#23363a');
 loft([[x,-37,z,12,10],[x,-30,z+1,13,12],[x-2,-17,z+3,15,14],[x-9,-8,z+6,24,17],[x-9,-3,z+5,24,18]],'#394247','fabric');
 loft([[x-9,-3,z+5,25,18],[x-9,0,z+5,25,18],[x-9,2,z+4,24,17]],'#1f2d31');
 curve([[x-28,-7,z+10],[x-18,-11,z+19],[x+6,-10,z+18],[x+13,-4,z+8]],.8,'#68716e');
 for(let i=0;i<4;i++){
  const y=-28+i*5,zz=z+14+(i>1?4:0);
  rod([x-8,y,zz],[x+4,y+4,zz],.7,'#9b9d88');rod([x+5,y,zz],[x-7,y+4,zz],.7,'#8c927f');
  solid(x-9,y,z+15,1.3,1,1,'#74847e',0,'metal');solid(x+6,y,z+15,1.3,1,1,'#74847e',0,'metal');
 }
 for(let i=0;i<8;i++)rod([x-29+i*6,-2,z+18],[x-29+i*6,1,z+18],1,'#46524e');
}
// Pelvis, tailored waist and jacket. No visible ball/socket limb joints.
loft([[0,-224,-2,26,17],[0,-217,-2,31,17],[0,-210,-3,32,16],[0,-207,-4,31,14]],pants);
loft([[-10,-326,-4,13,10],[-5,-313,-2,32,20],[0,-301,0,41,22],[0,-277,0,40,24],[0,-250,1,35,23],[0,-225,0,29,20],[0,-217,0,29,19]],shirt,'fabric',.027);
// Far sleeve and forearm, natural elbow bend toward the reel.
loft([[-33,-306,-9,9,10],[-40,-294,-9,13,12],[-45,-278,-8,13,12],[-51,-258,-4,12,11],[-58,-251,3,11,10],[-68,-253,8,9,9],[-79,-260,14,8,7]],'#254d55','fabric',.012);
// A fitted vest front, split at the zipper, textured cloth rather than plastic armor.
loft([[-8,-315,7,22,12],[-3,-306,8,34,18],[0,-281,8,35,19],[0,-249,8,31,19],[0,-226,8,27,15]],vest,'fabric',.007);
rod([-5,-311,22],[-2,-228,25],1.6,'#5b5d49');
for(let i=0;i<20;i++)rod([-5,-307+i*3.7,25],[-1,-307+i*3.7,26],.42,'#c9c1a0','metal');
box(-4,-289,28,4,9,1,'#b9b9a2');
// Collar, shoulder webbing and stitched edges follow the garment surface.
loft([[-11,-333,-1,12,10],[-10,-327,0,15,12],[-10,-320,1,16,13]],'#23464c');
rod([-24,-309,23],[-27,-285,25],3.1,'#777b5d');rod([21,-305,24],[23,-281,26],3.1,'#71775b');
rod([-25,-306,27],[-27,-286,28],.6,seam);rod([20,-302,28],[22,-283,29],.6,seam);
for(const [x,y,w,h] of [[-20,-272,12,16],[17,-273,11,15],[-17,-241,11,10],[16,-242,11,10]]){
 loft([[x,y-h,26,w-1,1],[x,y-h+2,28,w,2],[x,y+h-2,28,w,2.7],[x,y+h,26,w-1,1]],'#968461');
 rod([x-w+2,y-h+4,32],[x+w-2,y-h+4,32],.7,'#d4bd82');
 rod([x-w+1,y-h+5,30],[x-w+1,y+h-3,30],.45,'#c5b17e');
 rod([x-w+2,y+h-2,30],[x+w-2,y+h-2,30],.45,'#c5b17e');
 box(x-2,y-h+1,33,4,5,1,'#4f5a4b');
}
rod([-25,-224,12],[25,-224,18],2.6,'#384b42');box(-3,-227,25,9,6,1,'#989c7e');box(-1,-226,27,5,3,1,'#34483f');
// Fine accessory loop and modest hemostat (not a pile of equipment).
ellipse(25,-269,30,3,4,'#7a8c88',.7);rod([25,-264,30],[27,-246,30],.8,'#98aaa5','metal');
// Neck and anatomically shaped adult head, turned toward the line.
sph([-12,-335,0],[9,11,9],skin,'skin');
const yaw=-.72,hy=-358,hx=-15,hz=1;
const face=p=>[hx+p[0]*Math.cos(yaw)+p[2]*Math.sin(yaw),hy+p[1],hz-p[0]*Math.sin(yaw)+p[2]*Math.cos(yaw)];
function faceSolid(p,r,col,mat='skin'){sph(face(p),r,col,mat,yaw);}
function faceLine(a,b,r,col){rod(face(a),face(b),r,col,'skin');}
function faceCurve(p,r,col){curve(p.map(face),r,col,'skin');}
loft([[0,-28,0,5,7],[0,-25,0,15,16],[0,-18,0,19,19],[0,-8,0,20,20],[0,1,-1,20,19],[0,9,-1,18,17],[0,17,-1,14,14],[0,22,-2,8,10],[0,23,-3,2,3]],skin,'skin',0,face);
// Hair mass, sideburns and ear with natural inner folds.
faceSolid([6,-19,-5],[16,8,15],'#33352f','fabric');
faceSolid([19,-2,0],[3.5,7,4],skin);faceSolid([21,-2,2],[1.8,4.5,1.1],'#a4765e');
faceCurve([[20,-6,3],[23,-7,3],[23,2,3],[20,3,3]],.55,'#d1a789');
faceLine([18,-13,4],[19,-4,5],1.25,'#3f3e32');
// Subtle orbital shadows, narrow adult eyes, upper lid and eyebrows.
for(const x of [-8,8]){
 faceSolid([x,-5,18.8],[4.1,1.7,1.3],'#ab8062');
 faceSolid([x,-5.1,20.1],[3.15,.85,.6],'#c9c7ad');
 faceSolid([x-1,-5,20.8],[.95,.85,.5],'#343f36');
 faceSolid([x-1.25,-5.35,21.2],[.32,.32,.2],'#c9d5c2');
 faceCurve([[x-3.5,-5.1,20.5],[x-1,-6.1,21.2],[x+2,-6.1,21.1],[x+3.3,-5.1,20.3]],.45,'#635445');
 faceCurve([[x-4,-10,18.8],[x-2,-11.4,19.8],[x+2,-10.9,19.9],[x+4,-9.4,19]],.85,'#5b5142');
}
// Nose bridge, tip and alae are one restrained profile, not a round toy nose.
faceSolid([0,-.5,20],[2.5,6.8,3.1],'#c69876');faceSolid([0,5.7,23.1],[3.0,2.4,2.8],'#d0a27e');
faceSolid([-2.6,6.6,20.6],[1.7,1.5,1.8],'#bb8d6c');faceSolid([2.6,6.6,20.6],[1.7,1.5,1.8],'#b98b69');
faceLine([-2.8,7.5,21.6],[-1.1,7.7,23],.45,'#7a5c47');faceLine([1.5,7.5,23],[3,7.4,21.7],.4,'#805e48');
// Restrained neutral mouth, defined adult chin, no exaggerated smile.
faceCurve([[-6.5,14.2,14.8],[-2.8,14.8,17.9],[2.9,14.8,18.2],[6.4,14.1,15.5]],.65,'#8e6857');
faceCurve([[-5.1,15.2,15.7],[-1.9,16.4,17.4],[1.9,16.4,17.7],[5.2,15,16]],.55,'#c29579');
faceCurve([[-10,7,14],[-8,9,16],[-8,11,16],[-7,12,15.5]],.35,'#b18468');
// Structured cap: fabric crown, curved flat bill, panel seams and unlettered fish mark.
loft([[0,-38,-1,2,2],[0,-36,-1,11,12],[0,-31,-1,18,19],[0,-25,0,21,22],[0,-22,0,21,22]],'#b89650','fabric',0,face);
faceCurve([[-19,-23,10],[-10,-22,23],[10,-22,23],[19,-23,10]],.8,'#746b45');
surface((u,v)=>{const a=(u-.5)*2.7,rad=21+v*14;return face([Math.sin(a)*22*(.85+.12*v),-23+v*.8-v*v*2,Math.cos(a)*rad]);},40,12,'#c1a05c');
faceCurve([[-20,-26,6],[-18,-35,7],[-10,-39,8],[0,-38,1]],.45,'#d5bc7b');
faceCurve([[19,-26,9],[16,-34,12],[9,-39,9],[0,-38,1]],.45,'#8f7c4a');
faceSolid([0,-38.6,-1],[2,1.5,2],'#a5884b','fabric');
faceSolid([-1,-29,20],[4.3,1.7,.5],'#375c5c','fabric');faceLine([2,-29,20],[4,-31,19.5],.65,'#375c5c');faceLine([2,-29,20],[4,-27,21],.65,'#375c5c');
// Near arm: integrated shoulder -> bent elbow -> forearm; visible tailored creases.
loft([[31,-304,8,9,11],[38,-294,11,14,13],[41,-278,15,14,13],[40,-260,22,13,12],[31,-251,32,12,11],[16,-253,37,10,10],[-3,-258,40,9,9],[-23,-265,42,8,7]],'#2c6067','fabric',.024);
curve([[40,-271,29],[35,-267,33],[33,-264,37],[29,-260,42]],.7,'#47777c');
curve([[33,-248,40],[20,-249,47],[3,-253,50],[-15,-260,48]],.7,'#1a4850');
rod([-23,-266,41],[-26,-266,43],8.2,'#1d4850');rod([-26,-269,47],[-27,-262,49],.6,'#597f7c');
// Rod handle and two hands: far hand on reel handle, near hand around rod seat.
rod([-91,-277,34],[-10,-248,51],3.4,'#a68c62');rod([-70,-269,40],[-45,-260,45],3.7,'#364647','metal');
sph([-81,-263,24],[8,6.7,6],skin,'skin',-.4);
for(let i=0;i<4;i++)rod([-88+i*3,-266,27],[-88+i*3,-260,30],1.55,'#bc8d6a','skin');
sph([-33,-267,48],[9,6.2,5.4],skin,'skin',-.3);
for(let i=0;i<4;i++){
 curve([[-41+i*3,-271,52],[-42+i*3,-267,56],[-40+i*3,-262,55],[-38+i*3,-263,51]],1.45,'#c79875','skin');
}
rod([-30,-272,51],[-37,-275,53],2.3,'#d2a482','skin');
// Reel: stem, body, horizontal spool with rim and curved bail, cranked handle.
rod([-54,-263,42],[-55,-250,44],2.0,'#778b88','metal');sph([-58,-245,44],[7,10,6],'#344b51','metal');
sph([-66,-253,46],[8,6,5.5],'#9eada4','metal');ellipse(-66,-253,53,7,5,'#d3d4bc',.75);
for(let i=0;i<4;i++)rod([-71,-256+i*2,51],[-61,-256+i*2,51],.4,'#c2ba9c','metal');
curve([[-73,-251,49],[-79,-265,50],[-61,-268,54],[-59,-252,52]],.7,'#b5c1b9','metal');
rod([-58,-241,50],[-69,-237,52],1.3,'#9cacaa','metal');rod([-69,-237,52],[-80,-256,29],1.2,'#9cacaa','metal');sph([-81,-260,27],[2.7,6,3],'#263f44');
// Rod and aligned guide rings; fine line starts at spool and follows guides.
const rodPoints=[[-90,-277,34],[-152,-308,32],[-227,-330,29],[-289,-327,27]],guide=[];
function bez(points,t){const q=1-t;return points[0].map((v,k)=>q*q*q*v+3*q*q*t*points[1][k]+3*q*t*t*points[2][k]+t*t*t*points[3][k]);}
curve(rodPoints,1.15,'#1e383e','metal');
for(const t of [.07,.28,.49,.7,.9]){const p=bez(rodPoints,t);ellipse(p[0],p[1]+2,p[2]+2,2.1,1.8,'#8b9f9f',.45);guide.push([p[0],p[1]+3.5,p[2]+2])}
let prev=[-66,-257,53];for(const g of guide){rod(prev,g,.28,'#b9c6be');prev=g;}rod(prev,rodPoints[3],.28,'#b9c6be');
curve([rodPoints[3],[-290,-245,27],[-286,-100,25],[-285,-15,25]],.32,'#b1c3bf');
// Reed clumps grow from the same shore plane as the character and equipment.
for(let i=0;i<24;i++){
 const x=168+rand()*100,y=30+rand()*35;
 curve([[x,y,45],[x-8,y-16,45],[x-10+rand()*20,y-28,45],[x-18+rand()*32,y-36-rand()*25,45]],.75,['#6a8370','#8e9b78','#526d65'][i%3]);
}
// Simple lantern resting on rock: warm highlight is localized to the object.
box(185,-31,35,17,28,4,'#364b4c');box(189,-27,37,9,19,2,'#e4b366');
curve([[185,-31,40],[181,-49,40],[205,-49,40],[202,-31,40]],1.2,'#91a09b','metal');
solid(194,-32,41,12,3,5,'#40534f');solid(194,-2,41,12,3,5,'#344746');
// Box-filter supersampling; the JPEG/WebP encoder never sees jagged procedural edges.
const out=Buffer.alloc(width*height*3);
for(let y=0;y<height;y++)for(let x=0;x<width;x++)for(let k=0;k<3;k++){
 let sum=0;for(let yy=0;yy<SS;yy++)for(let xx=0;xx<SS;xx++)sum+=rgba[((y*SS+yy)*W+x*SS+xx)*3+k];out[(y*width+x)*3+k]=Math.round(sum/(SS*SS));
}
const target='.hero-adult-20261204/shore-adult-'+(mobile?'mobile':'wide')+'.ppm';
fs.writeFileSync(target,Buffer.concat([Buffer.from(`P6\n${width} ${height}\n255\n`),out]));console.log(target,width,height);
