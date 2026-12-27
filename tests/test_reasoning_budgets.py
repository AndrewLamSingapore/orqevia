import asyncio
import pytest
from app.provider_runtime import ModelSpec,Chunk,Usage,ProviderFailure,complete
from app.reasoning_budgets import select_budget,verify_reserved_cost

MODEL=ModelSpec('fixture','fixture','MINI',4096,128)











def test_config_extension_cannot_exceed_model_or_job_caps():
    job={'task_class':'coding','timeout_seconds':2}
    entry={'task_budgets':{'coding':{'output_tokens':256,'context_tokens':1024,'timeout_seconds':1}}}
    with pytest.raises(ProviderFailure,match='CONFIG_INVALID'):select_budget(entry,job,MODEL)
    entry['task_budgets']['coding']['output_tokens']=32
    entry['task_budgets']['coding']['timeout_seconds']=3
    with pytest.raises(ProviderFailure,match='CONFIG_INVALID'):select_budget(entry,job,MODEL)


def test_configured_extension_selection_and_absent_policy():
    job={'task_class':'coding','timeout_seconds':2}
    entry={'task_budgets':{'coding':{'selected_extension':'reviewed','extensions':{'reviewed':{'output_tokens':16,'context_tokens':512,'timeout_seconds':1}}}}}
    assert select_budget(entry,job,MODEL).extension=='reviewed'
    assert not select_budget({},job,MODEL).configured


def test_selected_task_limits_reach_generic_in_memory_adapter():
    job={'task_class':'coding','timeout_seconds':2}
    entry={'task_budgets':{'coding':{'output_tokens':8,'context_tokens':256,'timeout_seconds':.5}}}
    budget=select_budget(entry,job,MODEL)
    class Adapter:
        async def stream(self, model, messages, output):
            assert (model.context_tokens,output)==(256,8)
            yield Chunk(text='fixture complete',usage=Usage(10,2,0))
            yield Chunk(complete=True)
    result=asyncio.run(complete(Adapter(),budget.model,[],output_tokens=budget.output_tokens,
        timeout=budget.timeout_seconds))
    assert result['text']=='fixture complete' and budget.receipt()['automatic_extension'] is False

@pytest.mark.parametrize('mode,code',[('timeout','TASK_TIMEOUT'),('exhaust','OUTPUT_BUDGET_EXHAUSTED')])
def test_generic_exhaustion_never_extends_or_returns_success(mode,code):
    class Adapter:
        async def stream(self,*args):
            if mode=='timeout':await asyncio.sleep(1)
            yield Chunk(usage=Usage(10,17,0))
    with pytest.raises(ProviderFailure,match=code):
        asyncio.run(complete(Adapter(),MODEL,[],output_tokens=16,timeout=.01))

def test_legacy_cost_contract_never_admits_even_with_large_reserve():
    budget=select_budget({}, {'timeout_seconds':2}, MODEL)
    with pytest.raises(ProviderFailure,match='EXTERNAL_PROVIDER_EXECUTION_RETIRED'):
        verify_reserved_cost(budget, {'max_cost_usd': 1000}, [], mandatory=True)
