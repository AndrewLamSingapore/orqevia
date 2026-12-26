import {expect,test} from '@playwright/test';
import {mockSession,expectNoHorizontalOverflow} from './fixtures.mjs';

test('project service failure is visible, has no unhandled exception, and recovers by refresh',async({page})=>{
 await mockSession(page);const errors=[];page.on('pageerror',error=>errors.push(error.message));let available=false;
 await page.route('**/pwa/api/project-workflows/templates',route=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({templates:[{template_id:'sme-profitability.v1',agent_count:21}]})}));
 await page.route('**/pwa/api/project-workflows?limit=20',route=>route.fulfill({status:available?200:503,contentType:'application/json',body:JSON.stringify(available?{runs:[]}:{detail:'Controlled fixture outage'})}));
 await page.goto('/pwa/projects.html');await expect(page.locator('#session-state')).toHaveText('Owner connected');await expect(page.locator('#workflow-message')).toContainText('Controlled fixture outage');expect(errors).toEqual([]);
 available=true;await page.locator('#refresh-runs').click();await expect(page.locator('#runs')).toContainText('No workflow runs yet.');await expect(page.locator('#workflow-message')).toHaveText('Project runs refreshed.');await expectNoHorizontalOverflow(page);
 await page.setViewportSize({width:390,height:844});await expectNoHorizontalOverflow(page);
});

test('registered non-SME workflows use their real task count and show advisory status', async ({page}) => {
 await mockSession(page);
 const run = {run_id:'fixture-document-run',project_id:'DOC-FIXTURE',template_id:'document-review.v1',
  state:'COMPLETED',current_phase:2,cancel_requested:false,updated_at:'2026-12-26T00:00:00Z',
  verification_status:'UNVERIFIED_MODEL_ADVISORY',summary:{agents:3,completed:3,failed:0,handoffs:3},
  tasks:[{agent_id:'a07',responsibility:'Evidence',status:'completed',queue_job_id:'job-1'},
    {agent_id:'a26',responsibility:'Limitations',status:'completed',queue_job_id:'job-2'},
    {agent_id:'a09',responsibility:'Summary',status:'completed',queue_job_id:'job-3'}],artifacts:[]};
 await page.route('**/pwa/api/project-workflows/templates',route=>route.fulfill({json:{templates:[
  {template_id:'sme-profitability.v1',agent_count:21},{template_id:'document-review.v1',agent_count:3}]}}));
 await page.route('**/pwa/api/project-workflows?limit=20',route=>route.fulfill({json:{runs:[run]}}));
 await page.goto('/pwa/projects.html');
 await page.getByRole('button',{name:/DOC-FIXTURE/}).click();
 await expect(page.locator('#run-detail')).toContainText('3/3 tasks');
 await expect(page.locator('#run-detail')).toContainText('Independent evidence verification is not established');
 await expect(page.locator('#run-detail .progress span')).toHaveAttribute('style', /width: 100%/);
 await expect(page.locator('#runs')).toContainText('3/3 completed');
 await expectNoHorizontalOverflow(page);
});

test('document form replays the same request key after a lost response and polls only the selected run', async ({page}) => {
 await mockSession(page);
 await page.setViewportSize({width:390,height:844});
 const submissions=[];let listReads=0, detailReads=0, admitted=false;
 const active={run_id:'fixture-review-id',project_id:'DOC-001',template_id:'document-review.v1',
  state:'RUNNING',current_phase:1,cancel_requested:false,updated_at:'2026-12-26T00:00:00Z',
  verification_status:'UNVERIFIED_MODEL_ADVISORY',summary:{agents:3,completed:1,failed:0,handoffs:3},
  tasks:[{agent_id:'a07',responsibility:'Evidence',status:'completed',queue_job_id:'job-1'},
    {agent_id:'a26',responsibility:'Limitations',status:'running',queue_job_id:'job-2'},
    {agent_id:'a09',responsibility:'Summary',status:'pending',queue_job_id:null}],artifacts:[]};
 const done={...active,state:'COMPLETED',current_phase:2,summary:{...active.summary,completed:3},
  tasks:active.tasks.map(item=>({...item,status:'completed'}))};
 await page.route('**/pwa/api/project-workflows/templates',route=>route.fulfill({json:{templates:[
  {template_id:'sme-profitability.v1',agent_count:21},{template_id:'document-review.v1',agent_count:3}]}}));
 await page.route('**/pwa/api/project-workflows?limit=20',route=>{
  listReads++;return route.fulfill({json:{runs:admitted?[active]:[]}});
 });
 await page.route('**/pwa/api/project-workflows',route=>{
  submissions.push(route.request().postDataJSON());
  if(submissions.length===1)return route.fulfill({status:503,json:{detail:'Controlled lost response'}});
  admitted=true;return route.fulfill({status:202,json:active});
 });
 await page.route('**/pwa/api/project-workflows/fixture-review-id',route=>{
  detailReads++;return route.fulfill({json:done});
 });
 await page.goto('/pwa/projects.html');
 await expect(page.locator('#workflow-template option[value="document-review.v1"]')).toBeEnabled();
 await page.selectOption('#workflow-template','document-review.v1');
 await expect(page.locator('#financial-inputs')).toBeHidden();
 await page.locator('[name="source_ref"]').fill('synthetic-reference');
 await page.locator('[name="source_text"]').fill('Synthetic document text; no live inference.');
 await page.getByRole('button',{name:'Start durable workflow'}).click();
 await expect(page.locator('#workflow-message')).toContainText('Controlled lost response');
 await page.getByRole('button',{name:'Start durable workflow'}).click();
 await expect(page.locator('#run-detail')).toContainText('3/3 tasks');
 expect(submissions).toHaveLength(2);
 expect(submissions[0].idempotency_key).toBe(submissions[1].idempotency_key);
 expect(submissions[1].source_text).toBe('Synthetic document text; no live inference.');
 expect(submissions[1]).not.toHaveProperty('inputs');
 expect(listReads).toBe(2);
 expect(detailReads).toBe(1);
 await expectNoHorizontalOverflow(page);
});

test('refresh restores registered template availability after an initial service outage', async ({page})=>{
 await mockSession(page);let available=false;
 await page.route('**/pwa/api/project-workflows/templates',route=>route.fulfill({
  status:available?200:503,json:available?{templates:[
   {template_id:'sme-profitability.v1',agent_count:21},{template_id:'document-review.v1',agent_count:3}]}:{detail:'Template fixture outage'}}));
 await page.route('**/pwa/api/project-workflows?limit=20',route=>route.fulfill({json:{runs:[]}}));
 await page.goto('/pwa/projects.html');
 await expect(page.locator('#template-state')).toHaveText('Template unavailable');
 available=true;
 await page.locator('#refresh-runs').click();
 await expect(page.locator('#template-state')).toHaveText('21 registered tasks');
 await expect(page.locator('#workflow-template option[value="document-review.v1"]')).toBeEnabled();
});
