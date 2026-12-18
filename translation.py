import logging
from deep_translator import GoogleTranslator
from app.config import settings

log = logging.getLogger(__name__)

def translate_text(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    try:
        return GoogleTranslator(source=settings.source_language, target=settings.target_language).translate(text)
    except Exception:
        log.exception("Translation provider failed")
        raise RuntimeError("تعذر الاتصال بخدمة الترجمة. تحقق من اتصال الخادم بالإنترنت.")
