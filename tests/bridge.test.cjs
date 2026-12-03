const {test} = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('../integration/dist/draftgap.cjs');
const datasetPath = path.resolve(__dirname, '../integration/demo-dataset.json');
test('real upstream engine ranks candidates and excludes picked/banned/unowned champions', () => {
    const result = run({datasetPath, ally:[{role:0,championKey:'266'}],
        enemy:[{role:2,championKey:'103'}], bans:['99'], unavailable:['54'], role:2, owned:['99','12','81','54']});
    assert.ok(result.suggestions.length > 0);
    assert.deepEqual(new Set(result.suggestions.map(s=>s.championKey)), new Set(['12','81']));
    assert.ok(result.suggestions.every(s=>s.role===2 && Number.isFinite(s.winrate) && s.winrate>0 && s.winrate<1));
    assert.ok(result.suggestions.every((s,i,a)=>!i || a[i-1].winrate>=s.winrate));
    assert.ok(result.bans.every(s=>!['266','103','99'].includes(s.championKey)));
    assert.equal(result.timing.length,5);
    assert.ok(result.damage.physical>0);
});
test('does not mutate caller input and handles empty drafts', () => {
    const request={datasetPath,ally:[],enemy:[],bans:[]};
    const before=JSON.stringify(request);
    const result=run(request);
    assert.equal(result.estimate,0.5);
    assert.equal(JSON.stringify(request),before);
});
test('rejects ambiguous role collisions and unsupported datasets',()=>{
    assert.throws(()=>run({datasetPath,ally:[{role:0,championKey:'266'},{role:0,championKey:'64'}]}),/重复/);
    assert.throws(()=>run({datasetPath,ally:[{role:8,championKey:'266'}]}),/位置/);
    assert.throws(()=>run({datasetPath,ally:[{role:0,championKey:'266'}],enemy:[{role:1,championKey:'266'}]}),/重复/);
});
