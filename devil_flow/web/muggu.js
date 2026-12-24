// A muggu: dots on a floor, and one line of powder that goes round every dot and meets itself.
// The line is worked out, not drawn by hand, so each company, server and person gets one of their own.
// Kept free of names from the other files: everything is inside Muggu.
const Muggu=(()=>{
  const rng=seed=>{let s=2166136261;for(const c of String(seed))s=Math.imul(s^c.charCodeAt(0),16777619);
    return()=>{s=Math.imul(s^s>>>15,s|1);s^=s+Math.imul(s^s>>>7,s|61);return((s^s>>>14)>>>0)/4294967296}};
  const SHAPES={
    one:['1'],two:['11'],pair:['1','1'],
    four:['11','11'],plus:['010','111','010'],
    oblong:['111','111'],tall:['11','11','11'],nine:['111','111','111'],step:['110','111','011'],bow:['101','111','101'],hut:['010','111','111'],
    small:['0110','1111','1111','0110'],
    star:['00100','01110','11111','01110','00100'],
    lamp:['0001000','0011100','0111110','1111111','0111110','0011100','0001000'],
    wide:['000010000','000111000','001111100','011111110','111111111','011111110','001111100','000111000','000010000']};
  // Corner of a cell: which two of its sides it joins. 0 top, 1 right, 2 bottom, 3 left.
  const MID=[[0,-1],[1,0],[0,1],[-1,0]];
  function build(shape,seed){
    const rows=SHAPES[shape],H=rows.length,W=rows[0].length,on=(x,y)=>y>=0&&x>=0&&y<H&&x<W&&rows[y][x]==='1';
    const cells=[];for(let y=0;y<H;y++)for(let x=0;x<W;x++)if(on(x,y))cells.push([x,y]);
    const joints=[];for(const[x,y]of cells){if(on(x+1,y))joints.push([x,y,1]);if(on(x,y+1))joints.push([x,y,2])}
    // Joints that mirror each other get the same turn, so the pattern is even. Fewer mirrors are tried when one line is not found.
    const same=(x,y,s,kind)=>{const X=x*2+(s===1?1:0)-(W-1),Y=y*2+(s===2?1:0)-(H-1),a=Math.abs(X),b=Math.abs(Y);
      if(kind===0)return Math.min(a,b)+','+Math.max(a,b);if(kind===1)return a+','+b;
      return X>0||X===0&&Y>0?X+','+Y:-X+','+-Y};
    const r=rng(seed);let best=null;
    for(let t=0;t<420;t++){
      const pick={},turn={},p=.12+.4*r(),kind=t<120?0:t<280?1:2;
      for(const[x,y,s]of joints){const k=same(x,y,s,kind);if(!(k in pick))pick[k]=r()<p?(r()<.62?'wall':'gate'):'';turn[x+','+y+','+s]=pick[k]}
      const m=walk(on,cells,turn),score=m.loops.length*10-Math.min(m.turns,6);
      if(!best||score<best.score)best={...m,score};
      if(m.loops.length===1&&m.turns>(joints.length>8?3:-1))break}
    // several loops are joined end to end in drawing order; most shapes find a single one
    return{W,H,cells,loops:best.loops,quads:best.quads}}
  function walk(on,cells,turn){
    const at=(x,y,s)=>{ // what happens where cell (x,y) meets its neighbour on side s
      const[dx,dy]=MID[s];if(!on(x+dx,y+dy))return'edge';
      return s===1||s===2?turn[x+','+y+','+s]||'':turn[(x+dx)+','+(y+dy)+','+(s===3?1:2)]||''};
    // A quarter q of a cell joins side q and side q+1.
    const id=(x,y,q)=>x+','+y+','+q;let turns=0;
    const next=(x,y,q,out)=>{ // leaving quarter q of a cell through side `out`: which quarter comes next
      const kind=at(x,y,out),other=q===out?(out+3)%4:out; // the other quarter of this cell on that side
      if(kind==='edge'||kind==='wall')return[x,y,other];
      const[dx,dy]=MID[out],b=(out+2)%4;            // same side seen from the neighbour
      // the neighbour's two quarters on side b are b (clockwise after) and b-1
      const after=q===out; // our quarter lies clockwise after the side
      const straight=after?(b+3)%4:b,cross=after?b:(b+3)%4;
      return[x+dx,y+dy,kind==='gate'?straight:cross]};
    const end=(x,y,s,q)=>{ // point and direction on side s, as quarter q sees it, moving away from the cell's middle side
      const[mx,my]=MID[s],kind=at(x,y,s),after=q===s;
      const tx=-my*(after?1:-1),ty=mx*(after?1:-1); // along the side, towards this quarter
      if(kind==='edge')return{p:[mx*.86,my*.86],t:[tx,ty]};
      if(kind==='wall')return{p:[mx*.86,my*.86],t:[tx,ty]};
      if(kind==='gate')return{p:[mx+tx*.17,my+ty*.17],t:[-mx,-my]};
      return{p:[mx,my],t:[(-mx+tx)*.7071,(-my+ty)*.7071]}};
    const quads={};
    for(const[x,y]of cells)for(let q=0;q<4;q++){
      const a=end(x,y,q,q),b=end(x,y,(q+1)%4,q),d=Math.hypot(a.p[0]-b.p[0],a.p[1]-b.p[1])*.42;
      const o=p=>[x*2+p[0],y*2+p[1]];
      quads[id(x,y,q)]=[o(a.p),o([a.p[0]+a.t[0]*d,a.p[1]+a.t[1]*d]),o([b.p[0]+b.t[0]*d,b.p[1]+b.t[1]*d]),o(b.p)]}
    for(const k in turn)if(turn[k])turns++;
    const seen=new Set,loops=[];
    for(const[x0,y0]of cells)for(let q0=0;q0<4;q0++){
      if(seen.has(id(x0,y0,q0)))continue;
      const loop=[];let x=x0,y=y0,q=q0,from=q0; // enter on side q0, leave on q0+1
      do{seen.add(id(x,y,q));const out=from===q?(q+1)%4:q;
        const c=quads[id(x,y,q)];loop.push(from===q?c:[c[3],c[2],c[1],c[0]]);
        const n=next(x,y,q,out),stay=n[0]===x&&n[1]===y;
        from=stay?out:(out+2)%4;[x,y,q]=n}while(!(x===x0&&y===y0&&q===q0));
      loops.push(loop)}
    return{loops,quads,turns}}
  // Points along the line, a fixed step apart, in cell units (a cell is 2 wide).
  function points(m,step){
    const all=[];for(const loop of m.loops){let left=0,prev=null;
      for(const[a,b,c,d]of loop)for(let i=0;i<=24;i++){const t=i/24,u=1-t;
        const p=[u*u*u*a[0]+3*u*u*t*b[0]+3*u*t*t*c[0]+t*t*t*d[0],u*u*u*a[1]+3*u*u*t*b[1]+3*u*t*t*c[1]+t*t*t*d[1]];
        if(prev){const L=Math.hypot(p[0]-prev[0],p[1]-prev[1]);let s=step-left;
          while(s<=L){all.push(prev[0]+(p[0]-prev[0])*s/L,prev[1]+(p[1]-prev[1])*s/L);s+=step}
          left=(left+L)%step}prev=p}}
    return all}
  const cache={};
  const make=(shape,seed)=>cache[shape+seed]||=build(shape,seed);

  const mix=(h,k)=>{const n=parseInt(h.slice(1),16),f=v=>Math.max(0,Math.min(255,Math.round(k<0?v*(1+k):v+(255-v)*k)));
    return`rgb(${f(n>>16)},${f(n>>8&255)},${f(n&255)})`};
  const shades=h=>[mix(h,-.28),mix(h,-.12),h,h,mix(h,.16),mix(h,.38)];
  // One pinch of powder: a few hundred grains with a thin shadow under them.
  function grain(g,x,y,w,cols,r,n){
    for(let i=0;i<n;i++){const a=r()*6.283,d=(r()+r()-1)*w,s=(.45+r()*.95)*Math.min(1.25,.55+w*.12);
      g.fillStyle=cols[r()*cols.length|0];g.fillRect(x+Math.cos(a)*d,y+Math.sin(a)*d,s,s)}}
  const place=(m,box,pad)=>{const k=(box-2*pad)/(2*Math.max(m.W,m.H));
    return{k,x:(box-k*2*m.W)/2+k,y:(box-k*2*m.H)/2+k}};

  // Pour powder on a canvas. `upto` 0..1 is how much of the line is there; more can be poured later.
  class Floor{
    constructor(canvas,{shape,seed,size,line,dot,fills,width,pad,dpr}){
      this.m=make(shape,seed);this.c=canvas;this.dpr=Math.min(2,dpr||devicePixelRatio||1);this.size=size;
      canvas.width=canvas.height=Math.round(size*this.dpr);canvas.style.width=canvas.style.height=size+'px';
      const g=this.g=canvas.getContext('2d');g.scale(this.dpr,this.dpr);
      this.at=place(this.m,size,pad??size*.05);this.w=width||Math.max(.9,this.at.k*.115);this.r=rng(seed+'p');
      this.line=shades(line);this.shade=line;this.done=0;this.dots(dot||line);
      this.p=points(this.m,Math.max(.6,this.w*.42)/this.at.k);this.n=this.p.length/2;
      if(fills)fills.forEach((f,i)=>f&&this.fill(i,f))}
    xy(i){return[this.at.x+this.p[2*i]*this.at.k,this.at.y+this.p[2*i+1]*this.at.k]}
    dots(col){const cs=shades(col),s=this.at.k*.13;for(const[x,y]of this.m.cells){
      const X=this.at.x+x*2*this.at.k,Y=this.at.y+y*2*this.at.k;
      if(this.size<70){this.g.fillStyle=col;this.g.beginPath();this.g.arc(X,Y,Math.max(1,s*1.1),0,7);this.g.fill()}
      else grain(this.g,X,Y,s*1.25,cs,this.r,70)}}
    pour(from,to){const a=Math.floor(from*this.n),b=Math.floor(to*this.n),{g,w,r}=this,fine=this.size<70;
      if(b<=a)return;
      for(const[wide,col,al]of[[w*2.5,'#000',fine?0:.16],[w*(fine?2:1.5),this.shade,fine?.95:.8]]){
        if(!al)continue;g.globalAlpha=al;g.strokeStyle=col;g.lineWidth=wide;g.lineCap='round';g.beginPath();
        for(let i=Math.max(0,a-1);i<b;i++){const[x,y]=this.xy(i);
          const far=i&&Math.hypot(this.p[2*i]-this.p[2*i-2],this.p[2*i+1]-this.p[2*i-1])>.5;
          const o=wide===w*2.5?w*.35:0;i===Math.max(0,a-1)||far?g.moveTo(x+o,y+o):g.lineTo(x+o,y+o)}
        g.stroke();g.globalAlpha=1}
      if(!fine)for(let i=a;i<b;i++){const[x,y]=this.xy(i);grain(g,x,y,w*1.25,this.line,r,4)}
      this.done=to}
    // A faint row of specks where the powder has yet to go.
    trace(){const{g}=this,gap=Math.max(3,Math.round(6/(this.w*.42)));g.fillStyle=this.shade;g.globalAlpha=.4;for(let i=Math.floor(this.done*this.n);i<this.n;i+=gap){const[x,y]=this.xy(i);g.fillRect(x-.7,y-.7,1.5,1.5)}g.globalAlpha=1}
    region(i){const[x,y]=this.m.cells[i],{k}=this.at,p=new Path2D,X=v=>this.at.x+v[0]*k,Y=v=>this.at.y+v[1]*k;
      for(let q=0;q<4;q++){const[a,b,c,d]=this.m.quads[x+','+y+','+q];
        q?p.lineTo(X(a),Y(a)):p.moveTo(X(a),Y(a));p.bezierCurveTo(X(b),Y(b),X(c),Y(c),X(d),Y(d))}
      p.closePath();return p}
    // Colour poured inside the line round one dot, thicker towards the middle.
    fill(i,col,share=1){const p=this.region(i),{g,r}=this,{k}=this.at,[cx,cy]=this.m.cells[i],X=this.at.x+cx*2*k,Y=this.at.y+cy*2*k,cs=shades(col);
      g.save();g.clip(p);
      if(share===1){const q=g.createRadialGradient(X-k*.25,Y-k*.3,0,X,Y,k*1.15);q.addColorStop(0,mix(col,.22));q.addColorStop(.6,col);q.addColorStop(1,mix(col,-.3));g.globalAlpha=.9;g.fillStyle=q;g.fillRect(X-k*1.3,Y-k*1.3,k*2.6,k*2.6);g.globalAlpha=1}
      if(this.size>=70)for(let n=k*k*1.1*share|0;n--;){const s=.5+r()*1.1;g.fillStyle=cs[r()*6|0];g.globalAlpha=.75;g.fillRect(X+(r()*2-1)*k,Y+(r()*2-1)*k,s,s)}
      g.restore();g.globalAlpha=1}
    // Pour on, a frame at a time. Resolves when the powder has landed.
    run(to,ms,head){const from=this.done;if(matchMedia('(prefers-reduced-motion:reduce)').matches||!ms){this.pour(from,to);return Promise.resolve()}
      const my=this.turn=(this.turn||0)+1;
      return new Promise(ok=>{let t0;const step=t=>{if(my!==this.turn||!this.c.isConnected)return ok();t0??=t;
        const e=Math.min(1,(t-t0)/ms),s=e<.5?2*e*e:1-(2-2*e)**2/2,v=from+(to-from)*s;
        this.pour(this.done,v);head&&head(...this.xy(Math.min(this.n-1,Math.floor(v*this.n))),e);
        e<1?requestAnimationFrame(step):ok()};requestAnimationFrame(step)})}}
  return{Floor,make,rng,shades,mix,SHAPES}})();
