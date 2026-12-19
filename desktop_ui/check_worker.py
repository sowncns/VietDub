"""Local integration checks. No credentials, remote services or user projects."""
import json
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

import worker


def check():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        video = root / "sample.mp4"
        audio = root / "track.wav"
        subprocess.run([worker.FFMPEG,"-v","error","-f","lavfi","-i",
                        "testsrc2=size=360x640:rate=24","-f","lavfi","-i","sine=frequency=250",
                        "-t","7",str(video),"-t","7",str(audio)],check=True)
        opts = dict(source="auto",target="vi",duration=6100,position=400,music=str(audio),
                    fps=30,mirror=True,originalVolume=0.2,musicVolume=0.4)
        layers = [dict(kind=k,begin=0,finish=2500,caption="Xin chào",original="Hello",
                  px=.1,py=.5,pw=.7,ph=.15,shown=True,strength=75,tint="#ffffff",
                  size=4,follow=True,pixelate=True,backdrop=True) for k in (0,1,2,4)]
        job = dict(video=str(video),clips=[dict(start=300,end=6400)],options=opts,layers=layers)
        with patch.object(worker,"ROOT",root), patch("services.studio_license.handle",return_value={"active":True}):
            from unittest.mock import Mock
            import sys
            import wave
            translate = Mock()
            result = translate.translate_segments.return_value
            result.success, result.stage, result.segments = True, "ai_direct", [{"text":"Chào bạn"}]
            request = dict(options=dict(ai=True,learnTranslation=True,source="en",target="vi",pairs=[["Hello","Xin chào"]]))
            cues = [dict(text="Hello",start=0,end=1),dict(text="Hello friend",start=1,end=2)]
            translated = worker.translate_cues(request,cues,translate)
            assert translated["learned"] == [dict(key="en → vi:Hello friend",text="Chào bạn")]
            assert [r["text"] for r in translated["cues"]] == ["Xin chào","Chào bạn"]
            args = translate.translate_segments.call_args.kwargs
            assert args["segments"] == cues[1:] and "Xin chào" not in args["context_guidance"]
            request["options"]["shareExamples"] = True
            result.stage = "translation"
            assert not worker.translate_cues(request,cues,translate)["learned"]
            assert "Xin chào" in translate.translate_segments.call_args.kwargs["context_guidance"]
            translate.reset_mock()
            worker.translate_cues(request,cues[:1],translate)
            translate.translate_segments.assert_not_called()
            print("Translation reuse, example sharing and fallback exclusion OK")
            import os
            from translation.orchestrator import TranslationOrchestrator
            for provider, model in [("openai_api","gpt-5-mini"),("google_ai_studio","gemini-3.1-flash-lite"),
                                    ("claude","claude-haiku-5-5"),("deepseek","deepseek-flash")]:
                with patch.dict(os.environ), patch.object(TranslationOrchestrator,"translate_segments",return_value=result) as call:
                    options = dict(opts,provider=provider,key="dummy",ai=True,model=model,base="https://invalid.invalid/")
                    worker.run(dict(job, task="translate",options=options),root)
                    assert call.call_args.kwargs["require_ai"]
                    _, client = TranslationOrchestrator()._resolve_ai_provider()
                    assert client.api_key=="dummy" and client.base_url==worker.API_PRESETS[provider]
                    params = client._build_completion_kwargs("test","test",1024,30)
                    assert params["model"] == model
                    assert ("max_completion_tokens" in params) == (provider=="openai_api")
            print("All four API presets and request parameters OK")
            from translation.prompt_builder import build_translation_messages
            with patch.dict(os.environ), patch.object(TranslationOrchestrator,"translate_segments",return_value=result) as call:
                options = dict(opts,ai=True,style="Giữ tên nhân vật",translationPreset="zh_wuxia_xianxia",runId="test123")
                out = worker.run(dict(job,task="translate",options=options),root)
                path = Path(out["path"])
                assert path.name == "sample-test123-02-dich.srt"
                text = path.read_text(encoding="utf-8-sig")
                assert "Chào bạn" in text and "00:00:00,000 --> 00:00:02,500" in text
                prompt,_ = build_translation_messages(source_texts=["测试"],translated_texts=None,
                    src_lang="zh",target_lang="vi",style_instruction=call.call_args.kwargs["style_instruction"])
                assert "Wuxia" in prompt and "Giữ tên nhân vật" in prompt
            with patch.object(worker,"scan_subtitles",return_value=[dict(start=0,end=1.5,text="Hel1o")]):
                options = dict(opts,pairs=[["Hel1o","Hello"]],runId="test123")
                output = worker.run(dict(job,task="ocr",options=options),root)
                original = Path(output["path"])
                assert original.name == "sample-test123-01-goc.srt" and "Hello" in original.read_text(encoding="utf-8-sig")
                assert output["cues"][0]["memoryKey"] == "OCR auto:Hel1o"
            print("Preset, custom instructions and both SRT files OK")
            options = dict(provider="deepseek",model="deepseek-flash",key="dummy")
            with patch("openai.OpenAI") as sdk:
                send = sdk.return_value.__enter__.return_value.chat.completions.create
                reply = Mock()
                send.return_value.choices = [reply]
                reply.message.content = "  "
                assert "trống" in worker.check_api(options)["error"]
                assert send.call_args.kwargs["extra_body"]["thinking"]["type"] == "disabled"
                reply.message.content = "OK"
                assert "message" in worker.run({"task":"check_api","options":options},root)
                assert send.call_args.kwargs["messages"] == [dict(role="user",content="Reply with OK.")]
                assert sdk.call_args.kwargs["base_url"] == worker.API_PRESETS[provider]
                for code in (401,402,403,404,429,500):
                    exc = RuntimeError("dummy")
                    exc.status_code = code
                    send.side_effect = exc
                    response = worker.check_api(options)
                    assert "dummy" not in response["error"]
            print("Model probe and safe error handling OK")
            detector = Mock(side_effect=lambda path, **kw: [
                dict(start=kw["start_seconds"], end=kw["end_seconds"], text=str(kw["start_seconds"]))])
            scan = dict(job, task="ocr", options=dict(opts,region="bottom"),
                        clips=[dict(start=4000,end=6000),dict(start=0,end=1000),dict(start=1000,end=2000)])
            with patch.dict(sys.modules, {"ocr_processor":Mock(transcribe_video_ocr=detector)}):
                cues = worker.scan_subtitles(scan)
                assert [(c["start"],c["end"],c["text"]) for c in cues] == [(0,2,"4.0"),(2,4,"0.0")]
                assert worker.scan_subtitles(scan) == cues and detector.call_count == 2
                scan["options"]["ocrQuality"] = "standard"
                worker.scan_subtitles(scan)
                assert detector.call_count == 4
            speech = root/"speech.wav"
            worker.render(dict(scan,task="audio"), root, str(speech), clean=True, speech=True)
            with wave.open(str(speech)) as wav:
                assert wav.getframerate()==16000 and wav.getnchannels()==1 and wav.getnframes()==64000
            print("OCR cache, reordered timestamps and speech extraction OK")
            cover = dict(job,task="export",options={},layers=[
                dict(layers[0],begin=1000,finish=2000),
                dict(layers[0],begin=2300,finish=3000),
                dict(layers[0],begin=3300,finish=4000,shown=False),
                dict(layers[2],coverSubtitles=True,begin=4500,finish=5000,
                     px=0.1,py=0.1,pw=0.8,ph=0.8,tint="#000000",strength=100)])
            assert worker.cover_windows(cover) == [(0.95,3.05)]
            covered = root/"cover.mp4"
            worker.render(cover,root,covered,omit_text=True)
            def brightness(seconds):
                pixels = subprocess.check_output([worker.FFMPEG,"-v","error","-ss",str(seconds),
                    "-i",str(covered),"-frames:v","1","-vf","crop=100:100,format=gray","-f","rawvideo","-"])
                return sum(pixels)/len(pixels)
            assert brightness(.5)>20 and brightness(1.5)<5 and brightness(2.15)<5 and brightness(4.7)>20
            print("Subtitle cover timing and rendered frames OK")
            with patch.object(worker, "voice_catalog", return_value={"test":"Local"}), patch("services.workflow_runtime.WorkflowRuntime") as runtime:
                runtime.return_value.run_voice.return_value = {"voice_track": str(audio)}
                response = worker.run(dict(job,task="voice",options=dict(opts,name="test",speed=1,runId="test123")),root)
                voice_file = Path(response["path"])
                assert voice_file.name == "sample-test123-03-giong-dich.wav"
                assert voice_file.read_bytes() == audio.read_bytes()
                assert runtime.return_value.run_voice.call_args.kwargs["segments"][0]["text"]=="Xin chào"
                assert not (voice_file.parent/"sample-test123-04-video.mp4").exists()
            print("Standalone voice WAV without video or music OK")
            for task in ("preview","frame","audio","mixdown","original","srt","export","review","draft","split","join","mux"):
                work = root/task
                work.mkdir()
                request = dict(job,task=task,input=str(audio if task=="mux" else video))
                if task=="export":
                    request["options"]=dict(opts,runId="test123",voice=str(voice_file))
                if task=="preview":
                    request["options"]=dict(opts,aspect="1:1",fit="blur")
                if task=="split":
                    request["clips"] = [dict(start=0,end=1000),dict(start=1000,end=3500)]
                data = worker.run(request,work)
                if task=="review":
                    assert data["report"]
                else:
                    target = Path(data["path"])
                    assert target.stat().st_size > 0
                    if task=="export":
                        assert target.name=="sample-test123-04-video.mp4" and original.is_file() and path.is_file()
                    if task=="draft":
                        assert "Xin chào" in target.read_text(encoding="utf8")
                    if task=="split":
                        assert (target.parent/"002.mp4").exists()
                    if task=="original":
                        assert "Hello" in target.read_text(encoding="utf-8-sig")
                    if task in ("preview","export"):
                        meta = json.loads(subprocess.check_output([worker.FFPROBE,
                            "-v","error","-show_streams","-show_format","-of","json",str(target)]))
                        assert len(meta["streams"])==2
                        if task=="preview":
                            assert meta["streams"][0]["width"]==640
                        assert abs(float(meta["format"]["duration"])-(5 if task=="preview" else 6.1))<0.15
                print(task,"OK")


if __name__=="__main__":
    check()
