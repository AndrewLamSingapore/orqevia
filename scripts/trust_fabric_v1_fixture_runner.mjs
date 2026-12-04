// Offline CI fixture runner, not a network/production parser.
import {readFileSync} from 'node:fs';
import {verifyReceipt} from './verify_trust_fabric_v1.mjs';
const cases=JSON.parse(readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(cases.map(c=>verifyReceipt(c.record,Buffer.from(c.artifact,'hex'),c.pins,c.grants,c.now))));
