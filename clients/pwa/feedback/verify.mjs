/** Generated consumer check; compares distributed bytes to their pinned source manifest. */
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
const manifest=JSON.parse(await readFile(new URL('./SOURCE.json',import.meta.url),'utf8'));
for(const [name,expected] of Object.entries(manifest.files)){
  if(!/^[\w.-]+$/.test(name))throw Error('Invalid feedback manifest path');
  const actual=createHash('sha256').update(await readFile(new URL('./'+name,import.meta.url))).digest('hex');
  if(actual!==expected)throw Error('Task feedback distribution drift: '+name);
}
console.log(`Task feedback ${manifest.version}: ${Object.keys(manifest.files).length} files match ${manifest.sourceRevision}`);
