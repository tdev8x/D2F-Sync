import datetime as dt
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from common import *
def values(field,lo,hi):
    result=set()
    for term in field.split(','):
        base,sep,step=term.partition('/');step=int(step) if sep else 1
        if base=='*':a,b=lo,hi
        elif '-' in base:a,b=map(int,base.split('-'))
        else:a=b=int(base)
        need(lo<=a<=b<=hi and step>0,'Cron ngoài phạm vi.')
        result.update(range(a,b+1,step))
    return result
def matcher(j):
    mode=j.get('schedule','daily');need(mode in ('daily','weekly','cron'),'Lịch không hợp lệ.')
    if mode=='cron':
        expr=j.get('cron','');need(isinstance(expr,str) and len(expr)<=120 and len(expr.split())==5,'Cron cần 5 trường.')
        fs=expr.split()
        try:mn,hr,day,month,dow=[values(s,*r) for s,r in zip(fs,[(0,59),(0,23),(1,31),(1,12),(0,6)])]
        except (ValueError,TypeError):raise Problem('Biểu thức cron không hợp lệ.')
        def matches(d):
            dm=d.day in day;dw=(d.weekday()+1)%7 in dow
            date=(dm and dw) if fs[2]=='*' or fs[4]=='*' else (dm or dw)
            return d.minute in mn and d.hour in hr and d.month in month and date
        return matches
    t=j.get('time','');need(not t or re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d',t),'Giờ chạy không hợp lệ.')
    wd=j.get('weekdays',[0]);need(isinstance(wd,list) and all(type(x)==int and 0<=x<=6 for x in wd),'Ngày trong tuần không hợp lệ.')
    return lambda d:t==f'{d.hour:02d}:{d.minute:02d}' and (mode=='daily' or d.weekday() in wd)
def latest(j,last,now):
    match=matcher(j);zone=timezone(j)
    for minute in range(now,max(last,now-1440),-1):
        d=dt.datetime.fromtimestamp(minute*60,zone)
        if d.fold:continue
        if match(d):return minute
    return None

def timezone(job):
    try:return ZoneInfo(job.get('timezone') or os.environ.get('TZ','Asia/Ho_Chi_Minh'))
    except (ZoneInfoNotFoundError,ValueError,TypeError):
        raise Problem('Múi giờ IANA không hợp lệ.')

def upcoming(job,after=None):
    zone=timezone(job)
    matches=matcher(job)
    now=dt.datetime.now(dt.timezone.utc) if after is None else after
    if job.get('schedule')=='cron':
        minute,hour,*_=job['cron'].split()
        hours=sorted(values(hour,0,23));minutes=sorted(values(minute,0,59))
    elif job.get('time'):
        h,m=map(int,job['time'].split(':'))
        hours=[h];minutes=[m]
    else:return []
    day=now.astimezone(zone).date()
    found=[]
    for offset in range(366*5):
        date=day+dt.timedelta(days=offset)
        first=dt.datetime.combine(date,dt.time(hours[0],minutes[0]),zone)
        if not matches(first):continue
        for h in hours:
            for m in minutes:
                local=first.replace(hour=h,minute=m)
                utc=local.astimezone(dt.timezone.utc)
                if utc<=now or utc.astimezone(zone)!=local:continue
                found.append(local.isoformat())
                if len(found)==3:return found
    return found
