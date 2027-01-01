from tests.test_agent_dispatch_api import AgentDispatchFixture
from unittest.mock import patch

import pytest

from app import objective_api


@pytest.mark.parametrize('request_priority,ready_priority,is_owner', [
    ('critical', 'P0', True),
    ('high', 'P1', False),
    ('normal', 'P2', False),
    ('low', 'P3', False),
    ('background', 'P3', False),
])
def test_ready_submission_uses_request_priority_without_promoting_every_step_to_owner(
        request_priority, ready_priority, is_owner):
    with patch.object(objective_api, 'run_ready_work', wraps=objective_api.run_ready_work) as scheduler:
        result = objective_api.dispatch_ready_capabilities(
            ['responsibility.a02'], lambda capability: capability, priority=request_priority)
    item = scheduler.call_args.args[0][0]
    assert (item.priority, item.owner) == (ready_priority, is_owner)
    assert result == ['responsibility.a02']


def test_invalid_ready_submission_priority_fails_before_dispatch():
    called = []
    with pytest.raises(ValueError, match='invalid ready-work priority'):
        objective_api.dispatch_ready_capabilities(['responsibility.a02'], called.append,
                                                  priority='untrusted')
    assert called == []


class ObjectiveTests(AgentDispatchFixture):
    def test_live_objective_submission_uses_ready_work_for_independent_dispatch(self):
        with patch.object(objective_api, 'run_ready_work', wraps=objective_api.run_ready_work) as scheduler:
            response=self.client.post('/api/agents/objectives',headers=self.headers,json={
                'objective':'Classify as yes or no.','task_class':'classification',
                'capabilities':['responsibility.a02','responsibility.a18']})
        assert response.status_code==202,response.text
        assert scheduler.call_count==1
        assert scheduler.call_args.kwargs['max_parallel']==2
        assert [item.id for item in scheduler.call_args.args[0]]==['dispatch-0','dispatch-1']
        assert all(item.priority=='P2' and not item.owner for item in scheduler.call_args.args[0])
        assert len(response.json()['steps'])==2

    def test_independent_failure_does_not_block_signed_siblings(self):
        response=self.client.post('/api/agents/objectives',headers=self.headers,json={
            'objective':'Classify as yes or no.','task_class':'classification',
            'capabilities':['responsibility.a02','invented','responsibility.a18']})
        assert response.status_code==202,response.text
        body=response.json()
        assert len([step for step in body['steps'] if 'dispatch' in step])==2
        assert len([step for step in body['steps'] if step.get('state')=='blocked'])==1
        loaded=self.client.get('/api/agents/objectives/'+body['id'],headers=self.headers)
        assert loaded.status_code==200
        assert self.client.get('/api/agents/objectives/'+body['id']).status_code==401


    def test_objective_queue_identity_distinguishes_same_owner_capabilities_and_revisions(self):
        from app import agent_dispatch_api, compute_queue_api
        from app.agent_dispatch_api import AgentRequest
        import uuid

        parent = str(uuid.uuid4())
        request = AgentRequest(capability='responsibility.a02', objective='Classify yes or no.',
                               task_class='classification')
        kwargs = {'parent_task_id': parent, 'parent_revision': 0}
        first = agent_dispatch_api.dispatch_request(request, self.headers['Authorization'], **kwargs)
        replay = agent_dispatch_api.dispatch_request(request, self.headers['Authorization'], **kwargs)
        assert first['job']['id'] == replay['job']['id']
        assert first['correlation_id'] == replay['correlation_id']
        with pytest.raises(ValueError, match='idempotency_key conflicts'):
            agent_dispatch_api.dispatch_request(request.model_copy(update={'objective': 'Classify red or blue.'}),
                                                self.headers['Authorization'], **kwargs)
        sibling = agent_dispatch_api.dispatch_request(request.model_copy(update={'capability': 'responsibility.a03'}),
                                                      self.headers['Authorization'], **kwargs)
        later = agent_dispatch_api.dispatch_request(request, self.headers['Authorization'],
                                                    parent_task_id=parent, parent_revision=1)
        assert first['job']['agent'] == sibling['job']['agent'] == later['job']['agent'] == 'a02'
        assert len({item['job']['id'] for item in (first, sibling, later)}) == 3
        assert len({item['correlation_id'] for item in (first, sibling, later)}) == 3
        assert len(compute_queue_api.queue.list()) == 3

    def test_objective_dispatch_passes_stable_revision_zero_identity(self):
        with patch.object(objective_api, 'dispatch_request', wraps=objective_api.dispatch_request) as dispatch:
            response = self.client.post('/api/agents/objectives', headers=self.headers, json={
                'objective': 'Classify yes or no.', 'task_class': 'classification',
                'capabilities': ['responsibility.a02', 'responsibility.a03']})
        assert response.status_code == 202, response.text
        assert dispatch.call_count == 2
        for call in dispatch.call_args_list:
            assert call.kwargs['parent_task_id'] == response.json()['id']
            assert call.kwargs['parent_revision'] == 0


    def test_direct_compute_api_cannot_claim_internal_objective_key(self):
        from app import compute_queue_api
        from app.agent_dispatch_api import objective_inference_identity
        import uuid

        key, _ = objective_inference_identity(str(uuid.uuid4()), 0, 'responsibility.a02')
        body = {'agent': 'a02', 'prompt': 'fixture', 'idempotency_key': key}
        assert self.client.post('/api/compute-queue/jobs', json=body).status_code == 401
        denied = self.client.post('/api/compute-queue/jobs', headers=self.headers, json=body)
        assert denied.status_code == 422
        assert compute_queue_api.queue.list() == []
        body['idempotency_key'] = 'ordinary-fixture'
        accepted = self.client.post('/api/compute-queue/jobs', headers=self.headers, json=body)
        assert accepted.status_code == 202, accepted.text


    def test_persisted_intent_matches_committed_receipt_for_each_capability(self):
        from app import compute_queue_api

        response = self.client.post('/api/agents/objectives', headers=self.headers, json={
            'objective': 'Classify yes or no.', 'task_class': 'classification',
            'capabilities': ['responsibility.a02', 'responsibility.a03']})
        assert response.status_code == 202, response.text
        value = response.json()
        db = objective_api.connect(read_only=True)
        try:
            rows = db.execute('SELECT capability,agent,submission_key,request_sha256 FROM objective_inference_intents '
                              'WHERE task=? AND revision=0 ORDER BY capability', (value['id'],)).fetchall()
        finally:
            db.close()
        assert len(rows) == 2
        jobs = {step['capability']: step['dispatch']['job']['id'] for step in value['steps']}
        for capability, agent, key, digest in rows:
            receipt = compute_queue_api.queue.submission_receipt(
                agent=agent, idempotency_key=key, request_sha256=digest)
            assert receipt['job_id'] == jobs[capability]
        assert len(compute_queue_api.queue.list()) == 2
