'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const paths = {
  projects:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  docker:'M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5',
  system:'M3 4h18v6H3z M3 14h18v6H3z M7 7h1 M7 17h1',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0 M16 16l5 5',
  plus:'M5 12h14 M12 5v14', x:'M6 6l12 12 M18 6 6 18',
  refresh:'M20 5v5h-5 M4 19v-5h5 M20 10a8.3 8.3 0 0 0-15-3 M4 14a8.3 8.3 0 0 0 15 3',
  restart:'M4 4v6h6 M4.5 9A8 8 0 1 1 5 16',
  folder:'M2 5h8l2 3h10v12H2z',
  play:'M7 4.5 20 12 7 19.5z',stop:'M6 6h12v12H6z',
  star:'m12 2 3 6.5 7 1-5 5 1.2 7L12 18l-6.2 3.5 1.2-7-5-5 7-1z',
  pc:'M3 4h18v13H3z M8 21h8 M12 17v4',
  lock:'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
  bot:'M5 8h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z M12 8V3H9 M8 13v2 M16 13v2',
  audio:'M3 10v4 M7.5 6v12 M12 3v18 M16.5 8v8 M21 10v4',
  send:'M2 10 22 3l-5 18-6-5-4 3v-6z M7 13 22 3',
  net:'M9 2h6v6H9z M2 16h6v6H2z M16 16h6v6h-6z M12 8v4 M5 16v-4h14v4',
  code:'M7 7l-5 5 5 5 M17 7l5 5-5 5 M14 4l-4 16',
  wifi:'M2 8q10-9 20 0 M5 12q7-6 14 0 M8 16q4-3 8 0 M12 20h.1',
  book:'M12 6C8 3 5 4 2 4v15q5-2 10 1 5-3 10-1V4c-3 0-6-1-10 2v14',
  chart:'M4 20V9 M10 20V4 M16 20v-7 M22 20V7',
  mic:'M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0z M5 11v1a7 7 0 0 0 14 0v-1 M12 19v3',
  terminal:'M3 4h18v16H3z M7 9l3 3-3 3 M13 15h4',
  pen:'M4 16 17 3l4 4L8 20l-5 1z M14 6l4 4'
};
const icon = (id,size=18,fill=false) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="${fill?'currentColor':'none'}" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[id]}"/></svg>`;
document.querySelectorAll('[data-icon]').forEach(i => i.innerHTML=icon(i.dataset.icon));
const symbols=[
  [/audio/,'audio',''],[/dictation|speech|voice/,'mic','pink'],[/wifi|hotspot/,'wifi','teal'],
  [/proxy|tunnel|bridge|vpn|network/,'net','gold'],[/bot|model|llm/,'bot','blue'],
  [/tg-|telegram/,'send','blue'],[/book|math|learn/,'book','gold'],[/^user:rele\.service$/,'projects',''],
  [/monitor/,'pc','teal'],[/^docker:/,'docker','blue'],[/^system:/,'system','slate'],[/rele-/,'code','']
];
function tile(r){
  const [,id,tone]=symbols.find(([re])=>re.test(r.key.toLowerCase())) || [null,'terminal',''];
  return `<span class="tile ${tone}">${icon(id,21)}</span>`;
}
const session=document.querySelector('meta[name="rele-session"]').content;
let offline=false;
async function webRpc(method,params){
  let response;
  try{
    response=await fetch('/rpc',{
      method:'POST', credentials:'omit', cache:'no-store', keepalive:method==='close',
      headers:{'Content-Type':'application/json','X-Rele-Session':session},
      body:JSON.stringify({method,params})
    });
  }catch{
    offline=true;
    throw new Error('Веб-служба Реле недоступна. Для запуска откройте Реле в меню приложений.');
  }
  if(response.status===410){
    if(method==='snapshot'&&!$('form').open&&!editing)location.reload();
    throw new Error('Сеанс завершён. Обновите страницу.');
  }
  if(!response.ok)throw new Error('Реле отклонило запрос · '+response.status);
  if(response.status===204)return;
  const reply=await response.json();
  if(reply.error)throw new Error(reply.error);
  return reply.value;
}
if(session)window.addEventListener('pagehide',e=>{
  if(!e.persisted)webRpc('close',{}).catch(()=>{});
});
let seq=0;
const pending=new Map();
function rpc(method,params={}){
  if(session)return webRpc(method,params);
  return new Promise((resolve,reject)=>{
    const id=++seq;
    pending.set(id,{resolve,reject});
    window.webkit.messageHandlers.rele.postMessage(JSON.stringify({id,method,params}));
  });
}
window.receive=(id,value,error)=>{
  const promise=pending.get(id);
  pending.delete(id);
  if(error) promise.reject(new Error(error)); else promise.resolve(value);
};
const states={running:'Работает',failed:'Ошибка',stopped:'Остановлен',changing:'Переход',done:'Завершён',missing:'Не найден',paused:'Пауза'};
const pages={projects:'Проекты',docker:'Контейнеры',system:'Службы'};
const kinds={user:'systemd пользователя',system:'Системная служба',docker:'Docker'};
const ops={start:'Запустить',stop:'Остановить',restart:'Перезапустить',enable:'Включить автозапуск',disable:'Выключить автозапуск',unpause:'Продолжить'};
const active=r=>['running','done','paused'].includes(r.state)||r.sub==='running';
const category=r=>['failed','missing'].includes(r.state)?'failed':active(r)?'running':'stopped';
const status=r=>`<span class="state ${r.state}"><i class="dot"></i>${states[r.state]}</span>`;
const unit=r=>r.kind==='docker'?r.desc:r.ref;
const dash='<span class="dim">—</span>';
function duration(t){
  if(t==null)return dash;
  const m=Math.floor(t/60),h=Math.floor(m/60),d=Math.floor(h/24);
  if(d)return d+' д '+h%24+' ч';
  if(h)return h+' ч '+m%60+' м';
  return m?m+' мин':t+' с';
}
const cpu=n=>n==null?dash:String(n).replace('.',',')+'%';
const mem=n=>n==null?dash:n>=2**30?(n/2**30).toFixed(1).replace('.',',')+' ГБ':n<2**20?Math.round(n/1024)+' КБ':Math.round(n/2**20)+' МБ';
let page='projects',filter='all',sort='name',dir=1,selected='',busy='',timer,toastTimer,loading=false,queued=false,editing=false;
let snapshot={rows:[],errors:[],docker:'',host:null};
const find=key=>snapshot.rows.find(r=>r.key===key);
const current=()=>page==='system'?$('scope').value:page;
const historyCpu=[],historyMem=[];
function spark(items,value){
  if(value!=null)items.push(value);
  if(items.length>36)items.shift();
  const data=Array(36-items.length).fill(items[0]||0).concat(items);
  const pts=data.map((v,i)=>i*5+','+(32-.3*v).toFixed(1)).join(' ');
  return `<svg viewBox="0 0 175 34" preserveAspectRatio="none" aria-hidden="true"><polygon points="0,34 ${pts} 175,34" fill="currentColor" opacity=".10"/><polyline points="${pts}" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-width="1.6"/></svg>`;
}
function host(h){
  $('host').innerHTML=`<div class="machine">${icon('pc',17)}<span class="clip">${esc(h.name)}</span><small>${h.cores} CPU</small></div>
    <div class="meter"><div class="line">Процессор<b>${cpu(h.cpu)}</b></div>${spark(historyCpu,h.cpu)}</div>
    <div class="meter"><div class="line">Память<b>${mem(h.memory)} / ${Math.round(h.total/2**30)} ГБ</b></div>${spark(historyMem,h.memory*100/h.total)}</div>`;
}
function button(act,title,symbol,cls='',disabled=false){
  return `<button data-act="${act}" class="square ${cls}" title="${esc(title)}" aria-label="${esc(title)}" ${disabled?'disabled':''}>${icon(symbol,17)}</button>`;
}
function toggle(r,field='auto'){
  if(r[field]==null)return `<span class="dim" title="${esc(r.mode||'Недоступно')}">—</span>`;
  const title=field==='auto'?ops[r.auto?'disable':'enable']:'Показывать в проектах';
  return `<button role="switch" aria-checked="${r[field]}" class="switch" data-act="${field}" aria-label="${title}" title="${title}" ${busy?'disabled':''}></button>`;
}
function actions(r,full=false){
  if(r.load==='masked'||r.mode==='masked'||r.state==='missing')return '<span class="dim">—</span>';
  const op=r.state==='paused'?'unpause':active(r)||r.sub==='auto-restart'||r.sub==='restarting'?'stop':'start';
  const disabled=busy||r.state==='changing';
  const list=[op];
  if(op==='stop'&&r.sub!=='auto-restart')list.push('restart');
  if(op==='unpause')list.push('stop');
  return list.map(a=>{
    const i=a==='stop'?'stop':a==='restart'?'restart':'play';
    return full?`<button class="${a==='stop'?'border danger':a==='restart'?'border':'primary'}" data-act="${a}" ${disabled?'disabled':''}>${icon(i,16)}${ops[a]}</button>`:button(a,ops[a],i,i,disabled);
  }).join('');
}
function row(r){
  return `<div class="row grid" role="group" tabindex="0" data-key="${esc(r.key)}">
    <div class="service">${tile(r)}<div class="clip"><strong class="clip">${esc(r.name)}</strong><small class="clip">${esc(unit(r))}</small></div></div>
    ${status(r)}<span>${duration(r.uptime)}</span><span>${cpu(r.cpu)}</span><span>${mem(r.memory)}</span>
    <div class="center">${toggle(r)}</div><div class="controls">${actions(r)}</div>
  </div>`;
}
const collator=new Intl.Collator('ru',{numeric:true,sensitivity:'base'});
function render(){
  const rows=snapshot.rows,projects=rows.filter(r=>r.project),docker=rows.filter(r=>r.kind==='docker');
  const group=page==='projects'?projects:rows.filter(r=>r.kind===current());
  $('title').textContent=pages[page];
  $('scope').hidden=page!=='system';
  $('nav').innerHTML=Object.entries(pages).map(([id,title])=>`<button data-page="${id}" title="${title}" class="${page===id?'selected':''}">${icon(id,19)}<span>${title}</span><span class="navnum">${id==='projects'?projects.length:id==='docker'?(snapshot.docker?icon('lock',14):docker.length):''}</span></button>`).join('');
  $('pins').innerHTML=rows.filter(r=>r.pin).map(r=>`<button data-key="${esc(r.key)}" class="${r.state}" title="${esc(r.name)}"><i class="dot"></i><span class="clip">${esc(r.name)}</span></button>`).join('') || '<p>Нажмите ☆ в карточке проекта, чтобы закрепить его здесь.</p>';
  const q=$('query').value.trim().toLowerCase();
  const matched=group.filter(r=>[r.key,r.name,r.desc,r.path,r.compose].join(' ').toLowerCase().includes(q));
  $('filters').innerHTML=Object.entries({all:'Все',running:'Активные',stopped:'Остановлены',failed:'Ошибки'}).map(([k,label])=>{
    const n=k==='all'?matched.length:matched.filter(r=>category(r)===k).length;
    return `<button class="${filter===k?'selected':''}" data-filter="${k}">${label}<span>${n}</span></button>`;
  }).join('');
  const headers={name:page==='projects'?'Проект':page==='docker'?'Контейнер':'Служба',state:'Статус',uptime:'В работе',cpu:'CPU',memory:'Память',auto:'Автозапуск'};
  $('head').innerHTML=Object.entries(headers).map(([k,label])=>`<button data-sort="${k}">${label} ${sort===k?(dir===1?'↑':'↓'):''}</button>`).join('');
  const notes=snapshot.errors.map(e=>`<div class="notice error">${esc(e)}</div>`);
  if(page==='docker'&&snapshot.docker){
    const locked=snapshot.docker==='locked';
    notes.push(`<div class="notice">${icon('lock')}${locked?'Для работы с Docker нужен доступ к локальному сокету.':esc(snapshot.docker)}<button class="border" data-act="${locked?'auth':'refresh'}">${locked?'Подключить':'Повторить'}</button></div>`);
  }
  $('notices').innerHTML=notes.join('');
  const shown=matched.filter(r=>filter==='all'||category(r)===filter);
  shown.sort((a,b)=>{
    const x=a[sort],y=b[sort];
    if((x==null)!==(y==null))return x==null?1:-1;
    const cmp=typeof x==='string'?collator.compare(x,y):(x??0)-(y??0);
    return dir*cmp||collator.compare(a.name,b.name);
  });
  const list=$('list'), focused=document.activeElement, key=focused.closest('.row')?.dataset.key;
  const html=shown.map(row).join('');
  if(!html){
    list.innerHTML=`<div class="empty">${q||filter!=='all'?'Ничего не найдено':page==='docker'&&snapshot.docker?'':page==='docker'?'Нет контейнеров':page==='projects'?'Здесь появятся ваши службы и проекты Docker Compose.':'Нет служб'}</div>`;
  } else {
    // Preserve focused controls and selection on metric refreshes.
    const temp=document.createElement('template');
    temp.innerHTML=html;
    const next=Array.from(temp.content.children);
    next.forEach((el,i)=>{
      const old=list.children[i];
      if(!old)list.append(el);
      else if(old.outerHTML!==el.outerHTML)old.replaceWith(el);
    });
    while(list.children.length>next.length)list.lastElementChild.remove();
    if(key && !focused.isConnected){
      const target=Array.from(list.children).find(el=>el.dataset.key===key);
      (focused.dataset.act?target?.querySelector('[data-act="'+focused.dataset.act+'"]'):target)?.focus({preventScroll:true});
    }
  }
  if($('detail').open&&!editing)details();
}
function details(){
  const r=find(selected);
  if(!r){
    $('info').innerHTML='<div class="line">Служба недоступна'+button('close','Закрыть','x')+'</div>';
    return;
  }
  const fields=[
    ['Тип',kinds[r.kind]],['Описание',r.desc!==r.name?r.desc:null],['Состояние',[states[r.state],r.sub].filter(Boolean).join(' · ')],
    ['Результат',r.reason],[r.signal?'Сигнал':'Код выхода',!active(r)?r.code:null],
    ['Перезапуски',r.restarts],['PID',Number(r.pid)||null],['Автозапуск',r.mode],['Compose',r.compose],['Папка',r.path],['Файл',r.file],
    ['Контейнер',r.kind==='docker'?r.ref.substring(0,12):null]
  ];
  $('info').innerHTML=`<div class="line"><div class="service">${tile(r)}<div><h2>${esc(r.name)}</h2><p>${esc(r.kind==='docker'?r.key.slice(7):r.ref)}</p></div></div>
    <div class="inline">${button('rename','Переименовать в Реле','pen')}<button class="square ${r.pin?'gold':''}" data-act="pin" title="Избранное" aria-pressed="${r.pin}">${icon('star',18,r.pin)}</button>${button('close','Закрыть','x')}</div></div>
    <div class="actions">${actions(r,true)}</div>
    <div class="meta"><div class="line">${status(r)}<span>${duration(r.uptime)}</span><span>CPU   ${cpu(r.cpu)}</span><span>${mem(r.memory)}</span></div>
    <div class="line">Автозапуск ${toggle(r)}</div><div class="line">Показывать в проектах ${toggle(r,'project')}</div></div>
    <dl>${fields.filter(([,v])=>v!=null&&v!=='').map(([k,v])=>`<dt>${k}</dt><dd>${k==='Папка'?`<button class="path" data-act="open-folder" title="Открыть в файловом менеджере">${icon('folder',16)}<span>${esc(v)}</span></button>`:esc(v)}</dd>`).join('')}</dl>`;
}
async function logs(){
  const key=selected, out=$('output');
  out.textContent='Читаю журнал…';
  try{
    const content=await rpc('action',{key,op:'logs'});
    if(selected===key){
      out.textContent=content||'В журнале нет записей.';
      out.scrollTop=out.scrollHeight;
    }
  }catch(e){if(selected===key)out.textContent=e.message}
}
function openDetail(key){
  selected=key;
  editing=false;
  details();
  $('detail').showModal();
  $('detail').scrollTop=0;
  logs();
  if(!find(key)?.file&&find(key)?.kind!=='docker')refresh();
}
function toast(text){
  clearTimeout(toastTimer);
  const el=$('toast');
  el.textContent=text;
  if(!el.matches(':popover-open'))el.showPopover();
  toastTimer=setTimeout(()=>el.hidePopover(),5000);
}
function confirmOp(title,warning,verb){
  $('question').textContent=title;
  $('warning').textContent=warning;
  $('proceed').textContent=verb;
  $('proceed').onclick=()=>$('confirm').close('yes');
  $('confirm').returnValue='';
  $('confirm').showModal();
  return new Promise(resolve=>$('confirm').addEventListener('close',()=>resolve($('confirm').returnValue==='yes'),{once:true}));
}
async function refresh(force=false,authorize=false){
  if(loading){
    queued=true;
    return;
  }
  clearTimeout(timer);
  loading=true;
  const target=current(), first=!snapshot.host;
  $('table').setAttribute('aria-busy','true');
  try{
    const result=await rpc('snapshot',{page:target,force,authorize,focus:selected});
    if(target===current()){
      offline=false;
      snapshot=result;
      host(result.host);
      render();
    }else queued=true;
  }catch(e){
    if(offline){
      snapshot={rows:[],errors:[e.message],docker:'',host:snapshot.host};
      render();
    }else toast(e.message);
  }
  finally{
    loading=false;
    $('table').removeAttribute('aria-busy');
    if(queued){queued=false;refresh(true)}
    else timer=setTimeout(()=>{if(!document.hidden)refresh()},first?950:5000);
  }
}
function go(next){
  page=next;filter='all';sort='name';dir=1;
  $('query').value='';
  $('table').scrollTop=0;
  render();
  refresh();
}
async function act(op,key){
  const r=find(key);
  if(!r||busy)return;
  if(op==='open-folder'){
    await rpc('open_folder',{key});
    return;
  }
  if(op==='rename'){
    editing=true;
    $('info').innerHTML=`<div class="line"><h2>Название в Реле</h2>${button('cancel-edit','Отмена','x')}</div>
      <div class="inline rename"><input id="alias" maxlength="90" value="${esc(r.name)}"><button class="primary" data-act="save">Сохранить</button></div><p>Оставьте поле пустым, чтобы вернуть исходное имя.</p>`;
    $('alias').select();return;
  }
  if(op==='cancel-edit'){editing=false;details();return}
  if(op==='auto')op=r.auto?'disable':'enable';
  const save=['save','pin','project'].includes(op);
  const selfAction=!!session&&key==='user:rele.service'&&['stop','restart'].includes(op);
  if(selfAction){
    const warning=op==='stop'?'Эта страница отключится. Запустить веб-службу снова можно из приложения Реле.':'Страница обновится после перезапуска веб-службы.';
    if(!await confirmOp(ops[op]+' веб-службу Реле?',warning,ops[op]))return;
  }
  if(!save&&r.kind==='system'){
    if(!await confirmOp(ops[op]+' '+r.ref+'?', 'Это системная служба. Изменение может повлиять на другие приложения и подключение к сети.',ops[op]))return;
  }
  if(!save&&r.kind==='docker'&&['disable','enable'].includes(op)){
    if(!await confirmOp(ops[op]+' для '+r.name+'?', 'Политика Docker изменится с «'+r.mode+'» на «'+(op==='enable'?'unless-stopped':'no')+'».',ops[op]))return;
  }
  busy=key;
  try{
    if(save){
      const changes=op==='save'?{name:$('alias').value}:{[op]:!r[op]};
      await rpc('save',{key,changes});
      editing=false;
    }else{
      render();
      toast(ops[op]+' · '+r.name+'…');
      await rpc('action',{key,op,confirmed:selfAction});
      if(selfAction){
        $('detail').close();
        await new Promise(resolve=>setTimeout(resolve,900));
      }
      toast(r.name+' · команда выполнена');
    }
  } finally{
    busy='';
    await refresh(true);
    if(!save&&selected===key)logs();
  }
}
document.addEventListener('click',async e=>{
  const b=e.target.closest('button');
  if(!b){
    const row=e.target.closest('.row');
    if(row)openDetail(row.dataset.key);
    if(e.target.tagName==='DIALOG'){
      const box=e.target.getBoundingClientRect();
      if(e.clientX<box.left||e.clientX>box.right||e.clientY<box.top||e.clientY>box.bottom)e.target.close('');
    }
    return;
  }
  const {act:op,page:p,filter:f,sort:s,key}=b.dataset;
  try{
    if(p){go(p);return}
    if(key){openDetail(key);return}
    if(f){filter=f;$('table').scrollTop=0;render();return}
    if(s){dir=sort===s?-dir:s==='name'||s==='state'?1:-1;sort=s;render();return}
    if(op==='close'){b.closest('dialog').close('');return}
    if(op==='refresh'){refresh(true);return}
    if(op==='auth'){
      if(loading)return toast('Дождитесь обновления списка');
      if(await confirmOp('Подключить Docker?', 'Системное окно запросит доступ к /run/docker.sock через socat. Сокет даёт полное управление Docker с правами root до закрытия соединения.','Подключить')){
        b.disabled=true;
        await refresh(true,true);
      }
      return;
    }
    if(op==='add'){await addProject();return}
    if(op==='folder'){
      const name=await rpc('folder');
      if(name)$('create').elements.directory.value=name;
      return;
    }
    if(op==='logs'){await logs();return}
    if(op)await act(op,b.closest('[data-key]')?.dataset.key||selected);
  }catch(e){toast(e.message)}
});
async function addProject(){
  $('form-error').textContent='';
  const select=$('suggest'), form=$('create');
  select.hidden=true;
  $('form').showModal();
  form.elements.title.focus();
  const options=await rpc('suggestions');
  if(!options.length)return;
  select.replaceChildren(new Option('Заполнить из папки проекта…',''));
  options.forEach((item,i)=>select.add(new Option(item.title,String(i))));
  select.hidden=false;
  select.onchange=()=>{
    if(select.value==='')return;
    const choice=options[Number(select.value)];
    for(const [name,value] of Object.entries(choice))form.elements[name].value=value;
    if(!choice.slug)form.elements.slug.focus();
    else form.elements.command.focus();
  };
}
$('create').onsubmit=async e=>{
  e.preventDefault();
  const form=e.target, button=form.querySelector('[type=submit]');
  button.disabled=true;
  try{
    const key=await rpc('register',Object.fromEntries(new FormData(form)));
    $('form').close();
    form.reset();
    go('projects');
    toast('Служба '+key.slice(5)+' создана');
  }catch(e){$('form-error').textContent=e.message}
  finally{button.disabled=false}
};
$('detail').onclose=()=>{selected='';editing=false};
$('query').oninput=()=>{$('table').scrollTop=0;render()};
$('scope').onchange=()=>go('system');
document.addEventListener('keydown',e=>{
  if(e.target.id==='alias'&&e.key==='Enter')$('info').querySelector('[data-act=save]').click();
  if(document.querySelector('dialog[open]'))return;
  if(e.key==='Enter'&&e.target.classList.contains('row'))openDetail(e.target.dataset.key);
  if((e.key==='/'&&e.target.tagName!=='INPUT')||(e.ctrlKey&&e.code==='KeyF')){
    e.preventDefault();$('query').select();$('query').focus();
  }
  if(e.key==='F5'){e.preventDefault();refresh(true)}
});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
refresh();
