"""Shared filesystem contract. Never follow links; exclusions are exact relative paths."""
import contextlib
import os
import stat
from pathlib import Path
from common import Problem, need, rel

KINDS = ('file', 'directory', 'symlink', 'socket', 'fifo', 'block_device', 'character_device', 'unknown')
SUPPORTED = ('file', 'directory')
DEFAULT = {'socket': 'skip', 'fifo': 'fail', 'symlink': 'fail', 'exclude': []}
STRICT = dict(DEFAULT, socket='fail')
SAMPLE_LIMIT = 12


def kind(mode):
    for test, name in zip((stat.S_ISREG, stat.S_ISDIR, stat.S_ISLNK, stat.S_ISSOCK,
                           stat.S_ISFIFO, stat.S_ISBLK, stat.S_ISCHR), KINDS):
        if test(mode):
            return name
    return 'unknown'


def normalize(policy):
    need(isinstance(policy, dict) and set(policy) <= set(DEFAULT), 'Chính sách filesystem không hợp lệ.')
    out = {**DEFAULT, **policy}
    for key in ('socket', 'fifo', 'symlink'):
        need(out[key] in ('skip', 'fail'), 'Chính sách '+key+' không hợp lệ.')
    paths = out['exclude']
    need(isinstance(paths, list) and len(paths) <= 64, 'Tối đa 64 đường dẫn loại trừ.')
    for p in paths:
        rel(p, False)
        need(not any(c in p for c in '*?[]') and len(p)<=512, 'Loại trừ cần đường dẫn chính xác (không wildcard), tối đa 512 ký tự.')
        need(not any(0xD800<=ord(c)<=0xDFFF for c in p), 'Đường dẫn loại trừ không hợp lệ.')
    out['exclude'] = sorted(set(paths))
    return out


def for_source(policy, source):
    return normalize(STRICT if source.get('kind') in ('database', 'compose') else policy)


def decision(policy, entry_kind, arc, root=False):
    # Never omit the selected root or implicitly permit device files.
    if root or entry_kind not in (*SUPPORTED, 'socket', 'fifo', 'symlink'):
        return ('include', '') if entry_kind in SUPPORTED else ('reject', 'unsupported')
    if arc in policy['exclude']:
        return 'skip', 'exclude'
    if entry_kind in SUPPORTED:
        return 'include', ''
    return ('skip', 'policy') if policy[entry_kind] == 'skip' else ('reject', 'unsupported')


def display(path):
    return str(path).encode('utf-8', 'backslashreplace').decode('utf-8')


class EntryProblem(Problem):
    def __init__(self, code, path, entry_kind, message):
        self.detail = dict(code=code, path=display(path), entry_type=entry_kind)
        self.message = message
        super().__init__(f'{message} [{entry_kind}: {display(path)!r}]')

    def attach(self, source, index, total):
        self.detail.update(source={k: source[k] for k in ('kind','ref','container','volume','mount') if k in source}, source_index=index, source_total=total)
        self.args = (f'Nguồn {index}/{total} ({display(source.get("volume") or source.get("container") or source.get("ref") or "/")}): '+str(self),)
        return self


def require_regular(entry_kind, path):
    if entry_kind not in SUPPORTED:
        raise EntryProblem('UNSUPPORTED_ENTRY', path, entry_kind, 'Không hỗ trợ liên kết hoặc tệp đặc biệt.')


def archive_kind(member):
    if member.issparse(): return 'sparse'
    if member.isdir(): return 'directory'
    if member.isreg(): return 'file'
    if member.issym(): return 'symlink'
    if member.islnk(): return 'hardlink'
    if member.isfifo(): return 'fifo'
    if member.isblk(): return 'block_device'
    if member.ischr(): return 'character_device'
    return 'unknown'


def entry_name(arc):
    if arc != '.':
        try:
            rel(arc, False)
            need(len(arc.split('/'))<=64 and not any(0xD800<=ord(c)<=0xDFFF for c in arc), 'Đường dẫn không thể khôi phục an toàn.')
        except Problem as exc:
            raise EntryProblem('UNRESTORABLE_PATH', arc, 'unknown', str(exc)) from exc


def fingerprint(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


@contextlib.contextmanager
def parent_fd(source):
    # Pin each parent directory without following links (including source ancestors).
    parts=Path(os.path.abspath(source)).parts
    fd=os.open('/', os.O_PATH|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in parts[1:-1]:
            nxt=os.open(part, os.O_PATH|os.O_DIRECTORY|os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd);fd=nxt
        yield fd, parts[-1] if len(parts)>1 else '.'
    finally:
        os.close(fd)


def walk(source, policy, check, enter, leave=lambda *args:None, issue=lambda *args:None, inspect=False):
    """Descriptor-relative traversal. Inspect reports rejects; capture fails closed."""
    policy=normalize(policy)
    def visit(parent, name, arc=None, root=False):
        check()
        entry_kind='unknown'
        try:
            initial=os.stat(name,dir_fd=parent,follow_symlinks=False)
            entry_kind=kind(initial.st_mode)
            if root:arc='.' if entry_kind=='directory' else name
            action,reason=decision(policy,entry_kind,arc,root)
            if action!='include':
                issue(arc,entry_kind,action,reason)
                if action=='reject' and (not inspect or root):
                    require_regular(entry_kind,arc)
                return
            entry_name(arc)
            # O_PATH pins even a raced-in special file without opening its device
            # or pipe. Reopen only a verified regular file/directory via the
            # kernel's own fd reference, never via a user-controlled symlink.
            pin=os.open(name,os.O_PATH|os.O_NOFOLLOW,dir_fd=parent)
            try:
                st=os.fstat(pin)
                if fingerprint(st)!=fingerprint(initial):
                    raise EntryProblem('SOURCE_CHANGED',arc,entry_kind,'Nguồn thay đổi trước khi đọc.')
                if inspect and entry_kind=='file':
                    enter(pin,st,arc,entry_kind);return
                flags=os.O_RDONLY|os.O_NONBLOCK
                if entry_kind=='directory':flags|=os.O_DIRECTORY
                fd=os.open(f'/proc/self/fd/{pin}',flags)
                try:
                    if fingerprint(st)!=fingerprint(os.fstat(fd)):
                        raise EntryProblem('SOURCE_CHANGED',arc,entry_kind,'Nguồn thay đổi trước khi đọc.')
                    enter(fd,st,arc,entry_kind)
                    if entry_kind=='directory':
                        for name2 in sorted(os.listdir(fd)):
                            visit(fd,name2,name2 if arc=='.' else arc+'/'+name2)
                    if not inspect and (fingerprint(st)!=fingerprint(os.fstat(fd)) or
                            fingerprint(st)!=fingerprint(os.stat(name,dir_fd=parent,follow_symlinks=False))):
                        raise EntryProblem('SOURCE_CHANGED',arc,entry_kind,'Nguồn thay đổi khi đang sao lưu. Hãy thử lại hoặc dùng dump/stop.')
                    leave(fd,st,arc,entry_kind)
                finally:os.close(fd)
            finally:os.close(pin)
        except OSError as exc:
            raise EntryProblem('SOURCE_IO',arc or '.',entry_kind,f'Không thể đọc nguồn (errno={exc.errno}).') from exc
    try:
        with parent_fd(source) as (parent,name):visit(parent,name,root=True)
    except OSError as exc:
        raise EntryProblem('SOURCE_IO','.', 'unknown',f'Không thể mở nguồn an toàn (errno={exc.errno}).') from exc


def omissions():
    return dict(count=0, by_type={}, by_reason={}, sample=[], truncated=False)


def record(summary, path, entry_kind, reason):
    summary['count']+=1
    for key,value in [('by_type',entry_kind),('by_reason',reason)]:
        summary[key][value]=summary[key].get(value,0)+1
    text=display(path)
    if len(summary['sample'])<SAMPLE_LIMIT:
        summary['sample'].append(dict(path=text[:512],path_truncated=len(text)>512,entry_type=entry_kind,reason=reason))
    else:summary['truncated']=True


def coverage(manifest):
    """Old archives had strict capture. New omissions are recorded per artifact.

    Return a bounded summary for RPC / restore preview; the manifest retains the
    per-artifact sample and counts. Do not silently treat malformed data as full.
    """
    result=dict(omitted_count=0, artifacts=[], sample=[], truncated=False)
    modern='filesystem_policy' in manifest
    if modern:normalize(manifest['filesystem_policy'])
    for a in manifest.get('artifacts',[]):
        if 'omissions' not in a:
            need(not modern,'Manifest thiếu thông tin loại trừ.')
            continue
        summary=a['omissions']
        need(isinstance(summary,dict) and type(summary.get('count')) is int and summary['count']>=0,'Thông tin loại trừ trong manifest không hợp lệ.')
        count=summary['count']
        for key,allowed in [('by_type',KINDS),('by_reason',('policy','exclude'))]:
            counts=summary.get(key)
            need(isinstance(counts,dict) and set(counts)<=set(allowed) and all(type(n) is int and n>0 for n in counts.values()) and sum(counts.values())==count,'Số lượng loại trừ trong manifest không khớp.')
        sample=summary.get('sample')
        need(isinstance(sample,list) and len(sample)==min(count,SAMPLE_LIMIT) and type(summary.get('truncated')) is bool and summary['truncated']==(count>SAMPLE_LIMIT),'Mẫu loại trừ trong manifest không hợp lệ.')
        for entry in sample:
            need(isinstance(entry,dict) and isinstance(entry.get('path'),str) and len(entry['path'])<=512 and entry.get('entry_type') in KINDS and entry.get('reason') in ('policy','exclude') and type(entry.get('path_truncated')) is bool,'Mục loại trừ trong manifest không hợp lệ.')
        if count:
            result['omitted_count']+=count
            sources=[{k:s[k] for k in ('kind','ref','container','volume','mount') if k in s} for s in manifest.get('sources',[]) if s.get('artifact_id')==a['id']]
            result['artifacts'].append(dict(artifact=a['id'],count=count,by_type=summary['by_type'],by_reason=summary['by_reason'],sources=sources))
            for entry in sample:
                if len(result['sample'])<24:result['sample'].append(dict(entry,artifact=a['id']))
    result['truncated']=result['omitted_count']>len(result['sample']) or any(x['path_truncated'] for x in result['sample'])
    return result
