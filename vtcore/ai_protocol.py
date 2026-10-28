"""Safe provider diagnostics. Never persist response bodies, headers or prompts."""
import math
import re

HINTS = {
 'AI_AUTH': 'The API key was rejected. Save a valid key for this provider.',
 'AI_ACCESS_DENIED': 'The account cannot access this service/model. Check provider permissions and billing.',
 'AI_REQUEST_4XX': 'The provider rejected a request parameter. Review the sanitized error and test supported output settings.',
 'AI_MODEL_NOT_FOUND': 'Select an available model from the provider model list; check access and deprecations.',
 'AI_UNSUPPORTED_REQUEST': 'The provider rejected this request schema or parameter. Test structured-output compatibility.',
 'AI_CONTEXT_LIMIT': 'Reduce the evidence context or use a model with sufficient context capacity.',
 'AI_RATE_LIMIT': 'Provider quota or the local request budget is exhausted. Wait until the reported reset.',
 'AI_NETWORK': 'The AI provider could not be reached. Check connectivity and provider availability.',
 'AI_SERVER': 'The provider service failed. A bounded cooldown is active before another request.',
 'AI_INVALID_RESPONSE': 'The model returned invalid structured evidence. No approval was granted.',
 'AI_NOT_CONFIGURED': 'Configure a provider, an available model and its API key in Security.',
 'AI_EVIDENCE_TOO_LARGE': 'The evidence exceeded the configured context budget. Reduce history or adjust the budget.',
 'AI_INVALID_EVIDENCE': 'Evidence was not valid finite JSON; no provider request was sent.',
}


def sanitized_text(value, secrets=(), limit=300):
    if not isinstance(value, str):
        return ''
    value = value[:4000]
    for secret in secrets:
        if isinstance(secret, str) and secret:
            value = value.replace(secret, '[redacted]')
    value = re.sub(r'(?i)bearer\s+[^\s,;\"\']+', 'Bearer [redacted]', value)
    value = re.sub(r'(?i)(api[-_ ]?key|password|authorization|secret|token|private[-_ ]?key)\s*[:=]\s*[^\s,;]+', r'\1=[redacted]', value)
    value = re.sub(r'\b(?:gsk_|sk-)[A-Za-z0-9_\-]{8,}\b|\b[A-Za-z0-9_\-]{48,}\b', '[redacted]', value)
    value = re.sub(r'https?://\S+', '[URL omitted]', value)
    value = re.sub(r'[\x00-\x1f\x7f]+', ' ', value)
    return value[:limit]


def response_diagnostic(response, provider, model, api_key='', retry_after=0):
    """Allow only the provider's error fields, never arbitrary JSON/body text."""
    status = response.status_code
    provider_code = message = ''
    try:
        error = response.json().get('error')
        if isinstance(error, dict):
            raw_code = error.get('code') or error.get('type') or ''
            provider_code = sanitized_text(raw_code, (api_key,), 100)
            message = sanitized_text(error.get('message'), (api_key,))
        # Ollama uses {error: string}; restrict to known operational errors.
        elif provider == 'ollama' and isinstance(error, str):
            message = sanitized_text(error, (api_key,))
    except (ValueError, AttributeError, TypeError):
        pass
    code = {401:'AI_AUTH', 403:'AI_ACCESS_DENIED', 404:'AI_MODEL_NOT_FOUND',
            422:'AI_UNSUPPORTED_REQUEST', 429:'AI_RATE_LIMIT'}.get(status,
                'AI_REQUEST_4XX' if status < 500 else 'AI_SERVER')
    if status in (400, 413, 422) and re.search(r'context_length|context window|maximum context|too many tokens', provider_code+' '+message, re.I):
        code = 'AI_CONTEXT_LIMIT'
    return {'code':code, 'provider':provider, 'model':sanitized_text(model, (api_key,), 150),
            'http_status':status, 'provider_code':provider_code or None,
            'message':message or HINTS[code], 'remediation':HINTS[code],
            'retryable': status == 429 or status >= 500,
            'retry_after_seconds':max(0, math.ceil(retry_after))}
