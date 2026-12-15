const paths = {
 guide:'M3 4c3-1 6-1 9 1 3-2 6-2 9-1v15c-3-1-6-1-9 1-3-2-6-2-9-1zM12 5v15',
 jobs:'M3 5h7l2 2h9v12H3z', history:'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2',
 storage:'M7 18H6a4 4 0 0 1-1-8 7 7 0 0 1 13-1 4.5 4.5 0 0 1 0 9h-1M9 18h6',
 restore:'M12 3v10m-4-4 4 4 4-4M4 14v6h16v-6', settings:'M4 6h16M4 12h16M4 18h16M8 3v6m8 0v6m-6 0v6',
 logout:'M10 4H4v16h6m-1-8h12m-4-4 4 4-4 4', plus:'M12 5v14M5 12h14',
 search:'M15.5 15.5 21 21M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',
 calendar:'M3 5h18v15H3zM3 10h18M7 3v5m10-5v5',
 check:'M20 6 9 17l-5-5', ok:'M21 12a9 9 0 1 1-3-7M8 12l3 3 8-9',
 activity:'M2 12h5l3-7 4 14 3-7h5', layers:'m12 3 10 5-10 5L2 8zm-9 10 9 5 9-5m-18 5 9 5 9-5',
 server:'M3 3h18v7H3zm0 11h18v7H3zM6 6h3m-3 11h3',
 key:'M14 12a5 5 0 1 0-3-5L3 15v5h5v-3h3z',
 shield:'m12 2 8 3v6c0 5-3 8-8 11-5-3-8-6-8-11V5zM8 11l3 3 5-6',
 arrow:'M4 12h15m-6-6 6 6-6 6', play:'m7 4 13 8-13 8z',
 person:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21a8 8 0 0 1 16 0',
 refresh:'M20 10a8 8 0 0 0-14-5L3 8m0-5v5h5m-4 6a8 8 0 0 0 14 5l3-3m0 5v-5h-5',
 chevron:'m9 5 7 7-7 7', archive:'M3 4h18v4H3zm2 4v12h14V8M10 12h4',
 lock:'M5 10h14v11H5zm3 0V7a4 4 0 0 1 8 0v3', dots:'M4 12h1m6 0h1m6 0h1'
}
function icon(name){return '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[name]+'"/></svg>'}
const pageNames={jobs:'Tác vụ',history:'Lịch sử',storage:'Kết nối',restore:'Khôi phục',guide:'Hướng dẫn',settings:'Quản trị'}
function visiblePage(id){
 return Object.hasOwn(pageNames,id)&&(admin()||['jobs','history','guide','settings'].includes(id))
}
const roleNames={admin:'Quản trị viên',operator:'Vận hành',viewer:'Chỉ xem'}
const statesVi={succeeded:'Thành công',failed:'Thất bại',partial:'Một phần',recovery_required:'Cần đối soát',running:'Đang chạy',queued:'Đang chờ',interrupted:'Gián đoạn',cancel_requested:'Đang hủy',cancelled:'Đã hủy',legacy:'Phiên V1'}
const kinds={backup:'Sao lưu',restore:'Khôi phục',maintenance:'Bảo trì kho',legacy:'Phiên V1'}
const sourceKinds={volume:'Volume',directory:'Thư mục',project:'Dự án',database:'Database',container:'Container',container_name:'Container',compose:'Compose'}
function stateClass(s){return s==='succeeded'?'good':['failed','partial','recovery_required','interrupted'].includes(s)?'bad':['running','queued','cancel_requested'].includes(s)?'busy':'neutral'}
function runBadge(r){return r.state==='succeeded'&&(r.detail?.result?.coverage?.omitted_count||r.detail?.coverage?.omitted_count)?'<span class="status bad">Hoàn tất có cảnh báo</span>':badge(r.state)}
function badge(s){return '<span class="status '+stateClass(s)+'"><i></i>'+esc(statesVi[s]||s)+'</span>'}
function dateTime(v){return new Intl.DateTimeFormat('vi-VN',{dateStyle:'short',timeStyle:'short'}).format(new Date(v*1000))}
const viNumber=new Intl.NumberFormat('vi-VN',{maximumFractionDigits:2})
function freeSpace(bytes){
 if(!Number.isFinite(bytes)||bytes<0)return 'Chưa có số liệu'
 const units=['B','KiB','MiB','GiB','TiB','PiB']
 let unit=0,amount=bytes
 while(amount>=1024&&unit<units.length-1){amount/=1024;unit++}
 return viNumber.format(amount)+' '+units[unit]
}
function healthView(data){
 const status=(flag,yes,no,offStyle='neutral')=>{
  const text=flag===true?yes:flag===false?no:'Chưa có số liệu'
  const style=flag===true?'good':flag===false?offStyle:'neutral'
  return '<span class="status '+style+'"><i></i>'+esc(text)+'</span>'
 }
 const age=data.catalog_age_seconds
 const areas={'/backups':'Kho sao lưu','/restore':'Vùng khôi phục','/tmp':'Vùng tạm'}
 const disks=Object.entries(data.free_bytes||{}).map(([path,bytes])=>
  '<div class="disk-tile"><small>'+esc(areas[path]||'Vùng lưu trữ')+'</small><strong>'+freeSpace(bytes)+'</strong><code>'+esc(path)+'</code></div>')
 const clients=Object.entries(data.clients||{}).map(([name,installed])=>
  '<li><code>'+esc(name)+'</code>'+status(installed,'Đã cài','Chưa cài','bad')+'</li>')
 return '<div class="health-report"><section class="health-catalog"><span class="tile">'+icon('server')+'</span><div><h3>Danh mục Docker</h3><small>'+
  (Number.isFinite(age)?'Cập nhật cách đây '+viNumber.format(age)+' giây':'Chưa ghi nhận lần cập nhật')+'</small></div>'+
  status(data.catalog_ready,'Sẵn sàng','Chưa sẵn sàng','bad')+'</section>'+
  '<dl class="health-facts"><div><dt>Phiên đang chạy</dt><dd>'+esc(data.active_run??'Không có phiên đang chạy')+'</dd></div>'+
  '<div><dt>Bộ điều khiển Docker</dt><dd>'+status(data.controller,'Đã kết nối','Chưa kết nối')+'</dd></div>'+
  '<div><dt>Phiên bản lược đồ SQLite</dt><dd>'+esc(data.sqlite_schema??'Chưa có số liệu')+'</dd></div></dl>'+
  '<section><h3>Dung lượng còn trống</h3><div class="disk-grid">'+(disks.join('')||'<p>Chưa có số liệu dung lượng.</p>')+'</div></section>'+
  '<section><h3>Công cụ trong worker</h3>'+(clients.length?'<ul class="client-list">'+clients.join('')+'</ul>':'<p>Chưa có danh sách công cụ.</p>')+'</section></div>'
}

const auditActions={
 'auth/login':'Đăng nhập','auth/logout':'Đăng xuất','auth/setup':'Thiết lập quản trị viên','auth/change-password':'Đổi mật khẩu',
 'auth/sessions/:id':'Thu hồi phiên đăng nhập','migrate-v1':'Nhập dữ liệu từ V1',
 'users':'Tạo người dùng','users/:id':'Cập nhật phân quyền',
 'jobs':'Tạo tác vụ','PATCH jobs/:id':'Sửa tác vụ','DELETE jobs/:id':'Xóa tác vụ',
 'jobs/:id/runs':'Yêu cầu chạy sao lưu','jobs/:id/maintenance':'Cập nhật lịch bảo trì','jobs/:id/verify':'Yêu cầu xác minh kho',
 'runs/:id/cancel':'Yêu cầu hủy phiên','runs/:id/retry':'Yêu cầu thử lại','runs/:id/reconcile':'Đối soát phiên',
 'paths/browse':'Duyệt thư mục','schedule/preview':'Xem trước lịch chạy','database-profiles':'Lưu profile database',
 'remotes':'Lưu kết nối lưu trữ','remotes/probe-inline':'Thử kết nối lưu trữ','remotes/:id/probe':'Kiểm tra quyền lưu trữ',
 'repositories/scan':'Quét kho sao lưu','copies/pin':'Cập nhật trạng thái ghim bản sao',
 'retention/preview':'Xem trước chính sách giữ bản','retention/apply':'Áp dụng chính sách giữ bản',
 'retention/quarantine/return':'Đưa bản cách ly về kho','restores/preview':'Xem trước khôi phục','restores/apply':'Yêu cầu khôi phục',
 'keys':'Tạo khóa archive','keys/rotate':'Xoay khóa archive','keys/retire':'Ngừng khóa archive','keys/trust':'Ghim khóa máy nguồn',
 'keys/identity':'Tạo khóa công khai','keys/passphrase':'Tạo khóa từ mật khẩu','system/backup-sqlite':'Sao lưu SQLite',
 'notifications/test':'Thử gửi thông báo','config/export':'Xuất gói kết nối và khóa',
 'config/import/preview':'Kiểm tra gói kết nối','config/import/apply':'Nhập gói kết nối và khóa'
}
function auditLabel(action){
 const [method,route]=action.includes(' ')?action.split(' '):['',action]
 if(Object.hasOwn(auditActions,route))return auditActions[route]
 const parts=route.split('/')
 if(parts[0]==='auth'&&parts[1]==='sessions'&&parts.length===3)parts[2]=':id'
 else if(['jobs','users','runs','remotes'].includes(parts[0])&&parts.length>1)parts[1]=':id'
 const pattern=parts.join('/')
 return auditActions[method+' '+pattern]||(Object.hasOwn(auditActions,pattern)?auditActions[pattern]:action)
}
const auditClock=new Intl.DateTimeFormat('vi-VN',{dateStyle:'short',timeStyle:'medium'})
function auditList(records,query=''){
 const term=query.trim().toLocaleLowerCase('vi')
 const visible=records.filter(r=>[r.user,r.action,auditLabel(r.action||''),r.object,r.seq].join(' ').toLocaleLowerCase('vi').includes(term))
 if(!visible.length)return empty('history',records.length?'Không tìm thấy hoạt động phù hợp':'Chưa có hoạt động quản trị')
 return '<div class="audit-list">'+visible.map(r=>{
  const when=new Date(r.at*1000)
  const time=r.at!=null&&Number.isFinite(when.getTime())?'<time datetime="'+when.toISOString()+'">'+auditClock.format(when)+'</time>':'Chưa rõ thời điểm'
  return '<details class="audit-entry"><summary><span class="audit-symbol">'+icon('history')+'</span><span><strong>'+esc(auditLabel(r.action||'Hoạt động chưa rõ'))+
   '</strong><small>'+icon('person')+esc(r.user||'Chưa rõ tài khoản')+'</small></span><span class="audit-time">'+time+'</span>'+icon('chevron')+'</summary>'+
   '<dl><dt>Mã bản ghi</dt><dd>#'+esc(r.seq)+'</dd><dt>Thao tác gốc</dt><dd><code>'+esc(r.action)+'</code></dd>'+
   (r.object?'<dt>Đối tượng</dt><dd>'+esc(r.object)+'</dd>':'')+'</dl></details>'
 }).join('')+'</div>'
}
function command(label,act,glyph,id='',primary=false){return '<button type="button" class="'+(primary?'primary':'')+'" data-act="'+act+'" data-id="'+esc(id)+'">'+icon(glyph)+esc(label)+'</button>'}
function heading(title,subtitle,action=''){return '<div class="pagehead"><div><h1>'+esc(title)+'</h1><p>'+esc(subtitle)+'</p></div>'+action+'</div>'}
function empty(glyph,text,detail=''){return '<div class="empty"><span class="tile">'+icon(glyph)+'</span><div><strong>'+esc(text)+'</strong>'+(detail?'<p>'+esc(detail)+'</p>':'')+'</div></div>'}
function shell(){
 const items=Object.keys(pageNames).filter(visiblePage)
 $('#nav').innerHTML=items.map(k=>'<button type="button" data-act="page" data-id="'+k+'" '+(page===k?'aria-current="page"':'')+'>'+icon(k)+'<span>'+pageNames[k]+'</span></button>').join('')
 $('#account').innerHTML='<span class="avatar">'+esc(me.user.slice(0,1).toUpperCase())+'</span><span><b>'+esc(me.user)+'</b><small>'+esc(roleNames[me.role]||me.role)+'</small></span><button type="button" aria-label="Đăng xuất" title="Đăng xuất" data-act="logout">'+icon('logout')+'</button>'
 $('#crumb').textContent=pageNames[page]
 $('#today').innerHTML=icon('calendar')+esc(new Intl.DateTimeFormat('vi-VN',{day:'numeric',month:'long',year:'numeric'}).format(new Date()))
 document.title=pageNames[page]+' · D2F-Sync'
}
function loginView(setup){
 const title=setup?'Tạo quản trị viên':'Đăng nhập'
 const labels=['Docker','Filen','Cloud']
 return '<div class="signin"><div class="architecture"><img class="brand" src="/logod2f.svg" width="790" height="168" alt="TDev × D2F-Sync"><div class="rack" aria-hidden="true"><i></i><i></i><i></i><i></i></div><div class="arch-caption"><h2>Docker to Filen Sync</h2><div class="flow">'+labels.map(s=>'<span>'+s+'</span>').join(icon('arrow'))+'</div></div></div><div class="signin-panel"><div class="tile">'+icon('shield')+'</div><h1>'+title+'</h1><p>'+(setup?'Thiết lập tài khoản quản trị đầu tiên trên máy chủ.':'Truy cập không gian quản lý bản sao của bạn.')+'</p><form id="login">'+field('Tên đăng nhập','name','','text','required autocomplete="username"')+field('Mật khẩu','password','','password','required autocomplete="'+(setup?'new-password':'current-password')+'"')+(setup?field('Mã thiết lập từ máy chủ','token','','password','required')+'<small>Mã trong <code>runtime/web/setup-token</code> có hiệu lực 24 giờ.</small>':'')+actions(setup?'Tạo tài khoản':'Đăng nhập')+'</form></div></div>'
}
function metrics(){
 const enabled=jobs.filter(j=>j.enabled).length
 const cards=[['layers','Tác vụ sao lưu',jobs.length,'Tổng tác vụ hiện có'],['calendar','Lịch tự động',enabled,'Tác vụ đã bật lịch'],['ok','Sao lưu thành công',chartDays.reduce((total,day)=>total+day.ok,0),'Trong 7 ngày qua']]
 return '<div class="metrics">'+cards.map(([glyph,label,value,desc],i)=>'<section class="metric hue-'+i+'"><div><span>'+label+'</span><strong>'+value+'</strong><small>'+desc+'</small></div><i class="tile">'+icon(glyph)+'</i></section>').join('')+'</div>'
}
function runTitle(r){const j=jobs.find(x=>x.id===r.job);return j?(r.kind==='maintenance'?'Bảo trì · ':'')+j.name:(kinds[r.kind]||r.kind)}
function activity(){
 const days=chartDays
 const max=2*Math.ceil(Math.max(2,...days.map(d=>d.ok+d.bad))/2),unit=72/max
 const chart='<svg class="chart" viewBox="0 0 490 108" role="img" aria-label="Số lần sao lưu thành công và gặp lỗi trong 7 ngày">'+[0,1,2].map(i=>'<path d="M22 '+(82-i*36)+'H480"/><text x="1" y="'+(85-i*36)+'">'+Math.round(max*i/2)+'</text>').join('')+days.map((d,i)=>{const x=44+i*66;return '<g><title>'+d.label+' · '+d.ok+' thành công, '+d.bad+' gặp lỗi</title><rect class="track" x="'+x+'" y="79" width="21" height="3" rx="1"/><rect class="bar-ok" x="'+x+'" y="'+(82-d.ok*unit)+'" width="21" height="'+d.ok*unit+'"/><rect class="bar-bad" x="'+x+'" y="'+(82-(d.ok+d.bad)*unit)+'" width="21" height="'+d.bad*unit+'"/><text text-anchor="middle" x="'+(x+10)+'" y="103">'+d.label+'</text></g>'}).join('')+'</svg>'
 return '<div class="insights"><section class="surface activity"><div class="sectionhead"><h2>Hoạt động sao lưu</h2><small>7 ngày qua</small></div>'+chart+'<div class="legend"><span>Thành công</span><span>Gặp lỗi</span></div></section><section class="surface recent"><div class="sectionhead"><h2>Phiên gần đây</h2><button type="button" data-act="page" data-id="history" class="link">Xem lịch sử '+icon('chevron')+'</button></div>'+(runs.length?runs.slice(0,3).map(r=>'<button class="recent-row" data-act="details" data-id="'+esc(r.id)+'"><span class="mini '+stateClass(r.state)+'">'+icon(r.state==='succeeded'?'check':'activity')+'</span><span><b>'+esc(runTitle(r))+'</b><small>'+dateTime(r.created)+'</small></span>'+runBadge(r)+'</button>').join(''):empty('history','Chưa có phiên chạy','Các lần sao lưu và khôi phục sẽ xuất hiện ở đây.'))+'</section></div>'
}
let jobSearch='',jobMode='',runMode='',didScan=false
function taskRows(){
 const list=jobs.filter(j=>j.name.toLocaleLowerCase('vi').includes(jobSearch.toLocaleLowerCase('vi'))&&(!jobMode||Boolean(j.enabled)===(jobMode==='auto')))
 if(!list.length)return jobs.length?empty('search','Không tìm thấy tác vụ','Thử tên khác hoặc thay đổi bộ lọc.'):empty('archive','Chưa có tác vụ sao lưu',admin()?'Chọn “Tạo tác vụ” để cấu hình nguồn và nơi lưu.':'Các tác vụ được cấp quyền sẽ xuất hiện ở đây.')
 return '<div class="task-table"><div class="table-head"><span>Tác vụ / nguồn</span><span>Nơi lưu</span><span>Lịch chạy</span><span>Thao tác</span></div>'+list.map(j=>'<article class="task-row"><div class="identity"><span class="tile">'+icon('layers')+'</span><div><h3>'+esc(j.name)+'</h3><small>'+esc(j.sources.map(s=>(sourceKinds[s.kind]||s.kind)+' · '+(s.ref||'/')).join(', '))+'</small></div></div><div class="cell"><small class="mobile-label">Nơi lưu</small><b>'+esc(j.remote||'Máy chủ')+'</b><small>'+esc((j.remote?j.cloud:j.folder)||'/')+'</small></div><div class="cell"><small class="mobile-label">Lịch chạy</small><span>'+esc(j.enabled?(j.cron&&j.schedule==='cron'?j.cron:j.time||'Tự động'):'Thủ công')+'</span></div><div class="row-actions">'+(me.role!=='viewer'?command('Chạy ngay','run','play',j.id):'')+(admin()?'<details class="menu"><summary aria-label="Tùy chọn tác vụ '+esc(j.name)+'">'+icon('dots')+'</summary><div>'+button('Sửa','edit',j.id)+button('Bảo trì kho','maintenance',j.id)+'</div></details>':'')+'</div></article>').join('')+'</div>'
}
function jobsView(){
 return heading('Tác vụ sao lưu','Quản lý nguồn dữ liệu, lịch chạy và bản sao Docker.',admin()?command('Tạo tác vụ','edit','plus','',true):'')+metrics()+activity()+'<section class="surface inventory"><div class="sectionhead"><h2>Danh sách tác vụ <span class="count">'+jobs.length+'</span></h2><div class="filters"><label class="search">'+icon('search')+'<input id="job-search" type="search" aria-label="Tìm tác vụ" placeholder="Tìm tác vụ…" value="'+esc(jobSearch)+'"></label><select aria-label="Lọc theo lịch" id="job-mode">'+opt('','Mọi lịch chạy',jobMode)+opt('auto','Tự động',jobMode)+opt('manual','Thủ công',jobMode)+'</select></div></div><div id="job-list">'+taskRows()+'</div></section>'
}
function historyView(){
 const list=runs.filter(r=>!runMode||r.state===runMode)
 return heading('Phiên chạy','Theo dõi tiến trình sao lưu, bảo trì và khôi phục.',command('Làm mới','refresh','refresh'))+'<section class="surface inventory"><div class="sectionhead"><h2>Lịch sử <span class="count">'+list.length+'</span></h2><select id="run-mode" aria-label="Lọc trạng thái">'+opt('','Mọi trạng thái',runMode)+Object.entries(statesVi).map(([k,v])=>opt(k,v,runMode)).join('')+'</select></div>'+(list.length?list.map(r=>'<article class="history-row"><div class="identity"><span class="tile">'+icon(r.kind==='restore'?'restore':'activity')+'</span><div><h3>'+esc(runTitle(r))+'</h3><small>'+esc(kinds[r.kind]||r.kind)+' · '+dateTime(r.created)+'</small>'+runActivityLine(r)+'</div></div><div>'+runBadge(r)+'</div><div class="row-actions">'+button('Chi tiết','details',r.id)+(me.role!=='viewer'&&['running','queued'].includes(r.state)?button('Yêu cầu hủy','cancel',r.id):'')+(me.role!=='viewer'&&r.kind==='backup'&&['partial','failed','interrupted','cancelled'].includes(r.state)?button('Thử lại','retry',r.id):'')+'</div></article>').join(''):empty('history','Chưa có phiên phù hợp'))+'</section>'
}
function storageView(){
 return heading('Kết nối lưu trữ','Quản lý các đích lưu trữ mà Rclone sử dụng.',command('Thêm kết nối','remote','plus','',true))+'<section class="surface inventory"><div class="sectionhead"><h2>Kết nối đã cấu hình <span class="count">'+remotes.length+'</span></h2></div>'+(remotes.length?remotes.map(r=>'<article class="storage-row"><div class="identity"><span class="tile">'+icon('storage')+'</span><div><h3>'+esc(r.name)+'</h3><small>'+esc(r.type)+'</small></div></div><div class="row-actions">'+button('Kiểm tra quyền','probe',r.name)+button('Cập nhật','remote',r.name)+'</div></article>').join(''):empty('storage','Chưa có kết nối','Thêm Filen, WebDAV, S3 hoặc một đích lưu trữ khác.'))+'</section>'
}
function restoreView(){
 return heading('Khôi phục bản sao','Quét kho, xem trước nội dung rồi chọn đích phục hồi.')+'<section class="surface"><div class="sectionhead"><h2>'+icon('storage')+' Chọn kho lưu trữ</h2></div><form id="scan" class="scan-form"><label>Kho<select name="remote">'+opt('','Trên máy chủ',scanRef.remote)+remotes.map(r=>opt(r.name,r.name,scanRef.remote)).join('')+'</select></label>'+field('Thư mục bắt đầu quét','folder',scanRef.folder)+actions('Quét kho')+'</form></section><section class="surface inventory"><div class="sectionhead"><h2>Bản sao tìm thấy'+(didScan?' <span class="count">'+copies.length+'</span>':'')+'</h2></div>'+(copies.length?restoreCards(copies):empty('restore',didScan?'Không tìm thấy bản sao':'Chưa quét kho',didScan?'Kiểm tra lại thư mục hoặc chọn kho khác.':'Chọn kho và thư mục phía trên để tìm bản sao.'))+'</section>'+decryptTool()
}
function settingsView(){
 const sections=[
 ['person','Tài khoản và quyền',[['Đổi mật khẩu','password'],['Tạo người dùng','user'],['Phân quyền','grants']]],
 ['server','Vận hành',[['Sức khỏe hệ thống','health'],['Quyền dừng container','stop-permissions'],['Cảnh báo','alerts'],['Nhật ký','audit'],['Profile database','dbprofile']]],
 ['archive','Kho và chính sách',[['Chính sách giữ bản','retention'],['Kho cách ly','quarantine'],['Sao lưu SQLite','sqlite']]],
 ['key','Khóa mã hóa',[['Tạo khóa archive','newkey'],['Xoay khóa archive','rotatekey'],['Ngừng khóa archive','retirekey'],['Tạo khóa từ mật khẩu','passphrasekey'],['Tạo khóa công khai','identitykey'],['Khóa công khai','identitylist']]],
 ['shield','Xác minh máy nguồn',[['Khóa ký máy này','signinfo'],['Tin cậy máy nguồn','trust']]],
 ['restore','Gói khôi phục',[['Xuất kết nối và khóa','export'],['Nhập gói kết nối','import']]]]
 return heading('Quản trị','Tài khoản, chính sách lưu trữ và bảo mật hệ thống.')+'<div class="setting-grid">'+sections.map(([glyph,name,links])=>{const visible=links.filter(([,act])=>admin()||act==='password');return visible.length?'<section class="surface setting"><span class="tile">'+icon(glyph)+'</span><h2>'+name+'</h2>'+visible.map(([label,act])=>'<button data-act="'+act+'">'+label+icon('chevron')+'</button>').join('')+'</section>':''}).join('')+'</div>'
}

function organizeEditor(form){
 const headings=Array.from(form.querySelectorAll(':scope > h3'))
 const footer=form.querySelector(':scope > .actions')
 if(headings.length!==3||!footer)return
 const tabs=document.createElement('div')
 tabs.className='editor-tabs'
 tabs.setAttribute('role','tablist')
 tabs.setAttribute('aria-label','Phần cấu hình')
 const panels=headings.map((heading,i)=>{
  const panel=document.createElement('section')
  panel.id='edit-panel-'+i
  panel.setAttribute('role','tabpanel')
  panel.setAttribute('aria-labelledby','edit-tab-'+i)
  const tab=document.createElement('button')
  tab.type='button'
  tab.id='edit-tab-'+i
  tab.setAttribute('role','tab')
  tab.setAttribute('aria-controls',panel.id)
  tab.textContent=heading.textContent
  tabs.append(tab)
  return panel
 })
 let index=0
 for(const node of Array.from(form.children)){
  if(node===footer)continue
  if(headings.includes(node)){index=headings.indexOf(node);node.remove()}
  else panels[index].append(node)
 }
 form.prepend(tabs,...panels)
 function select(n){
  panels.forEach((panel,i)=>{
   panel.hidden=i!==n
   tabs.children[i].setAttribute('aria-selected',String(i===n))
   tabs.children[i].tabIndex=i===n?0:-1
  })
 }
 Array.from(tabs.children).forEach((tab,i)=>{
  tab.onclick=()=>select(i)
  tab.onkeydown=e=>{
   const targets={ArrowRight:(i+1)%3,ArrowLeft:(i+2)%3,Home:0,End:2}
   if(Object.hasOwn(targets,e.key)){e.preventDefault();select(targets[e.key]);tabs.children[targets[e.key]].focus()}
  }
 })
 form.addEventListener('invalid',e=>{const i=panels.findIndex(p=>p.contains(e.target));if(i>=0)select(i)},true)
 const {archive_key:symmetric,archive_public:identity,remote}=form.elements
 if(symmetric&&identity){
  symmetric.addEventListener('change',()=>{if(symmetric.value)identity.value=''})
  identity.addEventListener('change',()=>{if(identity.value)symmetric.value=''})
 }
 const browseCloud=form.querySelector('[data-id="cloud:cloud"]')
 if(remote&&browseCloud){
  const sync=()=>{browseCloud.disabled=!remote.value}
  remote.addEventListener('change',sync);sync()
 }
 select(0)
}

function restoreSummary(plan){
 const files=plan.artifacts||[]
 const bytes=files.reduce((sum,file)=>sum+Number(file.bytes||0),0)
 const mode={new:'Thư mục mới',merge:'Gộp dữ liệu',replace:'Thay bản xuất'}
 const info=[
  ['Đích khôi phục',plan.target],
  ['Chế độ',mode[plan.mode]||plan.mode],
  ['Chữ ký',plan.trusted_signature?'Đã xác minh':'Chưa xác minh được'],
  ['Archive',files.length+' · '+new Intl.NumberFormat('vi-VN').format(bytes)+' byte']
 ]
 if(plan.database)info.push(['Database đích',plan.database.profile])
 if(plan.volume_index)info.push(['Tạo Docker volume','Artifact '+plan.volume_index])
 return '<section class="restore-plan"><h3>Kế hoạch khôi phục</h3><dl class="kv">'+info.map(([k,v])=>'<dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd>').join('')+'</dl>'+(plan.coverage?.omitted_count?'<p class="warning">Bản sao đã loại trừ '+esc(plan.coverage.omitted_count)+' mục. Xem chi tiết trước khi khôi phục.</p>':'')+'<details><summary>Danh sách archive và thông tin xác minh</summary>'+pretty(plan)+'</details>'+command('Áp dụng kế hoạch','apply','restore','',true)+'</section>'
}
