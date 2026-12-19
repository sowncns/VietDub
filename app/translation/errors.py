class TranslationError(Exception):
    pass


class TranslationConfigError(TranslationError):
    pass


class TranslationProviderError(TranslationError):
    pass


class BrowserBridgeConnectionError(TranslationProviderError):
    pass


class BrowserExtensionDisconnectedError(TranslationProviderError):
    pass


class TranslationValidationError(TranslationError):
    pass


def translation_failure_reason(error: Exception) -> str:
    message = ""
    while error is not None:
        if isinstance(error, BrowserBridgeConnectionError):
            return "Could not connect the translation worker to Browser Bridge."
        if isinstance(error, BrowserExtensionDisconnectedError):
            return "Browser Bridge is running, but the browser extension is not connected."
        if isinstance(error, TranslationConfigError):
            return "AI API key or model is not configured."
        if isinstance(error, TranslationValidationError):
            return "AI returned incomplete or invalid subtitles."
        status = getattr(error, "status_code", None)
        reasons = {
            400: "AI service rejected the request (HTTP 400). Check the API key, model name and provider settings.",
            401: "AI API authentication failed (HTTP 401).",
            402: "AI account has insufficient balance (HTTP 402).",
            403: "AI API access was denied (HTTP 403).",
            404: "AI model or API endpoint was not found (HTTP 404).",
            408: "AI service request timed out (HTTP 408).",
            413: "AI request is too large (HTTP 413).",
            429: "AI API request or quota limit reached (HTTP 429).",
            503: "AI service is temporarily overloaded or unavailable (HTTP 503).",
            504: "AI service did not respond in time (HTTP 504).",
        }
        if status in reasons:
            return reasons[status]
        if isinstance(status, int) and 500 <= status < 600:
            return "AI service returned a server error."
        message = f"{type(error).__name__} {error}".lower()
        error = error.__cause__
    if "timeout" in message or "timed out" in message:
        return "AI service did not respond within the time limit."
    if "connectionerror" in message or "connecterror" in message or "connection failed" in message:
        return "Could not connect to the AI service."
    if "empty response: token limit" in message:
        return "AI đã hết giới hạn token trước khi trả lời. Hãy dịch ít câu hơn mỗi lần."
    if "empty response" in message:
        return "AI trả về nội dung trống. Hãy thử dịch lại hoặc chọn model khác."
    return "AI translation failed for an unknown reason."
