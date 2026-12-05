"""Pinned Qwen Beijing pay-as-you-go text adapter, no SDK dependency.

Official API: https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions
The shared mainland endpoint remains supported; workspace-specific endpoints
require a separate reviewed configuration. No model ID or price is inferred.
"""

from .provider_runtime import ChatCompletionProvider


class QwenChinaChatProvider(ChatCompletionProvider):
    ENDPOINT = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    SECRET_REF = "env:DASHSCOPE_API_KEY"

    def __init__(self, secret_ref=SECRET_REF, **kwargs):
        if secret_ref != self.SECRET_REF:
            raise ValueError("Qwen requires its isolated DASHSCOPE_API_KEY reference")
        super().__init__(self.ENDPOINT, secret_ref, **kwargs)

    def request_body(self, model, messages, output_tokens):
        return {
            "model": model.name,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_tokens": output_tokens,
        }
