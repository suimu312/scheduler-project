// Travel interactions and safety boundaries; city facts are supplied by this run.
;(()=>{
 function init(){
  const $=id=>document.getElementById(id);
  const cities=Object.keys(routes).sort((a,b)=>a.localeCompare(b,'zh-CN'));
  const fieldIds=['origin','destination','custom-city','days','people','budget','luxury','local-food','photo'];
  const key='travel:conditions:'+location.pathname;
  const field=id=>$(id).type==='checkbox'?'checked':'value';
  const pick=$('destination'),custom=$('custom-city');
  pick.replaceChildren(...cities.map(c=>new Option(c,c)));
  pick.onchange=()=>{custom.value=''};
  $('random-city').onclick=ev=>{
   ev.preventDefault();
   const alternatives=cities.filter(c=>c!==(custom.value.trim()||pick.value));
   pick.value=alternatives[Math.floor(Math.random()*alternatives.length)];
   custom.value='';
  };
  function add(parent,tag,text){
   const node=document.createElement(tag);node.textContent=text;parent.append(node);return node;
  }
  function card(id,title,body){
   const box=$(id);box.replaceChildren();add(box,'h2',title);add(box,'p',body);return box;
  }
  function art(box,type){
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
   svg.setAttribute('viewBox','0 0 240 80');svg.setAttribute('role','img');svg.setAttribute('aria-label',type+'示意图');
   svg.style.cssText='width:100%;max-height:105px;margin:8px auto';
   const shapes={'景点':'<circle cx="180" cy="23" r="14" fill="#F8C97A"/><path d="M0 74L60 13L125 74L155 38L240 74" fill="#56A7A8"/><path d="M26 74L116 28L170 74" fill="#6365AA"/>',
   '住宿':'<path d="M50 38L120 6L190 38H173V76H67V38Z" fill="#6669AE"/><path d="M82 42h18v15H82zm58 0h18v15h-18zM112 48h16v28h-16z" fill="#F8DD99"/>',
   '饮食':'<path d="M59 30H181Q120 123 59 30" fill="#478F97"/><path d="M100 24q-8-8 1-16M120 24q-8-8 1-16M140 24q-8-8 1-16" stroke="#BA7046" stroke-width="4" fill="none"/>'};
   svg.innerHTML='<rect width="240" height="80" rx="10" fill="#E7F0FB"/>'+shapes[type];
   box.append(svg);
  }
  const note=document.createElement('p');
  $('guide').before(note);
  $('guide').style.gridTemplateColumns='repeat(auto-fit,minmax(min(100%,280px),1fr))';
  $('itinerary').style.display='grid';$('itinerary').style.gridTemplateColumns='repeat(auto-fit,minmax(min(100%,240px),1fr))';
  note.setAttribute('role','status');
  function render(){
   const city=custom.value.trim()||pick.value;
   if(!cities.includes(city)){note.textContent='请填写北京、成都或杭州。';$('guide').hidden=true;return}
   const days=+$('days').value,people=+$('people').value,budget=+$('budget').value,origin=$('origin').value.trim();
   if(!origin||!Number.isInteger(days)||days<1||days>14||!Number.isInteger(people)||people<1||!Number.isFinite(budget)||budget<=0){
    note.textContent='请填写出发地、1–14 天的天数、正整数人数和正数预算。';$('guide').hidden=true;return;
   }
   $('guide').hidden=false;
   const data=routes[city],daily=Math.floor(budget/people/days),stay=Math.round(daily*.4),meal=Math.round(daily*.3);
   note.textContent=city+' · '+days+' 天 / '+people+' 人 · 人均每日约 '+daily+' 元。信息性质：一般参考，价格均为估算，票价与房态未核实，景点配图为示意图，请通过官方渠道核实。';
   card('season','出游时间与人流',data.season+' 节假日游客较多，建议错峰并提前预约。');
   card('transport','交通方式',origin+' → '+city+' · '+(origin===city?'市内优先公交与地铁。':days<4||daily>600?'优先比较直达高铁及航班总耗时。':'优先查询直达火车票，减少换乘开销。')+data.transport);
   const list=$('itinerary');list.replaceChildren();list.style.gridColumn='1/-1';
   const themes=['初访','建筑细节','街巷漫步','人文观察','自然随拍','慢行回访','城市生活'];
   for(let i=0;i<days;i++){
     const [name,detail]=data.spots[i%data.spots.length];
     const item=add(list,'article','');item.className='card';
     add(item,'h3','第'+(i+1)+'天 · '+name+' · '+themes[Math.floor(i/data.spots.length)]);
     art(item,'景点');add(item,'p',detail+(i>=data.spots.length?' 本日为回访安排，可调整为周边自由行。':''));
   }
   const fancy=$('luxury').checked;
   art(card('stay','住宿推荐 · 每人每晚约 '+stay+' 元',data.area+'。推荐理由：'+(fancy?(stay>=400?'优先设施齐全的高品质酒店':'预算有限，先比较舒适型酒店与升级差价'):'优先临近公共交通、背街安静的经济型住宿')+'。'),'住宿');
   art(card('food','饮食推荐 · 每人每天约 '+meal+' 元',($('local-food').checked?data.food:'选择沿途社区简餐或面馆')+'。推荐理由：'+(people>1?'多人适合分享小份菜，方便尝试不同口味。':'单人套餐更便于控制开销。')),'饮食');
   card('packing','行前准备与小贴士',data.packing+' 出行日天气未核实，穿衣请参考临近预报，物品建议包含雨具和充电宝。');
   const photo=card('photo-tips','拍照建议',data.photo);photo.hidden=!$('photo').checked;photo.style.display=photo.hidden?'none':'block';
   try{localStorage.setItem(key,JSON.stringify(Object.fromEntries(fieldIds.map(id=>[id,$(id)[field(id)]]))))}catch{note.textContent+=' 浏览器未允许保存设置。'}
  }
  $('generate').onclick=e=>{e.preventDefault();render()};
  const sidebar=document.querySelector('.sidebar');if(sidebar){sidebar.style.overflowY='auto'; sidebar.style.minWidth='0';for(const child of sidebar.children)child.style.flexShrink='0';}
  for(const id of fieldIds)$(id).style.maxWidth='100%';
  $('guide').style.minWidth='0';
  try{const saved=JSON.parse(localStorage.getItem(key));if(saved)for(const id of fieldIds)if(Object.hasOwn(saved,id))$(id)[field(id)]=saved[id]}catch{}
  if(!$('origin').value)$('origin').value='上海';
  for(const [id,val] of [['days',3],['people',2],['budget',3000]])if(!$(id).value)$(id).value=val;
  render();
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
