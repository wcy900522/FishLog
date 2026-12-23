/* Native horizontal viewport. No data loading, touch interception or carousel dependency. */
(() => {
 'use strict';
 window.AnglrTimeline=class {
  constructor(track,{previous,next,onSelect}) {
   this.track=track;this.previous=previous;this.next=next;this.onSelect=onSelect;
   this.media=matchMedia('(prefers-reduced-motion: reduce)');this.index=0;this.positions=[];this.frame=0;this.edgeFrame=0;this.drag=null;this.suppressClick=false;
   previous.addEventListener('click',()=>this.page(-1));next.addEventListener('click',()=>this.page(1));
   track.addEventListener('scroll',()=>this.queueEdges(),{passive:true});
   track.addEventListener('click',e=>{
    if(this.suppressClick){e.preventDefault();e.stopPropagation();this.suppressClick=false;return;}
    const button=e.target.closest('[data-index]');if(button&&track.contains(button))this.onSelect(Number(button.dataset.index));
   },true);
   track.addEventListener('keydown',e=>{
    this.suppressClick=false;
    if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key)||!this.buttons.length)return;
    e.preventDefault();this.stop();
    const i=e.key==='Home'?0:e.key==='End'?this.buttons.length-1:Math.max(0,Math.min(this.buttons.length-1,this.index+(e.key==='ArrowRight'?1:-1)));
    this.onSelect(i);this.buttons[i].focus({preventScroll:true});
   });
   track.addEventListener('wheel',e=>{
    this.stop();
    // Trackpads and normal vertical wheel scrolling keep native behavior.
    if(!e.shiftKey||Math.abs(e.deltaX)>=Math.abs(e.deltaY))return;
    const delta=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?track.clientWidth:1);
    if((delta<0&&track.scrollLeft<=1)||(delta>0&&track.scrollLeft>=this.max-1))return;
    e.preventDefault();track.scrollLeft+=delta;
   },{passive:false});
   track.addEventListener('pointerdown',e=>{
    this.stop();this.suppressClick=false;
    if(e.pointerType!=='mouse'||e.button!==0||this.max<=0)return;
    this.drag={id:e.pointerId,start:e.clientX,last:e.clientX,scroll:track.scrollLeft,time:performance.now(),velocity:0,moved:false};
   });
   track.addEventListener('pointermove',e=>{
    const d=this.drag;if(!d||e.pointerId!==d.id)return;
    const delta=e.clientX-d.start;
    if(!d.moved&&Math.abs(delta)<6)return;
    if(!d.moved){d.moved=true;track.setPointerCapture(d.id);track.classList.add('is-dragging');}
    e.preventDefault();const now=performance.now(),dt=Math.max(8,now-d.time);
    d.velocity=Math.max(-2.5,Math.min(2.5,(d.last-e.clientX)/dt));d.last=e.clientX;d.time=now;
    track.scrollLeft=d.scroll-delta;
   });
   const finish=(e,cancelled=false)=>{
    const d=this.drag;if(!d||e.pointerId!==d.id)return;
    this.drag=null;this.suppressClick=d.moved;
    if(track.hasPointerCapture(d.id))track.releasePointerCapture(d.id);
    track.classList.remove('is-dragging');
    if(d.moved){
     if(!cancelled&&!this.media.matches&&performance.now()-d.time<100)this.coast(d.velocity);
     else this.snap();
    }
   };
   track.addEventListener('pointerup',e=>finish(e));track.addEventListener('pointercancel',e=>finish(e,true));
   track.addEventListener('lostpointercapture',e=>finish(e,true));
   track.addEventListener('pointerleave',e=>{if(this.drag&&!this.drag.moved)finish(e,true);});
   this.resize=new ResizeObserver(()=>{this.measure();this.reveal(this.index,true);});this.resize.observe(track);
   document.addEventListener('visibilitychange',()=>{if(document.hidden)this.stop();});
   window.addEventListener('blur',()=>this.stop());
   this.media.addEventListener('change',()=>{this.stop();this.snap();});
   this.refresh();
  }
  get max(){return Math.max(0,this.track.scrollWidth-this.track.clientWidth);}
  get buttons(){return [...this.track.querySelectorAll('[data-index]')];}
  behavior(immediate=false){return immediate||this.media.matches?'instant':'smooth';}
  stop(){
   cancelAnimationFrame(this.frame);this.frame=0;
   const d=this.drag;this.drag=null;
   if(d&&this.track.hasPointerCapture(d.id))this.track.releasePointerCapture(d.id);
   this.track.classList.remove('is-dragging','is-coasting');
  }
  measure(){this.positions=this.buttons.map(b=>({left:b.offsetLeft,width:b.offsetWidth}));this.updateEdges();}
  refresh(index=0){this.stop();this.suppressClick=false;this.measure();this.select(index,true);}
  select(index,immediate=false){
   this.index=index;
   this.buttons.forEach((b,i)=>{b.setAttribute('aria-pressed',String(i===index));b.tabIndex=i===index?0:-1;});
   this.reveal(index,immediate);
  }
  reveal(index,immediate=false){
   const p=this.positions[index];if(!p)return;
   const start=this.track.scrollLeft,end=start+this.track.clientWidth;
   if(p.left<start+8||p.left+p.width>end-8)this.track.scrollTo({left:Math.max(0,Math.min(this.max,p.left-(this.track.clientWidth-p.width)/2)),behavior:this.behavior(immediate)});
   this.queueEdges();
  }
  page(direction){this.stop();this.track.scrollBy({left:direction*this.track.clientWidth*.75,behavior:this.behavior()});}
  snap(){
   if(!this.positions.length)return;
   const left=this.track.scrollLeft;
   const closest=this.positions.reduce((a,b)=>Math.abs(b.left-left)<Math.abs(a.left-left)?b:a);
   this.track.scrollTo({left:Math.max(0,Math.min(this.max,closest.left)),behavior:this.behavior()});this.queueEdges();
  }
  coast(velocity){
   if(Math.abs(velocity)<.08){this.snap();return;}
   this.track.classList.add('is-coasting');let last=performance.now(),started=last;
   const tick=now=>{
    const dt=Math.min(32,now-last);last=now;velocity*=Math.exp(-dt/135);
    this.track.scrollLeft+=velocity*dt;
    if(Math.abs(velocity)<.035||now-started>600||this.track.scrollLeft<=0||this.track.scrollLeft>=this.max){this.stop();this.snap();return;}
    this.frame=requestAnimationFrame(tick);
   };
   this.frame=requestAnimationFrame(tick);
  }
  queueEdges(){if(!this.edgeFrame)this.edgeFrame=requestAnimationFrame(()=>{this.edgeFrame=0;this.updateEdges();});}
  updateEdges(){
   const start=this.max<=1||this.track.scrollLeft<=1,end=this.max<=1||this.track.scrollLeft>=this.max-1;
   this.previous.disabled=start;this.next.disabled=end;
   this.track.parentElement.classList.toggle('has-earlier',!start);this.track.parentElement.classList.toggle('has-later',!end);
  }
 };
})();
