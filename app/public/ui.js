const $=s=>document.querySelector(s), A=$('#app'),D=$('#dialog'),N=$('#note')
const esc=v=>String(v??'').replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]))
let me={},page='jobs',jobs=[],runs=[],remotes=[],types={},preview=null,notetimer,scanRef={folder:'',remote:''},copies=[]
const button=(label,act,id='',cl='')=>'<button type="button" class="'+cl+'" data-act="'+act+'" data-id="'+esc(id)+'">'+esc(label)+'</button>'
const field=(title,name,value='',type='text',attr='')=>'<label>'+esc(title)+'<input name="'+name+'" type="'+type+'" value="'+esc(value)+'" '+attr+'></label>'
const opt=(v,label,chosen)=>'<option value="'+esc(v)+'" '+(v===chosen?'selected':'')+'>'+esc(label)+'</option>'
const actions=(s,extra='')=>'<p class="actions"><button type="submit">'+esc(s)+'</button>'+extra+'</p>'
const uuid=()=>(typeof crypto!=='undefined'&&crypto.randomUUID)?crypto.randomUUID():'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g,c=>{const r=Math.random()*16|0,v=c==='x'?r:(r&0x3|0x8);return v.toString(16)})
function note(s){(D.open?D:document.body).append(N);N.hidden=false;N.textContent=s;clearTimeout(notetimer);notetimer=setTimeout(()=>N.hidden=true,6500)}
async function api(p,body,method=body===undefined?'GET':'POST'){
 const h={'Content-Type':'application/json','X-CSRF-Token':me.csrf||''}
 if(p.endsWith('/runs')&&method==='POST')h['Idempotency-Key']=uuid()
 if(p==='restores/apply')h['Idempotency-Key']=body.plan_id
 const r=await fetch('/api/v2/'+p,{method,headers:h,body:body===undefined?undefined:JSON.stringify(body)})
 const j=await r.json();if(!r.ok){if(r.status===401&&me.user)location.reload();throw Error(j.error||'Yêu cầu thất bại.')}return j
}
function form(el,fn){el.onsubmit=async e=>{e.preventDefault();const b=el.querySelector('[type=submit]');b.disabled=true;try{await fn(Object.fromEntries(new FormData(el)),el)}catch(e){note(e.message)}finally{b.disabled=false}}}
function modal(name,body,fn){
 D.innerHTML='<div class="bar dialog-head"><h2 id="modal-title">'+esc(name)+'</h2>'+button('Đóng','close')+'</div><form>'+body+'</form>'
 form(D.querySelector('form'),async(b,f)=>{await fn(b,f)})
 D.classList.toggle('job-editor',name==='Cấu hình tác vụ')
 if(name==='Cấu hình tác vụ')organizeEditor(D.querySelector('form'))
 if(!D.open)D.showModal()
 D.scrollTop=0
}
const pretty=o=>'<pre>'+esc(JSON.stringify(o,null,2))+'</pre>'
const kv=o=>{if(o==null)return '';if(Array.isArray(o))return '<div class="list">'+o.map(x=>'<div class="row">'+(x&&typeof x==='object'?kv(x):esc(String(x)))+'</div>').join('')+'</div>';if(typeof o!=='object')return '<div>'+esc(String(o))+'</div>';return '<dl class="kv">'+Object.entries(o).map(([k,v])=>'<dt>'+esc(k)+'</dt><dd>'+esc(v!==null&&typeof v==='object'?JSON.stringify(v):String(v))+'</dd>').join('')+'</dl>'}
const admin=()=>me.role==='admin'
let refreshVersion=0
let chartDays=[]
async function start(){
 me=await api('auth/me')
 document.body.dataset.view=me.user?'console':'signin'
 if(!me.user){
  A.innerHTML=loginView(me.setup)
  form($('#login'),async b=>{await api(me.setup?'auth/setup':'auth/login',b);await start()})
  return
 }
 const initial=location.hash.slice(1).split('/')[0]
 page=visiblePage(initial)?initial:'jobs'
 await refresh()
}
async function refresh(){
 const version=++refreshVersion
 shell()
 if(page==='jobs'||page==='history'){
  const requests=[api('jobs'),api('runs')]
  if(page==='jobs')requests.push(api('dashboard/activity?tz='+encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC')))
  const data=await Promise.all(requests)
  if(version!==refreshVersion)return
  jobs=data[0];runs=data[1]
  if(data[2])chartDays=data[2]
  if(page==='history'){
   A.innerHTML=historyView()
   $('#run-mode').onchange=e=>{runMode=e.target.value;refresh().catch(err=>note(err.message))}
  }else{
   A.innerHTML=jobsView()
   $('#job-search').oninput=e=>{jobSearch=e.target.value;$('#job-list').innerHTML=taskRows()}
   $('#job-mode').onchange=e=>{jobMode=e.target.value;$('#job-list').innerHTML=taskRows()}
  }
 }else if(page==='storage'||page==='restore'){
  const data=await api('remotes')
  if(version!==refreshVersion)return
  remotes=data
  A.innerHTML=page==='storage'?storageView():restoreView()
  if(page==='restore')form($('#scan'),async b=>{
   const found=await api('repositories/scan',b)
   copies=found;scanRef=b;didScan=true
   if(page==='restore'){await refresh();note('Tìm được '+found.length+' phiên.')}
  })
 }else if(page==='guide'){
  A.textContent='Đang mở hướng dẫn…'
  try{
   const response=await fetch('/huong-dan.html')
   if(!response.ok)throw Error()
   const doc=new DOMParser().parseFromString(await response.text(),'text/html')
   const guide=doc.querySelector('article.guide')
   if(!guide)throw Error()
   if(version!==refreshVersion)return
   A.replaceChildren(guide)
   if(location.hash.startsWith('#guide/'))document.getElementById(location.hash.slice(1))?.scrollIntoView()
  }catch{
   if(version===refreshVersion)A.innerHTML='<p role="alert">Không tải được hướng dẫn.</p>'+button('Thử lại','refresh')
  }
 }else A.innerHTML=settingsView()
}
window.addEventListener('popstate',()=>{
 if(page==='guide'&&location.hash.split('/')[0]==='#guide'&&A.querySelector('article.guide'))return
 if(me.user)start().catch(e=>note(e.message))
})
async function edit(id){
 const j=jobs.find(x=>x.id===id)||{name:'',sources:[],folder:'docker',cloud:'docker',remote:'',time:'',enabled:false,limit:0,transfers:2}
 let cats=[];try{cats=await api('catalog/containers')}catch(e){note(e.message)}
 remotes=await api('remotes')
 const keys=await api('keys');const idents=await api('keys/identities');const dbs=await api('catalog/databases');const dirs=j.sources.filter(s=>s.kind==='directory').map(s=>s.ref||'.').join('\n')
 modal('Cấu hình tác vụ',field('Tên tác vụ','name',j.name,'text','required')+'<h3>Nguồn</h3><label>Thư mục trong SOURCE_ROOT · mỗi dòng một thư mục, dấu . là gốc<textarea name="dirs">'+esc(dirs)+'</textarea></label>'+button('Duyệt nguồn','choose','sources:dirs')+field('Tệp Compose trong SOURCE_ROOT (tùy chọn)','compose_file',j.sources.find(s=>s.kind==='compose')?.ref||'')+field('Tên Docker volume độc lập · phân cách bằng dấu phẩy','vol',j.sources.filter(s=>s.kind==='volume').map(s=>s.ref).join(','))+'<details><summary>Chọn container ('+cats.length+')</summary>'+cats.map(c=>'<label><input type="checkbox" name="container" value="'+esc(c.id)+'" '+(j.sources.some(s=>s.ref===c.id||(s.kind==='container_name'&&s.ref===c.name))?'checked':'')+'>'+esc(c.name)+' · '+esc(c.state)+'</label>').join('')+'</details><label><input type="checkbox" name="stop" '+(j.sources.some(s=>s.consistency==='stop')?'checked':'')+'>Dừng container đã chọn khi đóng gói (cần controller)</label><p class="warning">Dữ liệu đang ghi cần bản dump nhất quán. Chỉ chọn nguồn đã chuẩn bị hoặc tệp có thể đọc trực tiếp.</p>'+dbs.map(d=>'<label><input type="checkbox" name="database" value="'+esc(d.id)+'" '+(j.sources.some(s=>s.kind==="database"&&s.ref===d.id)?'checked':'')+'>Dump '+esc(d.engine)+' · '+esc(d.id)+'</label>').join('')+'<h3>Nơi lưu</h3>'+field('Thư mục lưu trên máy chủ','folder',j.folder)+button('Duyệt nơi lưu','choose','backups:folder')+'<label>Kết nối cloud<select name="remote">'+opt('','Chỉ cục bộ',j.remote)+remotes.map(r=>opt(r.name,r.name,j.remote)).join('')+'</select></label>'+field('Thư mục cloud','cloud',j.cloud)+button('Duyệt cloud','choose','cloud:cloud')+'<label>Mã hóa archive và manifest cục bộ<select name="archive_key">'+opt('','Bản rõ',j.archive_key)+keys.map(x=>opt(x,x,j.archive_key)).join('')+'</select></label>'+'<label>Hoặc mã hóa bằng khóa công khai (X25519)<select name="archive_public">'+opt('','Không dùng',j.archive_public)+idents.map(x=>opt(x.name,x.name,j.archive_public)).join('')+'</select></label>'+field('Số tệp truyền song song','transfers',j.transfers,'number','min=1 max=32')+field('MiB/s · 0 là không giới hạn','limit',j.limit,'number','min=0')+'<h3>Lịch chạy</h3><label>Kiểu lịch<select name="schedule">'+['daily','weekly','cron'].map(x=>opt(x,({daily:'Hằng ngày',weekly:'Hằng tuần',cron:'Cron'})[x],j.schedule||'daily')).join('')+'</select></label>'+field('Giờ chạy','time',j.time,'time')+field('Thứ trong tuần · 0 là thứ hai, 6 là chủ nhật','weekdays',(j.weekdays||[0]).join(','))+field('Cron · 5 trường','cron',j.cron||'')+field('Múi giờ IANA','timezone',j.timezone||'Asia/Ho_Chi_Minh')+button('Xem ba lần chạy tiếp','next')+'<label><input type="checkbox" name="enabled" '+(j.enabled?'checked':'')+'>Bật lịch</label>'+'<details><summary>Tự động giữ bản sau lần sao lưu thành công</summary><small>Chỉ xóa ở đích đã có bản khôi phục thử. Nếu không dùng chính sách giữ bản, hãy bỏ tick cả hai ô dưới và để trống mật khẩu.</small><label><input name="rlocal" type="checkbox" '+(j.retention?.local?'checked':'')+'>Bật cho local</label><label><input name="rcloud" type="checkbox" '+(j.retention?.cloud?'checked':'')+'>Bật cho cloud</label>'+field('Giữ bản mới nhất','retain',j.retention?.keep_last||7,'number','min=1')+field('Mật khẩu quản trị khi bật xóa (bắt buộc nếu tick giữ bản)','password','','password')+'</details>'+actions('Lưu tác vụ',id?button('Xóa tác vụ','remove',id):''),async(b,f)=>{
 const sources=[...(b.compose_file?[{kind:'compose',ref:b.compose_file}]:[]),...new FormData(f).getAll('database').map(ref=>({kind:'database',ref,consistency:'dump'})),...b.dirs.split('\n').map(x=>x.trim()).filter(Boolean).map(x=>({kind:'directory',ref:x==='.'?'':x})),...b.vol.split(',').map(x=>x.trim()).filter(Boolean).map(ref=>({kind:'volume',ref})),...new FormData(f).getAll('container').map(ref=>({kind:'container',ref,consistency:b.stop?'stop':'live'}))]
 await api('jobs'+(id?'/'+id:''),{...b,sources,retention:{local:!!b.rlocal,cloud:!!b.rcloud,keep_last:Number(b.retain),min_verified:2,max_delete:3,keep_weekly:4,keep_monthly:12},weekdays:b.weekdays.split(',').map(x=>Number(x.trim())),limit:+b.limit,transfers:+b.transfers,enabled:!!b.enabled,version:j.version},id?'PATCH':'POST');D.close();await refresh()
 })
}
async function remote(id){
 types=await api('providers');const r=remotes.find(x=>x.name===id)
 modal('Kết nối Rclone',field('Tên kết nối','name',id,'text',id?'readonly':'required')+'<label>Dịch vụ<select id="typ" '+(id?'disabled':'')+'>'+Object.keys(types).map(t=>opt(t,t,r?.type||'filen')).join('')+'</select></label><div id="opts"></div>'+actions('Lưu',button('Kiểm tra kết nối','rtest'))+'<div id="rtout"></div>',async b=>{
 const values=Object.fromEntries(types[$('#typ').value].map(k=>[k,b[k]||'']));await api('remotes',{name:b.name,type:$('#typ').value,values,edit:!!id});D.close();await refresh()
 })
 const fields=()=>{const t=$('#typ').value;$('#opts').innerHTML=(t==='filen'?'<p>Lấy API key ban đầu bằng Filen CLI với <code>export-api-key</code>. Khi đổi mật khẩu cần cấp lại khóa.</p>':t==='crypt'?'<p>Nhập remote cơ sở dạng filen-home:backup-root. Cất giữ bộ khóa bên ngoài máy chủ.</p>':t==='webdav'?'<p class="warning">Filén WebDAV (gateway cục bộ): mật khẩu dạng <code>password=&lt;mật khẩu Filen&gt;&amp;twoFactorAuthentication=&lt;mã 2FA&gt;</code>. '+button('Điền gateway Filen cục bộ','gwfill')+'<br><small>Proxy cần đúng tiền tố password=. Lên lịch tự động nên dùng standalone: đặt FILEN_EMAIL/PASSWORD/2FA + WEBDAV_USER/PASS rồi khởi động lại gateway; sau đó user=WEBDAV_USER, pass=WEBDAV_PASS (không cần password=).</small></p>':'')+types[t].map(k=>field(k+(r?.configured.includes(k)?' · bỏ trống để giữ nguyên':''),k,'',/pass|secret|key/i.test(k)?'password':'text')).join('')}
 $('#typ').onchange=fields;fields()
}
async function goTo(id){
 if(page!==id){page=id;history.pushState(null,'','#'+id)}
 await refresh()
 A.focus({preventScroll:true})
 window.scrollTo(0,0)
}
async function act(a,id){
 if(a==='page')await goTo(id)
 if(a==='refresh')await refresh()
 if(a==='close')D.close()
 if(a==='logout'){await api('auth/logout',{});location.reload()}
 if(a==='rtest'){const t=$('#typ').value;if(!types)types={};const vals={};types[t].forEach(k=>{const el=D.querySelector('[name="'+k+'"]');vals[k]=el?el.value:''});$('#rtout').innerHTML='Đang kiểm tra...';try{const r=await api('remotes/probe-inline',{type:t,values:vals});$('#rtout').innerHTML='<p class="probe-good">Kết nối OK'+(r.entries&&r.entries.length?' ('+r.count+' mục gốc)':'')+'.</p>'}catch(err){$('#rtout').innerHTML='<p class="probe-error">'+esc(err.message)+'</p>'}}
 if(a==='gwfill'){const u=D.querySelector('[name=url]'),v=D.querySelector('[name=vendor]');if(u)u.value='http://filen-webdav:1900';if(v)v.value='other';return}
 if(a==='edit')await edit(id)
 if(a==='remote')await remote(id)
 if(a==='run'){await api('jobs/'+id+'/runs',{});await goTo('history')}
 if(['cancel','retry'].includes(a)){await api('runs/'+id+'/'+a,{});await refresh()}
 if(a==='details'){
  const [run,copies,events]=await Promise.all(['','/copies','/events'].map(s=>api('runs/'+id+s)))
  const rows=copies.map(c=>'<li><b>'+esc(c.target)+'</b><code>'+esc(c.path)+'</code></li>').join('')
  const body='<div class="detail-top">'+badge(run.state)+'<strong>'+esc(runTitle(run))+'</strong><small>'+dateTime(run.created)+'</small></div>'+
   '<p>'+esc(run.detail.message||'')+'</p>'+(rows?'<h3>Bản sao tại từng đích</h3><ul class="copy-list">'+rows+'</ul>':'')+
   '<details><summary>Thông tin kỹ thuật và sự kiện ('+events.length+')</summary>'+pretty(run)+pretty(events)+'</details>'
  modal('Chi tiết phiên',body,()=>{})
 }
 if(a==='remove'&&confirm('Xóa tác vụ? Các bản sao vẫn được giữ.')){await api('jobs/'+id,{},'DELETE');D.close();await refresh()}
 if(a==='choose'){
 const [kind,key]=id.split(':');const f=D.querySelector('form'),input=f.elements[key],host=document.createElement('dialog');document.body.append(host);host.onclose=()=>host.remove()
 const walk=async folder=>{const dirs=await api('paths/browse',{kind,folder,remote:f.elements.remote.value});host._sel=host._sel||new Set();host.innerHTML='<h3>Chọn thư mục · /'+esc(folder)+'</h3>'+(dirs.length?dirs.map((s,i)=>{const full=[folder,s.replace(/\/$/,'')].filter(Boolean).join('/');return '<div><input type="checkbox" data-dir="'+esc(full)+'"'+(host._sel.has(full)?' checked':'')+'> '+esc(s)+' <button type="button" data-idx="'+i+'">Mở</button></div>'}).join(''):'<p><em>Không có thư mục con.</em></p>')+'<div class="actions"><button type="button" id="ok">OK (thêm mục đã tick)</button><button type="button" id="here">Chọn thư mục này</button><button type="button" id="up">Lên</button><button type="button" id="exit">Hủy</button></div>';host.onclick=async e=>{try{const cb=e.target.closest('[data-dir]');if(cb){cb.checked?host._sel.add(cb.dataset.dir):host._sel.delete(cb.dataset.dir);return}if(e.target.id==='exit')return host.close();if(e.target.id==='here'){if(key==='dirs'){host._sel.add(folder||'.');}else{input.value=folder;return host.close()}}if(e.target.id==='ok'){if(key==='dirs'){const add=[...host._sel];input.value=[input.value,...add.map(x=>x||'.')].filter(Boolean).join('\n')}else{const one=[...host._sel][0];if(one)input.value=one}return host.close()}if(e.target.id==='up')return await walk(folder.split('/').slice(0,-1).join('/'));if(e.target.dataset.idx!==undefined)return await walk([folder,dirs[e.target.dataset.idx].replace(/\/$/,'')].filter(Boolean).join('/'))}catch(err){alert(err.message)}}}
 try{await walk('');host.showModal()}catch(e){host.remove();throw e}
 }
 if(a==='probe')modal('Kiểm tra '+id,field('Thư mục từ xa','folder')+'<label><input type="checkbox" name="write">Thử ghi và đọc lại tệp mẫu</label><label><input type="checkbox" name="delete">Xóa đúng tệp thử sau khi đọc</label>'+actions('Kiểm tra')+'<div id="out"></div>',async b=>{$('#out').innerHTML=pretty(await api('remotes/'+id+'/probe',{folder:b.folder,write:!!b.write,delete:!!b.delete}))})
 if(a==='preview'){const c=copies[+id],targets=await api('catalog/restore-profiles');modal('Xem trước khôi phục',field('Thư mục trong RESTORE_ROOT','target','restore-'+Date.now())+'<label>Chế độ<select name="mode"><option value="new">Xuất sang nơi mới</option><option value="merge">Gộp vào bản xuất V2, giữ tệp cũ</option><option value="replace">Thay bản xuất V2, giữ thư mục hoàn tác</option></select></label>'+'<label>Database đích<select name="db_profile">'+opt('','Chỉ xuất tệp','')+targets.map(x=>opt(x.id,x.engine+' · '+x.id,'')).join('')+'</select></label>'+field('Tên profile database nguồn (nếu nạp DB)','db_source')+field('ID artifact cần sao chép sang Docker volume mới (tùy chọn)','volume_artifact')+actions('Xem trước')+'<div id="out"></div>',async b=>{preview=await api('restores/preview',{ref:{folder:c.folder,remote:c.remote},target:b.target,mode:b.mode,db_profile:b.db_profile,db_source:b.db_source,volume_artifact:b.volume_artifact});$('#out').innerHTML=restoreSummary(preview)})}
 if(a==='apply'){const send=async password=>api('restores/apply',{plan_id:preview.plan_id,hash:preview.hash,password});if(preview.mode!=='new'||preview.database||preview.volume_index){modal('Xác nhận thay đổi bản xuất',field('Mật khẩu quản trị','password','','password')+actions('Tiến hành'),async b=>{await send(b.password);D.close();await goTo('history')});return}await send('');D.close();await goTo('history')}
 if(a==='password')modal('Đổi mật khẩu',field('Mật khẩu hiện tại','old','','password')+field('Mật khẩu mới','new','','password')+actions('Lưu'),async b=>{await api('auth/change-password',b);location.reload()})
 if(a==='user')modal('Tạo tài khoản',field('Tên','name')+field('Mật khẩu','password','','password')+'<label>Vai trò<select name="role">'+['viewer','operator','admin'].map(x=>opt(x,x,'viewer')).join('')+'</select></label>'+actions('Tạo'),async b=>{await api('users',b);D.close();note('Đã tạo.')})
 if(a==='dbprofile')modal('Profile database',field('Tên profile','name')+'<label>Loại<select name="engine">'+['postgres','mariadb','redis'].map(x=>opt(x,x,'postgres')).join('')+'</select></label><label>Vai trò<select name="role"><option value="source">Nguồn</option><option value="restore">Đích phục hồi cô lập</option></select></label>'+field('Host','host')+field('Port tùy chọn','port')+field('Database','database')+field('User DB','user')+field('Mật khẩu DB','db_password','','password')+'<label><input name="confirm_isolated" type="checkbox">Đích này dành riêng cho phục hồi</label>'+field('Mật khẩu quản trị V2','password','','password')+actions('Lưu profile'),async b=>{await api('database-profiles',{...b,confirm_isolated:!!b.confirm_isolated});D.close()})
 if(a==='signinfo')modal('Khóa ký máy này',kv(await api('keys/signing')),()=>{})
 if(a==='trust')modal('Ghim khóa máy nguồn',field('Host ID','host_id')+field('Khóa công khai','public_key')+field('SHA-256 nhận qua kênh độc lập','fingerprint')+field('Mật khẩu quản trị','password','','password')+actions('Ghim khóa'),async b=>{await api('keys/trust',b);D.close()})
 if(a==='newkey'){const k=await api('keys',{});note('Khóa mới '+k.key_id+' · hãy xuất bộ khôi phục.')}
 if(a==='rotatekey')modal('Xoay khóa archive',field('Mật khẩu quản trị','password','','password','required')+actions('Tạo khóa mới'),async b=>{const k=await api('keys/rotate',b);D.close();note('Khóa archive mới '+k.new_key_id+' · hãy xuất bộ khôi phục.')})
 if(a==='retirekey'){modal('Ngừng khóa archive',field('ID khóa','key_id','','text','required')+'<p class="warning">Bản đã mã hóa bằng khóa này sẽ không giải mã được sau khi ngừng. Đảm bảo không còn tác vụ dùng khóa và bạn đã xuất gói khôi phục.</p>'+field('Mật khẩu quản trị','password','','password')+actions('Ngừng khóa'),async b=>{await api('keys/retire',b);D.close();note('Đã ngừng khóa '+b.key_id)})}
 if(a==='identitykey')modal('Tạo khóa công khai (X25519)',field('Tên khóa','name')+'<p class="warning">Lưu khóa riêng ra ngoài máy chủ. Dùng khóa công khai này để mã hóa archive; khôi phục trên máy mới chỉ cần khóa riêng (nằm trong bộ khôi phục).</p>'+actions('Tạo'),async b=>{const r=await api('keys/identity',b);note('Đã tạo khóa '+r.name+' · công khai '+r.public)})
 if(a==='identitylist')modal('Danh sách khóa công khai',kv(await api('keys/identities')),()=>{})
 if(a==='passphrasekey')modal('Tạo khóa archive từ mật khẩu',field('Mật khẩu tạo khóa · 14–512 ký tự','passphrase','','password')+'<p class="warning">Khóa được suy ra từ mật khẩu bằng scrypt và lưu trong vault (kèm bộ khôi phục). Nhờ đó lịch chạy tự động và khôi phục vẫn dùng được mà không phải nhập lại mỗi lần.</p>'+actions('Tạo khóa'),async b=>{const r=await api('keys/passphrase',b);D.close();note('Đã tạo khóa '+r.key_id+' · chọn khóa này khi tạo tác vụ.')})
 if(a==='alerts')modal('Cảnh báo vận hành',kv(await api('alerts')),()=>{})
 if(a==='grants'){const users=await api('users'),js=await api('jobs');modal('Phân quyền theo tác vụ','<label>Tài khoản<select name="name">'+users.filter(x=>x.name!==me.user).map(x=>opt(x.name,x.name,'')).join('')+'</select></label><label>Vai trò<select name="role">'+['viewer','operator','admin'].map(x=>opt(x,x,'viewer')).join('')+'</select></label><p>Chọn toàn bộ tác vụ được phép. Danh sách này thay thế phân quyền cũ.</p>'+js.map(j=>'<label><input type="checkbox" name="job" value="'+esc(j.id)+'">'+esc(j.name)+'</label>').join('')+actions('Lưu quyền'),async(b,f)=>{await api('users/'+b.name,{role:b.role,jobs:new FormData(f).getAll('job')},'PATCH');D.close()})}
 if(a==='next'){
 const values=Object.fromEntries(new FormData(D.querySelector('form')))
 values.weekdays=values.weekdays.split(',').map(Number)
 const times=await api('schedule/preview',values)
 note(times.length?times.join(' · '):'Chưa có lần chạy trong 5 năm tới.')
 }
 if(a==='health')modal('Sức khỏe hệ thống',healthView(await api('system/health')),()=>{})
 if(a==='sqlite')modal('Tạo bản sao SQLite nhất quán',field('Mật khẩu quản trị','password','','password')+actions('Sao lưu'),async b=>{const r=await api('system/backup-sqlite',b);D.close();note('Đã lưu runtime/web/'+r.file)})
 if(a==='maintenance'){
 const base='jobs/'+id, conf=await api(base+'/maintenance')
 modal('Bảo trì kho',field('Chu kỳ xác minh (giờ, 0 để tắt)','interval_hours',conf.interval_hours,'number','min=0 max=8760')+field('Dọn bản dở sau (giờ, 0 để giữ)','partial_hours',conf.partial_hours,'number','min=0 max=8760')+field('Dọn kho cách ly sau (ngày, 0 để giữ)','quarantine_days',conf.quarantine_days,'number','min=0 max=3650')+field('Mật khẩu quản trị','password','','password')+actions('Lưu chính sách',button('Chỉ xác minh ngay','verifyjob',id)),async b=>{await api(base+'/maintenance',{password:b.password,interval_hours:Number(b.interval_hours),partial_hours:Number(b.partial_hours),quarantine_days:Number(b.quarantine_days)});D.close();note('Đã lưu chính sách bảo trì.')})
 }
 if(a==='verifyjob'){await api('jobs/'+id+'/verify',{});D.close();await goTo('history')}
 if(a==='quarantine'){
 const records=await api('retention/quarantine')
 if(!records.length){note('Kho cách ly trống.');return}
 modal('Đưa bản cách ly về kho','<label>Bản sao<select name="receipt">'+records.map(r=>opt(r.receipt,(r.ref.remote||'local')+' / '+r.ref.folder,'')).join('')+'</select></label>'+field('Mật khẩu quản trị','password','','password')+actions('Kiểm tra và đưa về kho'),async b=>{await api('retention/quarantine/return',b);D.close();note('Đã đưa bản sao về kho.')})
 }
 if(a==='audit'){
  const records=await api('audit')
  modal('Nhật ký quản trị','<label class="audit-search">'+icon('search')+'<input id="audit-filter" type="search" aria-label="Tìm trong nhật ký" placeholder="Tìm tài khoản hoặc thao tác…"></label><div id="audit-results">'+auditList(records)+'</div>',()=>{})
  $('#audit-filter').oninput=e=>{$('#audit-results').innerHTML=auditList(records,e.target.value)}
 }
 if(a==='retention'){
 const js=await api('jobs');if(!js.length)throw Error('Chưa có tác vụ.')
 modal('Xem trước chính sách giữ bản','<label>Tác vụ<select name="job_id">'+js.map(j=>opt(j.id,j.name,'')).join('')+'</select></label><label><input type="checkbox" name="cloud">Áp dụng cho bản cloud</label>'+field('Giữ gần nhất','keep_last',7,'number','min=1')+field('Số tuần','keep_weekly',4,'number','min=0')+field('Số tháng','keep_monthly',12,'number','min=0')+actions('Xem trước')+'<div id="out"></div>',async b=>{
 const p=await api('retention/preview',{...b,cloud:!!b.cloud});$('#out').innerHTML='<p>'+p.items.length+' bản. Đề xuất xóa '+p.candidates.length+' bản.</p>'+pretty(p.candidates.map(x=>x.ref.folder))
 if(!p.allowed)$('#out').append('Chặn xóa do thiếu bản khôi phục thử hoặc vượt giới hạn.')
 if(p.allowed&&p.candidates.length){const btn=document.createElement('button');btn.type='button';btn.textContent='Xác nhận kế hoạch xóa';$('#out').append(btn);btn.onclick=()=>modal('Xác nhận xóa '+p.candidates.length+' phiên',pretty(p.candidates.map(x=>x.ref.folder))+field('Mật khẩu quản trị','password','','password')+actions('Xóa đúng các phiên trên'),async f=>{await api('retention/apply',{plan_id:p.plan_id,digest:p.digest,password:f.password});D.close();note('Đã áp dụng kế hoạch.')})}
 })}
 if(a==='export'||a==='import')modal('Bộ khôi phục kết nối Rclone',field('Mật khẩu tài khoản hiện tại','password','','password')+field('Mật khẩu mở gói · tối thiểu 14 ký tự','passphrase','','password')+(a==='import'?'<label>Nội dung tệp gói đã mã hóa<textarea name="bundle" required></textarea></label>':'')+actions(a==='export'?'Tải gói mã hóa':'Kiểm tra rồi nhập'),async b=>{if(a==='export'){const v=await api('config/export',b),url=URL.createObjectURL(new Blob([v]));const link=document.createElement('a');link.href=url;link.download='rclone-v2-keys.txt';link.click();setTimeout(()=>URL.revokeObjectURL(url),3000)}else{const names=await api('config/import/preview',b);if(confirm('Nhập các remote: '+names.join(', ')+'?'))await api('config/import/apply',b)}D.close()})
}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-act]');if(!b)return;b.disabled=true;try{await act(b.dataset.act,b.dataset.id)}catch(err){note(err.message)}finally{b.disabled=false}})
setInterval(()=>{if(me.user&&!document.hidden&&!D.open&&page==='history'&&!document.activeElement?.matches('button,select,input'))refresh().catch(e=>note(e.message))},3500)
start().catch(e=>note(e.message))
