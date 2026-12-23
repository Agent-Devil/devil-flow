// Drawn faces and pictures, so the prototype needs no photos of real people.
const FACES={
  ravi:   {bg:'#d9e4f2',skin:'#b98257',top:'#24507a',hair:'#1c1714',cut:'short',tash:1},
  asha:   {bg:'#f6dfc8',skin:'#c68f63',top:'#0f7a6c',hair:'#231812',cut:'long',bindi:1},
  imran:  {bg:'#dcead9',skin:'#cf9b70',top:'#4a5568',hair:'#17120f',cut:'short',specs:1},
  lakshmi:{bg:'#efe0f3',skin:'#a87048',top:'#7b3f8f',hair:'#1d1512',cut:'bun',bindi:1},
  suresh: {bg:'#fbe9b7',skin:'#a4683f',top:'#2f6b3c',hair:'#201813',cut:'cap',tash:1},
  divya:  {bg:'#d7eef0',skin:'#d3a07a',top:'#c2571a',hair:'#2b1c14',cut:'bob'},
  farhan: {bg:'#e9e4dc',skin:'#bd8a60',top:'#5c4630',hair:'#1b1512',cut:'short',beard:1},
  kiran:  {bg:'#e6ecd8',skin:'#b57c52',top:'#3d4a5c',hair:'#1b1411',cut:'short',specs:1},
  meera:  {bg:'#fde3d2',skin:'#b9835a',top:'#a63d6b',hair:'#1f1613',cut:'long',bindi:1},
  arjun:  {bg:'#d8e8d3',skin:'#a97248',top:'#d08a1c',hair:'#191310',cut:'short',beard:1,specs:1},
  nila:   {bg:'#dfe3f5',skin:'#8f5c3a',top:'#2e7f86',hair:'#16100d',cut:'bob'},
  kabir:  {bg:'#f3ead0',skin:'#d2a27b',top:'#31456e',hair:'#2a1b12',cut:'cap'},
  tara:   {bg:'#f7dbe0',skin:'#c99368',top:'#5d6f2c',hair:'#2a1a12',cut:'bun',specs:1}
};
function faceSvg(id){
  const f=FACES[id];
  if(!f)return devilMark();
  const back={long:`<path d="M27 44c-3-24 9-32 23-32s26 8 23 32c-1 14 2 24 4 32H23c2-8 5-18 4-32Z" fill="${f.hair}"/>`,
    bob:`<path d="M27 46c-3-25 9-33 23-33s26 8 23 33c0 8 1 12 0 16H27c-1-4 0-8 0-16Z" fill="${f.hair}"/>`,
    bun:`<circle cx="50" cy="13" r="9" fill="${f.hair}"/><path d="M29 44c-2-22 8-29 21-29s23 7 21 29Z" fill="${f.hair}"/>`}[f.cut]||'';
  const front={short:`<path d="M31 41c-3-19 7-27 20-27 14 0 21 10 18 27-3-8-6-12-10-14-8 4-18 3-24 1-2 3-3 7-4 13Z" fill="${f.hair}"/>`,
    cap:`<path d="M30 36c0-15 8-22 20-22s20 7 20 22Z" fill="#c79a24"/><path d="M28 35h38c7 0 11 2 13 5H28Z" fill="#a67d12"/>`,
    long:`<path d="M31 42c0-17 8-24 19-24s19 7 19 24c-5-3-13-9-18-18-4 9-12 15-20 18Z" fill="${f.hair}"/>`,
    bob:`<path d="M30 42c0-17 8-24 20-24s20 7 20 24c-8-1-20-6-26-14-3 7-8 12-14 14Z" fill="${f.hair}"/>`,
    bun:`<path d="M31 41c0-16 8-22 19-22s19 6 19 22c-5-3-15-8-19-17-4 9-13 14-19 17Z" fill="${f.hair}"/>`}[f.cut];
  return `<svg viewBox="0 0 100 100" aria-hidden="true"><rect width="100" height="100" fill="${f.bg}"/>${back}
  <path d="M12 104c2-23 17-31 38-31s36 8 38 31Z" fill="${f.top}"/><path d="M42 62h16v12c0 10-16 10-16 0Z" fill="${f.skin}"/><path d="M42 66c5 5 11 5 16 0v4c-5 5-11 5-16 0Z" fill="#0002"/>
  <ellipse cx="50" cy="45" rx="19" ry="23" fill="${f.skin}"/>${f.beard?`<path d="M31 47c1 16 8 23 19 23s18-7 19-23c-3 6-6 8-10 8H41c-4 0-7-2-10-8Z" fill="${f.hair}"/>`:''}
  <circle cx="42.500" cy="45" r="2.300" fill="#1a1310"/><circle cx="57.500" cy="45" r="2.300" fill="#1a1310"/>
  <path d="M38 39.500q4.500-3 8-.5M54 39q4-2.500 8 .5" stroke="${f.hair}" stroke-width="1.800" fill="none" stroke-linecap="round"/>
  <path d="M43 57q7 6 14 0" stroke="#5a2b1c" stroke-width="2" fill="${f.beard?'#e9c9b1':'none'}" stroke-linecap="round"/>
  ${f.tash?`<path d="M41 54q9-6 18 0-9-1.500-18 0Z" fill="${f.hair}"/>`:''}${f.bindi?'<circle cx="50" cy="35" r="1.700" fill="#8a2f12"/>':''}
  ${f.specs?'<g fill="none" stroke="#2b2b2b" stroke-width="1.600"><circle cx="42" cy="45" r="6.500"/><circle cx="58" cy="45" r="6.500"/><path d="M48.500 45h3"/></g>':''}${front}</svg>`;
}
function devilMark(){
  return `<svg viewBox="0 0 100 100" aria-hidden="true"><rect width="100" height="100" fill="#15120b"/><path d="M27 42C19 36 17 25 21 15c4 9 11 14 20 16Zm46 0c8-6 10-17 6-27-4 9-11 14-20 16Z" fill="#e0b84f"/><circle cx="50" cy="55" r="25" fill="none" stroke="#e0b84f" stroke-width="9"/><circle cx="41" cy="54" r="3.500" fill="#f4eedd"/><circle cx="59" cy="54" r="3.500" fill="#f4eedd"/></svg>`;
}
const jar=(x,y,s,c,l)=>`<g transform="translate(${x} ${y}) scale(${s})"><ellipse cx="30" cy="99" rx="34" ry="5" fill="#0003"/><rect x="4" y="14" width="52" height="84" rx="9" fill="${c}"/><path d="M40 14h7a9 9 0 0 1 9 9v66a9 9 0 0 1-9 9h-7Z" fill="#0002"/><rect x="9" y="20" width="5" height="70" rx="2.500" fill="#fff6"/><rect x="1" y="2" width="58" height="14" rx="4" fill="#6b4a16"/><rect x="1" y="2" width="58" height="5" rx="2.500" fill="#8d6724"/><rect x="4" y="40" width="52" height="34" fill="#fffaf0"/><circle cx="30" cy="53" r="7" fill="${c}"/><rect x="16" y="65" width="28" height="3" rx="1.500" fill="${l||'#6b4a16'}"/></g>`;
const SCENES={
  jars:`<svg viewBox="0 0 400 300" preserveAspectRatio="xMidYMid slice"><defs><linearGradient id="jw" x1="0" x2="1"><stop stop-color="#f7e7c1"/><stop offset="1" stop-color="#e8cf97"/></linearGradient></defs><rect width="400" height="300" fill="url(#jw)"/><path d="M0 0h150L60 180H0Z" fill="#fff5"/><rect y="118" width="400" height="12" fill="#a97a35"/><rect y="130" width="400" height="8" fill="#7d5722"/>${[0,1,2,3,4,5,6].map(i=>jar(14+i*54,42,.76,['#dd9a12','#c8641b','#7f8f3a'][i%3])).join('')}<rect y="262" width="400" height="38" fill="#b98a44"/><rect y="262" width="400" height="5" fill="#d2a55c"/>${[0,1,2,3,4].map(i=>jar(8+i*78,146,1.200,'#e0a01a')).join('')}</svg>`,
  truck:`<svg viewBox="0 0 400 300" preserveAspectRatio="xMidYMid slice"><defs><linearGradient id="ts" x2="0" y2="1"><stop stop-color="#f8c777"/><stop offset="1" stop-color="#fdeccb"/></linearGradient></defs><rect width="400" height="300" fill="url(#ts)"/><circle cx="312" cy="70" r="30" fill="#fff3cf"/><path d="M0 176c50-34 96-24 140-8s96-34 150-14 80 8 110-4v90H0Z" fill="#c9b27a"/><path d="M0 198c70-22 130-6 210-12s130-8 190 4v50H0Z" fill="#8f9a5c"/><rect y="232" width="400" height="68" fill="#5b5548"/><path d="M0 266h60m40 0h60m40 0h60m40 0h60" stroke="#e8dcae" stroke-width="5"/><ellipse cx="206" cy="252" rx="142" ry="9" fill="#0003"/><rect x="72" y="108" width="172" height="124" rx="6" fill="#d98a16"/><rect x="72" y="108" width="172" height="14" rx="6" fill="#f0ab3c"/><rect x="72" y="204" width="172" height="28" fill="#0002"/><rect x="100" y="140" width="116" height="46" rx="4" fill="#fff6df"/><circle cx="126" cy="163" r="13" fill="#d98a16"/><rect x="148" y="152" width="54" height="7" rx="3" fill="#6b4a16"/><rect x="148" y="166" width="38" height="6" rx="3" fill="#b9975a"/><path d="M250 138h48c10 0 14 5 18 14l16 34c4 3 6 7 6 13v33h-88Z" fill="#2c6b72"/><path d="M262 150h34c6 0 9 3 12 9l12 26h-58Z" fill="#cfeaf0"/><path d="M262 150h16l-10 35h-6Z" fill="#fff8"/><rect x="326" y="204" width="12" height="9" rx="3" fill="#ffe9a3"/><g><circle cx="120" cy="236" r="21" fill="#23201b"/><circle cx="120" cy="236" r="9" fill="#b9b2a2"/><circle cx="292" cy="236" r="21" fill="#23201b"/><circle cx="292" cy="236" r="9" fill="#b9b2a2"/></g></svg>`,
  kites:`<svg viewBox="0 0 400 300" preserveAspectRatio="xMidYMid slice"><defs><linearGradient id="ks" x2="0" y2="1"><stop stop-color="#1c6f8c"/><stop offset="1" stop-color="#f6d79b"/></linearGradient></defs><rect width="400" height="300" fill="url(#ks)"/><path d="M0 250c80-26 150-10 220-18s130-14 180 0v68H0Z" fill="#5d4a2a"/><path d="M36 250v-46h52v46m20 0v-66h62v66m150 0v-54h52v54" fill="#7b6237"/><g stroke="#fff9" stroke-width="1.200" fill="none"><path d="M118 122q30 70 20 122M262 92q-20 90 70 152M322 168q-40 40-150 76"/></g>${[[118,72,'#e8a317','#b87506'],[262,40,'#f4eedd','#cfc4a4'],[322,126,'#d9661b','#a64407']].map(([x,y,a,b])=>`<path d="M${x} ${y-38}l36 44-36 44-36-44Z" fill="${a}"/><path d="M${x} ${y-38}l36 44-36 44Z" fill="${b}"/><path d="M${x} ${y-38}v88M${x-36} ${y+6}h72" stroke="#0003" stroke-width="2"/><path d="M${x} ${y+50}l-9 16h18Z" fill="${b}"/>`).join('')}</svg>`,
  labels:`<svg viewBox="0 0 400 300" preserveAspectRatio="xMidYMid slice"><rect width="400" height="300" fill="#e9dfc9"/><path d="M0 210h400v90H0Z" fill="#d6c6a2"/><ellipse cx="200" cy="262" rx="160" ry="12" fill="#0002"/>${[[62,'#1d1a12','#e0b84f','#f4eedd'],[218,'#fff8e6','#c25a14','#3a2a12']].map(([x,a,b,c])=>`<g transform="translate(${x} 38)"><path d="M6 20h108l6 200a8 8 0 0 1-8 8H8a8 8 0 0 1-8-8Z" fill="${a}"/><path d="M94 20h20l6 200a8 8 0 0 1-8 8H98Z" fill="#0002"/><path d="M4 6h112v18H4Z" fill="${b}"/><path d="M60 62c26 18 34 48 12 78-6-20-16-26-30-34 16-8 22-22 18-44Z" fill="${b}"/><path d="M60 62q-6-10 6-18" stroke="#6d8a3a" stroke-width="5" fill="none" stroke-linecap="round"/><rect x="24" y="158" width="72" height="9" rx="4" fill="${c}"/><rect x="34" y="176" width="52" height="6" rx="3" fill="${c}" opacity=".6"/><rect x="42" y="196" width="36" height="14" rx="7" fill="${b}"/></g>`).join('')}</svg>`
};
