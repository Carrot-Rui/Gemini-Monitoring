"""Headless backend to render ordered VSE intervals to FFV1/RGB without a second audio encode."""
from pathlib import Path
import sys,bpy,argparse,time
ap=argparse.ArgumentParser()
ap.add_argument('target',type=Path)
ap.add_argument('cuts',nargs='+')
ap.add_argument('--threads',type=int,default=8)
o=ap.parse_args(sys.argv[sys.argv.index('--')+1:])
assert bpy.app.background
dest=o.target.resolve()
dest.mkdir(parents=True,exist_ok=True)
sc=next(s for s in bpy.data.scenes if s.name.startswith('01 ') and s.sequence_editor)
bpy.context.window.scene=sc
assert (sc.render.fps,sc.render.fps_base)==(24,1.0)
assert (sc.render.resolution_x,sc.render.resolution_y)==(1920,1080)
sc.render.resolution_percentage=100
sc.frame_step=1
sc.render.threads_mode='FIXED'
sc.render.threads=o.threads
sc.render.use_overwrite=True
sc.render.use_file_extension=True
sc.render.use_sequencer=True
sc.render.use_compositing=False
im=sc.render.image_settings
im.media_type='VIDEO'
im.file_format='FFMPEG'
ff=sc.render.ffmpeg
ff.format='MKV'
ff.codec='FFV1'
ff.audio_codec='NONE'
ff.use_autosplit=False
ff.gopsize=1
im.color_mode='RGB'
sc.sequence_editor.use_cache_raw=False
sc.sequence_editor.use_cache_final=False
bpy.context.preferences.system.memory_cache_limit=1024
t0=time.perf_counter()
done=0
def progress(scene,*rest):
 n=scene.frame_current-sc.frame_start+1
 if n%96==0 or scene.frame_current==sc.frame_end:
  sec=time.perf_counter()-t0
  print('PROGRESS',scene.frame_current,'/',sc.frame_end,'rendered',done+n,round(sec,1),'s',round((done+n)/max(.001,sec),2),'fps',flush=True)
bpy.app.handlers.render_write.append(progress)
for key in o.cuts:
 a,b=map(int,key.split('-'))
 assert 1<=a<=b<=4352
 target=dest/('%04d-%04d.mkv'%(a,b))
 if target.exists():raise FileExistsError(target)
 sc.frame_start=1
 sc.frame_end=b
 sc.frame_start=a
 sc.frame_set(a)
 assert (sc.frame_start,sc.frame_end)==(a,b)
 sc.render.filepath=str(target)
 print('START',target,sc.frame_start,sc.frame_end,ff.codec,flush=True)
 assert bpy.ops.render.render(animation=True,scene=sc.name)=={'FINISHED'}
 target.with_suffix('.done').write_text(str(target.stat().st_size),'ascii')
 done+=b-a+1
 print('COMPLETE',target,target.stat().st_size,round(time.perf_counter()-t0,2),flush=True)
