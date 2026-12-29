// A confetti burst over the page, once for every new video.
export default function({data}){
 if(!data||window.zooParty===data||matchMedia('(prefers-reduced-motion:reduce)').matches)return;
 window.zooParty=data;
 const canvas=document.createElement('canvas'),c=canvas.getContext('2d');
 canvas.style.cssText='position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:999999';
 canvas.width=innerWidth;canvas.height=innerHeight;document.body.append(canvas);
 const colors=['#69edc0','#ff5a78','#ffc846','#50aaff','#c86eff'];
 const bits=Array.from({length:180},(_,i)=>{
   const side=i%2,angle=(side?-115:-65)+(Math.random()-.5)*40,speed=9+Math.random()*14;
   return {x:side?canvas.width:0,y:canvas.height*.85,vx:Math.cos(angle*Math.PI/180)*speed,vy:Math.sin(angle*Math.PI/180)*speed,spin:Math.random()*6,color:colors[i%5]};
 });
 const start=performance.now();
 (function draw(now){
   c.clearRect(0,0,canvas.width,canvas.height);
   for(const b of bits){
     b.x+=b.vx;b.y+=b.vy;b.vy+=.28;b.vx*=.985;b.vy*=.985;b.spin+=.2;
     c.save();c.translate(b.x,b.y);c.rotate(b.spin);c.fillStyle=b.color;c.fillRect(-4,-6,8,12*Math.abs(Math.cos(b.spin))+2);c.restore();
   }
   if(now-start<3500)requestAnimationFrame(draw);else canvas.remove();
 })(start);
}
