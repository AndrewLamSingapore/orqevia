"""Configured model choices, not a second queue or Registry."""
import os
import math
import re
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone
from urllib.parse import urlsplit
from .provider_runtime import ModelSpec,HuggingFaceProvider
from .openai_deepseek_providers import OpenAIResponsesProvider,DeepSeekChatProvider
from .qwen_china_provider import QwenChinaChatProvider
from .kimi_china_provider import KimiChinaChatProvider
from .glm_china_provider import GLMChinaChatProvider
from .tier_router import Tier, classify_for_cloud, CLASSIFICATIONS
from .deterministic_ops import parse_strict_json


_BOUNDED_LIST_EN = re.compile(
    r"\b(?:create|write|produce|make)\b.{0,120}\b(?:[1-9]|10|one|two|three|four|five|six|seven|eight|nine|ten)\b"
    r".{0,40}\b(?:item|point|step)s?\b.{0,80}\b(?:list|checklist)\b",
    re.I | re.S,
)
_BOUNDED_LIST_ZH = re.compile(
    r"(?:创建|写|生成|制作).{0,120}(?:[一二三四五六七八九十]|[1-9]|10)\s*(?:项|条).{0,80}(?:清单|列表)",
    re.S,
)
_BOUNDED_REPLY = re.compile(
    r"^\s*(?:please\s+)?(?:reply|respond|return|say)\s+(?:with\s+)?(?:exactly|only)\b",
    re.I,
)


def bounded_list_task(objective):
    """Admit only an explicitly size-bounded short list to the measured Nano tier."""
    if not isinstance(objective, str) or not 1 <= len(objective) <= 1000:
        return False
    return bool(_BOUNDED_LIST_EN.search(objective) or _BOUNDED_LIST_ZH.search(objective))


def task_tier(objective, task_class='auto'):
    if task_class=='classification':return Tier.NANO
    if task_class in ('coding','architecture','complex_reasoning'):return Tier.FLAGSHIP
    if task_class in ('conversation','research','planning','writing'):return Tier.MINI
    text=objective.lower()
    if any(x in text for x in ('repository','implement','debug','refactor','architecture','formal proof','cryptographic')):return Tier.FLAGSHIP
    # Only tightly bounded tasks enter Nano without verified success data.
    if (text.startswith(('classify ','extract labels ','reply exactly:'))
            or bounded_list_task(objective) or _BOUNDED_REPLY.search(objective)):
        return Tier.NANO
    return Tier.MINI


def load_catalog(path=None):
    name=path or os.getenv('ORQEVIA_PROVIDER_CATALOG','')
    if not name:return []
    with Path(name).open('rb') as stream:
        data=parse_strict_json(stream.read(2_000_001))
    if not isinstance(data,dict):raise ValueError('Invalid model catalog')
    entries=data.get('models',[])
    if type(entries) is not list or len(entries)>32:raise ValueError('Invalid or excessive configured model entries')
    seen=set()
    for item in entries:
        if not isinstance(item,dict) or type(item.get('enabled',False)) is not bool:
            raise ValueError('Model entry and enabled flag must be explicitly typed')
        identity=item.get('id')
        if type(identity) is not str or not identity or identity != identity.strip() or not identity.isprintable():
            raise ValueError('Invalid model entry identity')
        if item.get('enabled') is True:
            model=item.get('model')
            if type(model) is not str or not model or model != model.strip() or not model.isprintable():
                raise ValueError('Invalid enabled model identity')
        if any(key in item for key in ('api_key','secret','credential','password','token')):
            raise ValueError('Catalog accepts secret references only')
        if item['id'] in seen:raise ValueError('Duplicate model entry')
        seen.add(item['id'])
        if item['tier'] not in Tier.__members__ or item['location'] not in ('local','cloud'):raise ValueError('Invalid model metadata')
        if item.get('enabled') and (not item.get('model') or not item.get('endpoint')):raise ValueError('Enabled model lacks endpoint/model')
        if item['location']=='cloud' and item.get('enabled') and not (item.get('secret_ref','').startswith('env:') or item.get('secret_ref')=='file:HF_TOKEN'):raise ValueError('Cloud secret reference unavailable')
        kind=item.get('provider_kind','chat_completions')
        if kind not in ('chat_completions','huggingface','openai_responses','deepseek_chat','qwen_china_chat','kimi_china_chat','glm_china_chat'):raise ValueError('Unknown provider kind')
        if item.get('secret_ref')==QwenChinaChatProvider.SECRET_REF and kind!='qwen_china_chat':
            raise ValueError('Qwen credential cannot be routed to another provider')
        if item.get('secret_ref')==KimiChinaChatProvider.SECRET_REF and kind!='kimi_china_chat':
            raise ValueError('Kimi credential cannot be routed to another provider')
        if item.get('secret_ref')==GLMChinaChatProvider.SECRET_REF and kind!='glm_china_chat':
            raise ValueError('GLM credential cannot be routed to another provider')
        if kind in ('openai_responses','deepseek_chat','qwen_china_chat','kimi_china_chat','glm_china_chat'):
            adapter={'openai_responses':OpenAIResponsesProvider,'deepseek_chat':DeepSeekChatProvider,'qwen_china_chat':QwenChinaChatProvider,'kimi_china_chat':KimiChinaChatProvider,'glm_china_chat':GLMChinaChatProvider}[kind]
            if item['location']!='cloud' or item.get('endpoint')!=adapter.ENDPOINT or item.get('secret_ref')!=adapter.SECRET_REF:
                raise ValueError('Provider endpoint and isolated credential reference must be pinned')
            if item.get('capabilities')!=['text_generation']:
                raise ValueError('This adapter supports explicitly declared text_generation only')
            if item.get('enabled'):
                if item.get('qualification_status')!='QUALIFIED':raise ValueError('Unqualified model cannot be enabled')
                if any(item.get(field) is None for field in ('input_usd_million','output_usd_million')):
                    raise ValueError('Enabled provider requires explicit verified price limits')
                model_spec(item)
                domains={'openai_responses':{'developers.openai.com','platform.openai.com'},'deepseek_chat':{'api-docs.deepseek.com'},'qwen_china_chat':{'help.aliyun.com'},'kimi_china_chat':{'platform.kimi.com'},'glm_china_chat':{'docs.bigmodel.cn','bigmodel.cn','open.bigmodel.cn'}}[kind]
                for field in ('rate_evidence','capability_evidence'):
                    evidence=item.get(field)
                    if not isinstance(evidence,dict) or set(evidence)!={'source_url','verified_at'}:
                        raise ValueError('Activation requires only dated official rate/model capability evidence')
                    url=urlsplit(str(evidence.get('source_url','')))
                    if url.scheme!='https' or url.hostname not in domains or url.username or url.password or url.query or url.fragment:
                        raise ValueError('Activation evidence must cite a credential-free official source')
                    try:
                        checked=datetime.fromisoformat(evidence['verified_at'].replace('Z','+00:00'))
                        if checked.tzinfo is None or checked>datetime.now(timezone.utc):raise ValueError()
                    except (KeyError,TypeError,AttributeError,ValueError):raise ValueError('Activation evidence requires an observed UTC timestamp') from None
        if item.get('secret_ref') in ('file:HF_TOKEN','env:HF_TOKEN') and kind!='huggingface':
            raise ValueError('Hugging Face secret cannot be routed to another provider')
        if kind=='huggingface':
            if item['location']!='cloud' or item.get('endpoint')!=HuggingFaceProvider.ENDPOINT:
                raise ValueError('Hugging Face endpoint/location must be fixed')
            if item.get('secret_ref') not in ('env:HF_TOKEN','file:HF_TOKEN'):raise ValueError('Hugging Face credential reference must be HF_TOKEN')
            model_id=item.get('model')
            if not isinstance(model_id,str) or not HuggingFaceProvider._PINNED_MODEL.fullmatch(model_id):
                raise ValueError('Hugging Face model must pin an explicit provider')
            if item.get('enabled') and item.get('qualification_status')!='QUALIFIED':
                raise ValueError('Unqualified Hugging Face model cannot be enabled')
            if item.get('enabled') and any(item.get(field) is None for field in ('input_usd_million','output_usd_million')):
                raise ValueError('Hugging Face model requires explicit current price limits')
            if item.get('enabled'):model_spec(item)
        if (type(item.get('output_tokens')) is not int or type(item.get('context_tokens')) is not int
                or not 1 <= item['output_tokens'] < item['context_tokens']):
            raise ValueError('Invalid model context limits')
        for field in ('expected_seconds','expected_cost_usd'):
            if field in item and (type(item[field]) not in (int, float) or item[field]<0 or item[field]>1.7976931348623157e308 or not math.isfinite(item[field])):
                raise ValueError('Invalid measurement')
        if type(item.get('concurrency',1)) is not int or not 1<=item.get('concurrency',1)<=16:raise ValueError('Invalid concurrency')
    return entries


def choose(entries,minimum,classification,text):
    if (type(classification) is not str or classification not in CLASSIFICATIONS
            or not isinstance(minimum,Tier) or type(text) is not str):
        raise ValueError('Invalid routing metadata')
    eligible = []
    cloud_allowed = None
    for entry in entries:
        if not isinstance(entry,dict) or entry.get('enabled') is not True:
            continue
        if Tier[entry['tier']] < minimum:
            continue
        if entry['location'] != 'local':
            # Classification and supplied text are fixed for this selection.
            # Defer the disclosure scan until an external candidate needs it.
            if cloud_allowed is None:
                cloud_allowed = classify_for_cloud(classification, text)
            if not cloud_allowed:
                continue
        eligible.append(entry)
    # Measurements are deployment-supplied evidence; missing measurements sort last.
    eligible.sort(key=lambda x:(float(x.get('expected_seconds',float('inf'))),float(x.get('expected_cost_usd',float('inf'))),Tier[x['tier']],x['id']))
    return eligible


def model_spec(entry):
    def price(name):
        value=entry.get(name)
        if value is None:return None
        rate=Decimal(str(value))
        if not rate.is_finite() or rate<0:raise ValueError('Invalid price')
        return rate
    return ModelSpec(entry['model'],entry['id'],entry['tier'],int(entry['context_tokens']),int(entry['output_tokens']),price('input_usd_million'),price('output_usd_million'),price('cached_usd_million'))
