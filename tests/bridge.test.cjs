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
test('unknown ally champions are inferred into free roles without duplicates',()=>{
    const result=run({datasetPath,unknownAlly:['64','12'],role:1});
    assert.equal(result.inferred.length,2);
    assert.equal(new Set(result.teams.ally.map(p=>p.role)).size,2);
    assert.equal(new Set(result.teams.ally.map(p=>p.championKey)).size,2);
    assert.deepEqual(new Set(result.inferred.map(p=>p.side)),new Set(['ally']));
    assert.ok(result.teams.ally.every(p=>['64','12'].includes(p.championKey)));
});
test('owned pool restricts suggestions and replaceRole frees the replaced pick',()=>{
    const result=run({datasetPath,ally:[{role:2,championKey:'103'}],enemy:[],bans:[],
        role:2,replaceRole:true,owned:['103','12','81']});
    assert.ok(result.suggestions.length);
    assert.ok(result.suggestions.every(s=>['103','12','81'].includes(s.championKey)));
    assert.ok(result.suggestions.some(s=>s.championKey==='103'));
    const locked=run({datasetPath,ally:[{role:2,championKey:'103'}],enemy:[],bans:[],owned:['12','81']});
    assert.ok(locked.suggestions.every(s=>!['103'].includes(s.championKey)||s.role!==2));
});
test('outputs describe coverage, bans and timing without leaking inputs',()=>{
    const result=run({datasetPath,ally:[{role:0,championKey:'266'}],enemy:[{role:2,championKey:'103'}],bans:['99']});
    assert.equal(typeof result.coverage.matchup,'boolean');
    assert.equal(typeof result.coverage.synergy,'boolean');
    assert.ok(Array.isArray(result.bans));
    assert.ok(result.bans.every(b=>!['266','103','99'].includes(b.championKey)));
    assert.equal(result.timing.length,5);
    assert.ok(result.timing.every(v=>Number.isFinite(v)));
    assert.equal(result.source,'DraftGap');
});
test('rejects incomplete datasets and more unknown champions than free roles',()=>{
    const folder=fs.mkdtempSync(path.join(os.tmpdir(),'seraphine-invalid-'));
    try {
        const data=JSON.parse(fs.readFileSync(datasetPath,'utf8'));
        data.version='';
        const actual=path.join(folder,'invalid.json');
        fs.writeFileSync(actual,JSON.stringify(data));
        assert.throws(()=>run({datasetPath:actual}),/有效/);
        assert.throws(()=>run({datasetPath,unknownAlly:['12','81','54','64','99','103']}),/超过剩余位置/);
    } finally {fs.rmSync(folder,{recursive:true});}
});
test('full roster scaling compares two curves and rejects incomplete teams',()=>{
    const data=JSON.parse(fs.readFileSync(datasetPath,'utf8'));
    const folder=fs.mkdtempSync(path.join(os.tmpdir(),'seraphine-scaling-'));
    const fixture=path.join(folder,'full.json');
    data.championData['900']=data.championData['12'];
    data.championData['901']=data.championData['54'];
    fs.writeFileSync(fixture,JSON.stringify(data));
    const keys=Object.keys(data.championData);
    const input={datasetPath:fixture,timingOnly:true,unknownAlly:keys.slice(0,5),unknownEnemy:keys.slice(5,10)};
    const result=run(input);
    assert.ok(result.scaling);
    assert.equal(result.scaling.ally.length,5);
    assert.deepEqual(result.scaling.enemy,run({...input,unknownAlly:input.unknownEnemy,unknownEnemy:input.unknownAlly}).scaling.ally);
    assert.equal(run({...input,unknownEnemy:[]}).scaling,null);
    fs.rmSync(folder,{recursive:true});
});
