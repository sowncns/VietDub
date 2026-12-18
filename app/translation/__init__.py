from .context_analyzer import clean_dialogue_context
from .models import TranslationResult
from .prompt_loader import (
    extract_preset_rules,
    get_preset_by_id,
    load_prompt_options,
    load_translation_presets,
    render_preset_prompt,
    render_prompt,
)

def __getattr__(name):
    # OCR and STT export SRT without installing translation-only providers.
    if name == "TranslationOrchestrator":
        from .orchestrator import TranslationOrchestrator
        return TranslationOrchestrator
    raise AttributeError(name)


__all__ = [
    "TranslationOrchestrator",
    "TranslationResult",
    "clean_dialogue_context",
    "load_prompt_options",
    "load_translation_presets",
    "get_preset_by_id",
    "render_preset_prompt",
    "render_prompt",
    "extract_preset_rules",
]

