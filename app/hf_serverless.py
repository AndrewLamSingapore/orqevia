"""Retired external QA adapter; pure input and source-span validators remain."""
from __future__ import annotations

import math

from .provider_runtime import ProviderFailure, _decode_wire_json
from .secret_refs import resolve_secret
from .tier_router import classify_for_cloud


class HFServerlessQA:
    MODEL = 'deepset/roberta-base-squad2'
    ENDPOINT = 'https://router.huggingface.co/hf-inference/models/' + MODEL
    MAX_CONTEXT_BYTES = 2048
    MAX_QUESTION_BYTES = 256
    MAX_RESPONSE_BYTES = 16384
    CIRCUIT_ID = 'hf-inference-qa'

    def __init__(self, secret_ref='file:HF_TOKEN', *, model=MODEL,
                 secret_resolver=resolve_secret, transport=None):
        if not isinstance(secret_ref, str) or secret_ref not in {'env:HF_TOKEN', 'file:HF_TOKEN'}:
            raise ValueError('HF serverless requires the governed HF_TOKEN reference')
        if model != self.MODEL:
            raise ValueError('HF serverless QA model is not admitted')
        if not callable(secret_resolver):
            raise ValueError('Invalid governed credential resolver')
        self.secret_ref = secret_ref
        self.resolve = secret_resolver
        self.transport = transport

    def health(self):
        return {'readiness': 'POLICY_BLOCKED', 'provider_health': 'UNMEASURED',
                'network_probe_performed': False, 'task': 'question-answering',
                'provider': 'hf-inference', 'route': 'DIRECT_HF'}

    @staticmethod
    def _decode(raw):
        try:
            return _decode_wire_json(raw)
        except (ValueError, UnicodeError, RecursionError):
            raise ProviderFailure('MALFORMED_QA_RESPONSE') from None

    @staticmethod
    def _answer_span(value, context):
        if isinstance(value, list):
            if len(value) != 1:
                raise ProviderFailure('MALFORMED_QA_RESPONSE')
            value = value[0]
        if not isinstance(value, dict):
            raise ProviderFailure('MALFORMED_QA_RESPONSE')
        answer, score = value.get('answer'), value.get('score')
        start, end = value.get('start'), value.get('end')
        try:
            answer_bytes = len(answer.encode('utf-8')) if isinstance(answer, str) else 0
        except UnicodeError:
            raise ProviderFailure('INVALID_QA_ANSWER_SPAN') from None
        if (not isinstance(answer, str) or not answer.strip() or
                answer_bytes > 1024 or type(score) not in (int, float) or
                not 0 <= score <= 1 or not math.isfinite(score) or
                type(start) is not int or type(end) is not int or
                not 0 <= start < end <= len(context) or context[start:end] != answer):
            raise ProviderFailure('INVALID_QA_ANSWER_SPAN')
        return {'answer': answer, 'provider_score': score, 'start': start, 'end': end}

    @classmethod
    def validate_request(cls, *, context, question, data_classification,
                         timeout_seconds=15):
        if (not isinstance(context, str) or not context.strip() or
                not isinstance(question, str) or not question.strip()):
            raise ProviderFailure('INVALID_QA_INPUT', pre_execution=True)
        try:
            context_bytes = len(context.encode('utf-8'))
            question_bytes = len(question.encode('utf-8'))
        except UnicodeError:
            raise ProviderFailure('INVALID_QA_INPUT', pre_execution=True) from None
        if (context_bytes > cls.MAX_CONTEXT_BYTES or
                question_bytes > cls.MAX_QUESTION_BYTES or
                any(ord(char) < 32 and char not in '\n\r\t' for char in context + question)):
            raise ProviderFailure('QA_INPUT_BUDGET_EXCEEDED', pre_execution=True)
        if not classify_for_cloud(data_classification, context + '\n' + question):
            raise ProviderFailure('DATA_LOCALITY', pre_execution=True)
        if (type(timeout_seconds) not in (int, float) or
                not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= 30):
            raise ProviderFailure('INVALID_TIMEOUT', pre_execution=True)

    @staticmethod
    def _cancelled(callback):
        if callback is None:
            return False
        try:
            value = callback()
        except Exception:
            raise ProviderFailure('CANCELLATION_STATE_UNAVAILABLE', pre_execution=True) from None
        if type(value) is not bool:
            raise ProviderFailure('CANCELLATION_STATE_INVALID', pre_execution=True)
        return value

    async def answer(self, *, context, question, data_classification,
                     timeout_seconds=15, circuits=None, cancelled=None):
        raise ProviderFailure('EXTERNAL_PROVIDER_EXECUTION_RETIRED', pre_execution=True)

    async def _answer_once(self, *, context, question, timeout_seconds):
        """Legacy direct-call boundary; no alternate wire path survives."""
        raise ProviderFailure('EXTERNAL_PROVIDER_EXECUTION_RETIRED', pre_execution=True)
