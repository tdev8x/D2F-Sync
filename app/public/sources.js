async function showStopPermissions(preferred){
 const title='Quyền dừng container'
 const {connected,items}=await api('stop-permissions')
 if(!connected||!items.length){
  modal(title,'<p>'+(connected?'Chưa tìm thấy container ứng dụng.':'Hãy bật Controller trên máy chủ để quản lý quyền dừng.')+'</p>',async()=>{})
  return
 }
 const options=items.map(item=>opt(item.id,item.name+' · '+(item.blocked?'Bị giới hạn trên máy chủ':item.allowed?'Đã cấp quyền':'Chưa cấp quyền'),preferred)).join('')
 const body='<label>Container ứng dụng<select name="container">'+options+'</select></label>'+
  '<p data-permission-state></p><small>Quyền gắn với ID container hiện tại và được kiểm tra khi tác vụ yêu cầu dừng để đóng gói.</small>'+
  field('Mật khẩu quản trị','password','','password','required autocomplete="current-password"')+actions('Cấp quyền dừng')
 modal(title,body,async values=>{
  const item=items.find(row=>row.id===values.container)
  const action=item.allowed?'revoke':'grant'
  await api('stop-permissions/'+item.id+'/'+action,{password:values.password})
  await showStopPermissions(item.id)
  note((action==='grant'?'Đã cấp quyền dừng cho ':'Đã thu hồi quyền dừng của ')+item.name)
 })
 const form=D.querySelector('form')
 const select=form.elements.container
 function display(){
  const item=items.find(row=>row.id===select.value)
  const source={web:'WebUI',label:'nhãn Docker',default:'mặc định'}
  form.querySelector('[data-permission-state]').textContent=item.blocked?'ID nằm ngoài danh sách được duyệt trên máy chủ.':
   (item.allowed?'Được phép dừng':'Chưa được phép dừng')+' · '+source[item.source]+' · ID '+item.id.slice(0,12)
  const submit=form.querySelector('[type="submit"]')
  submit.disabled=item.blocked
  submit.textContent=item.allowed?'Thu hồi quyền dừng':'Cấp quyền dừng'
  form.elements.password.value=''
 }
 select.onchange=display
 display()
}

// Policy is shared with the worker. The scanner is advisory; capture rechecks it.
function filesystemFields(job){
 const p=job.filesystem||{}
 const choices=(name,label,def)=>'<label>'+label+'<select name="fs_'+name+'">'+opt('fail','Báo lỗi',p[name]||def)+opt('skip','Bỏ qua và cảnh báo',p[name]||def)+'</select></label>'
 return '<details><summary>Chính sách filesystem</summary><p class="warning">Socket mặc định bỏ qua có cảnh báo. Symlink không bao giờ được đi theo. Bản có mục bị loại trừ không được dùng thay bản đầy đủ để xóa bản cũ.</p>'+choices('socket','Unix socket','skip')+choices('fifo','FIFO / named pipe','fail')+choices('symlink','Symlink (kể cả đích không tồn tại)','fail')+'<label>Loại trừ chính xác (mỗi dòng một đường dẫn tương đối, áp dụng cho mỗi nguồn/mount; không wildcard)<textarea name="fs_exclude">'+esc((p.exclude||[]).join('\n'))+'</textarea></label><small>Loại trừ thư mục bỏ qua cả cây; không áp dụng cho dump database hoặc metadata Compose. Device luôn bị từ chối.</small></details>'
}
function filesystemValues(b){
 return {socket:b.fs_socket||'skip',fifo:b.fs_fifo||'fail',symlink:b.fs_symlink||'fail',exclude:(b.fs_exclude||'').split('\n').filter(Boolean)}
}

function sourceEditor(job,inventory){
 const groups=[
  ['volume','Volumes','layers'],['container','Container','server'],
  ['folders','Thư mục','jobs'],['database','Database','archive']
 ]
 const states={running:'Đang chạy',exited:'Đã dừng',paused:'Tạm dừng',created:'Đã tạo',restarting:'Khởi động lại',dead:'Lỗi'}
 const engines={postgres:'PostgreSQL',mariadb:'MariaDB',redis:'Redis'}
 const key=s=>s.kind+':'+s.ref
 const selected=new Map(),known=new Map(),sizes=new Map()
 const lists={volume:[],container:[],folders:[],database:[]}
 const folderItem=(root,sub='')=>{
  const path=[root.path,sub].filter(Boolean).join('/')
  const ref=[root.ref,sub].filter(Boolean).join('/')
  return {kind:root.kind,ref,root,sub,name:sub?sub.split('/').pop():root.ref||'SOURCE_ROOT',details:[path],reason:root.reason,
   database:inventory.db_paths.some(p=>p===path||p.startsWith(path+'/')||path.startsWith(p+'/'))}
 }
 lists.volume=inventory.volumes.map(v=>({
  kind:'volume',ref:v.ref,name:v.ref,details:[v.path,v.owners.map(c=>c.name+' · '+(states[c.state]||c.state)).join(', ')||(inventory.error?'Chưa xác định container':'Chưa gắn container')],
  database:v.owners.some(c=>c.database)
 }))
 lists.container=inventory.containers.map(c=>({...c,kind:'container',details:c.paths}))
 lists.folders=inventory.roots.map(r=>folderItem(r))
 lists.database=inventory.databases.map(d=>({kind:'database',ref:d.id,name:d.id,details:[(engines[d.engine]||d.engine)+' · Xuất bản dump']}))
 for(const item of Object.values(lists).flat())known.set(key(item),item)
 function resolve(s){
  if(s.kind==='container_name')return lists.container.find(c=>c.name===s.ref)
  if(s.kind==='directory'||s.kind==='project'){
   const root=inventory.roots.find(r=>r.kind===s.kind&&(!r.ref||s.ref===r.ref||s.ref.startsWith(r.ref+'/')))
   if(root)return folderItem(root,s.ref.slice(root.ref?root.ref.length+1:0))
  }
  return known.get(key(s))
 }
 function add(s){
  const item=resolve(s)
  const value=item&&s.kind==='container_name'?{kind:'container',ref:item.ref}:s
  selected.set(key(value),value)
 }
 job.sources.filter(s=>s.kind!=='compose').forEach(s=>add({...s}))
 const stopped=job.sources.some(s=>s.consistency==='stop')
 const html='<div class="source-picker">'+
  '<div class="pick-head"><strong>Chọn nguồn sao lưu</strong><span aria-live="polite"></span></div>'+
  '<div class="pick-groups" role="group" aria-label="Loại nguồn">'+groups.map(([id,label,ico])=>
    '<button type="button" data-group="'+id+'">'+icon(ico)+label+' <b>'+lists[id].length+'</b></button>').join('')+'</div>'+
  '<div class="pick-search">'+icon('search')+'<input type="search" placeholder="Tìm tên, đường dẫn hoặc container…" aria-label="Tìm nguồn"></div>'+
  (inventory.error?'<p class="warning">'+esc(inventory.error)+' Trạng thái và cảnh báo database có thể chưa đầy đủ.</p>':'')+
  '<div class="pick-nav"></div><div class="pick-list"></div><div class="pick-chips"></div><div class="pick-notice" role="status"></div></div>'+
  '<details class="pick-advanced"><summary>Nhập thủ công và tùy chọn nâng cao</summary>'+
  '<label>Thư mục trong SOURCE_ROOT · mỗi dòng một thư mục, dấu . là gốc<textarea name="dirs"></textarea></label>'+
  field('Tên Docker volume độc lập · phân cách bằng dấu phẩy','vol')+
  field('Tệp Compose trong SOURCE_ROOT (tùy chọn)','compose_file',job.sources.find(s=>s.kind==='compose')?.ref||'')+
  '<label><input type="checkbox" name="stop" '+(stopped?'checked ':'')+(!inventory.controller&&!stopped?'disabled':'')+'>Dừng container đã chọn khi đóng gói</label>'+
  '<small>'+(inventory.controller?'Cấp quyền ở Quản trị → Quyền dừng container. Tách riêng tác vụ dump.':'Chưa bật controller. Container sẽ tiếp tục chạy khi sao lưu.')+'</small></details>'
 let group=lists.volume.length?'volume':'folders',current=null,rows=[],version=0
 function mount(form){
  const picker=form.querySelector('.source-picker')
  const el=s=>picker.querySelector(s)
  const search=el('input'),list=el('.pick-list'),nav=el('.pick-nav')
  const {dirs,vol,stop,compose_file}=form.elements
  const names=kind=>[...selected.values()].filter(s=>s.kind===kind).map(s=>s.ref||'.')
  function summary(sync=true){
   if(sync){
    dirs.value=names('directory').join('\n')
    vol.value=names('volume').join(', ')
   }
   const items=[...selected.values()]
   const count=items.length+Number(!!compose_file.value)
   el('.pick-head span').textContent='Đã chọn '+count+' / 64'
   el('.pick-chips').innerHTML=items.map(s=>{
    const item=resolve(s)
    const label=(sourceKinds[s.kind]||s.kind)+' · '+(item?.root?item.details[0]:item?.name||s.ref||'.')
    return '<button type="button" data-remove="'+esc(key(s))+'" aria-label="Bỏ '+esc(label)+'">'+esc(label)+' ×</button>'
   }).join('')
   const messages=[]
   if(items.some(s=>!resolve(s)||resolve(s).reason))messages.push('Có nguồn đã chọn không khả dụng. Kiểm tra lại trước khi lưu.')
   if(items.some(s=>resolve(s)?.database))messages.push('Có dữ liệu của database đang chạy. Sao chép tệp có thể thiếu giao dịch. Hãy chọn profile trong Database để xuất bản dump.')
   if(items.some(s=>s.kind==='project'))messages.push('Thư mục dự án có thể chứa .env, khóa và dữ liệu riêng. Nên mã hóa bản sao. Liên kết hoặc tệp đặc biệt sẽ làm phiên thất bại.')
   if(count>64)messages.push('Tối đa 64 nguồn trong một tác vụ.')
   el('.pick-notice').innerHTML=messages.map(t=>'<p class="warning">'+esc(t)+'</p>').join('')
   for(const input of picker.querySelectorAll('[data-pick]'))input.checked=selected.has(input.dataset.pick)
  }
  function render(){
   const q=search.value.trim().toLowerCase()
   const empty={volume:'Không tìm thấy volume local trong VOLUME_ROOT.',container:'Chưa có container trong danh mục.',folders:'Không có thư mục con. Bạn có thể chọn thư mục hiện tại.',database:'Chưa có profile nguồn. Vào Quản trị → Profile database để cấu hình PostgreSQL, MariaDB hoặc Redis.'}
   list.innerHTML=rows.map((item,i)=>{
    const {kind,name,details,reason,state,database}=item,k=key(item)
    if(q&&![name,...details].join(' ').toLowerCase().includes(q))return ''
    const size=sizes.get(k)
    return '<div class="pick-row"><label><input type="checkbox" aria-label="'+esc(name)+'" data-pick="'+esc(k)+'" '+(selected.has(k)?'checked ':'')+(reason?'disabled':'')+'>'+
     '<span><strong>'+esc(name)+'</strong>'+(state?'<em class="'+(state==='running'?'live':'')+'">'+esc(states[state]||state)+'</em>':'')+
     (database?'<em class="db-alert">DB đang chạy</em>':'')+details.map(x=>'<small>'+esc(x)+'</small>').join('')+
     (reason?'<small class="pick-error">'+esc(reason)+'</small>':'')+
     (size?.unsupported?'<small class="pick-error">Có mục không hỗ trợ: '+esc(size.rejected?.count||0)+' · '+esc((size.rejected?.sample?.[0]||size.errors?.[0])?.entry_type||'')+' · '+esc(size.rejected?.sample?.[0]?.path||size.errors?.[0]?.path||'')+'</small>':'')+
     (size?.omissions?.count?'<small class="warning">Sẽ loại trừ '+esc(size.omissions.count)+' mục · '+esc(size.omissions.sample?.[0]?.entry_type||'')+' · '+esc(size.omissions.sample?.[0]?.path||'')+'</small>':'')+'</span></label>'+
     (!reason&&kind!=='database'?'<button type="button" data-size="'+i+'" title="Ước tính dung lượng chưa nén">'+(size?(size.partial?'≥ ':'')+freeSpace(size.bytes):'Đo dung lượng')+'</button>':'')+
     (item.root&&!reason?'<button type="button" data-open="'+i+'" aria-label="Mở '+esc(name)+'">Mở '+icon('chevron')+'</button>':'')+'</div>'
   }).join('')||'<p class="pick-empty">'+(q?'Không tìm thấy nguồn phù hợp.':empty[group])+'</p>'
  }
  function show(id){
   version++
   group=id
   current=null
   search.value=''
   rows=lists[group]
   for(const b of picker.querySelectorAll('[data-group]'))b.setAttribute('aria-pressed',String(b.dataset.group===id))
   nav.innerHTML='<small>'+({volume:'Chọn dữ liệu volume độc lập. Dung lượng đo theo tệp, trước khi nén.',container:'Lấy tất cả mount của container. Nếu có mount bị chặn, hãy chọn riêng volume hoặc thư mục.',folders:'Chọn cả thư mục hoặc bấm Mở để chọn thư mục con.',database:'Chọn profile nguồn để xuất dữ liệu nhất quán.'})[group]+'</small>'
   render()
   list.scrollTop=0
  }
  async function open(item){
   const v=++version
   const children=await api('paths/browse',{kind:item.kind==='project'?'projects':'sources',folder:item.ref})
   if(version!==v)return
   current=item
   search.value=''
   nav.innerHTML='<button type="button" data-up>Lên</button><code>'+esc(item.details[0])+'</code><label><input type="checkbox" data-pick="'+esc(key(item))+'">Chọn thư mục này</label>'
   nav.querySelector('input').checked=selected.has(key(item))
   rows=children.map(name=>folderItem(item.root,[item.sub,name].filter(Boolean).join('/')))
   rows.forEach(r=>known.set(key(r),r))
   render()
   list.scrollTop=0
  }
  search.oninput=render
  search.onkeydown=e=>{if(e.key==='Enter')e.preventDefault()}
  for(const input of [dirs,vol])input.oninput=()=>{
   const kind=input===dirs?'directory':'volume'
   for(const [k,s] of selected)if(s.kind===kind)selected.delete(k)
   for(const ref of input.value.split(input===dirs?'\n':',').map(x=>x.trim()).filter(Boolean))add({kind,ref:kind==='directory'&&ref==='.'?'':ref})
   summary(false)
  }
  compose_file.oninput=()=>summary(false)
  picker.onchange=e=>{
   const k=e.target.dataset.pick
   if(!k)return
   const item=known.get(k)
   if(e.target.checked)add({kind:item.kind,ref:item.ref,...(item.kind==='database'?{consistency:'dump'}:{})})
   else selected.delete(k)
   summary()
  }
  picker.onclick=async e=>{
   const b=e.target.closest('button')
   if(!b)return
   const a=b.dataset
   try{
    if(a.group)show(a.group)
    if(a.remove){selected.delete(a.remove);summary()}
    if(a.open!==undefined)await open(rows[a.open])
    if(a.up!==undefined){
     if(!current.sub)show('folders')
     else await open(folderItem(current.root,current.sub.split('/').slice(0,-1).join('/')))
    }
    if(a.size!==undefined){
     const item=rows[a.size]
     b.disabled=true
     b.textContent='Đang đo…'
     const filesystem=filesystemValues(Object.fromEntries(new FormData(form)))
     const result=await api('paths/size',{kind:item.kind,ref:item.ref,filesystem})
     if(JSON.stringify(filesystem)!==JSON.stringify(filesystemValues(Object.fromEntries(new FormData(form)))))return
     sizes.set(key(item),result)
     if(b.isConnected)render()
     if(result.partial)note('Chỉ đo được một phần vì có lỗi truy cập hoặc đã đạt giới hạn quét.')
    }
   }catch(err){note(err.message);if(a.size!==undefined)render()}
  }
  for(const name of ['fs_socket','fs_fifo','fs_symlink','fs_exclude'])form.elements[name]?.addEventListener('input',()=>{sizes.clear();render()})
  stop.onchange=()=>{for(const s of selected.values())if(s.kind==='container')s.consistency=stop.checked?'stop':'live'}
  show(group)
  summary()
 }
 function values(b){
  const sources=[...selected.values()].map(s=>s.kind==='container'?{...s,consistency:s.consistency||(b.stop?'stop':'live')}:s)
  if(b.compose_file)sources.push({kind:'compose',ref:b.compose_file})
  if(!sources.length||sources.length>64)throw Error('Chọn từ 1 đến 64 nguồn sao lưu.')
  return sources
 }
 return {html,mount,values}
}

async function chooseDestination(id){
 const [kind,key]=id.split(':')
 const form=D.querySelector('form'),input=form.elements[key],remote=form.elements.remote.value
 const host=document.createElement('dialog')
 host.className='destination'
 host.setAttribute('aria-label','Chọn nơi lưu')
 let folder='',children=[]
 const select=path=>{input.value=path;host.close()}
 async function walk(path){
  const result=await api('paths/browse',{kind,folder:path,remote})
  folder=path
  children=result.map(s=>s.replace(/\/$/,''))
  host.innerHTML='<div class="bar"><h2>'+(kind==='cloud'?'Nơi lưu trên '+esc(remote):'Nơi lưu trên máy chủ')+'</h2><button type="button" data-cancel>Đóng</button></div>'+
   '<div class="pick-nav"><button type="button" data-up '+(!path?'disabled':'')+'>Lên</button><code>/'+esc(path)+'</code></div>'+
   '<div class="pick-list">'+(children.length?children.map((name,i)=>'<button type="button" class="dest-row" data-index="'+i+'">'+icon('jobs')+'<span>'+esc(name)+'</span>'+icon('chevron')+'</button>').join(''):'<p class="pick-empty">Chưa có thư mục con. Bạn có thể tạo thư mục mới bên dưới.</p>')+'</div>'+
   '<form class="dest-new"><input aria-label="Tên thư mục mới" placeholder="Tên thư mục mới" required maxlength="255"><button type="submit">Tạo và chọn</button></form>'+
   '<small>Thư mục được tạo ngay khi bấm Tạo và chọn.</small><small role="alert"></small>'+
   '<div class="actions"><button type="button" class="primary" data-here>Chọn thư mục này</button></div>'
 }
 async function busy(fn){
  if(host.hasAttribute('aria-busy'))return
  host.setAttribute('aria-busy','true')
  try{await fn()}catch(e){host.querySelector('[role=alert]').textContent=e.message}
  finally{host.removeAttribute('aria-busy')}
 }
 host.onclick=e=>{
  const b=e.target.closest('button[type=button]')
  if(!b)return
  const data=b.dataset
  if('cancel' in data)return host.close()
  if('here' in data)return select(folder)
  if('up' in data)return busy(()=>walk(folder.split('/').slice(0,-1).join('/')))
  if('index' in data)return busy(()=>walk([folder,children[data.index]].filter(Boolean).join('/')))
 }
 host.onsubmit=e=>{
  e.preventDefault()
  busy(async()=>{
   const name=host.querySelector('input').value.trim()
   if(!name||name.includes('/'))throw Error('Hãy nhập một tên thư mục.')
   const path=await api('paths/mkdir',{kind,remote,folder:[folder,name].filter(Boolean).join('/')})
   if(host.open)select(path)
  })
 }
 await walk('')
 document.body.append(host)
 host.onclose=()=>host.remove()
 host.showModal()
}
