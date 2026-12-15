const runStages={
 start:['Chuẩn bị dữ liệu','clock'],
 dump:['Xuất cơ sở dữ liệu','server'],
 pack:['Đóng gói dữ liệu','archive'],
 local:['Đã lưu bản sao trên máy chủ','server'],
 upload:['Tải bản sao lên đám mây','storage'],
 verify:['Đọc lại bản sao để kiểm tra','shield'],
 verify7z:['Kiểm tra tệp 7-Zip trên máy chủ','shield'],
 restore:['Kiểm tra và giải nén dữ liệu','restore'],
 switch:['Đưa dữ liệu vào thư mục khôi phục','jobs'],
 volume:['Tạo Docker volume mới','layers'],
 database:['Nạp dữ liệu vào cơ sở dữ liệu đích','server'],
 scrub:['Kiểm tra bản sao trong kho','shield']
}
const runClock=new Intl.DateTimeFormat('vi-VN',{hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'})
const isActiveRun=state=>['running','queued','cancel_requested'].includes(state)

function runStep(kind,state,detail={}){
 const {stage,message}=detail
 const [phase,glyph]=Object.hasOwn(runStages,stage)?runStages[stage]:['Đang xử lý','activity']
 if(state==='queued')return {title:'Chờ đến lượt chạy',glyph:'clock'}
 if(state==='cancel_requested')return {title:'Đang chờ tác vụ dừng',glyph:'clock'}
 if(state==='succeeded')return {title:(kinds[kind]||'Tác vụ')+' hoàn tất'+((detail.result?.coverage?.omitted_count||detail.coverage?.omitted_count)?' có cảnh báo':''),glyph:'ok',text:(detail.result?.coverage?.omitted_count||detail.coverage?.omitted_count)?message:''}
 if(state&&state!=='running'){
  const titles={failed:'Tác vụ gặp lỗi',partial:'Hoàn tất một phần',interrupted:'Tác vụ bị gián đoạn',
   cancelled:'Đã hủy tác vụ',recovery_required:'Cần kiểm tra lại trạng thái dịch vụ'}
  return {title:titles[state]||statesVi[state]||state,glyph:'activity',text:message,phase:runStages[stage]?.[0]}
 }
 if(stage==='pack'){
  const match=/(\d+)\s*\/\s*(\d+)/.exec(message||'')
  if(match&&+match[1]>0&&+match[1]<=+match[2]){
   return {title:'Đang đóng gói nguồn '+match[1]+' trong '+match[2],glyph,index:+match[1],total:+match[2]}
  }
 }
 const text=['upload','restore','scrub','local','dump'].includes(stage)||!runStages[stage]?message:''
 return {title:phase,glyph,text}
}

function runActivityLine(run){
 if(!isActiveRun(run.state))return ''
 return '<small class="run-activity">'+esc(runStep(run.kind,run.state,run.detail).title)+'</small>'
}

function runDuration(seconds){
 const value=Math.max(0,Math.floor(seconds))
 const h=Math.floor(value/3600),m=Math.floor(value%3600/60)
 return (h?h+' giờ ':'')+(h||m?m+' phút ':'')+value%60+' giây'
}

function eventBody(body){
 if(typeof body==='string'){
  try{body=JSON.parse(body)}catch{return {message:body}}
 }
 return body&&typeof body==='object'?body:{message:String(body??'')}
}

function runSummary(run){
 const step=runStep(run.kind,run.state,run.detail)
 const current=isActiveRun(run.state)
 const meter=step.total&&step.total<=64?'<div class="run-meter" aria-hidden="true">'+
  Array.from({length:step.total},(_,i)=>'<i class="'+(i+1===step.index?'current':i+1<step.index?'past':'')+'"></i>').join('')+'</div>':''
 return '<div class="detail-top">'+runBadge(run)+'<strong>'+esc(runTitle(run))+'</strong>'+
  (current?'<small class="run-live">Tự cập nhật</small>':'')+'</div>'+
  '<div class="run-step '+stateClass(run.state)+'"><span>'+icon(step.glyph)+'</span><div>'+
  '<strong>'+esc(step.title)+'</strong>'+meter+
  (step.phase?'<div>Bước ghi nhận gần nhất · '+esc(step.phase)+'</div>':'')+
  (step.text?'<div>'+esc(step.text)+'</div>':'')+'</div></div>'
}

function runResults(run,copies){
 const result=run.detail?.result||{}
 let html=''
 const error=run.detail?.error,coverage=result.coverage||run.detail?.coverage
 if(error)html+='<h3>Chi tiết lỗi filesystem</h3>'+pretty(error)
 if(coverage?.omitted_count)html+='<h3 class="warning">Đã loại trừ '+esc(coverage.omitted_count)+' mục</h3><p>Không có dữ liệu của các mục này trong archive.</p>'+pretty(coverage)
 if(result.restored){
  html+='<h3>Dữ liệu đã khôi phục</h3><p>'+esc(result.restored)+' · '+viNumber.format(result.files)+' mục · '+freeSpace(result.bytes)+'</p>'
  if(result.docker_target?.volume)html+='<p>Volume mới · <code>'+esc(result.docker_target.volume)+'</code></p>'
 }
 if(run.kind==='maintenance'&&result.verified){
  html+='<h3>Kết quả kiểm tra kho</h3><p>'+result.verified.length+' bản đạt · '+result.errors.length+' bản lỗi · '+result.removed.length+' mục đã dọn</p>'
  const incomplete=result.verified.filter(item=>item.omitted_count)
  if(incomplete.length)html+='<p class="warning">'+esc(incomplete.length)+' bản đạt kiểm tra hash nhưng có mục bị loại trừ.</p>'
  for(const item of result.errors)html+='<p class="warning">'+esc(item.error)+'<br><code>'+esc(item.path)+'</code></p>'
 }
 if(copies.length){
  html+='<h3>Bản sao tại từng đích</h3><ul class="copy-list">'+copies.map(copy=>{
   const local=copy.target==='local'
   const check={sha256:'Đã kiểm tra SHA-256',download:'Đã tải lại và đối chiếu'}[copy.verification]
   return '<li><strong>'+icon(local?'server':'storage')+esc(local?'Máy chủ (local)':copy.target)+'</strong>'+
    (check?'<small>'+check+'</small>':'')+'<code>'+esc(copy.path)+'</code></li>'
  }).join('')+'</ul>'
 }
 return html
}

function runTimeline(run,events){
 const rows=events.map(event=>{
  const detail=eventBody(event.body)
  return {time:detail.time||event.at,step:runStep(run.kind,detail.status,detail),state:detail.status}
 })
 if(!rows.length||rows.at(-1).state!==run.state){
  rows.push({time:run.state==='queued'?run.created:run.detail?.time,step:runStep(run.kind,run.state,run.detail),state:run.state})
 }
 return rows.reverse().map(({time,step,state},index)=>{
  const tone=index===0?stateClass(state):'neutral'
  return '<li><span class="run-symbol '+tone+'">'+icon(step.glyph)+'</span>'+
   '<div><strong>'+esc(step.title)+'</strong>'+(step.text?'<small>'+esc(step.text)+'</small>':'')+'</div>'+
   '<time>'+(Number.isFinite(time)?runClock.format(time*1000):'')+'</time></li>'
 }).join('')
}

async function showRunLog(id){
 const base='runs/'+encodeURIComponent(id)
 const events=[]
 let run,copies=[],poll,clock,version=''
 modal('Chi tiết phiên',
  '<section class="run-log"><p class="run-error" role="status" hidden></p>'+
  '<div class="run-summary" aria-live="polite">Đang tải nhật ký…</div>'+
  '<div class="run-content" hidden><dl class="run-times"></dl>'+
  '<div class="run-results"></div><h3>Nhật ký tiến trình</h3><ol class="run-events"></ol>'+
  '<details><summary>Thông tin kỹ thuật (JSON)</summary><pre></pre></details></div></section>',()=>{})
 const root=D.querySelector('.run-log')
 const find=s=>root.querySelector(s)
 const open=()=>D.open&&root.isConnected
 const error=find('.run-error')
 const technical=find('details')
 const stop=()=>{
  clearInterval(clock)
  clearTimeout(poll)
 }
 D.addEventListener('close',()=>{
  stop()
  if(page==='history')refresh().catch(err=>note(err.message))
 },{once:true})
 function showTechnical(){
  if(technical.open&&run)find('pre').textContent=JSON.stringify({run,events,copies},null,2)
 }
 technical.ontoggle=showTechnical
 function elapsed(){
  const end=isActiveRun(run.state)?Date.now()/1000:run.detail?.time||events.at(-1)?.at
  find('.run-duration').textContent=Number.isFinite(end)?runDuration(end-run.created):'Chưa ghi nhận'
 }
 function draw(){
  const key=[run.state,run.detail?.time,events.at(-1)?.seq,copies.length].join('/')
  if(version===key)return
  version=key
  const last=run.detail?.time||events.at(-1)?.at
  find('.run-summary').innerHTML=runSummary(run)
  find('.run-times').innerHTML='<div><dt>Tạo phiên</dt><dd>'+dateTime(run.created)+'</dd></div>'+
   '<div><dt>Thời lượng</dt><dd class="run-duration"></dd></div>'+
   '<div><dt>Ghi nhận gần nhất</dt><dd>'+(last?runClock.format(last*1000):'—')+'</dd></div>'
  elapsed()
  find('.run-results').innerHTML=runResults(run,copies)
  find('.run-events').innerHTML=runTimeline(run,events)
  find('.run-content').hidden=false
  showTechnical()
 }
 async function update(){
  if(!open())return
  try{
   let snapshot=await api(base)
   if(!open())return
   let batch
   do{
    batch=await api(base+'/events?after='+(events.at(-1)?.seq||0))
    if(!open())return
    events.push(...batch)
   }while(batch.length===200)
   const latest=events.at(-1)
   if(latest&&isActiveRun(snapshot.state)){
    const body=eventBody(latest.body)
    if(body.status&&!isActiveRun(body.status)||body.time>snapshot.detail?.time){
     snapshot=await api(base)
     if(!open())return
    }
   }
   if(!isActiveRun(snapshot.state))copies=await api(base+'/copies')
   if(!open())return
   run=snapshot
   error.hidden=true
   draw()
   if(!isActiveRun(run.state)){
    stop()
    return
   }
   poll=setTimeout(update,2500)
  }catch(err){
   if(!open())return
   error.hidden=false
   error.textContent='Chưa cập nhật được nhật ký. '+err.message+' Đang thử lại…'
   poll=setTimeout(update,5000)
  }
 }
 clock=setInterval(()=>{
  if(!open())stop()
  else if(run&&isActiveRun(run.state))elapsed()
 },1000)
 await update()
}
