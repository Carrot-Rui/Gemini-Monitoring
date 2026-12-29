"""Make a new 3840 x 1080 comparison from two local 1920 x 1080 movies. No temporary video frames."""
import argparse
from pathlib import Path
import time
import export_full as core

def compose(ref, master, out):
    if out.exists():
        raise FileExistsError(out)
    for path in (ref, master):
        video = core.info(path)[0]
        if (video["width"],video["height"],int(video["nb_frames"])) != (1920,1080,4352):
            raise ValueError(path)
    matrix = core.info(ref)[0].get("color_space","bt601")
    if matrix not in ("bt709","bt601","smpte170m"):
        matrix="bt601"
    fg=(f"[0:v:0]settb=1/24000,setpts=N*1000,scale=w=1920:h=1080:in_color_matrix={matrix}:out_color_matrix=bt709:"
        "in_range=tv:out_range=tv:flags=lanczos+accurate_rnd,format=yuv420p,setsar=1[left];"
        "[1:v:0]settb=1/24000,setpts=N*1000,format=yuv420p,setsar=1[right];"
        "[left][right]hstack=inputs=2:shortest=1,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709[duo]")
    core.ff("-threads",3,"-i",ref,"-threads",3,"-i",master,"-filter_complex_threads",4,"-filter_complex",fg,
            "-map","[duo]","-map","1:a:0","-map_metadata",-1,"-map_chapters",-1,"-r",24,"-fps_mode","cfr",
            "-c:v","libx264","-profile:v","high","-level:v","5.0","-pix_fmt","yuv420p","-preset","fast",
            "-crf",15,"-threads:v",8,"-g",48,"-keyint_min",6,"-bf",3,"-refs",4,
            "-x264-params","aq-mode=3:aq-strength=0.82:deblock=-1,-1","-colorspace","bt709","-color_trc","bt709",
            "-color_primaries","bt709","-color_range","tv","-video_track_timescale",24000,"-c:a","copy",
            "-metadata","title=原片 × 星穗 · 左右同步对照","-metadata","comment=左侧原片 / 右侧星穗 · 1920 × 1080 × 2 · 24 fps",
            "-movflags","+faststart",out)
    check(out,master)

def check(out,master):
    video,audio=core.info(out)
    assert (video["width"],video["height"],video["avg_frame_rate"],video["time_base"],int(video["nb_frames"]))==(3840,1080,"24/1","1/24000",4352)
    assert audio["codec_name"]=="aac" and int(audio["sample_rate"])==48000
    pts=core.info(out,True)
    assert sorted(int(p["pts"]) for p in pts)==list(range(0,4352000,1000))
    assert all(int(p["duration"])==1000 for p in pts)
    assert core.aac(out)==core.aac(master)
    print("PASS",out,flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--reference",type=Path,default=core.project.parent/"01_原始参考视频"/"DECO27 - モニタリング feat. 初音ミク.mp4")
    ap.add_argument("--master",type=Path,default=core.main)
    ap.add_argument("--out",type=Path,default=core.main.with_name(time.strftime("星穗_同步对照_%Y%m%d_%H%M%S.mp4")))
    cfg=ap.parse_args()
    compose(cfg.reference,cfg.master,cfg.out)