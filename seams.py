"""Frame-conserving, content-aware cut selection. Neither frame synthesis nor a video dissolve."""
from __future__ import annotations
from pathlib import Path
import json,math,re,secrets,time

REJOIN="只修接缝 · 复用分段"
CHOOSE="先分段生成或选择历史任务"
NAME=re.compile(r"[0-9]{8}_[0-9]{6}_[0-9a-f]{8}")
MAX_MARGIN=12

def radius(n):
    if type(n) is not int or not 0<=n<=MAX_MARGIN:raise ValueError("接缝帧数请选择 0 到 12。")
    return n

def handles(parts,count):
    """Both sides live on a single global frame clock. Anchor precedes the left end by one."""
    n=radius(count)
    return [min(n,(a['count']-1)//2,(b['count']-1)//2) for a,b in zip(parts,parts[1:])]

def folder():
    import folder_paths
    return Path(folder_paths.get_output_directory()).resolve()/'MAGI-2'/'Segments'

def albums():
    p=folder()
    if not p.is_dir():return []
    names=[]
    for d in p.iterdir():
        if not NAME.fullmatch(d.name) or not (d/'plan.json').is_file() or d.resolve().parent!=p.resolve():continue
        try:
            record=json.loads((d/'record.json').read_bytes())
            if record.get('complete') and record.get('id')==d.name and len(record.get('done',[]))>1:
                names.append(d.name)
        except (ValueError,OSError,AttributeError,TypeError):
            continue
    return sorted(names,reverse=True)

def read_album(ident):
    from .refinement import file_hash
    if not isinstance(ident,str) or not NAME.fullmatch(ident):
        raise ValueError("先在 #24 选择已完成的续拍任务，本模式不会调用主模型。")
    base=folder().resolve();path=base/ident
    if path.resolve()!=path:raise ValueError("续拍路径无效。")
    def read(name):
        f=path/name
        if not f.is_file() or f.resolve().parent!=path:raise ValueError("续拍目录不完整，请刷新后重新选择。")
        return json.loads(f.read_bytes())
    record=read('record.json');plan=read('plan.json')
    if not record.get('complete') or record.get('id')!=ident or record.get('version')!=1:
        raise ValueError("任务尚未全部完成。请先回到「分段续拍」运行。")
    items=record['done'];fps=record['fps']
    if not 2<=len(items)<=30 or len(items)!=len(plan['parts']) or fps not in (25,12.5):
        raise ValueError("只修接缝需要至少两个已完成的片段。")
    total=0
    for i,r in enumerate(items):
        if r['file']!=f'part_{i+1:02d}.mp4' or r['start']!=total or type(r['count']) is not int or r['count']<1:
            raise ValueError("片段时间记录不完整。")
        f=path/r['file']
        if f.resolve().parent!=path or not f.is_file() or file_hash(f)!=r['sha256']:
            raise ValueError(f"第 {i+1} 段文件缺失或已变更。未重跑主模型。")
        total+=r['count']
    if total!=record['frames'] or total>fps*60:raise ValueError("分段总帧数异常。")
    return path,record,plan

def frames(f,lo,hi):
    import av,numpy as np
    fields={}
    with f.open('rb') as stream,av.open(stream) as src:
        for j,frame in enumerate(src.decode(video=0)):
            if j<lo:continue
            if j>hi:break
            im=frame.reformat(width=144,height=80,format='rgb24',interpolation='AREA').to_ndarray().astype(np.float32)
            fields[j]=im
    return fields

def score_pair(left,right):
    """Penalize jumps and stalled duplicates. Keep the nominal cut if improvement is negligible."""
    import numpy as np
    def diff(x):
        # Include the full frame, with slight emphasis on subjects near the centre.
        a=np.abs(x)
        return .55*float(a.mean())+.45*float(a[10:-10,18:-18].mean())
    p,q=left;r,s=right
    prev=q-p;following=s-r;change=r-q
    jump=diff(change);motion=.5*(diff(prev)+diff(following))
    error=diff(change-.5*(prev+following))
    flash=abs(float(np.mean(q)-np.mean(r)))
    frozen=max(0.,.28*motion-jump)
    return dict(jump=round(jump,4),motion=round(motion,4),error=round(error,4),flash=round(flash,4),
                cost=round(.6*jump+.4*error+.12*flash+2.2*frozen,4))

def candidates(a,b,start,end,left,right):
    result=[]
    for d in range(start,end+1):
        i=a['skip']+a['count']+d;j=b['skip']+d
        if i-2 not in left or i-1 not in left or j not in right or j+1 not in right:continue
        items=score_pair((left[i-2],left[i-1]),(right[j],right[j+1]))
        items['offset']=d;items['rank']=round(items['cost']+.22*abs(d),4)
        result.append(items)
    origin=next((r for r in result if r['offset']==0),None)
    if not origin:raise RuntimeError("接缝两侧缺少可解码帧。原分段保留。")
    best=min(result,key=lambda r:(r['rank'],abs(r['offset'])))
    if origin['rank']-best['rank']<max(.35,.03*origin['rank']):best=origin
    return best,origin,result

def select(path,records,fps,n):
    radius(n)
    offsets=[0];notes=[]
    for i,(a,b) in enumerate(zip(records,records[1:])):
        before=min(n,b['skip'],(a['count']-1)//2)
        after=min(n,max(0,a['raw_frames']-int(fps==25)-a['skip']-a['count']),(b['count']-1)//2)
        if 'pre' in b:before=min(before,b['pre'])
        if 'post' in a:after=min(after,a['post'])
        margin=[-before,after]
        if b.get("shot_cut"):
            margin=[0,0]
            off=0;info=dict(shot_cut=True,tests=[])
        elif n:
            end=a['skip']+a['count']
            left=frames(path/a['file'],end-before-2,end+after-1)
            right=frames(path/b['file'],b['skip']-before,b['skip']+after+1)
            best,orig,scores=candidates(a,b,-before,after,left,right)
            # Old groups have only the repeated decoder anchor before the first real frame.
            # Selecting it produces a deceptively low score and just moves the same jump by a frame.
            if best["offset"] and b["skip"]+best["offset"]==0 and b.get("anchor"):
                best=orig
            off=best['offset']
            info=dict(original=orig,selected=best,tests=scores)
        else:off=0;info={}
        offsets.append(off)
        notes.append(dict(number=i+1,at=b['start'],range=margin,offset=off,chosen=b['start']+off,
                          seconds=(b['start']+off)/fps,requested=n,**info))
    offsets.append(0)
    clipped=[]
    for i,p in enumerate(records):
        start=p['skip']+offsets[i];count=p['count']+offsets[i+1]-offsets[i]
        if start<0 or count<1 or start+count>p['raw_frames']:raise ValueError("切点超出可用帧范围。")
        clipped.append(dict(p,start=p['start']+offsets[i],skip=start,count=count))
    if sum(p['count'] for p in clipped)!=sum(p['count'] for p in records):
        raise ValueError("合成总时长发生变化。")
    return clipped,notes

def repair(home,ident,amount):
    from . import runtime_manager as mgr
    from .segments import _join,_tools,receipt
    from .refinement import file_hash,_room
    t=time.monotonic()
    with mgr.lock(home):
        path,record,plan=read_album(ident)
        _room(path,1)
        fps=record['fps'];width=plan['width'];height=plan['height']
        clips,info=select(path,record['done'],fps,amount)
        name=f"{ident}_{width}x{height}_cut{amount}_{secrets.token_hex(4)}"
        target=path.parent/(name+'.mp4')
        tmp=path/(name+'.work.mp4')
        if target.exists():raise FileExistsError(target)
        _join(_tools(home),path,clips,width,height,fps,tmp,amount,path/(name+'.log'))
        tmp.replace(target)
        seconds=round(time.monotonic()-t,3)
        mgr.write(path/(name+'.json'),dict(version=1,source=ident,frames=record['frames'],fps=fps,filename=target.name,
            elapsed=seconds,requested=amount,cuts=info,sha256=file_hash(target),clips=clips))
        status='、'.join(f"{v['offset']:+d}" for v in info)
        msg=f"复用 {len(clips)} 段 · {len(info)} 个接缝 · 移动 {status} 帧 · {record['frames']/fps:g} 秒 · 处理 {seconds:g} 秒\n{target}"
        return receipt(dict(name=target.name,episode=name,result=str(target),parts=[p['file']for p in clips],
                            subdir=ident,msg=msg,duration=seconds))
