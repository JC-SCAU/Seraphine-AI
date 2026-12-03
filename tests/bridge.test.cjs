const {test} = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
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
test('real endpoint patch versions are accepted without applying rank correction twice',()=>{
    const folder=fs.mkdtempSync(path.join(os.tmpdir(),'seraphine-data-'));
    try {
        const data=JSON.parse(fs.readFileSync(datasetPath,'utf8'));
        data.version='16.23.1';
        const actual=path.join(folder,'patch.json');
        fs.writeFileSync(actual,JSON.stringify(data));
        const result=run({datasetPath:actual,role:2});
        assert.ok(result.suggestions.length);
        for(const s of result.suggestions) {
            const stats=data.championData[s.championKey].statsByRole[s.role];
            assert.equal(s.championWinrate,stats.wins/stats.games);
        }
        data.version='30';
        fs.writeFileSync(actual,JSON.stringify(data));
        assert.ok(run({datasetPath:actual}).suggestions.length);
        delete Object.values(Object.values(data.championData)[0].statsByRole)[0].matchup;
        fs.writeFileSync(actual,JSON.stringify(data));
        assert.throws(()=>run({datasetPath:actual}),/缺少/);
    } finally {fs.rmSync(folder,{recursive:true});}
});
test('unknown public roles are explicitly inferred and locked roles can be compared',()=>{
    const result=run({datasetPath,ally:[{role:0,championKey:'266'},{role:2,championKey:'103'}],
        unknownEnemy:['99','12'],role:2,replaceRole:true,bans:['81']});
    assert.equal(result.inferred.length,2);
    assert.equal(new Set(result.teams.enemy.map(p=>p.role)).size,2);
    assert.ok(result.suggestions.length);
    assert.ok(result.suggestions.every(s=>s.role===2 && !['266','99','12','81'].includes(s.championKey)));
    assert.ok(result.suggestions.some(s=>s.championKey==='103'));
});
