import hashlib
import json
import os
import tempfile
import time
import unittest
import uuid
import sqlite3
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app import interface_contract as contract
from app.artifact_factory import ArtifactFactory


class ContractTests(unittest.TestCase):
    def setUp(self):
        fixture = Path(os.environ['ORQEVIA_DATA_DIR']).parent / ('interface-case-' + uuid.uuid4().hex)
        fixture.mkdir(parents=True)
        self.tmp = SimpleNamespace(name=str(fixture))
        self.policies = {name: {'token_sha256': hashlib.sha256(name.encode()).hexdigest(),
            'expires_at': time.time() + 300, 'capabilities': ['identity.read', 'objective.submit',
                'task.read', 'task.cancel', 'artifact.read']} for name in ('dell', 'other')}
        self.env = patch.dict(os.environ, {'ORQEVIA_DATA_DIR': self.tmp.name,
            'ORQEVIA_SPINE_TOKEN': 'fixture-only', 'ORQEVIA_INTERFACE_SPKI_SHA256': 'a' * 64,
            'ORQEVIA_INTERFACE_HOST_ID': 'ABEX-TEST',
            'ORQEVIA_INTERFACE_CLIENTS_JSON': json.dumps(self.policies)})
        self.env.start()
        app = FastAPI()
        app.include_router(contract.router)
        app.include_router(contract.node.router)
        # Explicit ASGI fixture: no TLS socket, server, credential or network changes.
        self.client = TestClient(app, base_url='https://testserver')
        self.headers = {'X-Client-ID': 'dell', 'Authorization': 'Bearer dell'}
        def reserve_fixture(body, authorization, *, task_id):
            # Exercise the server-reserved identity and durable existence check
            # without invoking models or a real provider.
            assert str(uuid.UUID(task_id)) == task_id
            self.task_id = task_id
            db = contract.node.objective_api.connect()
            try:
                db.execute('INSERT INTO objectives VALUES(?,?,?,?)', (task_id, 'fixture', 'submitted', '[]'))
                db.commit()
            finally:
                db.close()
            return {'id': task_id}
        self.sub = patch.object(contract.node.objective_api, 'submit_reserved', side_effect=reserve_fixture)
        self.dispatch = self.sub.start()
        self.get = patch.object(contract.node.objective_api, 'get', side_effect=lambda *args, **kwargs: {
            'id': self.task_id, 'revision':0, 'state': 'COMPLETED', 'steps': [],
            'execution_metadata':{'authoritative':True,'task_id':self.task_id,'revision':0,
                'state':'COMPLETED','created_at':None,'started_at':None,'completed_at':None,
                'runtime':{'host_id':'ABEX-TEST','source_revision':'UNKNOWN'}}})
        self.get.start()

    def tearDown(self):
        self.get.stop()
        self.sub.stop()
        self.client.close()
        self.env.stop()
        # Retain disposable fixtures as test evidence; no recursive deletion.

    def submit(self):
        return self.client.post('/interface/v1/objectives', headers=self.headers,
            json={'objective': 'fixture supplied facts', 'idempotency_key': 'one'})

    def test_server_issued_owner_role_sets_interactive_priority(self):
        self.policies['dell']['role'] = 'OWNER'
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_CLIENTS_JSON': json.dumps(self.policies)}):
            assert self.submit().status_code == 202
            assert self.dispatch.call_args.args[0].priority == 'critical'
            with patch.object(contract.node.objective_api, 'continue_objective',
                              return_value={'task_id': self.task_id, 'state': 'ROUTED'}) as continued:
                response = self.client.post(f'/interface/v1/tasks/{self.task_id}/continue', headers=self.headers,
                    json={'objective': 'Continue fixture', 'expected_revision': 0, 'idempotency_key': 'turn'})
                assert response.status_code == 202, response.text
                assert continued.call_args.args[1].priority == 'critical'
        assert contract.node.dispatch_priority({'role': 'MEMBER'}) == 'normal'
        assert contract.node.dispatch_priority({}) == 'normal'

    def test_identity_transport_pin_auth_scope(self):
        assert self.client.get('/interface/v1/identity', headers=self.headers).json()['role'] == 'AUTHORITATIVE_ORQEVIA_HOST'
        assert self.client.get('http://testserver/interface/v1/identity', headers={**self.headers, 'X-Forwarded-Proto': 'https'}).status_code == 426
        assert self.client.get('/interface/v1/identity').status_code == 401
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_SPKI_SHA256': ''}):
            assert self.client.get('/interface/v1/identity', headers=self.headers).status_code == 503
        self.policies['dell']['expires_at'] = time.time() - 1
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_CLIENTS_JSON': json.dumps(self.policies)}):
            assert self.submit().status_code == 403
            assert self.client.get('/api/interface/v1/health', headers=self.headers).status_code == 403
        self.policies['dell']['expires_at'] = time.time() + 300
        self.policies['dell']['capabilities'] = ['identity.read']
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_CLIENTS_JSON': json.dumps(self.policies)}):
            body = {'objective': 'fixture', 'idempotency_key': 'scoped'}
            for prefix in ('/interface/v1', '/api/interface/v1'):
                assert self.client.post(prefix + '/objectives', headers=self.headers, json=body).status_code == 403

    def test_explicit_runtime_identity_has_honest_unknown_defaults(self):
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_RUNTIME_VERSION': 'UNKNOWN', 'ORQEVIA_INTERFACE_RUNTIME_REVISION': 'UNKNOWN', 'ORQEVIA_INTERFACE_CANDIDATE_STATUS': 'UNKNOWN'}):
            value=self.client.get('/interface/v1/identity',headers=self.headers).json()
            assert value['runtime_version']=='UNKNOWN' and value['runtime_revision']=='UNKNOWN' and value['candidate_status']=='UNKNOWN'
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_RUNTIME_VERSION': 'prime-next.20260914', 'ORQEVIA_INTERFACE_RUNTIME_REVISION': 'e88f6eb653c3e7c7628b31ad909143a2aebd05df', 'ORQEVIA_INTERFACE_CANDIDATE_STATUS': 'QUALIFICATION_RUNTIME'}):
            value=self.client.get('/interface/v1/identity',headers=self.headers).json()
            assert value['runtime_version']=='prime-next.20260914' and value['runtime_revision']=='e88f6eb653c3e7c7628b31ad909143a2aebd05df' and value['candidate_status']=='QUALIFICATION_RUNTIME'
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_RUNTIME_VERSION': 'https://private.invalid/fixture', 'ORQEVIA_INTERFACE_RUNTIME_REVISION': 'not-a-revision', 'ORQEVIA_INTERFACE_CANDIDATE_STATUS': 'invented'}):
            value=self.client.get('/interface/v1/identity',headers=self.headers).json()
            assert value['runtime_version']=='UNKNOWN' and value['runtime_revision']=='UNKNOWN' and value['candidate_status']=='UNKNOWN'

    def test_health_exposes_current_aggregate_evidence_without_legacy_zeros_or_contents(self):
        root=Path(self.tmp.name)
        with sqlite3.connect(root/'objectives.db') as db:
            db.execute('CREATE TABLE objectives(id TEXT, objective TEXT)')
            db.executemany('INSERT INTO objectives VALUES (?,?)', [('o1','private objective'),('o2','another private objective')])
        with sqlite3.connect(root/'compute-queue.db') as db:
            db.execute('CREATE TABLE compute_jobs(id TEXT,status TEXT,prompt TEXT)')
            db.executemany('INSERT INTO compute_jobs VALUES (?,?,?)', [('j1','completed','secret prompt'),('j2','queued','private prompt')])
        with sqlite3.connect(root/'pwa-sessions.db') as db:
            db.execute('CREATE TABLE sessions(session_hash TEXT,expires REAL,revoked INTEGER)')
            db.executemany('INSERT INTO sessions VALUES (?,?,?)', [('secret-token',time.time()+60,0),('old-token',time.time()-60,0),('revoked-token',time.time()+60,1)])
        ArtifactFactory(root/'artifacts').create(kind='json',content='{"private":"artifact"}',
            task_id='private-task',creator='a18',provenance='fixture')
        (root/'action-records.jsonl').write_text('{"sequence":1,"private":"action"}\n',encoding='utf-8')
        revision='1'*40
        self.policies['dell']['capabilities'].append('health.read')
        with patch.dict(os.environ,{'ORQEVIA_INTERFACE_RUNTIME_REVISION':revision,
                'ORQEVIA_INTERFACE_CLIENTS_JSON':json.dumps(self.policies)}):
            response=self.client.get('/interface/v1/health',headers=self.headers)
        assert response.status_code==200
        value=response.json()
        assert value['canonical_agent_count']==21 and 'logical_agents' not in value and 'agent_count' not in value
        evidence=value['evidence']
        assert evidence['runtime_revision']==revision
        assert evidence['read_only'] is True and evidence['physical_actuation'] is False
        assert evidence['agents']['canonical_agent_count']==21
        assert evidence['agents']['historical_responsibility_count']==29
        assert evidence['current_stores']['objectives']['count']==2
        assert evidence['current_stores']['compute_jobs']['count']==2
        assert evidence['current_stores']['compute_jobs']['status_counts']=={'completed':1,'queued':1}
        assert evidence['current_stores']['pwa_sessions']['stored_count']==3
        assert evidence['current_stores']['pwa_sessions']['non_revoked_count']==2
        assert evidence['current_stores']['pwa_sessions']['active_count']==1
        assert evidence['current_stores']['artifacts']['count']==1
        assert evidence['current_stores']['action_records']['count']==1
        assert evidence['legacy_metrics']['facts']['status']=='NOT_APPLICABLE'
        assert evidence['legacy_metrics']['objectives']['status']=='REPLACED'
        encoded=json.dumps(value)
        for private in ('private objective','secret prompt','secret-token','private-task','"private": "artifact"','"private": "action"'):
            assert private not in encoded

    def test_shared_idempotency_ownership_snapshot_cancel(self):
        assert self.submit().status_code == 202
        assert self.submit().json()['idempotent_replay']
        assert self.dispatch.call_count == 1
        changed = self.client.post('/interface/v1/objectives', headers=self.headers,
            json={'objective': 'changed', 'idempotency_key': 'one'})
        assert changed.status_code == 409
        other = {'X-Client-ID': 'other', 'Authorization': 'Bearer other'}
        for suffix in ('', '/events', '/artifacts'):
            assert self.client.get(f'/interface/v1/tasks/{self.task_id}' + suffix, headers=other).status_code == 404
        response = self.client.get(f'/interface/v1/tasks/{self.task_id}/events', headers=self.headers)
        assert response.status_code == 200 and 'task.status' in response.text
        cursor = response.text.splitlines()[0][4:]
        assert self.client.get(f'/interface/v1/tasks/{self.task_id}/events', headers={**self.headers, 'Last-Event-ID': cursor}).text == ''
        assert self.client.post(f'/interface/v1/tasks/{self.task_id}/cancel', headers=self.headers).status_code == 200

    def test_artifact_integrity_and_cross_client_isolation(self):
        self.submit()
        factory = ArtifactFactory(Path(self.tmp.name) / 'artifacts')
        item = factory.create(kind='json', content='{"fixture":true}', task_id=self.task_id, creator='fixture', provenance='test')
        listing = self.client.get(f'/interface/v1/tasks/{self.task_id}/artifacts', headers=self.headers).json()
        assert any(row['sha256'] == item['sha256'] for row in listing['artifacts'])
        assert 'location' not in listing['artifacts'][0]
        path = '/interface/v1/artifacts/' + item['artifact_id']
        response = self.client.get(path, headers=self.headers)
        assert hashlib.sha256(response.content).hexdigest() == response.headers['X-Artifact-SHA256']
        assert self.client.get(path, headers={'X-Client-ID': 'other', 'Authorization': 'Bearer other'}).status_code == 404
        (factory.root / item['artifact_id'] / item['location']).write_text('tamper')
        assert self.client.get(path, headers=self.headers).status_code == 404

    def test_artifact_listing_does_not_open_unrelated_payloads(self):
        assert self.submit().status_code == 202
        factory = ArtifactFactory(Path(self.tmp.name) / 'artifacts')
        owned = factory.create(kind='json', content='{"owned":true}', task_id=self.task_id,
                               creator='fixture', provenance='test')
        other = factory.create(kind='json', content='{"other":true}', task_id='different-task',
                               creator='fixture', provenance='test')
        unrelated_path = factory.root / other['artifact_id'] / other['location']
        original_open = Path.open
        reads = []

        def track_open(path, *args, **kwargs):
            if path == unrelated_path:
                reads.append(path)
            return original_open(path, *args, **kwargs)

        url = f'/interface/v1/tasks/{self.task_id}/artifacts'
        with patch.object(Path, 'open', track_open):
            response = self.client.get(url, headers=self.headers)
        assert response.status_code == 200
        listed = {item['artifact_id'] for item in response.json()['artifacts']}
        assert owned['artifact_id'] in listed and other['artifact_id'] not in listed
        assert reads == []
        (factory.root / owned['artifact_id'] / owned['location']).write_text('tampered')
        listing = self.client.get(url, headers=self.headers)
        assert owned['artifact_id'] not in {item['artifact_id'] for item in listing.json()['artifacts']}

    def test_terminal_artifact_materializes_once_through_adopted_get(self):
        self.submit()
        url = f'/interface/v1/tasks/{self.task_id}/artifacts'
        first = self.client.get(url, headers=self.headers)
        assert first.status_code == 200, first.text
        items = first.json()['artifacts']
        assert len(items) == 1
        again = self.client.get(url, headers=self.headers).json()['artifacts']
        assert again == items
        downloaded = self.client.get('/interface/v1/artifacts/' + items[0]['artifact_id'], headers=self.headers)
        assert downloaded.json()['state'] == 'COMPLETED'
        assert hashlib.sha256(downloaded.content).hexdigest() == items[0]['sha256']

    def test_running_task_does_not_materialize_placeholder(self):
        self.submit()
        with patch.object(contract.node.objective_api, 'get', return_value={
                'id': self.task_id, 'state': 'RUNNING', 'steps': []}):
            result = self.client.get(f'/interface/v1/tasks/{self.task_id}/artifacts', headers=self.headers)
        assert result.status_code == 200 and result.json()['artifacts'] == []

    def test_canonical_dell_identity_and_header_authentication(self):
        headers = {'X-ORQEVIA-Client-ID': 'dell', 'Authorization': 'Bearer dell'}
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_PUBLIC_KEY': 'fixture-public-SPKI'}):
            response = self.client.get('/interface/v1/identity', headers=headers)
            assert response.status_code == 200
            body = response.json()
            canonical = {key: body[key] for key in ('hostname', 'role', 'protocolVersion', 'publicKey')}
            assert canonical == {'hostname': 'ABEX-TEST', 'role': 'AUTHORITATIVE_ORQEVIA',
                'protocolVersion': '1', 'publicKey': 'fixture-public-SPKI'}
            assert body['identity_sha256'] == hashlib.sha256(json.dumps(canonical,
                separators=(',', ':')).encode()).hexdigest().upper()
            assert self.client.get('/interface/v1/identity', headers={**headers, 'X-Client-ID': 'other'}).status_code == 400
            assert self.client.get('/interface/v1/identity', headers={**headers, 'Authorization': 'Bearer wrong'}).status_code == 401
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_PUBLIC_KEY': ''}):
            assert self.client.get('/interface/v1/identity', headers=headers).status_code == 503
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_HOST_ID': ''}):
            assert self.client.get('/interface/v1/identity', headers=headers).status_code == 503

    def test_canonical_dell_objective_task_events_and_artifact(self):
        headers = {'X-ORQEVIA-Client-ID': 'dell', 'Authorization': 'Bearer dell', 'Idempotency-Key': 'dell-fixture-one'}
        response = self.client.post('/interface/v1/objectives', headers=headers, json={'objective': 'fixture supplied facts'})
        assert response.status_code == 202 and response.json()['taskId'] == self.task_id
        assert self.client.post('/interface/v1/objectives', headers=headers,
            json={'objective': 'fixture supplied facts'}).json()['idempotent_replay']
        assert self.dispatch.call_count == 1
        assert self.client.post('/interface/v1/objectives', headers=headers,
            json={'objective': 'fixture', 'idempotency_key': 'different'}).status_code == 400
        assert self.client.post('/interface/v1/objectives', headers=headers, json={}).status_code == 422
        assert self.client.get(f'/interface/v1/tasks/{self.task_id}', headers=headers).json()['taskId'] == self.task_id
        sse = self.client.get(f'/interface/v1/tasks/{self.task_id}/events', headers=headers).text
        assert f'"taskId":"{self.task_id}"' in sse and 'event: task.status' not in sse
        items = self.client.get(f'/interface/v1/tasks/{self.task_id}/artifacts', headers=headers).json()['artifacts']
        assert items[0]['artifactId'] == items[0]['artifact_id']
        downloaded = self.client.get('/interface/v1/artifacts/' + items[0]['artifactId'], headers=headers)
        assert hashlib.sha256(downloaded.content).hexdigest() == downloaded.headers['x-artifact-sha256']
        assert self.client.post(f'/interface/v1/tasks/{self.task_id}/cancel', headers=headers).json()['state'] == 'WAITING'
        with patch.object(contract.node.objective_api, 'get', return_value={'id': self.task_id, 'state': 'COMPLETED_WITH_FAILURES'}):
            assert self.client.get(f'/interface/v1/tasks/{self.task_id}', headers=headers).json()['state'] == 'FAILED'

    def test_canonical_health_retains_explicit_scope(self):
        headers = {'X-ORQEVIA-Client-ID': 'dell', 'Authorization': 'Bearer dell'}
        assert self.client.get('/interface/v1/health', headers=headers).status_code == 403
        self.policies['dell']['capabilities'].append('health.read')
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_CLIENTS_JSON': json.dumps(self.policies)}), patch.object(contract.node, 'health', return_value={'state': 'READY'}) as health:
            assert self.client.get('/interface/v1/health', headers=headers).json()['state'] == 'READY'
            health.assert_called_once_with('dell', 'Bearer dell')

    def test_real_objective_store_concurrent_materialization_is_idempotent(self):
        from concurrent.futures import ThreadPoolExecutor
        self.submit()
        self.get.stop()
        url = f'/interface/v1/tasks/{self.task_id}/artifacts'
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _: self.client.get(url, headers=self.headers), range(3)))
        assert all(result.status_code == 200 for result in results), [result.text for result in results]
        ids = [result.json()['artifacts'][0]['artifact_id'] for result in results]
        assert len(set(ids)) == 1



    def test_external_mission_concurrent_retry_requires_reconciliation_then_replays(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        entered, release = Event(), Event()
        original = self.dispatch.side_effect

        def paused_dispatch(*args, **kwargs):
            entered.set()
            if not release.wait(10):
                raise RuntimeError("Fixture dispatch synchronization timed out")
            return original(*args, **kwargs)

        self.dispatch.side_effect = paused_dispatch
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.submit)
            try:
                assert entered.wait(5)
                conflict = self.submit()
                assert conflict.status_code == 409, conflict.text
                assert 'reconciliation' in conflict.text.lower()
                assert self.dispatch.call_count == 1
                changed = self.client.post('/interface/v1/objectives', headers=self.headers,
                    json={'objective': 'modified during dispatch', 'idempotency_key': 'one'})
                assert changed.status_code == 409
            finally:
                release.set()
            first = pending.result(timeout=10)
        assert first.status_code == 202, first.text
        task = first.json()['task_id']
        # A fresh transport instance has no client-side response cache.
        with TestClient(self.client.app, base_url='https://testserver') as reconnect:
            repeated = reconnect.post('/interface/v1/objectives', headers=self.headers,
                json={'objective': 'fixture supplied facts', 'idempotency_key': 'one'})
        assert repeated.status_code == 202, repeated.text
        assert repeated.json()['task_id'] == task and repeated.json()['idempotent_replay']
        assert self.dispatch.call_count == 1
        other = {'X-Client-ID': 'other', 'Authorization': 'Bearer other'}
        separate = self.client.post('/interface/v1/objectives', headers=other,
            json={'objective': 'fixture supplied facts', 'idempotency_key': 'one'})
        assert separate.status_code == 202, separate.text
        assert separate.json()['task_id'] != task and not separate.json()['idempotent_replay']
        assert self.dispatch.call_count == 2
        assert self.client.get(f'/interface/v1/tasks/{task}', headers=other).status_code == 404

    def test_external_mission_ambiguous_dispatch_never_automatically_retries(self):
        self.dispatch.side_effect = RuntimeError('synthetic dispatch uncertainty')
        with self.assertRaises(RuntimeError):
            self.submit()
        with TestClient(self.client.app, base_url='https://testserver') as reconnect:
            retry = reconnect.post('/interface/v1/objectives', headers=self.headers,
                json={'objective': 'fixture supplied facts', 'idempotency_key': 'one'})
        assert retry.status_code == 409, retry.text
        assert 'reconciliation' in retry.text.lower()
        assert self.dispatch.call_count == 1
        with sqlite3.connect(Path(self.tmp.name) / 'interface.db') as db:
            rows = db.execute('SELECT client,key,task FROM requests').fetchall()
        assert len(rows) == 1 and rows[0][:2] == ('dell', 'one') and rows[0][2]
        # Revocation is checked before any replay lookup or dispatch.
        self.policies.pop('dell')
        with patch.dict(os.environ, {'ORQEVIA_INTERFACE_CLIENTS_JSON': json.dumps(self.policies)}):
            assert self.submit().status_code == 401
        assert self.dispatch.call_count == 1


if __name__ == '__main__':
    unittest.main()
