import {test,expect} from '@playwright/test';
import {mockSession,mockTaskApi,waitForSession,expectNoHorizontalOverflow} from './fixtures.mjs';

test('shared UI measures real counts, retains focus, escapes text and recovers',async({page})=>{
  await page.route('**/pwa/feedback-probe.html',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><head></head><body></body></html>'}));
  await page.goto('/pwa/feedback-probe.html');
  await page.evaluate(async()=>{
    const {mountFeedback}=await import('/pwa/feedback/web.mjs');
    const root=document.createElement('section');root.id='feedback-probe';document.body.replaceChildren(root);
    globalThis.feedback=mountFeedback(root);globalThis.clicks=0;
    globalThis.retry=()=>{clicks++;feedback.update({state:'completed',result:'Recovered result'});};
    feedback.update({state:'running',detail:'Checking files',progress:{completed:0,total:12},actions:[{id:'retry',label:'Refresh status',run:retry}]});
  });
  const root=page.locator('#feedback-probe');
  await expect(root.getByRole('progressbar')).toHaveAttribute('value','0');
  await root.getByRole('button').focus();
  await page.evaluate(()=>feedback.update({state:'running',result:'<img src=x onerror=alert(1)>',progress:{completed:8,total:12},actions:[{id:'retry',label:'Refresh status',run:retry}]}));
  await expect(root.getByRole('button')).toBeFocused();await expect(root.getByRole('progressbar')).toHaveAttribute('value','8');
  await expect(root).toContainText('Intermediate output — not complete');await expect(root.locator('img')).toHaveCount(0);
  await page.evaluate(()=>feedback.update({state:'failed',result:'Partial output',failure:'Connection failed',recovery:'Refresh the record before resubmitting.',actions:[{id:'retry',label:'Refresh status',run:retry}]}));
  await expect(root.getByRole('alert')).toHaveText('Connection failed');await expect(root.getByRole('progressbar')).toBeHidden();
  await expect(root).not.toContainText('Progress saved.');await expect(root).toContainText('Recorded partial output');
  await root.getByRole('button').press('Enter');await expect(root).toContainText('Recovered result');await expect(root).not.toContainText('Connection failed');
  expect(await page.evaluate(()=>clicks)).toBe(1);
});

test('shared UI unknown totals, Chinese and mobile reflow',async({page})=>{
  await page.setViewportSize({width:320,height:720});await page.route('**/pwa/feedback-probe.html',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><head></head><body></body></html>'}));
  await page.goto('/pwa/feedback-probe.html');
  await page.addStyleTag({url:'/pwa/feedback/feedback.css'});
  await page.evaluate(async()=>{const {mountFeedback}=await import('/pwa/feedback/web.mjs');const root=document.createElement('div');document.body.replaceChildren(root);mountFeedback(root).update({state:'running',locale:'zh-CN',detail:'测'.repeat(300),result:'x'.repeat(500),actions:[{id:'refresh',label:'刷新状态',run:()=>{}}]});});
  await expect(page.getByRole('status')).toHaveText('进行中');await expect(page.getByRole('progressbar')).not.toHaveAttribute('value');
  await expectNoHorizontalOverflow(page);
});

test('Orqevia actual submit renders shared failure without losing recorded output',async({page})=>{
  await mockSession(page);await mockTaskApi(page,{taskState:'FAILED',resultText:'Recorded evidence'});
  await page.goto('/pwa/?view=missions');await waitForSession(page);await page.locator('#objective').fill('Check task feedback');await page.locator('#submit-button').click();
  await expect(page.locator('#task-feedback')).toHaveAttribute('data-state','failed');await expect(page.locator('#task-feedback').getByRole('alert')).toContainText('This mission failed');
  await expect(page.locator('#task-result')).toContainText('Recorded evidence');await expect(page.locator('#followup-button')).toBeEnabled();
});

test('Orqevia offline recovery retains partial output and never resubmits a mission',async({page,context})=>{
  let submissions=0;page.on('request',request=>{if(new URL(request.url()).pathname==='/interface/v1/objectives')submissions++;});
  await mockSession(page);await mockTaskApi(page,{taskState:'RUNNING',resultText:'Observed partial output'});
  await page.goto('/pwa/?view=missions');await waitForSession(page);await page.locator('#objective').fill('Observe connection recovery');await page.locator('#submit-button').click();
  await expect(page.locator('#task-feedback')).toHaveAttribute('data-state','running');
  await context.setOffline(true);
  await expect(page.locator('#task-feedback')).toHaveAttribute('data-state','offline');
  await expect(page.locator('#task-result')).toContainText('Last recorded output');await expect(page.locator('#task-result')).toContainText('Observed partial output');
  await expect(page.locator('#progress-track')).toBeHidden();await expect(page.locator('#task-feedback')).not.toContainText('Progress saved.');
  await context.setOffline(false);await expect(page.locator('#task-feedback')).toHaveAttribute('data-state','running');expect(submissions).toBe(1);
});

test('shared feedback omits unlabeled actions and retains all distinct usable controls',async({page})=>{
  await page.route('**/pwa/feedback-probe.html',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><body></body></html>'}));
  await page.goto('/pwa/feedback-probe.html');
  await page.evaluate(async()=>{
    const {mountFeedback}=await import('/pwa/feedback/web.mjs');
    const root=document.createElement('div');root.id='feedback-probe';document.body.replaceChildren(root);
    const run=()=>{};
    mountFeedback(root).update({state:'running',label:'   ',actions:[{id:'empty',label:' ',run},
      ...Array.from({length:5},()=>({id:'refresh',label:'Refresh',run})),{id:'help',label:'Help',run}]});
  });
  const root=page.locator('#feedback-probe');
  await expect(root.getByRole('status')).toHaveText('Running');
  await expect(root.getByRole('button')).toHaveCount(2);
  await expect(root.getByRole('button',{name:'Refresh'})).toBeVisible();
  await expect(root.getByRole('button',{name:'Help'})).toBeVisible();
});
