import datetime, email.message, json, os, smtplib, ssl, time, urllib.request
from pathlib import Path
import db
from common import *
FILE=Path('/notify/channels.json')
def send(text):
    cfg=json.loads(FILE.read_text()) if FILE.is_file() else {}
    channels=cfg.get('enabled',[]);need(isinstance(channels,list),'Kênh không hợp lệ.')
    for k in channels:
        if k=='email':
            c=cfg[k];msg=email.message.EmailMessage();msg['Subject']='Rclone Backup V2';msg['From']=c['from'];msg['To']=c['to'];msg.set_content(text)
            with smtplib.SMTP_SSL(c['host'],int(c.get('port',465)),timeout=10,context=ssl.create_default_context()) as s:
                if c.get('user'):s.login(c['user'],c['password'])
                s.send_message(msg)
        elif k in ('telegram','discord'):
            c=cfg[k]
            if k=='telegram':
                need(re.fullmatch(r'[0-9]+:[\w-]+',c['token']),'Token không hợp lệ.')
                url='https://api.telegram.org/bot'+c['token']+'/sendMessage';data={'chat_id':c['chat_id'],'text':text}
            else:
                url=c['webhook'];need(url.startswith('https://discord.com/api/webhooks/'),'Webhook không hợp lệ.');data={'content':text,'allowed_mentions':{'parse':[]}}
            with urllib.request.urlopen(urllib.request.Request(url,data=dump(data).encode(),headers={'Content-Type':'application/json'}),timeout=10) as r:need(200<=r.status<300,'Gửi thất bại.')
        else:raise Problem('Không hỗ trợ kênh.')
    return len(channels)
def state(k,bad,text):
    with db.tx() as c:
        row=c.execute('SELECT * FROM alerts WHERE k=?',(k,)).fetchone();status='active' if bad else 'resolved'
        if row and row['status']==status:return
        if not row and not bad:return
        c.execute('INSERT INTO alerts VALUES(?,?,?,?,0) ON CONFLICT(k) DO UPDATE SET status=excluded.status,text=excluded.text,updated=excluded.updated,sent=0',(k,status,text if bad else 'Đã phục hồi',time.time()))
def check():
    now=time.time()
    for j in db.rows('SELECT * FROM jobs WHERE enabled=1'):
        b=json.loads(j['body']);q=db.rows("SELECT created,state,detail FROM runs WHERE job=? AND kind='backup' ORDER BY created DESC LIMIT 1",j['id'])
        ok=db.rows("SELECT MAX(created) t FROM runs WHERE job=? AND state='succeeded'",j['id'])[0]['t']
        state('failure/'+j['id'],bool(q and q[0]['state'] in ('failed','partial','interrupted','recovery_required')),'Lần sao lưu gần nhất gặp sự cố.')
        detail=json.loads(q[0]['detail']) if q else {}
        coverage=(detail.get('result') or {}).get('coverage') or detail.get('coverage') or {}
        state('coverage/'+j['id'],bool(coverage.get('omitted_count')),'Lần sao lưu gần nhất có mục bị loại trừ. Kiểm tra nhật ký và phạm vi dữ liệu.')
        first=b.get('enabled_at',now);state('overdue/'+j['id'],now-(ok or first)>b.get('rpo_hours',48)*3600,'Chưa có bản hoàn tất trong thời hạn RPO.')
    for alert in db.rows('SELECT * FROM alerts WHERE sent=0 LIMIT 5'):
        count=send('Rclone Backup V2 · '+alert['k']+' · '+alert['status']+' · '+alert['text'])
        if count:
            with db.tx() as c:c.execute('UPDATE alerts SET sent=1 WHERE k=? AND updated=?',(alert['k'],alert['updated']))
def loop():
    while True:
        try:check()
        except Exception:print('Notification check unavailable',flush=True)
        time.sleep(120)
