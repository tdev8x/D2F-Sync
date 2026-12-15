function archiveFields(job,keys,identities,sevenKeys){
 const seven=job.archive_key?.startsWith('z7-')
 const key=job.archive_key||''
 const publicKey=job.archive_public||''
 if(seven&&!sevenKeys.includes(key))sevenKeys.push(key)
 if(key&&!seven&&!keys.includes(key))keys.push(key)
 if(publicKey&&!identities.some(row=>row.name===publicKey))identities.push({name:publicKey})
 return '<label>Định dạng bản sao<select name="archive_format">'+
  opt('native','D2F-Sync · .tar.gz hoặc .tar.gz.enc',seven?'':'native')+
  opt('7z','7-Zip · .7z có mật khẩu',seven?'7z':'')+'</select></label>'+
  '<div data-native><label>Mã hóa archive và manifest cục bộ<select name="archive_key">'+
  opt('','Bản rõ',key)+keys.map(id=>opt(id,id,key)).join('')+'</select></label>'+
  '<label>Hoặc mã hóa bằng khóa công khai (X25519)<select name="archive_public">'+
  opt('','Không dùng',publicKey)+identities.map(row=>opt(row.name,row.name,publicKey)).join('')+'</select></label></div>'+
  '<div data-seven hidden><small>7-Zip mở từng tệp .7z bằng mật khẩu. Bên trong có data.tar.gz để giữ quyền tệp Linux.</small>'+
  '<label>Mật khẩu cho 7-Zip<select name="seven_id">'+opt('','Tạo mật khẩu mới',key)+
  sevenKeys.map(id=>opt(id,'Đã lưu · '+id.slice(-10),key)).join('')+'</select></label>'+
  '<div data-new-password>'+field('Mật khẩu 7-Zip mới','seven_password','','password','minlength="14" maxlength="96" autocomplete="new-password"')+
  field('Xác nhận mật khẩu 7-Zip','seven_confirm','','password','minlength="14" maxlength="96" autocomplete="new-password"')+
  '<small>Dùng 14–96 ký tự. D2F-Sync lưu mật khẩu dưới dạng mã hóa để chạy theo lịch. Sau khi lưu, hãy xuất lại gói kết nối và khóa.</small></div></div>'
}

function setupArchiveFields(form){
 const fields=form.elements
 function sync(){
  const seven=fields.archive_format.value==='7z'
  form.querySelector('[data-native]').hidden=seven
  form.querySelector('[data-seven]').hidden=!seven
  const entering=seven&&!fields.seven_id.value
  form.querySelector('[data-new-password]').hidden=!entering
  for(const input of [fields.seven_password,fields.seven_confirm]){
   input.disabled=!entering
   input.required=entering
   if(!entering)input.value=''
  }
 }
 fields.archive_format.onchange=sync
 fields.seven_id.onchange=sync
 sync()
}

async function readArchiveFields(values,form){
 if(values.archive_format==='7z'){
  if(!values.seven_id){
   if(values.seven_password!==values.seven_confirm)throw Error('Xác nhận mật khẩu 7-Zip chưa khớp.')
   const created=await api('keys/7z',{passphrase:values.seven_password})
   values.seven_id=created.key_id
   const select=form.elements.seven_id
   select.add(new Option('Đã lưu · '+created.key_id.slice(-10),created.key_id,true,true))
   select.onchange()
  }
  values.archive_key=values.seven_id
  values.archive_public=''
 }
 for(const name of ['archive_format','seven_id','seven_password','seven_confirm'])delete values[name]
}

function restoreCards(items){
 return items.map((item,index)=>{
  const segments=item.folder.split('/')
  const base=segments.indexOf('rclone-backup')
  const prefix=base<0?segments:segments.slice(0,base)
  const host=prefix.find(x=>/^Docker@.+/i.test(x))?.slice(7)
  const server=host||(item.host_id?'Máy '+String(item.host_id).slice(0,8):'')
  const name=item.job_name||prefix.at(-1)||'Bản sao '+(index+1)
  const time=Date.parse(item.captured_at)
  const date=Number.isFinite(time)?new Date(time).toLocaleString('vi-VN',{dateStyle:'short',timeStyle:'medium'}):''
  const label={'7z-aes256':'7-Zip · Có mật khẩu','aes-256-gcm':'AES-256-GCM','x25519+aes-256-gcm':'X25519 · AES-256-GCM'}
  const encrypted=item.encryption&&item.encryption!=='none'
  const chip=item.invalid?'<span class="status bad">Cần kiểm tra</span>':
   '<span class="status '+(encrypted?'good':'neutral')+'">'+icon(encrypted?'lock':'archive')+
    esc(encrypted?label[item.encryption]||'Đã mã hóa':item.version===1?'Bản V1':'Bản rõ')+'</span>'
  const remote=item.remote||scanRef.remote
  const fact=(glyph,value)=>value?'<span>'+icon(glyph)+esc(value)+'</span>':''
  const facts=fact('calendar',date)+fact('server',server)+fact(remote?'storage':'jobs',remote||'Máy chủ cục bộ')+
   (item.invalid?'':fact('archive',item.files+' tệp · '+freeSpace(item.bytes)))
  return '<article class="backup-card"><div class="backup-info"><div class="backup-name"><h3>'+esc(name)+'</h3>'+chip+'</div>'+
   '<div class="backup-facts">'+facts+'</div>'+(item.omitted_count?'<p class="warning">Đã loại trừ '+esc(item.omitted_count)+' mục</p>':'')+
   (item.invalid?'<small>Chưa đọc được bản sao. Kiểm tra khóa giải mã và các tệp của phiên.</small>':'')+
   '<details><summary>Thông tin kỹ thuật</summary><code>'+esc(item.folder)+'</code>'+
   (item.invalid?'':'<small>V'+esc(item.version)+' · '+esc(item.formats?.join(', '))+' · '+esc(item.host_id)+'</small>')+
   '</details></div>'+(item.invalid?'':button('Xem trước','preview',index,'primary'))+'</article>'
 }).join('')
}

let decryptDownloads={}
function decryptTool(){
 const variants=[
  ['D2F-Decrypt.exe','Windows x64 · .exe'],
  ['D2F-Decrypt-linux-amd64.tar.gz','Linux x64'],
  ['D2F-Decrypt-linux-arm64.tar.gz','Linux ARM64']
 ]
 const links=variants.filter(([file])=>decryptDownloads[file]).map(([file,label])=>
  '<a class="download-tool" download="'+file+'" href="/api/v2/downloads/'+file+'">'+icon('restore')+' Tải cho '+label+
  '<span>'+(decryptDownloads[file]/1048576).toFixed(1)+' MB</span></a>').join('')
 return '<section class="surface decrypt-tool"><div><h2>'+icon('key')+' Giải mã ngoại tuyến</h2>'+
  '<p>Mở <b>.tar.gz.enc</b> ngay trên máy của bạn, không cần cài Python.</p>'+
  '<p>Chọn bản cho máy dùng để giải mã. Nhấp đúp vào <b>D2F-Decrypt</b>, chọn tệp rồi nhập mật khẩu. Trên Linux, giải nén công cụ trước khi mở.</p>'+
  '<small>Giữ manifest.json cạnh bản sao. Một số bản sao cần gói khóa đã xuất. Tệp .7z mở trực tiếp bằng 7-Zip.</small>'+
  '<a href="#guide/giai-ma">Cách mở bản sao và lấy gói khóa</a></div><div class="tool-links">'+
  (links||'<p>Máy chủ chưa có bản chạy sẵn. Liên hệ quản trị viên để bổ sung công cụ.</p>')+
  '<details><summary>Mã nguồn</summary><a download="d2f_decrypt.py" href="/d2f_decrypt.py">Tải tệp Python</a></details></div></section>'
}
