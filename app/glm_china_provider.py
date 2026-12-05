"""Pinned mainland GLM text adapter, without vendor SDKs.

Official contract: https://docs.bigmodel.cn/api-reference/模型-api/对话补全
Only text, with bounded output; no tools, web search or media.
"""

from .provider_runtime import ChatCompletionProvider


class GLMChinaChatProvider(ChatCompletionProvider):
    ENDPOINT = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    SECRET_REF = "env:ZHIPUAI_API_KEY"

    def __init__(self, secret_ref=SECRET_REF, **kwargs):
        if secret_ref != self.SECRET_REF:
            raise ValueError("GLM requires its isolated ZHIPUAI_API_KEY reference")
        super().__init__(self.ENDPOINT, secret_ref, **kwargs)

    def request_body(self, model, messages, output_tokens):
        return {
            "model": model.name,
            "messages": messages,
            "stream": True,
            "max_tokens": output_tokens,
        }
