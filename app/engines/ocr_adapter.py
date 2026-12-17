from services import ocr_core
from services.gpu_stage_scheduler import GPUStageScheduler


class OcrAdapter:
    def transcribe(self, video_path: str, model_path: str = "", *, language: str = "auto", task: str = "transcribe", region: str = "bottom", **kwargs):
        if ocr_core.available() and kwargs.get("ocr_engine") is None:
            try:
                return ocr_core.client.run(video_path, region=region, language=language, **kwargs)
            except InterruptedError:
                raise
            except OSError as exc:
                print(f"[OCR] Core unavailable, running locally: {exc}")
        from ocr_processor import transcribe_video_ocr
        with GPUStageScheduler.stage("ocr"):
            return transcribe_video_ocr(video_path, region=region, language=language, **kwargs)

    def load_model(self, model_path: str = ""):
        from ocr_processor import _load_ocr_engine
        return _load_ocr_engine()

    def transcribe_with_model(self, model, video_path: str, *, language: str = "auto", task: str = "transcribe", region: str = "bottom", **kwargs):
        from ocr_processor import transcribe_video_ocr
        with GPUStageScheduler.stage("ocr"):
            return transcribe_video_ocr(video_path, region=region, ocr_engine=model, language=language, **kwargs)
