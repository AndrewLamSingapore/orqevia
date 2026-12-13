import {expect,test} from '@playwright/test';
import {expectNoHorizontalOverflow,mockSession,waitForSession} from './fixtures.mjs';

test.beforeEach(async({page})=>{await mockSession(page);});

test('Command Center uses the verified palette and one responsive capability directory',async({page})=>{
 await page.setViewportSize({width:1440,height:1000});await page.goto('/pwa/');await waitForSession(page);
 await expect(page).toHaveTitle(/ORQEVIA/);await expect(page.locator('#dashboard')).toBeVisible();
 await expect(page.locator('.command-grid > *')).toHaveCount(12);await expect(page.locator('[data-theme-toggle]')).toHaveCount(0);
 const design=await page.evaluate(()=>({background:getComputedStyle(document.body).backgroundColor,panel:getComputedStyle(document.querySelector('.command-card')).backgroundColor,columns:getComputedStyle(document.querySelector('.command-grid')).gridTemplateColumns.split(' ').length}));
 expect(design).toEqual({background:'rgb(247, 238, 220)',panel:'rgb(66, 68, 32)',columns:3});
 await expect(page.locator('link[rel="manifest"]')).toHaveAttribute('href','/pwa/manifest.webmanifest');await expectNoHorizontalOverflow(page);
 await page.locator('.command-grid [data-view="live-systems"]').click();
 for(const id of ['system-overview','live-system-health','active-tasks','live-activity'])await expect(page.locator('#'+id)).toBeVisible();
 await expect(page.locator('#ready-agent-count')).toBeVisible();await expect(page).toHaveURL(/view=live-systems/);
 await page.locator('.desktop-navigation [data-view="console"]').click();await expect(page.locator('#operations-view')).toBeVisible();await expect(page).toHaveURL(/view=console/);
 await expect(page.getByRole('heading',{name:'Probabilistic Intelligence Fabric (PIF)',exact:true})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Model Efficiency Layer (MEL)',exact:true})).toBeVisible();
 for(const id of ['pif','mel']){await page.locator(`[data-intelligence-jump="${id}"]`).click();await expect(page.locator('#'+id+'-heading')).toBeFocused();}
 await page.locator('.desktop-navigation [data-view="agents"]').click();await expect(page.locator('#capability-title')).toHaveText('Agents');await expectNoHorizontalOverflow(page);
});

test('mobile routes preserve accessible targets and fit the viewport',async({page})=>{
 for(const width of [320,390,639]){
  await page.setViewportSize({width,height:844});await page.goto('/pwa/');await waitForSession(page);
  await expect(page.locator('.mobile-navigation')).toBeVisible();await expect(page.locator('.desktop-navigation')).toBeHidden();await expectNoHorizontalOverflow(page);
  const targets=await page.locator('.mobile-navigation > button').evaluateAll(items=>items.map(n=>({width:n.getBoundingClientRect().width,height:n.getBoundingClientRect().height})));
  expect(targets).toHaveLength(5);expect(targets.every(n=>n.width>=44&&n.height>=44)).toBe(true);
  await page.locator('#mobile-more-open').click();await expect(page.locator('#mobile-more-dialog')).toBeVisible();
  const desktop=await page.locator('.desktop-navigation [data-view]').evaluateAll(nodes=>nodes.map(n=>n.dataset.view));
  const mobile=await page.locator('#mobile-more-dialog [data-view]').evaluateAll(nodes=>nodes.map(n=>n.dataset.view));for(const name of desktop)expect(mobile).toContain(name);
  await expect(page.locator('#mobile-more-dialog a[href="/pwa/projects.html"]')).toBeVisible();
  await page.locator('#mobile-more-dialog [data-view="console"]').click();await expect(page.locator('#mobile-more-dialog')).toBeHidden();await expect(page.locator('#operations-view')).toBeVisible();await expectNoHorizontalOverflow(page);
  await page.locator('#mobile-more-open').click();await page.locator('#mobile-more-dialog [data-view="live-systems"]').click();
  for(const id of ['system-overview','live-system-health','active-tasks','live-activity'])await expect(page.locator('#'+id)).toBeVisible();await expectNoHorizontalOverflow(page);
 }
});

test('primary controls expose labels, unique identifiers and canonical aliases',async({page})=>{
 await page.goto('/pwa/?view=plane');await waitForSession(page);await expect(page).toHaveURL(/view=intelligence/);await expect(page.locator('#osip-view')).toBeVisible();
 const audit=await page.evaluate(()=>{const ids=[...document.querySelectorAll('[id]')].map(n=>n.id);return {duplicates:[...new Set(ids.filter((id,i)=>ids.indexOf(id)!==i))],unlabeled:[...document.querySelectorAll('button')].filter(n=>!n.textContent.trim()&&!n.getAttribute('aria-label')).map(n=>n.outerHTML)};});
 expect(audit).toEqual({duplicates:[],unlabeled:[]});await expect(page.locator('[data-theme-toggle]')).toHaveCount(0);
});

test('new mission shortcut creates a draft through the existing composer without executing it',async({page})=>{
 const posts=[];await page.route('**/interface/v1/objectives',route=>{posts.push(route.request().postData());return route.fulfill({status:500,body:'{}'});});
 await page.goto('/pwa/');await waitForSession(page);await page.locator('#command-objective').fill('Inspect my local research notes');await page.locator('#command-objective-form button').click();
 await expect(page).toHaveURL(/view=missions/);await expect(page.locator('#objective')).toHaveValue('Inspect my local research notes');await expect(page.locator('#command-objective')).toHaveValue('');expect(posts).toEqual([]);
});


test('objective-first home keeps the draft action visible and keyboard-first on small and large screens',async({page})=>{
 for(const width of [320,390,768,1440]){
  await page.setViewportSize({width,height:844});await page.goto('/pwa/');await waitForSession(page);
  const objective=page.locator('#command-objective'),review=page.locator('#command-objective-form button');
  await expect(objective).toBeInViewport({ratio:1});await expect(review).toBeInViewport({ratio:1});
  await expect(review).toHaveText('Review mission');
  expect(await page.locator('.command-start').evaluate(node=>Boolean(node.compareDocumentPosition(document.querySelector('.command-grid'))&Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
  await objective.focus();await page.keyboard.press('Tab');await expect(review).toBeFocused();
  await expectNoHorizontalOverflow(page);
 }
 await page.locator('#lang-toggle').click();await expect(page.locator('.command-start label')).toHaveText('你想完成什么？');await expect(page.locator('#command-objective-form button')).toHaveText('审阅任务');
 await page.locator('#lang-toggle').click();await expect(page.locator('#command-objective-form button')).toHaveText('Review mission');
});


test('rejected mission handoff keeps the home draft and the unresolved submission intact',async({page})=>{
 await page.goto('/pwa/');await waitForSession(page);
 const pending=await page.evaluate(async()=>{
  const {TaskStore}=await import('/pwa/storage.mjs');const store=new TaskStore();
  return (await store.prepare('browser-owner','a'.repeat(64),[],{kind:'new'})).pending;
 });
 await page.locator('#command-objective').fill('Keep this new research objective');
 await page.locator('#command-objective-form button').click();
 await expect(page).toHaveURL(/view=missions/);
 await expect(page.locator('#message')).toBeVisible();
 await expect(page.locator('#command-objective')).toHaveValue('Keep this new research objective');
 await expect(page.locator('#objective')).not.toHaveValue('Keep this new research objective');
 expect(await page.evaluate(async()=>{
  const {TaskStore}=await import('/pwa/storage.mjs');
  return (await new TaskStore().load('browser-owner')).pending;
 })).toEqual(pending);
});

test('home mission handoff cannot replace an existing unsent mission draft',async({page})=>{
 await page.setViewportSize({width:1440,height:1000});await page.goto('/pwa/');await waitForSession(page);
 await page.locator('.command-grid [data-view="missions"]').click();
 await page.locator('#objective').fill('Keep the existing unsent mission');
 await page.locator('.desktop-navigation [data-view="home"]').click();
 await page.locator('#command-objective').fill('Another research objective');
 await page.locator('#command-objective-form button').click();
 await expect(page.locator('#message')).toHaveText('Finish your existing mission draft before reviewing another. Your new draft remains on the Command Center.');
 await expect(page.locator('#objective')).toHaveValue('Keep the existing unsent mission');
 await expect(page.locator('#command-objective')).toHaveValue('Another research objective');
});

test('keyboard navigation transfers focus to the destination heading and the skip link reaches main',async({page})=>{
 await page.setViewportSize({width:1440,height:900});await page.goto('/pwa/');await waitForSession(page);
 await page.keyboard.press('Tab');await expect(page.locator('.skip')).toBeFocused();
 await page.keyboard.press('Enter');await expect(page.locator('#workspace')).toBeFocused();
 const missions=page.locator('.command-grid [data-view="missions"]');await missions.focus();await page.keyboard.press('Enter');
 await expect(page.locator('#workspace-title')).toBeFocused();await expect(page.locator('#workspace-title')).toHaveText('Missions');
 await page.locator('.desktop-navigation [data-view="home"]').click();await expect(page.locator('#command-home-title')).toBeFocused();
 await page.setViewportSize({width:390,height:844});
 await page.locator('.mobile-navigation [data-view="missions"]').click();await expect(page.locator('#workspace-title')).toBeFocused();
 const height=await page.locator('#live-system-health .card-heading button').first().evaluate(node=>getComputedStyle(node).minHeight);
 expect(parseFloat(height)).toBeGreaterThanOrEqual(44);
});

test('long active task identifiers stay inside an accessible scroll region at compact widths',async({page})=>{
 const id='task-'+ 'a'.repeat(123);
 await page.route('**/interface/v1/telemetry',route=>{
  const stamp=new Date().toISOString();
  return route.fulfill({status:200,contentType:'application/json',headers:{'X-ORQEVIA-Protocol':'orqevia.interface.v1'},body:JSON.stringify({
   schema_version:'orqevia.telemetry.v1',observed_at:stamp,freshness_seconds:60,audience:{client_id:'browser-owner'},metrics:[],agents:[],
   source:{instance:'fixture',revision:'a'.repeat(40)},work_observation:{schema_version:'orqevia.owned-work.v1',status:'OBSERVED',scope:'OWNER_ACCOUNT',observed_at:stamp,tasks:[{id,state:'RUNNING',revision:1,agents:['a02'],progress:50,updated_at:stamp}],activity:[],has_more:false}
  })});
 });
 await page.setViewportSize({width:320,height:844});await page.goto('/pwa/?view=live-systems');await waitForSession(page);
 const region=page.getByRole('region',{name:'Active task records'}),task=page.getByRole('button',{name:'Open task '+id,exact:true});
 await expect(task).toHaveText(id);
 for(const width of [320,390,768,1440]){
  await page.setViewportSize({width,height:844});await expectNoHorizontalOverflow(page);
  const sizes=await region.evaluate(node=>({client:node.clientWidth,scroll:node.scrollWidth,table:node.querySelector('table').getBoundingClientRect().width}));
  if(width<=390)expect(sizes.scroll).toBeGreaterThan(sizes.client);
  expect(sizes.table).toBeGreaterThanOrEqual(560);
  await region.focus();await expect(region).toBeFocused();
 }
 await expect(region.getByRole('columnheader')).toHaveCount(5);
});
