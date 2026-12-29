"""Export the full Aster edit, preserving AAC packets. Requires Blender 5.3, ffmpeg and ffprobe.
Run from a portable project with "python 脚本/export_full.py" to make a fresh master.
Supply --reference path/to/local.mp4 for an additional frame-locked side-by-side.
The output filenames include a timestamp. Source files are never overwritten.
"""
from __future__ import annotations
import os, sys, shutil, json, hashlib, time, subprocess as sp, argparse, tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
production = here.parent
project = production
cache = project.parent/'星穗导出缓存'
src = project/'星穗_心瞳整合版.blend'
audio = project/'音频/原声.m4a'
main = project/'输出/星穗_心瞳整合版.mp4'
pair = project/'输出/星穗_同步对照.mp4'
# Every boundary is an existing source cut. End frames are inclusive.
N=4352
raw_size=1280*720*3//2
def expect(cond,why):
    if not cond: raise RuntimeError(str(why))
def exe(name):
    explicit = os.environ.get(name.upper()+'_LOCAL')
    if explicit: return explicit
    path=shutil.which(name)
    if path: return path
    raise FileNotFoundError(f'缺少 {name}。可设置 {name.upper()}_LOCAL 指定其可执行文件路径。')
def config():
    cache.mkdir(parents=True,exist_ok=True)
    for key in ['TMP','TEMP','TMPDIR','MPLCONFIGDIR','XDG_CACHE_HOME']:
        os.environ[key]=str(cache)
    os.environ.update(BLENDER_USER_CONFIG=str(cache/'config'),BLENDER_USER_RESOURCES=str(cache/'resources'),CUDA_CACHE_PATH=str(cache/'cuda'),PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',OPENBLAS_NUM_THREADS='1')
def ff(*args):
    sp.run([exe('ffmpeg'),'-nostdin','-n','-v','error','-xerror',*map(str,args)],check=True)
def info(file,packets=False):
    flags=['-show_streams']
    if packets: flags=['-show_packets','-select_streams','v:0','-show_entries','packet=pts,dts,duration,flags']
    return json.loads(sp.check_output([exe('ffprobe'),'-v','error','-of','json',*flags,str(file)]))['packets' if packets else 'streams']
def digest(file):
    with file.open('rb') as h: return hashlib.file_digest(h,'sha256').hexdigest()
def aac(file):
    return sp.check_output([exe('ffmpeg'),'-nostdin','-v','error','-xerror','-i',str(file),'-map','0:a:0','-c:a','copy','-f','hash','-hash','sha256','-']).decode().strip().split('=')[-1]
def verify(file,n,both,final=False):
    st=info(file)
    expect(len(st)==1+int(final),file)
    v=st[0]
    metrics=(v['codec_name'],v['width'],v['height'],v['pix_fmt'],v['time_base'],v['avg_frame_rate'],int(v['nb_frames']))
    size=(2560,720) if both else (1920,1080)
    expect(metrics==('h264',*size,'yuv420p','1/24000','24/1',n),(file,metrics,n))
    expect(all(v[k]=='bt709' for k in ['color_space','color_primaries','color_transfer']),v)
    packets=info(file,True)
    pts=sorted(int(q['pts']) for q in packets)
    dts=[int(q['dts']) for q in packets]
    expect(pts==list(range(0,n*1000,1000)),(file,'PTS',[(i,p) for i,p in enumerate(pts) if p!=i*1000][:5]))
    expect(dts==list(range(-2000,(n-2)*1000,1000)),(file,'DTS',dts[:8],dts[-8:]))
    expect(all(int(q['duration'])==1000 for q in packets),(file,'duration'))
    expect('K' in packets[0]['flags'],(file,'key'))
    if final:
        a=st[1]
        expect((a['codec_name'],int(a['sample_rate']),a['channels'])==('aac',48000,2),a)
        expect(all(abs(float(t['duration'])-n/24)<1.e-5 and float(t['start_time'])==0.0 for t in st),st)
        expect(aac(file)==aac(audio),(file,'AAC'))
        print('PASS',file.name,*size,n,'frames, exact PTS / DTS and original AAC',flush=True)
def key(a,b): return f'{a:04d}-{b:04d}'
def render(blend,intervals,dest,threads):
    dest.mkdir(parents=True,exist_ok=True)
    expect(blend.is_file(),blend)
    args=[exe('blender'),'-b','--factory-startup','--disable-autoexec','-noaudio',str(blend),'--python-exit-code','1','-P',str(here/'export_segment.py'),'--',str(dest)]
    args += [key(a,b) for a,b in intervals]+['--threads',str(threads)]
    sp.run(args,check=True)
def left(reference,folder):
    raw=folder/'original_720.yuv'
    original=info(reference)[0]
    expect(int(original['nb_frames'])==N and (original['width'],original['height'])==(1920,1080),original)
    space=original.get('color_space','bt601')
    if space not in ('bt709','bt601','smpte170m'):space='bt601'
    filt='settb=1/24000,setpts=N*1000,scale=w=1280:h=720:in_color_matrix='+space+':out_color_matrix=bt709:in_range=tv:out_range=tv:flags=lanczos+accurate_rnd,setsar=1,format=yuv420p'
    if not raw.exists():
        ff('-threads',3,'-i',reference,'-map','0:v:0','-an','-filter_threads',3,'-vf',filt,'-c:v','rawvideo','-fps_mode','passthrough','-threads:v',1,'-f','rawvideo','-progress',folder/'ref.progress',raw)
    expect(raw.stat().st_size==raw_size*N,raw)
    return raw
def encode(folder,a,b,raw,threads,crf=12):
    master=folder/(key(a,b)+'.mkv')
    outs=[folder/(key(a,b)+'.main.mp4')]
    if raw:outs.append(folder/(key(a,b)+'.pair.mp4'))
    n=b-a+1
    if all(out.is_file() for out in outs):
        for j,out in enumerate(outs):verify(out,n,bool(j))
        return
    st=info(master)
    v=st[0]
    expect(len(st)==1 and v['codec_name']=='ffv1' and (v['width'],v['height'],v['avg_frame_rate'])==(1920,1080,'24/1') and v['pix_fmt'] in ('bgr0','bgra'),st)
    expect(len(info(master,True))==n,(master,'frame count'))
    print('ENCODE',master.name,'frames',n,flush=True)
    args=['-threads',4,'-i',master]
    graph='[0:v]settb=1/24000,setpts=N*1000,setsar=1,scale=out_range=tv:out_color_matrix=bt709:flags=area+accurate_rnd,format=yuv420p'
    if raw:
        args+=['-skip_initial_bytes',(a-1)*raw_size,'-f','rawvideo','-pixel_format','yuv420p','-video_size','1280x720','-framerate',24,'-i',raw]
        graph+=',split=2[v0][full];[full]scale=1280:720:in_color_matrix=bt709:out_color_matrix=bt709:in_range=tv:out_range=tv:flags=lanczos+accurate_rnd,setsar=1,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709[right];[1:v]settb=1/24000,setpts=N*1000,setsar=1,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709[left];[left][right]hstack=inputs=2:shortest=1,format=yuv420p,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709[v1]'
    else:graph+='[v0]'
    args+=['-filter_complex_threads',4,'-filter_complex',graph,'-progress',folder/'encode.progress','-stats_period',3]
    partial=[]
    for i,dest in enumerate(outs):
        medium=bool(i)
        partial.append(folder/(dest.stem+'.partial.mp4'))
        args+=['-map',f'[v{i}]','-map_metadata',-1,'-map_chapters',-1,'-an','-r',24,'-fps_mode','cfr','-c:v','libx264','-pix_fmt','yuv420p','-preset','medium' if medium else 'slow','-crf',16 if medium else crf,'-profile:v','high','-level:v','4.1','-threads:v',max(3,threads-2) if medium else threads,'-refs',4,'-bf',3,'-g',48,'-keyint_min',6,'-x264-params','aq-mode=3:aq-strength=0.82:deblock=-1,-1:colorprim=bt709:transfer=bt709:colormatrix=bt709','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-color_range','tv','-video_track_timescale',24000,partial[-1]]
    start=time.perf_counter()
    ff(*args)
    for i,out in enumerate(partial):verify(out,n,bool(i))
    for p,out in zip(partial,outs):p.rename(out)
    print('ENCODED',master.name,round(time.perf_counter()-start,2),'s',flush=True)

def batch(blend,intervals,dest,raw,threads,crf):
    # Pipeline Blender and x264. Only consume files explicitly closed by Blender.
    from concurrent.futures import ThreadPoolExecutor
    dest.mkdir(parents=True,exist_ok=True)
    stamp=dest/'input.sha256'
    current=digest(blend)+' '+str(crf)
    if stamp.exists():
        expect(stamp.read_text('ascii')==current,'工程已更新。请使用新的缓存目录或重新运行独立导出。')
    else:
        stamp.write_text(current,'ascii')
    missing=[(a,b) for a,b in intervals if not (dest/(key(a,b)+'.mkv')).exists()]
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending=pool.submit(render,blend,missing,dest,threads) if missing else None
        for a,b in intervals:
            if (a,b) in missing:
                flag=dest/(key(a,b)+'.done')
                while not flag.exists() and not pending.done():time.sleep(.4)
                if pending.done():pending.result()
                expect(flag.is_file(),'缺少完成标志 '+str(flag))
            encode(dest,a,b,raw,threads,crf)
        if pending:pending.result()
def mux(folder,plan,both,out):
    # Precise duration lines prevent cumulative millisecond rounding by the concat demuxer.
    kind='pair' if both else 'main'
    table=folder/(kind+'.ffconcat')
    lines=['ffconcat version 1.0']
    for subdir,a,b in plan:
        path=folder/subdir/(key(a,b)+'.'+kind+'.mp4')
        expect(path.is_file(),path)
        lines.append("file '"+path.relative_to(folder).as_posix()+"'")
        lines.append(f'duration {(b-a+1)/24:.9f}')
    table.write_text('\n'.join(lines)+'\n',encoding='ascii')
    title='原片 / 星穗 · 逐帧同步' if both else '星穗 · 心瞳整合版'
    ff('-f','concat','-safe',0,'-i',table,'-i',audio,'-map','0:v:0','-map','1:a:0','-map_metadata',-1,'-map_chapters',-1,
       '-c','copy','-video_track_timescale',24000,'-metadata','title='+title,'-metadata','comment=ASTER 2D / Blender 5.3 / 24 fps','-movflags','+faststart',out)
    verify(out,N,both,True)
def release(folder,plan,destinations):
    expect([f for _,a,b in plan for f in range(a,b+1)]==list(range(1,N+1)),'时间线有重叠或缺口。')
    outputs=[]
    report={}
    for i,dest in enumerate(destinations):
        expect(not dest.exists(),dest)
        dest.parent.mkdir(parents=True,exist_ok=True)
        out=folder/(dest.stem+'_'+time.strftime('%Y%m%d_%H%M%S')+'.mp4')
        mux(folder,plan,bool(i),out)
        outputs.append((out,dest))
        report[dest.name]=dict(frames=N,pts_step_24000=1000,aac_sha256=aac(out),bytes=out.stat().st_size,sha256=digest(out))
    for out,dest in outputs:
        expect(not dest.exists(),dest)
        out.rename(dest)
        print('EXPORTED',dest,flush=True)
    (folder/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
def entry():
    global cache
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--threads',type=int,default=8)
    ap.add_argument('--crf',type=int,default=12)
    ap.add_argument('--reference',type=Path,help='Local original video for a full side-by-side export')
    ap.add_argument('--project',type=Path,default=src)
    ap.add_argument('--dest',type=Path,help='New primary mp4 path')
    opt=ap.parse_args()
    expect(1<=opt.threads<=32 and 0<=opt.crf<=35,'请检查线程数和 CRF 参数。')
    stamp=time.strftime('%Y%m%d_%H%M%S')
    # Render only from this portable edit.
    movie=opt.dest.resolve() if opt.dest else main.with_name('星穗_重导_'+stamp+'.mp4')
    dests=[movie]
    if opt.reference:dests.append(movie.with_name(movie.stem+'_同步对照.mp4'))
    for path in dests:expect(not path.exists(),path)
    cache=movie.parent/'星穗导出缓存'/stamp
    config()
    raw=left(opt.reference.resolve(),cache) if opt.reference else None
    batch(opt.project.resolve(),[(1,N)],cache/'render',raw,opt.threads,opt.crf)
    release(cache,[('render',1,N)],dests)
    print('已核验成片。可按需清理本次无损中间文件所在目录',cache)
if __name__=='__main__':entry()
