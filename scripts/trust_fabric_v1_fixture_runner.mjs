// Offline CI fixture runner, not a network/production parser.
import {readFileSync} from 'node:fs';
import {verifyReceipt,verifyWire} from './verify_trust_fabric_v1.mjs';
const cases=JSON.parse(readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(cases.map(c=>Object.hasOwn(c,'wire')?verifyWire(Buffer.from(c.wire,'hex'),Buffer.from(c.artifact,'hex'),c.pins,c.grants,c.now):verifyReceipt(c.record,Buffer.from(c.artifact,'hex'),c.pins,c.grants,c.now))));
