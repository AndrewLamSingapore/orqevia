"""Direct mainland Kimi text adapter; no SDK or external relay.

The official China chat contract is https://platform.kimi.com/docs/api/chat.
This adapter is for single-request text inference, not preserved-thinking chat
histories, tool execution, coding-plan billing or arbitrary model capabilities.
"""

from .provider_runtime import ChatCompletionProvider, ProviderFailure


class KimiChinaChatProvider(ChatCompletionProvider):
    ENDPOINT = "https://api.moonshot.cn/v1/chat/completions"
    SECRET_REF = "env:MOONSHOT_API_KEY"

    def __init__(self, secret_ref=SECRET_REF, **kwargs):
        if secret_ref != self.SECRET_REF:
            raise ValueError("Kimi requires its isolated MOONSHOT_API_KEY reference")
        super().__init__(self.ENDPOINT, secret_ref, **kwargs)

    def request_body(self, model, messages, output_tokens):
        return {
            "model": model.name,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_completion_tokens": output_tokens,
        }

    def normalize_stream_item(self, item):
        usage = item.get("usage")
        if isinstance(usage, dict) and "cached_tokens" in usage:
            cached = usage["cached_tokens"]
            details = usage.get("prompt_tokens_details")
            if details is not None and (not isinstance(details, dict) or details.get("cached_tokens") != cached):
                raise ProviderFailure("INVALID_USAGE")
            if details is None:
                item = {**item, "usage": {**usage, "prompt_tokens_details": {"cached_tokens": cached}}}
        return item
