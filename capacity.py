"""Local, temporary processing for MAGI-2 R2. Never change reference order or the original files."""
from __future__ import annotations
import math,subprocess
from pathlib import Path
from .conditioning import _target_rows, _MAX_ROWS

# Official reference encoder uses 16-pixel cells and at most 896 x 512 for a video.
# Its preset image buckets total 4000-4200 cells, irrespective of file size.
VIDEO_GRID=1792
MIN_GRID=256
POLICIES=("keep","auto","half","quarter")
NAMES={"keep":"保留原参考","auto":"按需缩小视频","half":"视频半面积","quarter":"视频四分之一面积"}

def bounds(w,h,cap):
    """Maximal grid close to the display aspect, with no upscaling."""
    if not (w>0 and h>0 and 0<cap<=VIDEO_GRID):raise ValueError("参考视频尺寸或预算异常。")
    lim=min(w*h//256,cap)
    if lim<1:raise ValueError("参考视频分辨率过小。")
    scale=math.sqrt(lim/(w*h))
    x,y=w*scale,h*scale
    best=None
    for a in range(max(1,math.floor(.90*x)), min(lim,math.ceil(x*1.08))+1):
        b=max(1,min(round(a*h/w),lim//a))
        score=abs(math.log((a/b)/(w/h)))+.14*(1-a*b/lim)
        if best is None or score<best[0]:best=(score,a,b)
    if not best or abs(math.log((best[1]/best[2])/(w/h)))>.08:
        raise ValueError("参考视频过宽或过高，缩小后会变形。请在素材卡裁短视频或使用原参考。")
    return 16*best[1],16*best[2]

def dimensions(f):
    import av
    from .media import DEMUXERS
    with f.open("rb") as buf,av.open(buf,options={"format_whitelist":DEMUXERS,"protocol_whitelist":"file",
                                                 "enable_drefs":"0","use_absolute_path":"0"}) as src:
        v=next(s for s in src.streams.video if not (s.disposition.attached_pic & s.disposition))
        w,h=v.width,v.height
        if int(float(v.metadata.get('rotate',0)))%180==90:w,h=h,w
        return w,h

def budget(peak,prompt,images,seconds,video_specs,policy):
    if policy not in POLICIES:raise ValueError("请选择有效的参考视频预处理方式。")
    # Text and vision context varies by encoder. Keep a reserve, then enforce actual post-encode counts.
    reserve=1024+len(prompt.encode('utf8'))+256*images+512*len(video_specs)
    still=images*4200
    sound=sum(math.ceil(min(30,x)*44100/1024)+2 for x in seconds)
    room=_MAX_ROWS-peak-still-sound-reserve
    def volume(n):return sum(min(n,area)*depth for area,depth in video_specs)
    cap=VIDEO_GRID
    if policy=="auto" and volume(cap)>room and video_specs:
        lo,hi=MIN_GRID,VIDEO_GRID
        while lo<hi:
            mid=(lo+hi+1)//2
            if volume(mid)<=room:lo=mid
            else:hi=mid-1
        cap=lo
    elif policy in ("half","quarter"):cap=VIDEO_GRID//(2 if policy=="half" else 4)
    return dict(policy=policy,goal=peak,stills=still,audio=sound,reserve=reserve,cap=cap,before=volume(VIDEO_GRID),
                after=volume(cap),remaining=room-volume(cap))

def _resize(ff,src,out,w,h):
    from .media import DEMUXERS
    # Only the model's small video proxy changes. The original audio remains on its own path.
    # Bake the author's frame clock once; use a lossless intermediate after spatial resampling.
    argv=[ff,"-v","error","-nostdin","-n","-threads","2","-protocol_whitelist","file",
          "-format_whitelist",DEMUXERS,
          "-i",str(src),"-t","30","-map","0:V:0","-an","-sn","-dn","-map_metadata","-1","-map_chapters","-1",
          "-vf",f"fps=12.5:start_time=0,scale={w}:{h}:flags=area,setsar=1","-c:v","libx264",
          "-threads","2","-pix_fmt","yuv420p","-crf","0","-preset","ultrafast",str(out)]
    try:
        subprocess.run(argv,capture_output=True,timeout=180,check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except (OSError,subprocess.SubprocessError) as exc:
        detail=(getattr(exc,'stderr',b'') or b'').decode('utf8','replace')[-240:]
        raise ValueError(f"参考视频预处理失败。源文件未改动，可选保留原参考或裁短选段。{detail}") from exc

def preprocess(spec,folder,home,prompt,width,height,seconds,fps,plan,policy):
    import logging
    from .media import _probe
    from .segments import shot_plan,scripts,_tools
    groups=[dict(g) for g in spec['groups']]
    videos=[];lengths=[];images=0
    for i,g in enumerate(groups,1):
        if 'image_path'in g:images+=1
        if 'audio_path'in g:lengths.append(_probe(Path(g['audio_path']))[0])
        if 'video_path' in g:
            p=Path(g['video_path']);w,h=dimensions(p)
            depth=1+math.ceil(max(0,math.floor(min(30,_probe(p)[0])*12.5+.5)-1)/4)
            videos.append((i,p,w,h,depth))
    if plan and plan['phase']=='segments':
        parts=shot_plan(prompt,seconds,fps,plan['segment_seconds'],plan.get('seam_frames',0),
                        plan.get('prefer_shots',False),images>0)
        peak=max(_target_rows(width,height,p['native']/fps,fps)for p in parts)
        prompt=max(scripts(prompt,parts,fps),key=lambda x:len(x.encode()))
    else:peak=_target_rows(width,height,seconds,fps)
    info=budget(peak,prompt,images,lengths,[(w*h//256,depth)for _,_,w,h,depth in videos],policy)
    details=[]
    for i,p,w,h,depth in videos:
        cap=info['cap']
        if cap>=VIDEO_GRID or w*h<=cap*256:continue
        a,b=bounds(w,h,cap)
        dst=folder/f"ref_{i}_small.mp4"
        _resize(_tools(home),p,dst,a,b)
        if dimensions(dst)!=(a,b):raise RuntimeError('临时视频尺寸核验失败。')
        if abs(_probe(dst)[0]-min(30,_probe(p)[0]))>.12:raise ValueError(f"ref_{i} 的视频和容器时长不符，请先使用素材卡选段。")
        groups[i-1]['video_path']=str(dst)
        details.append(f"ref_{i} 画面 {w}×{h} → {a}×{b}，原件、参考顺序及音轨保留")
    message=f"容量估算 · {NAMES[policy]} · 目标 {peak} 行，图片约 {info['stills']}，声音约 {info['audio']}，视频约 {info['before']} → {info['after']}，文字等预留 {info['reserve']}。实际以编码为准。"
    if info["remaining"]<0:message+=" 可能超限，请缩短视频选段、减少图片或缩短每段。"
    text="\n".join([message,*details])
    logger=logging.getLogger('dapao-TELA')
    if info["remaining"]<0:
        logger.warning('[dapao-TELA] %s',text)
    elif details:
        logger.info('[dapao-TELA] %s',"\n".join(details))
    else:
        logger.debug('[dapao-TELA] %s',text)
    return {'groups':groups},text

def actual_rows(path,width,height,seconds,fps):
    import struct
    with path.open('rb') as stream:
        _,_,nt,na,ni,nv,*_=struct.unpack("<12I",stream.read(48))
        rows=_target_rows(width,height,seconds,fps)+nt
        for _ in range(na):rows+=struct.unpack("<Ii",stream.read(8))[0]
        for _ in range(ni):rows+=math.prod(struct.unpack("<II",stream.read(8)))
        for _ in range(nv):rows+=math.prod(struct.unpack("<III",stream.read(12)))
    return rows
