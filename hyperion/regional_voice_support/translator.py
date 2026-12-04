"""
Automatic translation service using ONLY Google Cloud Translation Basic API (v2).

Endpoint:
https://translation.googleapis.com/language/translate/v2

Authentication:
Reads GOOGLE_CLOUD_TRANSLATE_API_KEY from backend .env and sends it via the
`x-goog-api-key` HTTP header. Never exposes the API key or sensitive complaint
content in logs, responses, or frontend code.

Supported languages -> English:
- Kannada (kn -> en)
- Telugu  (te -> en)
- Tamil   (ta -> en)
- Hindi   (hi -> en)
- English (direct pass-through)
"""

import html
import logging
import os
import re

import requests

logger = logging.getLogger("voiceseva.translator")

SUPPORTED_LANGUAGES = {
    "Kannada": {"iso": "kn", "speech_code": "kn-IN"},
    "Telugu": {"iso": "te", "speech_code": "te-IN"},
    "Tamil": {"iso": "ta", "speech_code": "ta-IN"},
    "Hindi": {"iso": "hi", "speech_code": "hi-IN"},
    "English": {"iso": "en", "speech_code": "en-IN"},
}

GOOGLE_TRANSLATE_V2_URL = "https://translation.googleapis.com/language/translate/v2"
MAX_CHUNK_CHARS = 4000


class TranslationServiceError(Exception):
    """Raised when Google Cloud Translation cannot complete a request."""

    def __init__(self, message, error_code="TRANSLATION_ERROR"):
        super().__init__(message)
        self.error_code = error_code


def _chunk_text(text, max_chars=MAX_CHUNK_CHARS):
    """
    Split long complaint descriptions on sentence, newline, or word boundaries
    in original order so chunks stay within API limits.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    sentences = re.split(r"(?<=[.!?।])\s+|\n+", cleaned)
    chunks = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > max_chars:
            for word in sentence.split():
                candidate = f"{current} {word}".strip() if current else word
                if len(candidate) <= max_chars:
                    current = candidate
                else:
                    if current:
                        chunks.append(current)
                    current = word[:max_chars]
            continue

        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) <= max_chars:
            current = candidate
        else:
            chunks.append(current)
            current = sentence

    if current:
        chunks.append(current)

    return chunks


def _parse_google_error(response):
    """Classify Google Cloud Translation HTTP errors without exposing credentials."""
    status_code = response.status_code
    raw_message = ""
    err_status = ""
    reasons = []
    try:
        err_body = response.json()
        err_obj = err_body.get("error") or {}
        raw_message = str(err_obj.get("message") or "")
        err_status = str(err_obj.get("status") or "")
        for detail in err_obj.get("details") or []:
            if isinstance(detail, dict) and detail.get("reason"):
                reasons.append(str(detail["reason"]))
        for item in err_obj.get("errors") or []:
            if isinstance(item, dict) and item.get("reason"):
                reasons.append(str(item["reason"]))
    except ValueError:
        raw_message = ""

    lower_msg = raw_message.lower()
    reasons_upper = " ".join(reasons).upper()

    if status_code == 400:
        if "api key" in lower_msg or "API_KEY_INVALID" in reasons_upper:
            return (
                "400_INVALID_KEY",
                "Invalid Google Cloud Translation API key. Check GOOGLE_CLOUD_TRANSLATE_API_KEY in .env.",
            )
        return (
            "400_INVALID_REQUEST",
            "Google Cloud Translation rejected the request (400 Invalid Request). Check language code and input text.",
        )
    if status_code == 401:
        return (
            "401_UNAUTHORIZED",
            "Google Cloud Translation authentication failed (401 Unauthorized). Check your API key.",
        )
    if status_code == 403:
        if "billing" in lower_msg or "BILLING_DISABLED" in reasons_upper:
            return (
                "403_BILLING_DISABLED",
                "Google Cloud billing is not enabled or active for this project (403 Billing Required).",
            )
        if (
            "API_KEY_HTTP_REFERRER_BLOCKED" in reasons_upper
            or "API_KEY_SERVICE_BLOCKED" in reasons_upper
            or "API_KEY_IP_ADDRESS_BLOCKED" in reasons_upper
            or "restriction" in lower_msg
            or "referer" in lower_msg
            or "referrer" in lower_msg
            or "blocked" in lower_msg
        ):
            return (
                "403_API_KEY_RESTRICTED",
                "Google Cloud API key restrictions blocked translate.googleapis.com (403 Key Restriction). Allow Cloud Translation API and remove HTTP referrer restrictions for server requests.",
            )
        if (
            "disabled" in lower_msg
            or "has not been used" in lower_msg
            or "not enabled" in lower_msg
            or "SERVICE_DISABLED" in reasons_upper
        ):
            return (
                "403_API_DISABLED",
                "Cloud Translation API is not enabled on this Google Cloud project (403 Service Disabled).",
            )
        if "quota" in lower_msg or "limit" in lower_msg or "rateLimitExceeded" in raw_message:
            return (
                "403_QUOTA_EXCEEDED",
                "Google Cloud Translation quota limit exceeded (403 Quota).",
            )
        if err_status == "PERMISSION_DENIED" or "ACCESS_DENIED" in reasons_upper or "permission denied" in lower_msg:
            return (
                "403_PERMISSION_DENIED",
                "Google Cloud returned 403 PERMISSION_DENIED for translate.googleapis.com. Check that Cloud Translation API is enabled, billing is linked, and API key restrictions allow server calls.",
            )
        return (
            "403_FORBIDDEN",
            "Access denied by Google Cloud Translation API (403). Verify API enablement, billing, and key restrictions.",
        )
    if status_code == 429:
        return (
            "429_QUOTA_EXCEEDED",
            "Google Cloud Translation quota or rate limit exceeded (429). Please retry later or check quota.",
        )
    if status_code in (500, 502, 503, 504):
        return (
            f"{status_code}_SERVICE_ERROR",
            f"Google Cloud Translation service is temporarily unavailable (HTTP {status_code}).",
        )

    return (
        f"{status_code}_ERROR",
        f"Google Cloud Translation request failed (HTTP {status_code}).",
    )


def _translate_via_google_v2(text, source_iso, api_key, timeout=10):
    """Translate text into English using Google Cloud Translation Basic API v2."""
    chunks = _chunk_text(text, max_chars=MAX_CHUNK_CHARS)
    if not chunks:
        raise TranslationServiceError("No complaint text to translate.")

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    logger.info(
        "Sending Google Cloud Translation v2 request (source=%s, chunks=%d)",
        source_iso,
        len(chunks),
    )

    translated_parts = []
    for idx, chunk in enumerate(chunks, start=1):
        payload = {
            "q": chunk,
            "source": source_iso,
            "target": "en",
            "format": "text",
        }
        try:
            response = requests.post(
                GOOGLE_TRANSLATE_V2_URL,
                headers=headers,
                json=payload,
                timeout=timeout,
            )
        except requests.Timeout as exc:
            logger.warning("Google Cloud Translation timeout on chunk %d/%d", idx, len(chunks))
            raise TranslationServiceError(
                "Google Cloud Translation API request timed out.",
                error_code="TIMEOUT",
            ) from exc
        except requests.ConnectionError as exc:
            logger.warning("Google Cloud Translation connection error on chunk %d/%d", idx, len(chunks))
            raise TranslationServiceError(
                "Network connection failed while reaching Google Cloud Translation API.",
                error_code="NETWORK_ERROR",
            ) from exc
        except requests.RequestException as exc:
            logger.warning("Google Cloud Translation request exception on chunk %d/%d", idx, len(chunks))
            raise TranslationServiceError(
                "Network error while calling Google Cloud Translation API.",
                error_code="NETWORK_ERROR",
            ) from exc

        if response.status_code != 200:
            err_code, reason = _parse_google_error(response)
            logger.warning(
                "Google Cloud Translation failed (http=%d, code=%s, source=%s): %s",
                response.status_code,
                err_code,
                source_iso,
                reason,
            )
            raise TranslationServiceError(reason, error_code=err_code)

        try:
            body = response.json()
        except ValueError as exc:
            logger.warning("Google Cloud Translation returned invalid JSON")
            raise TranslationServiceError(
                "Google Cloud Translation returned an invalid JSON response."
            ) from exc

        translations = (body.get("data") or {}).get("translations")
        if not isinstance(translations, list) or not translations:
            logger.warning("Google Cloud Translation returned empty translations list")
            raise TranslationServiceError(
                "Google Cloud Translation returned an empty translations list."
            )

        translated_chunk = html.unescape(
            str((translations[0] or {}).get("translatedText") or "")
        ).strip()
        if not translated_chunk:
            logger.warning("Google Cloud Translation returned blank translatedText")
            raise TranslationServiceError(
                "Google Cloud Translation returned empty translated text."
            )

        translated_parts.append(translated_chunk)

    combined = " ".join(translated_parts).strip()
    if len(translated_parts) != len(chunks) or not combined:
        raise TranslationServiceError(
            "One or more complaint chunks could not be translated."
        )

    logger.info(
        "Google Cloud Translation succeeded (source=%s, chunks=%d)",
        source_iso,
        len(chunks),
    )
    return combined


def get_provider_status():
    """Report backend Google Cloud Translation configuration status without exposing keys."""
    configured = bool((os.getenv("GOOGLE_CLOUD_TRANSLATE_API_KEY") or "").strip())
    return {
        "primary_provider": "Google Cloud Translation",
        "google_translate_configured": configured,
    }


def translate_to_english(text, source_language):
    """
    Translate complaint text into English using Google Cloud Translation Basic API v2.

    Preserves the original complaint and never exposes API keys. On failure,
    returns a clear fallback status without claiming translation succeeded.
    """
    cleaned_text = (text or "").strip()
    if not cleaned_text:
        return {
            "translated_text": "",
            "is_fallback": True,
            "provider": "Validation",
            "translation_status": "Manual Required",
            "error_detail": "Empty input text.",
            "message": "Please enter or speak your complaint before translating.",
        }

    lang_info = SUPPORTED_LANGUAGES.get(source_language)
    if not lang_info:
        return {
            "translated_text": "",
            "is_fallback": True,
            "provider": "Validation",
            "translation_status": "Manual Required",
            "error_detail": f"Unsupported language: {source_language}",
            "message": f"Unsupported language: {source_language}",
        }

    if lang_info["iso"] == "en":
        return {
            "translated_text": cleaned_text,
            "is_fallback": False,
            "provider": "Direct (English)",
            "translation_status": "Completed",
            "message": "Text is already in English.",
        }

    api_key = (os.getenv("GOOGLE_CLOUD_TRANSLATE_API_KEY") or "").strip()
    if not api_key:
        logger.warning("GOOGLE_CLOUD_TRANSLATE_API_KEY is missing or empty in .env")
        return {
            "translated_text": "",
            "is_fallback": True,
            "provider": "Manual Translation",
            "translation_status": "Manual Required",
            "error_detail": "GOOGLE_CLOUD_TRANSLATE_API_KEY is not configured in .env.",
            "message": "Automatic translation is unavailable. Please enter the English translation manually.",
        }

    try:
        translated = _translate_via_google_v2(
            cleaned_text, lang_info["iso"], api_key
        )
        return {
            "translated_text": translated,
            "is_fallback": False,
            "provider": "Google Cloud Translation",
            "translation_status": "Completed",
            "message": "Translation successful using Google Cloud Translation.",
        }
    except TranslationServiceError as exc:
        return {
            "translated_text": "",
            "is_fallback": True,
            "provider": "Manual Translation",
            "translation_status": "Manual Required",
            "error_code": exc.error_code,
            "error_detail": str(exc),
            "message": "Automatic translation is unavailable. Please enter the English translation manually.",
        }
