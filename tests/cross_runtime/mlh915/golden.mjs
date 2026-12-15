// Independent executable golden-vector oracle; not a production adapter.
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const widths={H9_333_V1:[3,3,3],H9_2223_V1:[2,2,2,3],H12_3333_V1:[3,3,3,3],H15_33333_V1:[3,3,3,3,3]};
const lines=readFileSync('docs/contracts/examples/mlh915-code-v1.psv','utf8').trim().split(/\r?\n/).slice(1);
assert.equal(lines.length,11);
for(const line of lines){
  const [profile,code,segments,depth,parent,decimal,path]=line.split('|');
  const w=widths[profile];let n=BigInt(code), length=w.reduce((a,b)=>a+b,0);
  const values=[];
  for(let i=w.length-1;i>=0;i--){const divisor=10n**BigInt(w[i]);values.unshift(String(n%divisor).padStart(w[i],'0'));n/=divisor;}
  const d=values.filter(x=>BigInt(x)>0n).length;
  const ancestors=values.slice(0,d).map((_,i)=>values.map((v,j)=>j<=i?v:'0'.repeat(w[j])).join(''));
  assert.equal(values.join(','),segments);assert.equal(d,Number(depth));
  assert.equal(ancestors.at(-2)??'-',parent);assert.equal(ancestors.join(','),path);
  assert.equal(BigInt(code),BigInt(decimal));assert.equal(String(Number(code)).padStart(length,'0'),code);
  assert(Number.isSafeInteger(Number(code)));assert.equal(JSON.parse(JSON.stringify({id:Number(code)})).id,Number(decimal));
}
assert.equal(Math.fround(999999998),Math.fround(999999999));
console.log('mlH915 JavaScript oracle: 11/11 golden vectors; float32 collision confirmed');
