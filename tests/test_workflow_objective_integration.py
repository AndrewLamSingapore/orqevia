from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import time
import unittest
import uuid
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app import interface_contract, objective_api
from app.artifact_factory import ArtifactFactory


class WorkflowObjectiveIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(os.environ['ORQEVIA_DATA_DIR']).parent/('workflow-objective-'+uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        policy={client:{'token_sha256':hashlib.sha256(client.encode()).hexdigest(),'expires_at':time.time()+300,
            'capabilities':['objective.submit','task.read','artifact.read','task.cancel']} for client in ('dell','phone')}
        self.env=patch.dict(os.environ,{'ORQEVIA_DATA_DIR':str(self.root),'ORQEVIA_SPINE_TOKEN':'workflow-owner-fixture',
            'ORQEVIA_INTERFACE_CLIENTS_JSON':json.dumps(policy)})
        self.env.start()
        app=FastAPI();app.include_router(interface_contract.router)
        self.client=TestClient(app,base_url='https://testserver')
        self.body={'objective':'Reconcile tabular totals','context':json.dumps({'rows':[
            {'item':'alpha','amount':'0.10'},{'item':'beta','amount':'0.20'}],'expected_total':'0.30'}),'idempotency_key':'one'}

    def tearDown(self):
        from app.action_records import close_ledgers
        self.client.close();close_ledgers();self.env.stop()

    def headers(self,client='dell'):
        return {'X-Client-ID':client,'Authorization':'Bearer '+client}

    def submit(self,client='dell',body=None):
        return self.client.post('/interface/v1/objectives',headers=self.headers(client),json=body or self.body)

    def test_same_client_contract_runs_roles_and_retrieves_owned_verified_artifact(self):
        with patch.object(objective_api,'dispatch_request',side_effect=AssertionError('No inference allowed')) as inference:
            response=self.submit()
        assert response.status_code==202,response.text
        assert inference.call_count==0
        task=response.json()['task_id']
        status=self.client.get('/interface/v1/tasks/'+task,headers=self.headers()).json()
        assert status['state']=='COMPLETED'
        workflow=status['steps'][0]['dispatch']['workflow']
        assert workflow['workflow_run_id']==task and workflow['validation']=='PASS'
        assert workflow['artifacts'][0]['task_id']==task
        listing=self.client.get('/interface/v1/tasks/'+task+'/artifacts',headers=self.headers()).json()
        artifact=next(row for row in listing['artifacts'] if row['artifact_id']==workflow['artifacts'][0]['artifact_id'])
        downloaded=self.client.get('/interface/v1/artifacts/'+artifact['artifact_id'],headers=self.headers())
        assert hashlib.sha256(downloaded.content).hexdigest()==artifact['sha256']
        assert downloaded.json()['valid_rows_total']=='0.30'
        assert self.client.get('/interface/v1/tasks/'+task+'/events',headers=self.headers()).status_code==200
        assert self.client.post('/interface/v1/tasks/'+task+'/cancel',headers=self.headers()).status_code==200

    def test_artifact_index_reuses_exact_verified_payload_and_repairs_stale_hints(self):
        from app import artifact_delivery

        task_id = str(uuid.uuid4())
        task = {"id": task_id, "revision": 0, "state": "COMPLETED", "steps": []}
        token = "Bearer workflow-owner-fixture"
        factory = ArtifactFactory(self.root / "artifacts")
        content = json.dumps(task, indent=2, sort_keys=True)
        provenance = "Source-labelled governed objective results"
        other = factory.create(kind="json", content=content, task_id="other",
                               creator="a09", provenance=provenance)
        legacy = factory.create(kind="json", content=content, task_id=task_id,
                                creator="a09", provenance=provenance)
        opened = []
        original_open = Path.open

        def observe_open(path, *args, **kwargs):
            if path.name == "artifact.json":
                opened.append(path.parent.name)
            return original_open(path, *args, **kwargs)

        with patch.object(objective_api, "get", return_value=task):
            with patch.object(Path, "open", observe_open):
                assert artifact_delivery.create_task_artifact(task_id, token) == legacy
            assert opened == [legacy["artifact_id"]]
            with patch.object(Path, "iterdir", side_effect=AssertionError("indexed retry scanned filesystem")):
                assert artifact_delivery.create_task_artifact(task_id, token) == legacy

            # A corrupted hint cannot authorize another task's artifact.
            db = objective_api.connect()
            try:
                db.execute("UPDATE objective_artifact_index SET artifact_id=?", (other["artifact_id"],))
                db.commit()
            finally:
                db.close()
            assert artifact_delivery.create_task_artifact(task_id, token) == legacy

            # A payload with an integrity failure must not be reused.
            (factory.root / legacy["artifact_id"] / legacy["location"]).write_bytes(b"corrupt")
            replacement = artifact_delivery.create_task_artifact(task_id, token)
            assert replacement["artifact_id"] not in {legacy["artifact_id"], other["artifact_id"]}
            assert factory.retrieve(replacement["artifact_id"])[1] == content.encode()
            with patch.object(Path, "iterdir", side_effect=AssertionError("repaired hint was not used")):
                assert artifact_delivery.create_task_artifact(task_id, token) == replacement

            # A new objective revision is a different snapshot, not cached inference.
            task["revision"] = 1
            newer = artifact_delivery.create_task_artifact(task_id, token)
            assert newer["artifact_id"] != replacement["artifact_id"]
            assert factory.retrieve(newer["artifact_id"])[1] == json.dumps(task, indent=2, sort_keys=True).encode()
            task["state"] = "RUNNING"
            from fastapi import HTTPException
            with self.assertRaises(HTTPException) as pending:
                artifact_delivery.create_task_artifact(task_id, token)
            assert pending.exception.status_code == 409

    def test_named_forecast_preserves_provisional_gate_and_owned_artifact(self):
        from app.workspace_observation import _project
        objective='Forecast world unemployment in 2027'
        raw={'target_year':2027,'historical_cutoff':2025,'source_mode':'supplied_snapshot',
             'snapshot':{'source_url':'https://example.test/fixture','vintage_date':'2026-10-08',
                         'rows':[{'year':year,'value':5.0} for year in range(1991,2026)]}}
        body={'objective':objective,'context':'{}','idempotency_key':'forecast'}
        assert self.submit(body=body).status_code==422
        body['context']=json.dumps(raw)
        with patch.object(objective_api,'dispatch_request',side_effect=AssertionError('No inference allowed')) as inference:
            response=self.submit(body=body)
        assert response.status_code==202,response.text
        assert inference.call_count==0
        task=response.json()['task_id']
        status=self.client.get('/interface/v1/tasks/'+task,headers=self.headers()).json()
        assert status['state']=='COMPLETED'
        workflow=status['steps'][0]['dispatch']['workflow']
        assert workflow['qualification']=='PROVISIONAL_HISTORICAL_ONLY'
        artifact=workflow['artifacts'][0]
        downloaded=self.client.get('/interface/v1/artifacts/'+artifact['artifact_id'],headers=self.headers())
        assert downloaded.status_code==200
        assert downloaded.json()['accepted_operational_outcome'] is False
        assert hashlib.sha256(downloaded.content).hexdigest()==artifact['sha256']
        assert self.client.get('/interface/v1/artifacts/'+artifact['artifact_id'],headers=self.headers('phone')).status_code==404
        canonical=objective_api.get(task,'Bearer workflow-owner-fixture')
        composition=_project(task,canonical)['composition']
        assert composition['qualification']=='PROVISIONAL_HISTORICAL_ONLY'
        assert composition['authority_engine_attestation']=='NOT_ESTABLISHED'
        assert composition['qualification_evidence']['holdout_coverage_count']==10

    def test_replay_and_concurrent_client_task_isolation(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(self.submit,('dell','phone')))
        assert all(result.status_code==202 for result in results)
        tasks=[result.json()['task_id'] for result in results]
        assert tasks[0]!=tasks[1]
        assert self.submit().json()['task_id']==tasks[0]
        for owner,other,task in [('dell','phone',tasks[0]),('phone','dell',tasks[1])]:
            assert self.client.get('/interface/v1/tasks/'+task,headers=self.headers(other)).status_code==404
            artifacts=self.client.get('/interface/v1/tasks/'+task+'/artifacts',headers=self.headers(owner)).json()['artifacts']
            assert all(row['task_id']==task for row in artifacts)
            assert self.client.get('/interface/v1/artifacts/'+artifacts[0]['artifact_id'],headers=self.headers(other)).status_code==404

    def test_unsupported_objective_or_context_keeps_existing_route(self):
        for objective,context in [('Explain the supplied facts','{}'),('Reconcile tabular totals','not-json')]:
            with patch.object(objective_api,'dispatch_request',return_value={'state':'COMPLETED','result':'existing-route'}) as dispatch:
                value=objective_api.submit(objective_api.ObjectiveRequest(objective=objective,context=context),'Bearer workflow-owner-fixture')
            assert dispatch.call_count>=1
            assert 'workflow' not in value['steps'][0]['dispatch']

    def test_continuation_preserves_explicit_capability_selection(self):
        from app import operational_workflows

        selections = (
            {'capability': 'responsibility.a02'},
            {'capabilities': ['responsibility.a02', 'responsibility.a07']},
        )
        for selection in selections:
            initial = objective_api.submit(
                objective_api.ObjectiveRequest(objective=self.body['objective'], context=self.body['context']),
                'Bearer workflow-owner-fixture')
            task_id = initial['id']
            body = objective_api.ObjectiveRequest(
                objective=self.body['objective'], context=self.body['context'], **selection)
            with patch.object(operational_workflows, 'execute_workflow',
                              side_effect=AssertionError('Explicit capability must not trigger automatic workflow')) as workflow:
                with patch.object(objective_api, 'dispatch_request',
                                  return_value={'state':'COMPLETED','result':'explicit-route'}) as dispatch:
                    value = objective_api.continue_objective(task_id, body, 0, 'explicit-turn',
                                                             'Bearer workflow-owner-fixture')
            assert value['revision'] == 1
            assert workflow.call_count == 0
            expected = selection.get('capabilities') or [selection['capability']]
            assert {call.args[0].capability for call in dispatch.call_args_list} == set(expected)
            assert dispatch.call_count == len(expected)

    def test_automatic_continuation_keeps_deterministic_workflow(self):
        initial = objective_api.submit(
            objective_api.ObjectiveRequest(objective=self.body['objective'], context=self.body['context']),
            'Bearer workflow-owner-fixture')
        task_id = initial['id']
        body = objective_api.ObjectiveRequest(objective=self.body['objective'], context=self.body['context'])
        with patch.object(objective_api, 'dispatch_request',
                          side_effect=AssertionError('Automatic named workflow must not invoke inference')) as dispatch:
            value = objective_api.continue_objective(task_id, body, 0, 'auto-turn',
                                                     'Bearer workflow-owner-fixture')
        assert value['revision'] == 1
        assert dispatch.call_count == 0
        current = objective_api.get(task_id, 'Bearer workflow-owner-fixture')
        assert current['state'] == 'COMPLETED'
        assert current['steps'][-1]['dispatch']['workflow']['validation'] == 'PASS'

    def test_failed_tool_is_persisted_without_inference_fallback(self):
        with patch.object(ArtifactFactory,'retrieve',side_effect=FileNotFoundError('fixture')):
            response=self.submit()
        task=response.json()['task_id']
        status=self.client.get('/interface/v1/tasks/'+task,headers=self.headers()).json()
        assert status['state']=='COMPLETED_WITH_FAILURES'
        assert status['steps'][0]['workflow']['validation']=='UNAVAILABLE'
        assert status['steps'][0]['workflow']['metrics']['readback_retries']==1


    def test_initial_dispatch_response_loss_preserves_owner_binding_without_replay(self):
        real = objective_api.submit_reserved
        def lose_response(*args, **kwargs):
            result = real(*args, **kwargs)
            assert result['id'] == kwargs['task_id']
            raise RuntimeError('synthetic response loss')

        with patch.object(objective_api, 'submit_reserved', side_effect=lose_response):
            with self.assertRaisesRegex(RuntimeError, 'synthetic response loss'):
                self.submit()
        with patch.object(objective_api, 'submit_reserved',
                          side_effect=AssertionError('A bound initial objective must not replay')):
            replay = self.submit()
        assert replay.status_code == 202, replay.text
        task = replay.json()['task_id']
        assert replay.json()['idempotent_replay'] is True
        assert self.client.get('/interface/v1/tasks/'+task, headers=self.headers()).json()['state'] == 'COMPLETED'
        assert self.client.get('/interface/v1/tasks/'+task, headers=self.headers('phone')).status_code == 404
        db=objective_api.connect(read_only=True)
        try: assert db.execute('SELECT COUNT(*) FROM objectives').fetchone()[0] == 1
        finally: db.close()

    def test_initial_reservation_without_objective_stays_unresolved(self):
        with patch.object(objective_api, 'submit_reserved', side_effect=RuntimeError('before objective insert')):
            with self.assertRaisesRegex(RuntimeError, 'before objective insert'):
                self.submit()
        with patch.object(objective_api, 'submit_reserved',
                          side_effect=AssertionError('An uncertain reservation must not replay')):
            response = self.submit()
        assert response.status_code == 409


if __name__=='__main__':unittest.main()
