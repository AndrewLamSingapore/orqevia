/** Fixture-only cross-product UI qualification. Run after each owning build.
 * npm dependencies: clients/pwa's pinned Playwright. Products are sibling checkouts.
 * No production API, provider, private host or customer data is accessed.
 */
import {createServer} from 'node:http';
import {readFile,stat} from 'node:fs/promises';
import {resolve,sep,extname,join} from 'node:path';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {chromium,expect} from '../clients/pwa/node_modules/@playwright/test/index.mjs';

const workspace=resolve(process.argv[2]||fileURLToPath(new URL('../..',import.meta.url)));
const executablePath=process.env.TASK_FEEDBACK_CHROMIUM;
const args=JSON.parse(process.env.TASK_FEEDBACK_CHROMIUM_ARGS||'[]');
const browser=await chromium.launch({...(executablePath?{executablePath}:{}),args});
const results=[];
const types={'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.json':'application/json','.wasm':'application/wasm','.svg':'image/svg+xml','.png':'image/png','.webp':'image/webp','.woff2':'font/woff2'};
async function staticServer(root,spa=false){
  const server=createServer(async(req,res)=>{
    try{
      const path=resolve(root,'.'+decodeURIComponent(new URL(req.url,'http://localhost').pathname));
      if(path!==root&&!path.startsWith(root+sep))throw Error('path');
      let file=path;
      try{if((await stat(file)).isDirectory())file=join(file,'index.html');await stat(file);}catch{if(spa&&!extname(path))file=join(root,'index.html');else throw Error('missing');}
      const raw=await readFile(file);res.writeHead(200,{'Content-Type':types[extname(file)]||'application/octet-stream'}).end(raw);
    }catch{res.writeHead(404).end('Not found');}
  });
  await new Promise(done=>server.listen(0,'127.0.0.1',done));
  return {origin:`http://127.0.0.1:${server.address().port}`,close:()=>new Promise(done=>server.close(done))};
}
async function pageFor(origin){
  const context=await browser.newContext({viewport:{width:390,height:844},serviceWorkers:'block'});
  // External requests fail closed; each test explicitly mocks its needed endpoint.
  await context.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
  return {context,page:await context.newPage()};
}
async function reflow(page){
  await page.setViewportSize({width:320,height:800});
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
}
async function check(name,run){const start=Date.now();await run();const row={name,status:'PASS',milliseconds:Date.now()-start};results.push(row);console.log(JSON.stringify(row));}
try{
  await check('Authority Engine: content failure, explicit retry and completed result',async()=>{
    const server=await staticServer(resolve(workspace,'authority-engine/dist'),true);const {context,page}=await pageFor(server.origin);
    try{
      let fail=true;
      await page.route('https://h3pl1rfx.*.sanity.io/**',route=>route.fulfill({status:fail?503:200,contentType:'application/json',body:JSON.stringify({result:[{_id:'fixture',title:'Fixture article',slug:'fixture-article',excerpt:'Synthetic browser test.',category:'Test',publishedAt:'2026-12-31'}]})}));
      await page.goto(server.origin+'/insights');
      await expect(page.locator('.oq-feedback[data-state="failed"]')).toBeVisible();
      await expect(page.getByRole('alert')).toContainText('Published articles could not load');
      fail=false;await page.getByRole('button',{name:'Try loading articles again'}).click();
      await expect(page.locator('.oq-feedback[data-state="completed"]')).toContainText('1 article found.');
      await expect(page.getByRole('link',{name:'Fixture article',exact:true})).toBeVisible();await reflow(page);
    }finally{await context.close();await server.close();}
  });
  await check('The Portal: failed submission retains input, next submission renders briefing',async()=>{
    const server=await staticServer(resolve(workspace,'the-portal'));const {context,page}=await pageFor(server.origin);
    try{
      let fail=true;
      await page.route('**/api/discover',route=>route.fulfill({status:fail?503:200,contentType:'application/json',body:JSON.stringify(fail?{error:'Fixture service unavailable'}:{seed:{text:'Fixture discovery'},stages:{explore:{shared_concepts:[]}},grounding:{},session:{turn:1}})}));
      await page.goto(server.origin);await page.locator('#discoveryQuery').fill('Explore a fixture idea');await page.locator('#discoverySubmit').click();
      await expect(page.locator('#discoveryStatus')).toHaveAttribute('data-state','failed');await expect(page.locator('#discoveryQuery')).toHaveValue('Explore a fixture idea');
      fail=false;await page.locator('#discoverySubmit').click();await expect(page.locator('#discoveryStatus')).toHaveAttribute('data-state','completed');
      await expect(page.locator('#discoveryResult')).toBeVisible();await reflow(page);
    }finally{await context.close();await server.close();}
  });
  await check('Living Worlds: backend failure and fresh guest recovery use shared status',async()=>{
    const server=await staticServer(resolve(workspace,'living-worlds'));const {context,page}=await pageFor(server.origin);
    try{
      let fail=true;
      await page.route('https://esm.sh/@supabase/supabase-js@2',route=>route.fulfill({contentType:'text/javascript',body:`export function createClient(){return {auth:{getUser:async()=>({data:{user:{id:'fixture-guest',is_anonymous:true}}}),onAuthStateChange(){}},from:()=>({select(){return this},order:async()=>({data:[],error:null}),insert:async()=>({error:null})})};}`}));
      await page.route('**/api/runtime-config',route=>route.fulfill({status:fail?503:200,contentType:'application/json',body:JSON.stringify({supabaseUrl:'https://fixture.invalid',supabaseKey:'fixture-public-key'})}));
      await page.goto(server.origin);await expect(page.locator('#notice')).toHaveAttribute('data-state','failed');
      fail=false;await page.reload();await expect(page.locator('#notice')).toHaveAttribute('data-state','completed');await expect(page.locator('#notice')).toContainText('Guest access active');await reflow(page);
    }finally{await context.close();await server.close();}
  });
  await check('Sky Tablet: computed result, invalid input, correction and Chinese status',async()=>{
    const server=await staticServer(resolve(workspace,'sky-tablet/public'));const {context,page}=await pageFor(server.origin);
    try{
      await page.goto(server.origin);await expect(page.locator('#error')).toHaveAttribute('data-state','completed');
      await page.locator('#height').fill('0');await expect(page.locator('#error')).toHaveAttribute('data-state','needs_input');
      await expect(page.locator('#error')).toContainText('Enter valid positive');await page.locator('#height').fill('146.5');await expect(page.locator('#error')).toHaveAttribute('data-state','completed');
      await page.goto(server.origin+'/geometry-zh.html');await expect(page.locator('#error')).toContainText('已完成');await reflow(page);
    }finally{await context.close();await server.close();}
  });
  await check('VELYQUA: built native-web guest feedback is visible and readable',async()=>{
    const server=await staticServer(resolve(workspace,'velyqua/dist'),true);const {context,page}=await pageFor(server.origin);
    try{
      await page.goto(server.origin);const label=page.getByText('Guest mode · saved on this device',{exact:true}).first();await expect(label).toBeVisible();
      const color=await label.evaluate(el=>getComputedStyle(el).color);expect(color).toBe('rgb(170, 196, 212)');await reflow(page);
    }finally{await context.close();await server.close();}
  });
  // Next's existing hosted build is exercised as a real server, not a disconnected demo.
  await check('VELYQUA website: calculated fictional evidence remains labelled and reactive',async()=>{
    const port=Number(process.env.TASK_FEEDBACK_NEXT_PORT||4388),origin=`http://127.0.0.1:${port}`;
    const child=spawn(process.execPath,['node_modules/next/dist/bin/next','start','--hostname','127.0.0.1','--port',String(port)],{cwd:resolve(workspace,'velyqua-website'),stdio:'ignore'});
    const {context,page}=await pageFor(origin);
    try{
      let ready=false;for(let i=0;i<100;i++){try{const r=await fetch(origin);if(r.ok){ready=true;break;}}catch{}await new Promise(done=>setTimeout(done,200));}
      if(!ready)throw Error('Next test server did not become ready');
      await page.goto(origin);const panel=page.locator('#evidence-coverage');await expect(panel.locator('.oq-feedback')).toContainText('4 / 4 recent records');
      await page.getByRole('combobox',{name:'pH availability',exact:true}).selectOption('missing');await expect(panel.locator('.oq-feedback')).toContainText('3 / 4 recent records');await expect(panel.locator('.oq-feedback')).toContainText('1 missing');
      await expect(panel.locator('.oq-feedback')).toContainText('fictional');await reflow(page);
    }finally{await context.close();child.kill('SIGTERM');}
  });
  console.log(JSON.stringify({status:'PASS',checks:results,scope:'Local built interfaces and mocked service boundaries; no deployment or physical-device acceptance'}));
}finally{await browser.close();}
