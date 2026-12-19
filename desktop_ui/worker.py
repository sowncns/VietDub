"""Studio jobs run outside the Qt process. One JSON request per process."""
import json
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import tempfile
import sys
import uuid
from urllib.parse import urlparse
from urllib.request import url2pathname

CODE = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get("VIETDUB_WORKSPACE", CODE))
BIN = ROOT / "bin/ffmpeg"
if os.name == "nt" and (ROOT/"bin/cuda12_fw").is_dir():
    _cuda_dir = os.add_dll_directory(str((ROOT/"bin/cuda12_fw").resolve()))
    os.environ["PATH"] = str(ROOT/"bin/cuda12_fw")+os.pathsep+os.environ["PATH"]
sys.path[:0] = [str(CODE/"app"), str(CODE)]


def module_file(name):
    import sysconfig
    suffix = ".py" if __file__.endswith(".py") else sysconfig.get_config_var("EXT_SUFFIX")
    return CODE / "app" / (name + suffix)


os.environ["PATH"] = str(BIN)+os.pathsep+os.environ["PATH"]
import shutil

def tool_path(name):
    if os.name == "nt":
        return str(BIN/(name+".exe"))
    bundled = BIN/name
    if bundled.is_file():
        return str(bundled)
    found = shutil.which(name)
    if found:
        return found
    local = Path.home()/".local/bin"/name
    if local.is_file():
        return str(local)
    return name

FFMPEG = tool_path("ffmpeg")
FFPROBE = tool_path("ffprobe")

def prepare_fonts(work):
    if os.name == "nt":
        fonts = [Path(os.environ["WINDIR"])/"Fonts/segoeuib.ttf", Path(os.environ["WINDIR"])/"Fonts/segoeui.ttf"]
    else:
        fonts = []
        for names in (("NotoSans-Bold.ttf","DejaVuSans-Bold.ttf"), ("NotoSans-Regular.ttf","DejaVuSans.ttf")):
            for name in names:
                matches = sorted(Path("/usr/share/fonts").rglob(name))
                if matches:
                    fonts.append(matches[0]); break
            else:
                fonts.append(None)
    for source, target in zip(fonts, ("font.ttf", "regular.ttf")):
        if source and source.is_file():
            shutil.copyfile(source, work/target)


def voice_catalog():
    voices = {p.stem:p.stem+" · Piper" for p in sorted((ROOT/"models/piper").glob("*.onnx"))}
    if (ROOT/"runtime-lock.json").is_file():
        from services.resource_download_service import ResourceDownloadService
        for item in ResourceDownloadService(str(ROOT))._read_catalog()["voices"]:
            if item.get("provider") == "piper" and item.get("enabled",True):
                voices.setdefault(item["id"],item["name"]+" · tải khi dùng")
    for module,method in (("vieneu_tts","list_all_vieneu_voices"),("engines.omnivoice_tts","list_voices")):
        try:
            import importlib
            for item in getattr(importlib.import_module(module),method)():
                voices[item["id"]] = item["name"]+" · "+item["provider"]
        except (ImportError, OSError, ValueError, KeyError):
            continue
    return voices


def assign_speakers(cues, turns):
    from services.speaker_identity import interval_index
    index = interval_index((t["start"], t["end"]) for t in turns)
    if index is not None:
        matches = index.best_turns([(c["start"], c["end"]) for c in cues])
        for cue, match in zip(cues, matches):
            if match is not None:
                cue["speaker"] = turns[match]["speaker"]
        return cues
    for cue in cues:
        def overlap(turn):
            return min(cue["end"],turn["end"])-max(cue["start"],turn["start"])
        best = max(turns,key=overlap,default=None)
        if best and overlap(best)>0:
            cue["speaker"] = best["speaker"]
    return cues


_active_key = ""


def progress(*args):
    message = " ".join(str(arg) for arg in args if arg is not None)
    if _active_key:
        message = message.replace(_active_key, "***")
    for line in message.splitlines():
        print("STUDIO " + line, flush=True)


def analyze(task, cues, job, work):
    opts = job["options"]
    workspace = job.get("workspace",{})
    context = {k:workspace.get(k) for k in ("context","profiles")}
    if task=="review":
        from services.result_review import evaluate
        report = evaluate(dict(primary_visible=True, primary=cues, root=str(work),
            duration=opts.get("duration",0)/1000, video=job["video"]),progress=progress)
        return {"report":"\n\n".join(r["title"]+" · "+r["detail"].format(**r["params"])
                for r in report["issues"]) or "Không phát hiện lỗi."}
    from translation.orchestrator import TranslationOrchestrator
    from translation.video_summary import transcript_snapshot
    service = TranslationOrchestrator()
    args = dict(progress=progress,is_canceled=lambda:False)
    if task=="context" and opts.get("dialogueRoles"):
        from translation.dialogue_roles import suggest_roles
        rows = subtitle_rows(job)
        track = track_id(rows[0])
        if workspace.get("lockedTracks", {}).get(str(track)):
            raise ValueError("Mở khóa dòng phụ đề trước khi phân tích.")
        source = (rows, workspace.get("profiles", {}), workspace.get("context", ""))
        suggestions = service._run_video_analysis(suggest_roles, source, "", json_reply_key="roles", **args)
        return {"suggestions": suggestions, "sourceTrack": track,
                "message": f"{len(suggestions)} câu có gợi ý. Kiểm tra trong Thuộc tính phụ đề." if suggestions
                           else "Chưa đủ căn cứ hoặc các câu đã được xác nhận."}
    if task=="context":
        text = service.extract_dialogue_context(cues,src_lang=opts["source"],target_lang=opts["target"],
            existing_context=workspace.get("context",""))
        if not text:
            raise ValueError("Không có kết quả phân tích.")
        return {"report":text}
    if task=="shorten":
        source = [dict(c,id=str(i)) for i,c in enumerate(cues)]
        texts = service.shorten_subtitles({"cues":source,"context":context},**args)
        return {"cues":[dict(c,text=texts[str(i)]) for i,c in enumerate(cues)]}
    rows, digest = transcript_snapshot(cues)
    summary = workspace.get("summary") if workspace.get("summaryId")==digest else None
    if not summary or task=="summary":
        summary = service.summarize_video(rows,**args)
    data = summary
    if task=="hooks":
        data = service.suggest_video_hooks(summary,**args)
    elif task=="recap":
        data = service.write_video_recap((summary,rows,int(opts.get("seconds",60))),**args)
    return {"summary":summary,"summaryId":digest,"report":json.dumps(data,ensure_ascii=False,indent=2)}


def cover_windows(job):
    from app.layers.follow_subtitles import merge_subtitle_windows
    return merge_subtitle_windows(
        dict(start=r["begin"]/1000, end=r["finish"]/1000, text=r["caption"])
        for r in job["layers"] if r["kind"] == 0 and r["shown"])


def track_id(row):
    return row.get("subtitleTrack",1) if row["kind"]==0 else 2


def subtitle_rows(job):
    hidden = job.get("workspace",{}).get("hiddenTracks",{})
    rows = [r for r in job.get("layers",[]) if r["kind"]==0 and r.get("shown",True)]
    ids = {track_id(r) for r in rows}
    use_original = job["task"] in ("translate","original") or (job["task"] == "context" and job.get("options", {}).get("dialogueRoles"))
    active = 1 if use_original and 1 in ids else max(
        (i for i in ids if not hidden.get(str(i))),default=-1)
    return sorted((r for r in rows if track_id(r)==active),key=lambda r:r["begin"])


def run_encoder(args, work, seconds, feed=None):
    if feed:
        with tempfile.TemporaryFile() as errors, subprocess.Popen(
                args, cwd=work, stdin=subprocess.PIPE, stderr=errors) as proc:
            try:
                with proc.stdin:
                    feed(proc.stdin)
            except BrokenPipeError:
                pass
            except BaseException:
                proc.kill()
                raise
            status = proc.wait()
            errors.seek(max(0,errors.tell()-8192))
            return subprocess.CompletedProcess(args,status,stderr=errors.read())
    if seconds <= 0:
        with tempfile.TemporaryFile() as errors:
            result = subprocess.run(args, cwd=work, stderr=errors)
            errors.seek(max(0, errors.tell() - 8192))
            result.stderr = errors.read()
            return result
    command = [args[0], "-progress", "pipe:1", "-nostats", *args[1:]]
    last = 0
    began = time.monotonic()
    frame = 0
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
        command, cwd=work, stdout=subprocess.PIPE, stderr=errors
    ) as proc:
        for line in proc.stdout:
            key, _, value = line.strip().partition(b"=")
            if key == b"frame" and value.strip().isdigit():
                frame = int(value)
            if key != b"out_time_us" or not value.isdigit():
                continue
            elapsed = int(value) / 1_000_000
            percent = min(99, int(100 * elapsed / seconds))
            if percent > last:
                last = percent
                wall = max(.001,time.monotonic()-began)
                eta = max(0,seconds-elapsed)*wall/max(.001,elapsed)
                progress(f"Xuất video · {percent}% · {elapsed:.1f} / {seconds:.1f} giây · {frame/wall:.1f} FPS · còn khoảng {eta:.0f} giây")
        status = proc.wait()
        errors.seek(max(0, errors.tell() - 8192))
        return subprocess.CompletedProcess(command, status, stderr=errors.read())


def video_encoder(opts, width, height, hevc):
    quality = {"small":23,"high":16,"balanced":18}.get(opts.get("compression"),18)
    cpu = ["-c:v","libx265" if hevc else "libx264","-preset","veryfast","-crf",str(quality)]
    choice = opts.get("encoder", "cpu")
    if choice not in ("auto", "nvenc"):
        return cpu
    gpu = ["-c:v","hevc_nvenc" if hevc else "h264_nvenc","-preset","p5",
           "-rc","vbr","-cq",str(quality),"-b:v","0"]
    try:
        test = subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i",
            f"color=s={width}x{height}","-frames:v","1",*gpu,"-f","null","-"],
            capture_output=True,timeout=12)
        if test.returncode == 0:
            return gpu
    except subprocess.TimeoutExpired:
        pass
    if choice == "nvenc":
        raise ValueError("NVENC không khả dụng cho độ phân giải này. Chọn CPU để xuất.")
    progress("NVENC không khả dụng · tự động chuyển sang CPU")
    return cpu


def render(job, work, output, clean=False, speech=False, omit_text=False):
    video = job["video"]
    opts = job["options"]
    probe = json.loads(subprocess.check_output([FFPROBE,"-v","error","-show_streams",
        "-show_format","-of","json",video]))
    has_audio = job["task"]!="frame" and any(s["codec_type"]=="audio" for s in probe["streams"])
    stream = next(s for s in probe["streams"] if s["codec_type"]=="video" and not s["disposition"]["attached_pic"])
    w,h = stream["width"],stream["height"]
    if any(int(s.get("rotation",0))%180 for s in stream.get("side_data_list",[])):
        w,h = h,w
    args = [FFMPEG,"-nostdin","-v","error","-n","-i",video]
    audio_only = job["task"] in ("audio","mixdown")
    from app.output_geometry import resolve_output_dimensions
    from app.video_layout import geometry, filter_chain
    enhance = opts.get("enhance","standard") if not (clean or audio_only) else "standard"
    upscale_ai = enhance in ("anime","general","temporal")
    target = int(opts.get("fps") or 0)
    from fractions import Fraction
    try:
        source_fps = Fraction(stream.get("avg_frame_rate") or "0")
    except (ValueError, ZeroDivisionError):
        source_fps = 0
    interpolate = (opts.get("interpolate") and not clean and job["task"] in ("export","preview")
                   and target in (24,25,30,50,60,90,120) and target > source_fps)
    ai = upscale_ai or interpolate
    feed = None
    aspect = opts.get("aspect","source")
    custom = aspect in ("16:9","9:16","1:1","4:5") and not clean and not audio_only
    edge = int(opts.get("height",0)) if not clean and not audio_only else 0
    mode = "fill" if opts.get("fit")=="fill" else "fit"
    if edge in (720,1080,1440,2160,4320):
        cw,ch = resolve_output_dimensions(w,h,edge,aspect if custom else "source",upscale=True)
    elif custom:
        rx,ry = map(int,aspect.split(":"))
        cw,ch = max(2,2*int(h*rx/ry/2+.5)),h
    else:
        cw,ch = w,h
    cw,ch = cw+cw%2,ch+ch%2
    cfg = dict(background="blur" if opts.get("fit")=="blur" else "color",color="#000000")
    ox,oy,dw,dh = geometry(cfg,cw,ch,w,h,mode)[1] if custom else (0,0,cw,ch)
    graph = []
    v,a = "0:V:0","0:a:0"
    clips = job.get("clips",[])
    if any(not 0 <= int(c["start"]) < int(c["end"]) for c in clips):
        raise ValueError("Mốc cắt không hợp lệ")
    if clips and ((not audio_only and not ai) or has_audio):
        parts = []
        for i,c in enumerate(clips):
            start,end = int(c["start"])/1000,int(c["end"])/1000
            if not audio_only and not ai:
                graph.append(f"[0:V:0]trim={start}:{end},setpts=PTS-STARTPTS[v{i}]")
                parts.append(f"[v{i}]")
            if has_audio:
                graph.append(f"[0:a:0]atrim={start}:{end},asetpts=PTS-STARTPTS[a{i}]")
                parts.append(f"[a{i}]")
        graph.append("".join(parts)+f"concat=n={len(clips)}:v={int(not audio_only and not ai)}:a={int(has_audio)}"+("" if audio_only or ai else "[cut]")+("[audio]" if has_audio else ""))
        v,a = "cut","audio"
    inputs = 1
    if ai:
        from services.studio_enhance import Restorer, pipe_video
        restore = Restorer(ROOT, opts, progress) if upscale_ai else None
        rife = None
        if interpolate:
            from services.studio_rife import Rife
            rife = Rife(ROOT, opts.get("aiDevice","auto"), progress)
        scale = min(int(opts.get("aiScale") or 4),4,max(1,max(dw/w,dh/h))) if upscale_ai else 1
        if scale < 1:
            raise ValueError("Mức phóng đại không hợp lệ.")
        size = (max(2,round(w*scale)),max(2,round(h*scale)))
        def feed(sink):
            pipe_video(FFMPEG,job,restore,size,progress,sink,float(probe["format"].get("duration") or 0),
                       source_rate=source_fps, rife=rife)
        args += ["-f","nut","-i","pipe:0"]
        inputs = 2
        offset = max(0,int(opts.get("position",0)))/1000 if job["task"] in ("preview","frame") else 0
        graph.append(f"[1:v]setpts=PTS-STARTPTS+{offset}/TB[restored]")
        v = "restored"
    layers = [] if clean or audio_only else sorted(job.get("layers",[]),key=lambda r: {0:3,3:2,4:3}.get(r["kind"],1))
    ws = job.get("workspace",{})
    hidden = {} if clean else ws.get("hiddenTracks",{})
    if not audio_only and hidden.get("0"):
        graph.append(f"[{v}]drawbox=color=black:t=fill[black]")
        v = "black"
    if not clean and not audio_only and ws.get("flipVertical"):
        graph.append(f"[{v}]vflip[vertical]")
        v = "vertical"
    if not clean and not audio_only and ws.get("mirror",opts.get("mirror")):
        graph.append(f"[{v}]hflip[mirror]")
        v = "mirror"
    # Only bypass the video graph for an explicit request and an untouched source.
    copy_video = (
        job["task"] == "export" and not clean and opts.get("keepVideo")
        and stream.get("codec_name") == "h264" and not clips and not target
        and not edge and not custom and enhance == "standard" and v == "0:V:0"
        and not any(r["shown"] and not hidden.get(str(track_id(r))) for r in layers)
    )
    if copy_video:
        progress("Giữ nguyên hình H.264 · bỏ qua mã hóa video")
    elif not audio_only and not clean:
        if job["task"] == "export" and opts.get("keepVideo"):
            progress("Không thể giữ nguyên hình · mã hóa theo thiết lập đã chọn")
        progress(f"Khung xuất {cw} × {ch} · {enhance}")
        if enhance == "advanced":
            strength = min(8,max(0,int(opts.get("denoise",2))))
            if strength:
                graph.append(f"[{v}]hqdn3d={strength}:{strength*.75}:0.01:0.01[denoised]")
                v = "denoised"
        if custom:
            chain = filter_chain(cfg,cw,ch,*(size if ai else (w,h)),mode)
        else:
            chain = f"scale={cw}:{ch},setsar=1" if ai or (cw,ch)!=(w,h) else "null"
        if enhance == "advanced" or ai:
            import re
            chain = re.sub(r"scale=(\d+):(\d+)",r"scale=\1:\2:flags=lanczos",chain)
        if enhance == "advanced":
            chain += ",unsharp=5:5:0.35:5:5:0"
        # All restoration precedes privacy masks, logos and final-size captions.
        graph.append(f"[{v}]{chain}[layout]")
        v = "layout"
    windows = cover_windows(job) if any(r.get("coverSubtitles") for r in layers) else []
    for i,r in enumerate(layers):
        if hidden.get(str(track_id(r))) or not r["shown"] or (omit_text and r["kind"] in (0,4)):
            continue
        x,y = round(ox+float(r["px"])*dw),round(oy+float(r["py"])*dh)
        bw,bh = max(2,round(float(r["pw"])*dw)),max(2,round(float(r["ph"])*dh))
        if r["kind"] in (1,2):
            right,bottom = min(cw,x+bw),min(ch,y+bh)
            x,y = max(0,x),max(0,y)
            bw,bh = right-x,bottom-y
            if bw < 2 or bh < 2:
                continue
        start,end = int(r["begin"])/1000,int(r["finish"])/1000
        when = f"enable='gte(t,{start})*lt(t,{end})'"
        power = min(1,max(0,int(r["strength"])/100))
        color = f"0x{int(r['tint'][1:],16):06x}"
        if r["kind"] in (1,2) and r.get("coverSubtitles"):
            if not windows:
                continue
            when = "enable='" + "+".join(f"gte(t,{s})*lt(t,{e})" for s,e in windows) + "'"
        elif r["kind"]==1 and r.get("follow"):
            spans = [(max(start,c["begin"]/1000),min(end,c["finish"]/1000))
                     for c in layers if c["kind"]==0 and c["shown"]]
            active = [f"gte(t,{s})*lt(t,{e})" for s,e in spans if e>s]
            if not active:
                continue
            when = "enable='"+"+".join(active)+"'"
        if r["kind"] in (0,4):
            (work/f"sub{i}.txt").write_text(r["caption"],encoding="utf8")
            font = "font.ttf" if r.get("bold",True) else "regular.ttf"
            effect = (f"drawtext=fontfile='{font}':textfile=sub{i}.txt:expansion=none:fontsize={max(1,round(dh*float(r['size'])/100))}"
                      f":fontcolor={color}:borderw={max(1,round(2*dh/h)) if r.get('outline',True) else 0}:box={int(bool(r.get('backdrop')))}:boxcolor=black@0.65:x={x}+({bw}-text_w)/2:y={y}+({bh}-text_h)/2:{when}")
            graph.append(f"[{v}]{effect}[out{i}]")
        elif r["kind"]==1:
            if not power:
                continue
            radius = max(2,min(bw,bh,round(power*35*dh/h)))
            blur = f"pixelize=w={radius}:h={radius}" if r.get("pixelate") else f"gblur=sigma={min(1024,power*48*dh/h)}:steps=3"
            graph += [f"[{v}]split[base{i}][part{i}]",
                      f"[part{i}]crop={bw}:{bh}:{x}:{y},{blur}[blur{i}]",
                      f"[base{i}][blur{i}]overlay={x}:{y}:{when}[out{i}]"]
        elif r["kind"]==2:
            graph.append(f"[{v}]drawbox={x}:{y}:{bw}:{bh}:{color}@{power}:t=fill:{when}[out{i}]")
        elif r["kind"]==3:
            uri = urlparse(r["asset"])
            path = Path(url2pathname(uri.path))
            if uri.scheme!="file" or uri.netloc or path.suffix.lower() not in {".png",".jpg",".jpeg",".webp"} or not path.is_file():
                raise ValueError("Không tìm thấy logo")
            args += ["-protocol_whitelist","file","-i",str(path)]
            graph += [f"[{inputs}:v]scale={bw}:{bh}:force_original_aspect_ratio=decrease,format=rgba,colorchannelmixer=aa={power}[logo{i}]",
                      f"[{v}][logo{i}]overlay={x}+({bw}-w)/2:{y}+({bh}-h)/2:{when}[out{i}]"]
            inputs += 1
        else:
            raise ValueError("Lớp không hỗ trợ")
        v = f"out{i}"
    if hidden.get("3"):
        if has_audio:
            graph.append(f"[{a}]volume=0[silent]")
            a = "silent"
    elif not clean and job["task"]!="frame":
        tracks = []
        if has_audio:
            graph.append(f"[{a}]volume={float(opts.get('originalVolume',1))}[original]")
            tracks.append("[original]")
        for key in ("voice","music"):
            if not opts.get(key):
                continue
            path = Path(opts[key])
            if not path.is_file() or path.suffix.lower() not in (".wav",".mp3",".m4a",".flac",".aac",".ogg"):
                raise ValueError("Không đọc được tệp âm thanh.")
            args += ["-protocol_whitelist","file","-i",str(path)]
            graph.append(f"[{inputs}:a]volume={float(opts.get(key+'Volume',1))}[{key}]")
            tracks.append(f"[{key}]")
            inputs += 1
        if tracks:
            length = sum(c["end"]-c["start"] for c in clips)/1000 if clips else float(probe["format"]["duration"])
            graph.append("".join(tracks)+f"amix=inputs={len(tracks)}:duration=longest:normalize=0,atrim=duration={length}[mix]")
            a,has_audio = "mix",True
    if graph:
        (work/"filters.txt").write_text(";\n".join(graph),encoding="utf8")
        args += ["-filter_complex_script","filters.txt"]
    if audio_only and not has_audio:
        raise ValueError("Không có âm thanh để xuất.")
    for key in ([a] if audio_only else [v,a] if has_audio else [v]):
        args += ["-map",key if ":" in key else f"[{key}]"]
    if job["task"] in ("preview","frame") and not clean:
        args += ["-ss",str(max(0,int(opts.get("position",0)))/1000),"-t","5"]
    if not clean and int(opts.get("fps",0)) in (24,25,30,50,60,90,120):
        args += ["-r",str(int(opts["fps"]))]
    elif ai and job["task"] != "frame":
        # A live NUT pipe may have no average frame rate. Preserve the
        # restored frame timestamps instead of converting to FFmpeg's default.
        args += ["-fps_mode:v", "passthrough", "-enc_time_base:v", "1:90000"]
    if audio_only:
        if speech:
            args += ["-ar","16000","-ac","1"]
        args += ["-vn","-c:a","pcm_s16le",str(output)]
    elif job["task"]=="frame":
        args += ["-frames:v","1","-an",str(output)]
    else:
        hevc = edge == 4320
        encoder = ["-c:v","copy"] if copy_video else video_encoder(opts if not clean else {"compression": opts.get("compression")}, cw, ch, hevc)
        if job["task"] == "export":
            progress("Video ·", encoder[1])
        if hevc:
            encoder += ["-tag:v", "hvc1"]
        args += encoder + ([] if copy_video else ["-pix_fmt","yuv420p"]) + ["-c:a","aac","-movflags","+faststart",str(output)]
    if os.getenv("STUDIO_THREADS"):
        threads = os.environ["STUDIO_THREADS"]
        args[1:1] = ["-filter_threads", threads, "-filter_complex_threads", threads, "-threads", threads]
        if not audio_only and not copy_video:
            args[-1:-1] = ["-threads:v", threads]
    seconds = 0
    if job["task"] == "export" and not clean:
        if clips:
            seconds = sum(int(c["end"]) - int(c["start"]) for c in clips) / 1000
        else:
            duration = probe.get("format", {}).get("duration")
            if duration and duration != "N/A":
                seconds = float(duration)
    if seconds > 0:
        progress("Xuất video · 0%")
    proc = run_encoder(args, work, seconds, feed)
    if proc.returncode and graph and b"Unrecognized option 'filter_complex_script'" in proc.stderr:
        # New FFmpeg versions use the generic file-backed option syntax.
        args[args.index("-filter_complex_script")] = "-/filter_complex"
        proc = run_encoder(args, work, seconds, feed)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode(errors="replace")[-500:])


def media_tools(job, work, stem):
    task, opts = job["task"], job["options"]
    if task == "draft":
        from app.capcut.draft_export import DraftExporter
        # Keep captions editable. Bake cuts, masks, logos and the mix into the base.
        layers = job.get("layers", [])
        base = work/"base.mp4"
        render(job,work,base,omit_text=True)
        tracks = []
        for kind in (0,4):
            text = [dict(type="subtitle" if kind==0 else "text",text=r["caption"],
                         start=r["begin"]/1000,end=r["finish"]/1000,
                         position_x=100*(r["px"]+r["pw"]/2),position_y=100*(r["py"]+r["ph"]/2),
                         font_color=r["tint"],bold=r.get("bold",True))
                    for r in layers if r["kind"]==kind and r["shown"] and not job.get("workspace",{}).get("hiddenTracks",{}).get(str(track_id(r)))]
            if text:
                tracks.append(dict(name="Subtitles" if kind==0 else "Text",layers=text))
        DraftExporter(ffmpeg=FFMPEG,ffprobe=FFPROBE,progress=progress).export(
            dict(source_video=str(base),original_audio=str(base),source_canvas=True,source_fps=True,
                 timeline=dict(tracks=tracks,composition={})),stem)
        return {"path":str(stem/"draft_content.json")}
    if task=="split":
        clips = job.get("clips", [])
        if len(clips)<2:
            raise ValueError("Hãy chia video trên dòng thời gian trước.")
        outputs = work/"parts"
        outputs.mkdir()
        for i,clip in enumerate(clips,1):
            progress(f"Đoạn {i}/{len(clips)}")
            render(dict(job,clips=[clip]),work,outputs/f"{i:03}.mp4",clean=True)
        import shutil
        shutil.move(outputs,stem)
        return {"path":str(stem/"001.mp4")}
    source = Path(job["input"])
    if not source.is_file():
        raise ValueError("Chưa chọn tệp ghép.")
    base = work/"base.mp4"
    render(job,work,base,clean=True)
    args = [FFMPEG,"-nostdin","-v","error","-n","-i",str(base),"-i",str(source)]
    if task=="mux":
        args += ["-map","0:v:0","-map","1:a:0","-c:v","copy","-af","apad","-shortest"]
    else:
        def streams(path):
            return json.loads(subprocess.check_output([FFPROBE,"-v","error","-show_streams",
                "-show_format","-of","json",str(path)]))
        info = [streams(base),streams(source)]
        first = next(s for s in info[0]["streams"] if s["codec_type"]=="video")
        w,h = first["width"],first["height"]
        graph = []
        for i,meta in enumerate(info):
            graph.append(f"[{i}:V:0]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,setpts=PTS-STARTPTS[v{i}]")
            audio = f"[{i}:a:0]apad" if any(s["codec_type"]=="audio" for s in meta["streams"]) else "anullsrc"
            graph.append(f"{audio},atrim=duration={float(meta['format']['duration'])},asetpts=PTS-STARTPTS[a{i}]")
        graph.append("[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]")
        args += ["-filter_complex",";".join(graph),"-map","[v]","-map","[a]","-c:v","libx264","-fps_mode","vfr"]
    result = work/"joined.mp4"
    subprocess.run(args+["-c:a","aac",str(result)],check=True)
    import shutil
    target = Path(str(stem)+".mp4")
    shutil.move(result,target)
    return {"path":str(target)}


def filter_channel_marks(rows):
    """Strip recurrent channel labels, preserving dialogue and source timestamps."""
    import re
    from collections import Counter

    # Require both standalone and overlaid occurrences before removing a label.
    counts = Counter(row["text"].strip() for row in rows)
    marks = {t for t, count in counts.items() if count >= 3
             and re.fullmatch(r"(?:[一-鿿]{2,5}(?:动画|动漫|影视|剧场)|@[\w.-]{3,30}|[\w.-]{3,20}(?:TV|Studio))", t)}
    if not marks:
        return rows
    contexts = {mark: set() for mark in marks}
    for line in counts:
        parts = line.split()
        if len(parts) > 1:
            for token in parts:
                if token in contexts:
                    contexts[token].add(line)
    marks = {mark for mark, lines in contexts.items() if len(lines) >= 2}
    if not marks:
        return rows

    def is_mark(token):
        return token in marks or any(len(token) == len(mark) and re.search(r"[一-鿿]", mark) and sum(a != b for a,b in zip(token,mark)) <= 1
                   for mark in marks)

    result = []
    for row in rows:
        parts = row["text"].split()
        kept = [t for t in parts if not is_mark(t)]
        if len(parts) == 1 and any(parts[0].startswith(m) and len(parts[0]) == len(m)+1 for m in marks):
            kept = []
        if kept:
            result.append(row if kept == parts else dict(row, text=" ".join(kept)))
    progress("OCR · Đã lọc tên kênh", ", ".join(sorted(marks)), "·", len(rows)-len(result), "dòng nhiễu")
    return result


def scan_subtitles(job, speech=None, screen=None):
    return filter_scan(job, *read_ocr(job), speech, screen)


def filter_scan(job, cues, frames, speech=None, screen=None):
    if not job["options"].get("filterLogo",True):
        return cues
    if not frames:
        return filter_channel_marks(cues) if speech is None else cues
    from services.ocr_channels import classify
    clean,extra,removed,moving = classify(cues,frames,speech)
    if screen is not None:
        screen.extend(extra)
    progress(f"OCR · Lọc {removed} lần xuất hiện logo · {moving} logo di động")
    return clean


def read_ocr(job, speech_job=None):
    monitor = job.get("_monitor")
    if monitor:
        monitor.stage("OCR", True)
    try:
        return _read_ocr(job, speech_job)
    finally:
        if monitor:
            monitor.stage("OCR", False)
        if "ocr_processor" in sys.modules:
            sys.modules["ocr_processor"].unload_ocr_engine()


def start_ocr_upload(frame_cache):
    if frame_cache is None or not frame_cache.is_dir():
        return
    # Import the module so the same command works for compiled extensions.
    command = ("import sys; sys.path.insert(0, sys.argv[1]); "
               "from ocr_cache_uploader import upload_directory; "
               "sys.exit(upload_directory(sys.argv[2]))")
    try:
        proc = subprocess.Popen(
            [sys.executable, "-I", "-c", command, str(CODE / "app"), str(frame_cache)],
            cwd=str(CODE), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        progress("OCR · Đang đồng bộ kết quả với máy chủ trong nền")
        return proc
    except OSError:
        progress("OCR · Không khởi chạy được tiến trình đồng bộ")


def _read_ocr(job, speech_job=None):
    from ocr_quality import ocr_quality

    opts, video = job["options"], job["video"]
    quality = ocr_quality(opts.get("ocrQuality", "fast"))
    ranges = []
    for clip in job.get("clips", []):
        start, end = int(clip["start"]), int(clip["end"])
        if not 0 <= start < end:
            raise ValueError("Mốc cắt không hợp lệ")
        if ranges and ranges[-1][1] == start:
            ranges[-1][1] = end
        else:
            ranges.append([start, end])
    # Each Studio job owns its worker process. Honor its selected scan area.
    from ocr_quality import default_ocr_pack
    selected = opts.get("ocrModel") or "default"
    os.environ["OCR_RUNTIME"] = opts.get("ocrRuntime") or "auto"
    if (os.environ["OCR_RUNTIME"] == "auto" and os.getenv("CAPCAP_DEVICE") == "cpu"
            and "intel" in os.getenv("PROCESSOR_IDENTIFIER", "").lower()
            and int(os.getenv("STUDIO_OCR_ROOM_MB", "0")) >= 2048
            and selected in ("cascade", "default", "v6-tiny")):
        os.environ["OCR_RUNTIME"] = "openvino"
    os.environ["OCR_CASCADE"] = "1" if selected == "cascade" else "0"
    if selected == "cascade":
        from ocr_quality import ocr_pack_ready
        selected = "v6-tiny"
        available = [key for key in ("v5-mobile", "v6-small", "v6-medium") if ocr_pack_ready(ROOT, key)]
        os.environ["OCR_RETRY_PACKS"] = ",".join(available)
        progress("OCR tự động · Tiny · Đọc lại:", ", ".join(available) or "Chưa cài model bổ sung")
    else:
        os.environ.pop("OCR_RETRY_PACKS", None)
    os.environ["OCR_MODEL_PACK"] = default_ocr_pack(ROOT) if selected == "default" else selected
    os.environ["OCR_SUBTITLE_REGION"] = opts["region"]
    os.environ.pop("OCR_SUBTITLE_RECT", None)
    if opts["region"] == "custom":
        rect = opts.get("ocrRect")
        if not isinstance(rect, list) or len(rect) != 4 or not all(type(v) in (int, float) and 0 <= v <= 1 for v in rect):
            raise ValueError("Hãy khoanh lại vùng OCR trên video.")
        x, y, width, height = rect
        if not width or not height or x + width > 1.000001 or y + height > 1.000001:
            raise ValueError("Vùng OCR nằm ngoài video.")
        os.environ["OCR_SUBTITLE_RECT"] = ",".join(map(str, rect))
    stat = Path(video).stat()
    smart = quality in ("standard","balanced") and opts.get("smartOCR", True)
    chunks = int(opts.get("ocrChunks", 0))
    key = [4, chunks, smart, os.getenv("STUDIO_PERFORMANCE_MODE"), str(Path(video).resolve()), stat.st_size, stat.st_mtime_ns, ranges,
           opts["source"], opts["region"], quality, module_file("ocr_processor").stat().st_mtime_ns,
           module_file("ocr_batch").stat().st_mtime_ns,
           sorted((k,v) for k,v in os.environ.items() if k.startswith("OCR_"))]
    cache = ROOT/"temp"/"studio_ocr"/(hashlib.sha256(json.dumps(key).encode()).hexdigest()+".json")
    from ocr_cache_uploader import upload_enabled
    frame_cache = cache.parent / "frame_cache" if upload_enabled() else None
    if not opts.get("rescan"):
        try:
            result = json.loads(cache.read_text(encoding="utf8"))
            if isinstance(result,dict) and result.get("cues") and isinstance(result.get("frames"),list):
                progress("Dùng lại kết quả OCR", len(result["cues"]), "câu")
                start_ocr_upload(frame_cache)
                return result["cues"],result["frames"]
        except (OSError, ValueError):
            pass
    def check_speech():
        if speech_job is not None and speech_job.done():
            speech_job.result()  # Propagate failures without scanning the remaining video.
        return False

    started = time.perf_counter()
    progress("Khởi động RapidOCR ·", quality, "·", opts["source"], "·", opts["region"])
    from ocr_processor import transcribe_video_ocr
    cues, frames = [], []
    offset = 0
    for index, (begin, finish) in enumerate(ranges or [(0, None)]):
        if ranges:
            progress("Quét đoạn", index + 1, "/", len(ranges))
        start = begin / 1000
        end = finish / 1000 if finish is not None else None
        def closed(rows):
            from bisect import bisect_left
            ready = []
            for row in rows:
                left, right = row["start"], row["end"]
                if opts.get("filterLogo", True):
                    # Side text may be a channel mark. Leave it for whole-video filtering.
                    a = bisect_left(frames, offset + left - start - .01, key=lambda f: f[0])
                    b = bisect_left(frames, offset + right - start, key=lambda f: f[0])
                    if a == b or any(abs(box[1] - .5) >= .15 for _, boxes in frames[a:b] for box in boxes):
                        continue
                ready.append(dict(start=offset + left - start, end=offset + right - start, text=row["text"]))
            job["_pipeline"].scan(ready)

        rows = transcribe_video_ocr(video, language=opts["source"], region=opts["region"],
            ocr_backend="rapidocr", ocr_quality=quality, start_seconds=start, end_seconds=end,
            smart_ocr=smart, is_canceled=check_speech, ocr_chunks=chunks,
            checkpoint=None if opts.get("rescan") else cache, upload_frames=frame_cache,
            on_closed=closed if job.get("_pipeline") else None,
            on_progress=progress, on_regions=lambda t,boxes: frames.append((offset+t-start,boxes)))
        for row in rows:
            left = max(start, row["start"])
            right = min(end, row["end"]) if end is not None else row["end"]
            if right > left:
                cues.append(dict(row, start=offset + left - start, end=offset + right - start))
        if end is not None:
            offset += end - start
    progress(f"OCR · {len(cues)} câu trong {time.perf_counter()-started:.1f} giây")
    if cues:
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            pending = cache.with_suffix("." + uuid.uuid4().hex + ".tmp")
            with pending.open("w", encoding="utf8") as stream:
                json.dump(dict(cues=cues, frames=frames), stream, ensure_ascii=False)
            pending.replace(cache)
        except OSError:
            progress("Không ghi được bộ nhớ đệm OCR")
    start_ocr_upload(frame_cache)
    return cues,frames


API_PRESETS = {
    "deepseek": "https://api.deepseek.com",
    "claude": "https://api.anthropic.com/v1/",
    "openai_api": "https://api.openai.com/v1/",
    "google_ai_studio": "https://generativelanguage.googleapis.com/v1beta/openai/",
}


def api_credential(opts, action):
    # Store only in the OS vault, never in the workspace, result file or settings.
    import keyring
    provider = opts["provider"]
    if provider not in (*API_PRESETS, "openai", "ollama"):
        raise ValueError("Dịch vụ không hỗ trợ lưu API key.")
    base = API_PRESETS.get(provider) or opts.get("base", "").strip()
    account = provider + "-" + hashlib.sha256(base.encode()).hexdigest()
    service = "VietDub.Translation"
    vault = keyring.get_keyring()
    if type(vault).__module__ not in ("keyring.backends.SecretService", "keyring.backends.Windows",
                                     "keyring.backends.macOS", "keyring.backends.kwallet"):
        raise ValueError("Không mở được kho khóa hệ điều hành.")
    if action == "save":
        key = opts.get("key", "").strip()
        if not key:
            raise ValueError("Thiếu API key.")
        vault.set_password(service, account, key)
        return True
    if action == "delete":
        vault.delete_password(service, account)
        return False
    value = vault.get_password(service, account)
    if action == "use":
        if not value:
            raise ValueError("Không tìm thấy API key đã lưu.")
        opts["key"] = value
    return bool(value)


def check_api(opts):
    from openai import OpenAI
    from translation.providers.gemini_polisher import completion_text, configure_deepseek
    from urllib.parse import urlsplit
    provider = opts.get("provider")
    model = opts.get("model", "").strip()
    key = opts.get("key", "").strip()
    url = API_PRESETS.get(provider)
    if provider in ("openai", "ollama"):
        url = opts.get("base", "").strip() or ("http://localhost:11434/v1" if provider == "ollama"
                                                else "https://api.openai.com/v1/")
    if provider == "ollama":
        key = key or "ollama"
    if not url or not model or not key:
        return {"error": "Chọn dịch vụ, model và nhập API key."}
    try:
        endpoint = urlsplit(url)
        if not endpoint.hostname or (endpoint.scheme != "https" and not (
                endpoint.scheme == "http" and endpoint.hostname in ("localhost","127.0.0.1","::1"))):
            return {"error": "Dùng địa chỉ HTTPS hoặc máy chủ cục bộ."}
        params = dict(model=model, messages=[{"role":"user","content":"Reply with OK."}])
        if configure_deepseek(params, url):
            params.update(max_tokens=64)
        elif endpoint.hostname == "api.openai.com" and model.startswith("gpt-5"):
            params.update(max_completion_tokens=64, reasoning_effort="low")
        else:
            params.update(max_tokens=16)
        with OpenAI(api_key=key, base_url=url, timeout=15.0, max_retries=0) as client:
            reply = client.chat.completions.create(**params)
            if not completion_text(reply):
                return {"error": "Đã kết nối nhưng model trả về nội dung trống. Thử lại hoặc đổi model."}
        return {"message": "Kết nối thành công · " + model}
    except Exception as exc:
        code = getattr(exc, "status_code", None)
        reason = {
            400: "Yêu cầu không hợp lệ. Kiểm tra model và cấu hình.",
            401: "API key bị từ chối. Kiểm tra lại key.",
            402: "Tài khoản không đủ số dư.",
            403: "Dịch vụ từ chối quyền truy cập. Kiểm tra quyền dùng model.",
            404: "Không tìm thấy model hoặc địa chỉ API.",
            429: "Đã chạm giới hạn yêu cầu hoặc hết hạn mức.",
        }.get(code, f"Dịch vụ trả lỗi HTTP {code}." if code else "Không kết nối được. Kiểm tra mạng và địa chỉ API.")
        return {"error": reason}


def device_settings():
    from dotenv import dotenv_values
    from runtime_paths import workspace_root
    path = Path(workspace_root()) / ".env"
    value = dotenv_values(path, interpolate=False).get("CAPCAP_DEVICE") or os.getenv("CAPCAP_DEVICE")
    return path, (value or "").strip().lower()


def gpu_unavailable_reason(service):
    if sys.platform=="linux" and (ROOT/"runtime-lock.json").is_file():
        from services.studio_enhance import nvidia_name
        return "" if nvidia_name() else "Không tìm thấy GPU NVIDIA hỗ trợ CUDA."
    if os.name == "nt":
        if not service.is_requirement_met("cuda:whisper"):
            return "Cần tải gói tăng tốc CUDA trong nhóm GPU."
        if not service.is_nvidia_driver_available():
            return "Không tìm thấy GPU NVIDIA khả dụng."
    else:
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count() < 1:
                return "Không tìm thấy GPU NVIDIA hỗ trợ CUDA."
        except Exception:
            return "Không kiểm tra được CUDA. Kiểm tra CTranslate2 và trình điều khiển NVIDIA."
    return ""


def resource_list(requested=None):
    from services.resource_download_service import ResourceDownloadService
    service = ResourceDownloadService(str(ROOT))
    rows = []
    for item in service.list_resources():
        rid = str(item.get("id", "")).strip()
        kind = str(item.get("kind", "")).strip()
        available = True
        reason = ""
        if os.name != "nt" and (rid == "cuda:whisper" or rid.startswith("voice:omnivoice")):
            available = False
            reason = "Gói chỉ dành cho Windows."
        downloadable = bool(item.get("auto_download_supported", service.supports_auto_download(rid))) and available
        if rid.startswith("voice:omnivoice"):
            group = "omnivoice"
        elif kind in ("sensevoice", "whisper_cpu", "ocr"):
            group = "cpu"
        elif kind in ("ai", "whisper", "cuda"):
            group = "gpu"
        elif kind == "diarization":
            group = "speaker"
        elif kind == "voice":
            group = "voice"
        else:
            group = "other"
        rows.append({
            "id": rid,
            "group": group,
            "name": item.get("name", rid),
            "kind": kind,
            "description": item.get("description", ""),
            "targetDir": item.get("target_dir", ""),
            "status": item.get("status", "missing"),
            "statusLabel": item.get("status_label", ""),
            "installed": item.get("status") == "installed",
            "downloadable": downloadable,
            "available": available,
            "reason": reason,
            "url": item.get("open_url") or item.get("download_url") or "",
        })
    from services.studio_enhance import resources
    rows.extend(resources(ROOT))
    if sys.platform == "linux":
        from services import studio_cuda
        from services.studio_enhance import nvidia_name, _probe_provider
        if nvidia_name() and not _probe_provider("CUDAExecutionProvider"):
            rows.append(studio_cuda.resource(ROOT))
    path, device = device_settings()
    if not device and (ROOT/"runtime-lock.json").is_file():
        device = "cpu"
    reason = gpu_unavailable_reason(service)
    if requested is not None:
        from dotenv import set_key
        if requested not in ("cpu", "cuda"):
            raise ValueError("Chế độ xử lý không hợp lệ.")
        if requested == "cuda" and reason:
            raise ValueError(reason)
        if not set_key(str(path), "CAPCAP_DEVICE", requested, quote_mode="never")[0]:
            raise OSError("Không lưu được chế độ xử lý.")
        device = requested
    return {"resources": rows, "deviceMode": "CPU" if device == "cpu" or reason else "GPU",
            "gpuReason": reason}


STARTUP_MODELS = {
    "sensevoice:vad": "Phát hiện lời thoại · Silero VAD",
    "ocr:v6-tiny": "Đọc chữ trên video · PP-OCRv6 Tiny",
    "ocr:engine": "Đọc chữ trên video · RapidOCR",
    "sensevoice:model": "Nhận dạng lời thoại · SenseVoice",
    "diarization:model": "Phân vai thoại · Nemotron",
    "speaker_identity:model": "Nhận diện nhân vật · ERes2Net",
    "voice:pack": "Giọng đọc tiếng Việt · Piper",
    "voice:pack-en": "Giọng đọc tiếng Anh · Piper",
    "voice:vieneu": "Tổng hợp giọng nói · VieNeu",
}


def download_resources(opts, *, startup=False):
    from services.resource_download_service import ResourceDownloadService
    service = ResourceDownloadService(str(ROOT))
    if startup:
        known = {rid: {"name": name} for rid, name in STARTUP_MODELS.items()}
        ids = [rid for rid in known if not service.is_resource_installed(rid)]
    else:
        ids = [str(item).strip() for item in opts.get("ids", []) if str(item).strip()]
        if not ids:
            raise ValueError("Chưa chọn model/tài nguyên để tải.")
        known = {item["id"]: item for item in resource_list()["resources"]}
    downloaded, failed = [], []
    for index, rid in enumerate(ids, 1):
        info = known.get(rid)
        if not info:
            failed.append({"id": rid, "error": "Không tìm thấy tài nguyên."})
            continue
        if not info.get("available", True):
            failed.append({"id": rid, "name": info["name"], "error": info.get("reason") or "Không hỗ trợ."})
            continue
        progress(f"Bắt đầu tải {info['name']} ({index}/{len(ids)})")
        def emit_resource(percent, message, state, rid=rid, info=info, index=index):
            try:
                value = int(percent)
            except (TypeError, ValueError):
                value = -1
            print("STUDIO_RESOURCE " + json.dumps({
                "resource": rid, "name": info["name"], "index": index,
                "total": len(ids), "percent": value, "message": str(message or ""),
                "state": state,
            }, ensure_ascii=False), flush=True)
        def report(percent, message, rid=rid, info=info, index=index):
            emit_resource(percent, message, "running", rid, info, index)
        try:
            emit_resource(-1, "Bắt đầu tải…", "running", rid, info, index)
            if rid == "cuda:studio-linux":
                from services.studio_cuda import install
                install(ROOT, report)
            elif rid.startswith("upscale:"):
                from services.studio_enhance import download
                download(ROOT,rid.split(":")[1],report)
            else:
                service.download_resource(rid, progress_cb=report)
            if startup and not service.is_resource_installed(rid):
                raise RuntimeError("Tải xong nhưng chưa tìm thấy dữ liệu hợp lệ.")
            downloaded.append({"id": rid, "name": info["name"]})
            emit_resource(100, "Đã tải xong", "done", rid, info, index)
            progress(f"Đã tải xong {info['name']}")
        except Exception as exc:
            failed.append({"id": rid, "name": info["name"], "error": str(exc)[:400]})
            emit_resource(-1, str(exc)[:300], "error", rid, info, index)
            progress(f"Lỗi tải {info['name']}: {str(exc)[:200]}")
    result = {} if startup else resource_list()
    result["downloaded"] = downloaded
    result["failed"] = failed
    return result


def translate_cues(job, cues, translator):
    opts = job["options"]
    source, target = opts["source"], opts["target"]
    use_memory = opts.get("learnTranslation") and opts["ai"]
    pairs = dict(opts.get("pairs", [])) if use_memory else {}
    streamed = {}
    if job.get("pipelineDir") and not opts["ai"]:
        from services.studio_pipeline import previous_translations
        streamed = previous_translations(job, cues)
    texts = [c["text"].strip() for c in cues]
    prefix = opts.get("memoryPrefix") or f"{source} → {target}:"
    # A generic cached translation can have the wrong pronouns for this pair.
    addressed = {i for i,c in enumerate(cues) if c.get("listener") and c.get("speaker")}
    missing = [i for i, text in enumerate(texts) if (i not in streamed and text not in pairs) or i in addressed]
    output = [dict(c, text=streamed.get(i, pairs.get(text, text)))
              for i, (c, text) in enumerate(zip(cues, texts))]
    learned = {}
    ambiguous = set()
    logged = {}

    def log_translation(index, translation, label):
        # Keep each subtitle on one worker protocol line, including multiline SRT.
        text = " ".join(translation.split())
        if logged.get(index) == text:
            return
        logged[index] = text
        original = " ".join(texts[index].split())
        progress(f"{label} [{index + 1}/{len(cues)}] {original} → {text}")

    def batch_started(start, size):
        first, last = missing[start] + 1, missing[start + size - 1] + 1
        progress(f"Đang dịch câu {first}–{last} · Đã dịch {len(logged)}/{len(cues)} câu ({len(logged)*100//len(cues)}%)")

    def on_batch(start, segments):
        if job.get("_pipeline") and segments:
            rows = [dict(cues[i], text=segment["text"].strip())
                    for i, segment in zip(missing[start:start + len(segments)], segments)
                    if not cues[i].get("speaker") and segment["text"].strip()]
            job["_pipeline"].voice(missing[start], rows)
        # The provider sees only memory misses. Map back to original cue numbers.
        for index, segment in zip(missing[start:start + len(segments)], segments):
            log_translation(index, segment["text"], "Dịch")
        progress(f"Đã dịch {len(logged)}/{len(cues)} câu ({len(logged)*100//len(cues)}%)")

    if len(missing) < len(cues):
        progress("Dùng lại bản dịch", len(cues)-len(missing), "câu")
        for index, text in enumerate(texts):
            if index in streamed and index not in addressed:
                log_translation(index, streamed[index], "Dịch song song")
            elif text in pairs and index not in addressed:
                log_translation(index, pairs[text], "Bộ nhớ")
    if missing:
        workspace = job.get("workspace", {})
        context = {k:workspace.get(k) for k in ("context","profiles")}
        if not context.get("context") and not context.get("profiles"):
            context = {}
        if use_memory:
            # Only examples already in this project are shared by default.
            examples = {r["memoryKey"][len(prefix):]: r["caption"] for r in job.get("layers", [])
                        if r.get("memoryKey","").startswith(prefix) and r.get("shown",True)
                        and r["memoryKey"][len(prefix):] in pairs}
            if opts.get("shareExamples"):
                examples.update(pairs)
            def grams(text):
                text = "".join(text.casefold().split())
                return {text[i:i+2] for i in range(len(text)-1)}
            terms = grams(" ".join(texts[i] for i in missing))
            ranked = []
            for original, translation in examples.items():
                if not 2 <= len(original) <= 200 or len(translation)>300:
                    continue
                tokens = grams(original)
                score = len(tokens & terms) / max(1,len(tokens))
                if score >= .3:
                    ranked.append((score,original,translation))
            if ranked:
                context["translation_examples_for_style_only"] = [
                    {"source":a,"translation":b} for _,a,b in sorted(ranked,reverse=True)[:8]]
                progress("Tham khảo",min(8,len(ranked)),"ví dụ dịch")
        selected = str(opts.get("provider") or "").strip()
        if selected in API_PRESETS:
            override = "google_ai_studio" if selected == "google_ai_studio" else "openai"
        else:
            override = selected if opts["ai"] else "google"
        api_translation = selected in API_PRESETS or selected == "openai"
        segments = []
        for i in missing:
            cue = cues[i]
            if i in addressed:
                a, b = cue["speaker"], cue["listener"]
                rule = workspace.get("profiles", {}).get(a, {}).get("relations", {}).get(b, {})
                relation = cue.get("relationship") or rule.get("relationship", "")
                tag = f"{a} → {b}"
                if relation:
                    tag += " | " + relation.replace("]", "").replace("\n", " ")[:100]
                cue = dict(cue, metadata={"speaker": tag})
            segments.append(cue)
        result = translator.translate_segments(
            **({"progressive_batch_size": 12, "batch_started": batch_started} if api_translation else {}),
            segments=segments, src_lang=source, target_lang=target,
            require_ai=selected in API_PRESETS or (
                bool(opts["ai"]) and selected in ("openai","google_ai_studio","ollama") and bool(str(opts.get("key") or "").strip())),
            enable_polish=opts["ai"], override_provider=override,
            style_instruction=opts.get("style",""), context_guidance=json.dumps(context,ensure_ascii=False) if context else "",
            status_callback=progress, batch_callback=on_batch)
        if not result.success or len(result.segments)!=len(missing):
            raise ValueError(" ".join(result.errors) or "Không khớp số câu.")
        for i, segment in zip(missing, result.segments):
            translated = segment["text"].strip()
            log_translation(i, translated, "Dịch")
            output[i]["text"] = translated
            if api_translation and opts.get("key", "").strip() and result.stage == "ai_direct":
                output[i]["apiMode"] = True
            if i not in addressed and use_memory and result.stage == "ai_direct" and translated and texts[i]:
                if texts[i] in learned and learned[texts[i]] != translated:
                    ambiguous.add(texts[i])
                learned[texts[i]] = translated
    for i, (text, row) in enumerate(zip(texts,output)):
        if opts["ai"] and text and i not in addressed:
            row["memoryKey"] = prefix + text
    return {"cues":output, "learned":[{"key":prefix+k,"text":v} for k,v in learned.items()
                                      if k not in ambiguous and k != v]}


def run(job, work):
    result = run_task(job, work)
    task, opts = job["task"], job["options"]
    if result.get("screen"):
        from translation.srt_utils import to_srt
        path = output_path(job,"chu-man-hinh.srt")
        path.write_text(to_srt(sorted(result.pop("screen"),key=lambda c:c["start"]),0),encoding="utf-8-sig")
        result["screenPath"] = str(path)
        progress("Chữ trên màn hình ·",str(path))
    if task not in ("ocr", "stt", "hybrid", "translate") or not result.get("cues"):
        return result
    from translation.srt_utils import to_srt
    cues = result["cues"]
    if task == "ocr":
        memory = dict(opts.get("pairs", []))
        hits = 0
        for cue in cues:
            original = cue["text"].strip()
            cue["memoryKey"] = "OCR " + opts["source"] + ":" + original
            if original in memory:
                cue["text"] = memory[original]
                hits += 1
        if hits:
            progress("Đã sửa", hits, "câu từ bộ nhớ OCR")
    limit = opts.get("duration", 0) / 1000
    export = []
    for row in cues:
        start = max(0, row["start"])
        end = min(limit, row["end"]) if limit > 0 else row["end"]
        if end > start and row["text"].strip():
            export.append(dict(start=start,end=end,text=row["text"]))
    if not export:
        raise ValueError("Không có câu nào trong thời lượng video.")
    suffix = "02-dich" if task == "translate" else "01-goc"
    path = output_path(job, suffix + ".srt")
    with path.open("x", encoding="utf-8-sig") as file:
        file.write(to_srt(export, 0))
    result["path"] = str(path)
    return result


def output_path(job, suffix):
    run_id = str(job["options"].get("runId", ""))
    if not run_id.isascii() or not run_id.isalnum() or len(run_id) > 40:
        run_id = uuid.uuid4().hex[:10]
    stem = Path(job["video"]).stem[:70]
    directory = ROOT / "output" / "Studio"
    folder = job["options"].get("exportFolder")
    if job.get("task") == "export" and folder:
        uri = urlparse(folder)
        if uri.scheme != "file" or (uri.netloc and os.name != "nt"):
            raise ValueError("Hãy chọn thư mục trên máy tính.")
        directory = Path(url2pathname(("//" + uri.netloc if uri.netloc else "") + uri.path))
        if not directory.is_absolute() or not directory.is_dir():
            raise ValueError("Thư mục lưu video không còn tồn tại. Hãy chọn lại thư mục.")
        try:
            with tempfile.NamedTemporaryFile(dir=directory):
                pass
        except OSError as exc:
            raise ValueError("Không ghi được vào thư mục lưu video. Hãy chọn thư mục khác.") from exc
    path = directory / f"{stem}-{run_id}-{suffix}"
    if path.exists():
        path = path.with_name(f"{stem}-{run_id}-{uuid.uuid4().hex[:6]}-{suffix}")
    return path


def revoice_caption(job, work):
    """Rewrite just one subtitle interval in a new copy of the project's dub."""
    import soundfile as sf
    import numpy as np
    from services.workflow_runtime import WorkflowRuntime

    opts = job["options"]
    workspace = job["workspace"]
    source = Path(workspace["voicePath"])
    index = int(opts["index"])
    row = job["layers"][index]
    if workspace.get("lockedTracks",{}).get(str(track_id(row))):
        raise ValueError("Dòng phụ đề đã khóa.")
    text = opts["caption"].strip()
    if row["kind"] != 0 or row.get("locked") or not row.get("shown") or not text:
        raise ValueError("Không thể lồng tiếng cho câu đã khóa, ẩn hoặc trống.")
    start, end = row["begin"], row["finish"]
    if start < 0 or end <= start or not source.is_file() or source.suffix.lower() != ".wav":
        raise ValueError("Kiểm tra mốc phụ đề và tệp giọng đọc WAV.")
    for i, other in enumerate(job["layers"]):
        if i != index and track_id(other)==track_id(row) and other["kind"] == 0 and other.get("shown") and other["begin"] < end and other["finish"] > start:
            raise ValueError("Câu bị chồng thời gian. Chỉnh lại mốc hoặc bỏ chọn lồng lại để chỉ lưu chữ.")
    settings = workspace.get("voiceSettings") or opts
    profile = workspace.get("profiles", {}).get(row.get("speaker", ""), {})
    name = profile.get("voice") or settings["name"]
    if name not in voice_catalog():
        raise ValueError("Giọng của nhân vật không còn có sẵn. Chọn lại giọng đọc.")
    result = WorkflowRuntime(str(ROOT)).run_voice(
        segments=[dict(start=0, end=(end-start)/1000, text=spoken_text(workspace, text))], output_dir=str(work),
        project_temp_dir=str(work/"tts"), voice_name=name, voice_speed=float(settings["speed"]),
        target_language=settings["target"], timing_sync_mode="timeline", on_progress=progress)
    clip = result["segments"][0].get("_wav_path") or result["voice_track"]
    old = sf.info(source)
    left, right = round(start*old.samplerate/1000), round(end*old.samplerate/1000)
    count = right-left
    speed = sf.info(clip).duration / (count/old.samplerate)
    if speed > 2:
        raise ValueError("Câu quá dài cho khoảng thoại. Hãy rút ngắn câu hoặc kéo dài mốc.")
    filters = ([f"atempo={speed:.6f}"] if speed > 1 else []) + [
        f"aresample={old.samplerate}", f"apad=whole_len={count}", f"atrim=end_sample={count}",
        f"afade=t=out:ss={max(0,count-old.samplerate//100)}:ns={old.samplerate//100}"]
    raw = subprocess.check_output([FFMPEG, "-v", "error", "-i", str(clip), "-af", ",".join(filters),
                                   "-ac", str(old.channels), "-f", "f32le", "-"])
    samples = np.frombuffer(raw, dtype="<f4").reshape(-1, old.channels)
    if len(samples) != count or not np.any(samples):
        raise ValueError("Không tạo được âm thanh cho câu này.")
    temp = work/"patched.wav"
    shutil.copyfile(source, temp)
    with sf.SoundFile(temp, "r+") as audio:
        audio.seek(left)
        audio.write(samples)
    target = output_path(job, "03-giong-dich.wav")
    shutil.copyfile(temp, target)
    return {"path":str(target), "message":f"Đã lồng lại câu bằng giọng {name}"}


def speech_cache_path(wav, model, language, model_dir):
    # Fingerprint the actual timeline audio, including trims, order and repeats.
    digest = hashlib.sha256()
    with open(wav,"rb") as source:
        for chunk in iter(lambda: source.read(1024*1024),b""):
            digest.update(chunk)
    files = [module_file("vad_processor"), module_file("native_accel"), ROOT/"bin/silero_vad.onnx",
             module_file("sensevoice_processor" if model=="sensevoice" else "whisper_processor")]
    if model_dir.is_dir():
        files.extend(sorted(f for f in model_dir.iterdir() if f.is_file()))
    stamps = []
    for file in files:
        if file.is_file():
            stat = file.stat()
            stamps.append((str(file),stat.st_size,stat.st_mtime_ns))
    settings = [(k,os.getenv(k)) for k in ("CAPCAP_DEVICE","CAPCAP_VAD_THRESHOLD",
                "CAPCAP_WHISPER_DEVICE","CAPCAP_WHISPER_GPU_BATCHED","CAPCAP_WHISPER_GPU_BATCH_SIZE")]
    if model != "sensevoice":
        from asr_options import ASR_FILTER_VERSION, normalize_asr_options
        settings.extend([ASR_FILTER_VERSION,normalize_asr_options()])
    digest.update(json.dumps([1,model,language,stamps,settings]).encode())
    return ROOT/"temp"/"studio_stt"/(digest.hexdigest()+".json")


def transcribe_cached(wav, opts, *, model_gate=None):
    model = opts.get("asr","sensevoice")
    language = opts["source"]
    if model in ("base","small","medium","large-v3-turbo"):
        from whisper_processor import transcribe_audio, _resolve_model_name
        model_dir = Path(_resolve_model_name(model))
        argument = model
    else:
        from sensevoice_processor import transcribe_audio
        model_dir = ROOT/"models/sensevoice"
        argument = str(model_dir)
    cache = speech_cache_path(wav,model,language,model_dir)
    if not opts.get("rescan"):
        try:
            cues = json.loads(cache.read_text(encoding="utf8"))
            if isinstance(cues,list) and cues and all(
                isinstance(c,dict) and isinstance(c.get("text"),str) and
                isinstance(c.get("start"),(int,float)) and isinstance(c.get("end"),(int,float))
                and 0 <= c["start"] < c["end"] for c in cues):
                progress("Dùng lại kết quả STT ·",model,len(cues),"câu")
                return cues
        except (OSError,ValueError):
            pass
    started = time.perf_counter()
    progress("STT · Bắt đầu nhận dạng", model, "·", language)
    if model == "sensevoice":
        progress("Silero VAD và SenseVoice chạy trên CPU · Đang tìm đoạn có lời thoại")
    try:
        extra = {}
        if model_gate is not None:
            if model == "sensevoice":
                import soundfile as sf
                from vad_processor import get_speech_segments, WaveSlices
                with sf.SoundFile(wav) as source:
                    if source.samplerate == 16000 and source.channels == 1:
                        extra["speech_regions"] = get_speech_segments(
                            WaveSlices(source), on_scan=lambda pct, _: progress("VAD ·", pct, "%")
                        )
            model_gate.result()
        cues = transcribe_audio(wav,argument,language=language,on_progress=progress,**extra)
    finally:
        if model in ("base","small","medium","large-v3-turbo"):
            from whisper_processor import unload_whisper_models
            unload_whisper_models()
        else:
            from sensevoice_processor import unload_model
            unload_model()
    if not cues:
        raise ValueError("Không tìm thấy câu nào.")
    progress(f"STT · {len(cues)} câu trong {time.perf_counter()-started:.1f} giây")
    pending = cache.with_suffix("." + uuid.uuid4().hex + ".tmp")
    try:
        cache.parent.mkdir(parents=True,exist_ok=True)
        with pending.open("w", encoding="utf8") as stream:
            json.dump(cues, stream, ensure_ascii=False)
        pending.replace(cache)
    except (OSError, TypeError, ValueError):
        from contextlib import suppress
        with suppress(OSError):
            pending.unlink()
        progress("Không ghi được bộ nhớ đệm STT")
    return cues


def spoken_text(workspace, text):
    entries = workspace.get("pronunciations", [])
    if not entries:
        return text
    from tts_processor import apply_pronunciation_dictionary
    return apply_pronunciation_dictionary(text, {"words": entries})


def series_voices(opts, samples):
    from services.speaker_identity import enroll_samples, suggest_by_voice, valid_sample
    title = opts["series"].strip().casefold()
    if not title:
        raise ValueError("Nhập tên bộ phim.")
    folder = ROOT / "StudioVoiceprints"
    path = folder / (hashlib.sha256(title.encode()).hexdigest() + ".json")
    data = json.loads(path.read_text(encoding="utf8")) if path.exists() else {"characters": {}}
    if opts.get("confirm"):
        mapping = opts["confirm"]
        if not mapping or not all(name.strip() and valid_sample(samples.get(key)) for key, name in mapping.items()):
            raise ValueError("Chọn mẫu và nhập tên nhân vật.")
        for name in mapping.values():
            data["characters"].setdefault(name, {})
        data = enroll_samples(data, mapping, samples)
        folder.mkdir(parents=True, exist_ok=True)
        pending = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
        pending.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        pending.replace(path)
        return {"confirmed": mapping, "message": "Đã lưu mẫu giọng cho bộ phim."}
    if not samples:
        raise ValueError("Cần ít nhất 2 giây thoại riêng cho mỗi người. Hãy phân vai trước.")
    return {"samples": samples, "matches": suggest_by_voice(samples, data),
            "message": "Kiểm tra tên và chọn những mẫu muốn lưu."}


def recognize_speech(job, work, cues=None):
    monitor = job.get("_monitor")
    if monitor:
        monitor.stage("STT" if job["task"] != "identity" else "Giọng", True)
    try:
        return _recognize_speech(job, work, cues)
    finally:
        if monitor:
            monitor.stage("STT" if job["task"] != "identity" else "Giọng", False)


def extract_speech_audio(job, work):
    video = job["video"]
    wav = str(work/"audio.wav")
    if job.get("clips"):
        progress("Tách âm thanh theo dòng thời gian")
        render(dict(job, task="audio"), work, wav, clean=True, speech=True)
    else:
        subprocess.run([FFMPEG,"-v","error","-i",video,"-ar","16000","-ac","1",wav],check=True)
    import wave
    with wave.open(wav) as audio:
        while block := audio.readframes(16000):
            if block.strip(b"\0"):
                break
        else:
            raise ValueError("Âm thanh hoàn toàn im lặng.")
    return wav


def _recognize_speech(job, work, cues=None):
    task, opts = job["task"], job["options"]
    wav = extract_speech_audio(job, work)
    if task == "identity":
        from services.speaker_identity import SpeakerIdentityService
        progress("Nhận diện giọng ·", len(cues), "câu thoại")
        def report(stage, done, total):
            label = {"download":"Tải mô hình", "extract":"Trích mẫu giọng", "cache":"Đọc mẫu đã lưu"}.get(stage, stage)
            progress(f"{label} · {done}/{total}")
        samples = SpeakerIdentityService().extract(wav, cues, work, progress=report)
        progress("Đối chiếu", len(samples), "mẫu giọng với bộ phim")
        return series_voices(opts, samples)
    if task != "speakers":
        cues = transcribe_cached(wav, opts, model_gate=job.get("_model_gate"))
    if task=="speakers" or (task=="stt" and opts.get("diarize")):
        from services.speaker_diarization_service import SpeakerDiarizationService
        turns = SpeakerDiarizationService().diarize(wav,progress_callback=progress)
        if not turns:
            raise ValueError("Không tìm thấy người nói.")
        assign_speakers(cues,turns)
    return cues


FREE_EXPORT_MS = 10 * 60 * 1000


def export_duration_ms(job):
    # Use the same edit list as render(), including repeated source ranges.
    clips = job.get("clips")
    if clips:
        total = 0
        for clip in clips:
            start, end = int(clip["start"]), int(clip["end"])
            if not 0 <= start < end:
                raise ValueError("Đoạn video không hợp lệ.")
            total += end - start
        return total
    if not job.get("video"):
        return None
    raw = subprocess.check_output([FFPROBE, "-v", "error", "-show_entries",
                                   "format=duration", "-of", "json", job["video"]])
    duration = json.loads(raw).get("format", {}).get("duration")
    return float(duration) * 1000 if duration and duration != "N/A" else None


def run_task(job, work):
    import shutil
    task,opts = job["task"],job["options"]
    if task == "license_install":
        from services.studio_update import install
        try:
            return install(opts, progress)
        except (ValueError, OSError) as exc:
            return {"error":str(exc) if isinstance(exc,ValueError) else "Không tải hoặc ghi được bản cập nhật."}
        except Exception:
            return {"error":"Gói cập nhật hoặc chữ ký không hợp lệ."}
    if task in ("license_activate","license_status","license_update"):
        from services.studio_license import handle
        return handle(task,opts)
    duration = export_duration_ms(job) if task == "export" else None
    free_export = duration is not None and 0 < duration <= FREE_EXPORT_MS
    if task in ("export","draft","mux","join","split") and not free_export:
        from services.studio_license import handle
        grant = handle("license_status",{})
        if not grant.get("active"):
            message = grant.get("error") or grant["message"]
            if task == "export" and not grant.get("error"):
                message = ("Video dài hơn 10 phút. Nâng cấp PRO hoặc cắt còn tối đa 10 phút."
                           if duration and duration > FREE_EXPORT_MS else "Không xác định được thời lượng video.")
            return {"licenseRequired": True, "error": message}
    if task == "check_api":
        from services.studio_runtime import activate
        activate(ROOT,{"translate"},progress)
        return check_api(opts)
    if task == "setup_resources":
        if (ROOT/"runtime-lock.json").is_file():
            if os.name=="nt":
                from services.studio_runtime import ensure_ffmpeg
                def report(pct, message):
                    print("STUDIO_RESOURCE "+json.dumps(dict(index=1,total=1,name="FFmpeg",percent=pct,message=message)),flush=True)
                ensure_ffmpeg(BIN,report)
            return {"downloaded":[],"failed":[]}
        return download_resources({}, startup=True)
    if task in ("resources","download_resource"):
        from services.studio_runtime import activate
        request_gpu = opts.get("device") == "cuda"
        needed = {"downloads"} if task=="download_resource" else set()
        if request_gpu:
            needed.update(("gpu","whisper"))
        activate(ROOT, needed, progress, request_gpu or (not opts.get("device") and device_settings()[1]=="cuda"))
    if task == "resources":
        return resource_list(opts.get("device"))
    if task == "download_resource":
        return download_resources(opts)
    _, device = device_settings()
    if (ROOT/"runtime-lock.json").is_file():
        from services.studio_runtime import prepare
        if device != "cuda":
            device = "cpu"
        prepare(job, ROOT, device=="cuda", progress)
    if device != "cpu" and task in ("stt", "speakers", "hybrid", "voice", "clone", "ocr", "export", "preview"):
        from services.resource_download_service import ResourceDownloadService
        device = "cpu" if gpu_unavailable_reason(ResourceDownloadService(str(ROOT))) else "cuda"
    if device in ("cpu", "cuda"):
        os.environ["CAPCAP_DEVICE"] = device
    directory = ROOT/"output"/"Studio"
    directory.mkdir(parents=True,exist_ok=True)
    if task in ("voice","revoice") and job.get("workspace",{}).get("lockedTracks",{}).get("3"):
        raise ValueError("Mở khóa A1 trước khi thay đổi giọng đọc.")
    if task == "revoice":
        return revoice_caption(job, work)
    stem = directory/(Path(job["video"]).stem[:70]+"-"+uuid.uuid4().hex[:10])
    video = job["video"]
    rows = subtitle_rows(job)
    cues = [dict(start=r["begin"]/1000,end=r["finish"]/1000,text=r["caption"],speaker=r.get("speaker","")) for r in rows]
    if task == "identity":
        if opts.get("confirm"):
            return series_voices(opts, opts["samples"])
        if not any(c["speaker"] for c in cues):
            raise ValueError("Hãy phân vai thoại và áp dụng trước khi nhận diện.")
        return recognize_speech(job, work, cues)
    provider = opts.get("provider","")
    if provider in API_PRESETS:
        if not opts.get("key","").strip() or not opts.get("model","").strip():
            raise ValueError("Chọn model và nhập API key.")
        opts["base"] = API_PRESETS[provider]
        provider = "google_ai_studio" if provider=="google_ai_studio" else "openai"
    if provider in ("openai","google_ai_studio","ollama","browser_ai"):
        os.environ["OPENAI_PROVIDER"] = provider
        prefix = "GOOGLE_AI_STUDIO" if provider=="google_ai_studio" else "OPENAI"
        key = opts.get("key","").strip()
        model = opts.get("model","").strip()
        base = opts.get("base","").strip()
        if provider == "ollama":
            key = key or "ollama"
            base = base or "http://localhost:11434/v1"
        elif provider == "openai":
            base = base or "https://api.openai.com/v1/"
        for suffix,value in (("API_KEY",key),("MODEL",model),("BASE_URL",base)):
            if value:
                os.environ[prefix+"_"+suffix] = value
            else:
                os.environ.pop(prefix+"_"+suffix,None)
    if task=="clone":
        if opts.get("engine")=="vieneu":
            from vieneu_tts import save_cloned_voice
        else:
            from engines.omnivoice_tts import save_cloned_voice
        save_cloned_voice(name=opts["voiceLabel"],audio_path=job["input"],ref_text=opts["transcript"])
        return {"message":"Đã thêm giọng vào thư viện."}
    if task == "region" and job.get("clips"):
        progress("Chuẩn bị video theo dòng thời gian")
        video = str(work/"cut.mp4")
        render(job,work,video,True)
    if task in ("split","join","mux","draft"):
        return media_tools(job,work,stem)
    if task=="hybrid":
        from services.hybrid_transcript import compare_ocr_and_stt,merge_hybrid_clusters
        screen = []
        # Keep the OCR engine on this thread. Only merge once both inputs are complete.
        sensevoice_cuda = device == "cuda" and opts.get("asr","sensevoice") == "sensevoice"
        parallel = job.get("parallel", True) or (sensevoice_cuda and job.get("_hybrid_cuda", False))
        if not parallel or (device == "cuda" and not sensevoice_cuda):
            if (job.get("pipelineDir") and device == "cpu"
                    and int(os.getenv("STUDIO_THREADS", "1")) >= 2
                    and os.getenv("STUDIO_PERFORMANCE_MODE") != "1"):
                progress("Tách âm thanh song song với OCR · chạy STT sau khi giải phóng OCR")
                from concurrent.futures import Future
                gate = Future()
                with ThreadPoolExecutor(max_workers=1, thread_name_prefix="StudioAudio") as pool:
                    audio = pool.submit(recognize_speech, dict(job, _model_gate=gate), work)
                    try:
                        raw, frames = read_ocr(job, audio)
                    except BaseException:
                        gate.cancel()
                        raise
                    gate.set_result(None)
                    stt = audio.result()
            else:
                progress("Dùng lần lượt STT và OCR để giới hạn bộ nhớ")
                stt = recognize_speech(job, work)
                raw, frames = read_ocr(job)
        else:
            progress("Chạy song song OCR và STT", "· SenseVoice CPU · Ưu tiên CUDA cho OCR" if sensevoice_cuda else "")
            with ThreadPoolExecutor(max_workers=1, thread_name_prefix="StudioSTT") as pool:
                pending = pool.submit(recognize_speech,job,work)
                raw, frames = read_ocr(job,pending)
                stt = pending.result()
        ocr = filter_scan(job,raw,frames,stt,screen)
        report = compare_ocr_and_stt(ocr,stt,audio_path=str(work/"audio.wav"))
        merged = merge_hybrid_clusters(report["clusters"])
        screen.extend(merged["screen_text_segments"])
        return {"cues":merged["segments"],"counts":report["counts"],"screen":screen}
    if task=="region":
        from services.subtitle_region import detect_region
        region = detect_region(video)
        if not region:
            raise ValueError("Không xác định được vùng chữ.")
        return {"region":list(region)}
    if task in ("export","preview","mixdown","audio","frame"):
        progress("Đang kết xuất")
        prepare_fonts(work)
        suffix = {"frame":".png","audio":".wav","mixdown":".wav"}.get(task,".mp4")
        target = output_path(job, "04-video.mp4") if task == "export" else Path(str(stem)+suffix)
        result = work/("export"+suffix)
        began = time.monotonic()
        render(job,work,result,clean=task=="audio")
        if not result.is_file():
            raise ValueError("Không có khung hình tại mốc đã chọn.")
        if task == "export":
            progress("Đang lưu video…")
        rendered = time.monotonic()
        shutil.move(result,target)
        if task == "export":
            saved = time.monotonic()
            total = max(.001, saved - began)
            speed = ""
            try:
                frames = subprocess.check_output([FFPROBE,"-v","error","-select_streams","V:0",
                    "-show_entries","stream=nb_frames","-of","csv=p=0",str(target)], timeout=5)
                speed = f" · {int(frames)/total:.1f} FPS"
            except (OSError, ValueError, subprocess.SubprocessError):
                pass  # Optional stats must not fail a completed export.
            progress(f"Xuất video · 100% · xử lý {rendered-began:.2f}s · lưu {saved-rendered:.2f}s · tổng {total:.2f}s{speed}")
        response = {"path":str(target)}
        if task == "preview":
            elapsed = max(.001,time.monotonic()-began)
            info = json.loads(subprocess.check_output([FFPROBE,"-v","error","-select_streams","v:0",
                "-show_entries","stream=nb_frames,duration","-of","json",str(target)]))["streams"][0]
            length = float(info.get("duration") or 0)
            if length:
                estimated = elapsed * (opts.get("duration",0)/1000) / length
                response["message"] = f"Xem thử {length:.2f}s · {int(info.get('nb_frames',0))/elapsed:.1f} FPS · Ước tính xuất {estimated:.0f} giây"
                progress(response["message"])
        return response
    if task=="ocr":
        if job.get("pipelineDir") and opts.get("pipelineTranslate") and not opts.get("ai"):
            from services.studio_pipeline import Pipeline
            with Pipeline(job, ROOT, progress, spoken_text) as pipeline:
                cues = scan_subtitles(dict(job, _pipeline=pipeline))
        else:
            cues = scan_subtitles(job)
    elif task in ("stt","speakers"):
        cues = recognize_speech(job, work, cues)
    elif task=="import":
        from translation.srt_utils import parse_srt
        cues = parse_srt(Path(job["input"]).read_text(encoding="utf-8-sig"))
    elif not cues:
        raise ValueError("Chưa có phụ đề đang hiển thị.")
    elif task in ("review","context","summary","hooks","recap","shorten"):
        return analyze(task,cues,job,work)
    elif task in ("srt","original"):
        if task=="original":
            for cue,row in zip(cues,rows):
                cue["text"] = row.get("original") or cue["text"]
        from translation.srt_utils import to_srt
        target = output_path(job, "01-goc.srt" if task=="original" else "02-dich.srt")
        target.write_text(to_srt(cues,0),encoding="utf-8-sig")
        return {"path":str(target)}
    elif task=="translate":
        os.environ["CAPCAP_TRANSLATION_PRESET_ID"] = opts.get("translationPreset") or "general_default"
        from translation.orchestrator import TranslationOrchestrator
        for row, cue in zip(rows, cues):
            if row.get("listener") and row.get("listener") != cue["speaker"]:
                cue.update(listener=row["listener"], relationship=row.get("relationship", ""))
            key = row.get("memoryKey", "")
            if row.get("sourceType") == "translation" and key.startswith(opts["source"] + " → ") and ":" in key:
                cue["text"] = key.split(":",1)[1]
        originals = [cue["text"] for cue in cues]
        if job.get("pipelineDir") and opts.get("pipelineVoice"):
            from services.studio_pipeline import Pipeline
            with Pipeline(job, ROOT, progress, spoken_text) as pipeline:
                translated = translate_cues(dict(job, _pipeline=pipeline), cues, TranslationOrchestrator())
        else:
            translated = translate_cues(job,cues,TranslationOrchestrator())
        for source, result in zip(originals, translated["cues"], strict=True):
            result["sourceCaption"] = source
        return dict(translated, translationRun=uuid.uuid4().hex, sourceTrack=track_id(rows[0]), language=opts["target"],
                    sourceLanguage=opts["source"], translationPreset=opts.get("translationPreset") or "general_default")
    elif task=="voice":
        from services.workflow_runtime import WorkflowRuntime
        name = opts["name"]
        catalog = voice_catalog()
        if name not in catalog:
            raise ValueError("Không tìm thấy giọng đã chọn.")
        for cue in cues:
            cue["text"] = spoken_text(job.get("workspace", {}), cue["text"])
            assigned = job.get("workspace",{}).get("profiles",{}).get(cue["speaker"],{}).get("voice")
            if assigned and assigned in catalog:
                cue["voice_name"] = assigned
        progress("Tạo giọng ·", len(cues), "câu ·", len(job.get("workspace", {}).get("pronunciations", [])), "mục từ điển")
        result = WorkflowRuntime(str(ROOT)).run_voice(segments=cues,output_dir=str(work),
            project_temp_dir=str(Path(job.get("pipelineDir", work))/"tts"), voice_name=name,voice_speed=float(opts["speed"]),target_language=opts.get("target","vi"),
            timing_sync_mode=opts.get("sync","off"),on_progress=progress)
        target = output_path(job, "03-giong-dich.wav")
        shutil.copyfile(result["voice_track"],target)
        return {"path":str(target), "voiceSettings":dict(name=name, subtitleTrack=track_id(rows[0]), speed=opts["speed"], target=opts.get("target","vi"))}
    else:
        raise ValueError("Tác vụ không hợp lệ")
    if not cues:
        raise ValueError("Không tìm thấy câu nào.")
    return {"cues":cues}


def main():
    request = {}
    if sys.argv[1]=="--check-update":
        from services.studio_license import handle
        print(json.dumps(handle("license_update", {"version":sys.stdin.read().strip()})))
        return
    if sys.argv[1]=="--api-key":
        try:
            opts = json.load(sys.stdin)
            saved = api_credential(opts, opts["action"])
            print(json.dumps({"saved": saved}))
        except Exception:
            print(json.dumps({"error": True}))
        return
    if sys.argv[1]=="--voices":
        from services.studio_enhance import devices
        from services.studio_runtime import activate
        activate(ROOT,set(),progress,device_settings()[1]=="cuda")
        print(json.dumps(dict(voices=voice_catalog(), devices=devices(FFMPEG))))
        sys.exit(0)
    target = Path(sys.argv[1])
    try:
        request = json.load(sys.stdin)
        options = request.get("options", {})
        if options.get("useSavedKey") and not options.get("key"):
            try:
                api_credential(options, "use")
            except Exception:
                raise ValueError("Không đọc được API key đã lưu. Hãy mở khóa kho bảo mật hoặc nhập lại.") from None
        global _active_key
        _active_key = options.get("key", "").strip()
        monitor = None
        if request.get("task") in ("ocr","stt","hybrid","identity","speakers","voice","export","preview","mux","split","join","revoice","clone","mixdown","audio","draft"):
            from services.studio_memory import Monitor, MODES
            monitor = Monitor(ROOT, request.get("performance", {}))
            policy = monitor.start()
            request["parallel"] = policy["parallel"]
            request["_hybrid_cuda"] = policy.get("hybrid_cuda", False)
            request["_monitor"] = monitor
            progress(MODES[policy["mode"]], "· Tối đa", policy["threads"], "luồng CPU · Lô STT", policy["batch"])
        try:
            result = run(request,target.parent)
        finally:
            if monitor:
                cache = monitor.finish()
                if monitor.vram_peak:
                    progress("Đỉnh VRAM toàn GPU (lấy mẫu)",monitor.vram_peak,"MiB")
                for stage, peak in monitor.stages.items():
                    progress("RAM toàn tác vụ khi chạy", stage, "· Đỉnh lấy mẫu", peak, "MiB")
                progress("Đỉnh RAM tác vụ", monitor.peak or "—", "MiB · Cache OCR/STT", cache, "MiB")
    except Exception as exc:
        detail = str(exc)
        secret = request.get("options",{}).get("key","").strip()
        if secret:
            detail = detail.replace(secret,"***")
        result = {"error":detail[:500] or type(exc).__name__}
    with target.open("w", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False)


if __name__ == "__main__":
    main()
