// Adapter around the unmodified, MIT-licensed DraftGap statistical engine.
import { readFileSync } from "node:fs";
import { analyzeDraft } from "../third_party/draftgap/packages/core/src/draft/analysis";
import { getSuggestions } from "../third_party/draftgap/packages/core/src/draft/suggestions";
import { getBanSuggestions } from "../third_party/draftgap/packages/core/src/draft/bans";
import { getTeamDamageDistribution } from "../third_party/draftgap/packages/core/src/damage-distribution/damage-distribution";
import { analyzeDraftExtra } from "../third_party/draftgap/packages/core/src/draft/extra-analysis";
import { Dataset } from "../third_party/draftgap/packages/core/src/models/dataset/Dataset";
import { Role } from "../third_party/draftgap/packages/core/src/models/Role";

export function run(input: any) {
    const dataset: Dataset = JSON.parse(readFileSync(input.datasetPath, "utf8"));
    const full: Dataset = input.fullDatasetPath && input.fullDatasetPath !== input.datasetPath
        ? JSON.parse(readFileSync(input.fullDatasetPath, "utf8")) : dataset;
    for (const data of new Set([dataset, full])) {
        if (!data.version || !data.date || !data.championData || !Object.keys(data.championData).length)
            throw new Error("需要有效的 DraftGap 统计数据");
        for (const champion of Object.values(data.championData))
            for (const stats of Object.values(champion.statsByRole))
                if (!stats.matchup || !stats.synergy || !stats.damageProfile || !stats.statsByTime)
                    throw new Error("数据集缺少 v5 统计字段");
        // Published datasets already have rank bias removed by the upstream pipeline.
    }
    const warnings: string[] = [];
    function teamOf(entries: any[] = []) {
        const team = new Map<Role, string>();
        const used = new Set<string>();
        for (const entry of entries) {
            if (!Number.isInteger(entry.role) || entry.role < 0 || entry.role > 4)
                throw new Error("位置必须是 0–4");
            const key = String(entry.championKey);
            if (!dataset.championData[key]) { warnings.push(`数据集中没有英雄 ${key}`); continue; }
            if (team.has(entry.role) || used.has(key)) throw new Error("队伍中位置或英雄重复");
            team.set(entry.role, key); used.add(key);
        }
        return team;
    }
    const ally = teamOf(input.ally), enemy = teamOf(input.enemy);
    const inferred: any[] = [];
    function infer(team: Map<Role, string>, unknown: any[], side: string) {
        const keys = [...new Set((unknown ?? []).map(String))].filter(key => dataset.championData[key] && ![...team.values()].includes(key));
        const roles = [0, 1, 2, 3, 4].filter(role => !team.has(role));
        if (keys.length > roles.length) throw new Error("队伍英雄数量超过剩余位置");
        let best = -Infinity, assignment: number[] = [];
        function search(index: number, left: number[], picked: number[], score: number) {
            if (index === keys.length) { if (score > best) { best = score; assignment = picked; } return; }
            const champion = full.championData[keys[index]] ?? dataset.championData[keys[index]];
            const total = Object.values(champion.statsByRole).reduce((sum, stats) => sum + (stats.games || 0), 0);
            for (const role of left) search(index + 1, left.filter(r => r !== role), [...picked, role],
                score + Math.log(((champion.statsByRole[role]?.games || 0) + 1) / (total + 5)));
        }
        search(0, roles, [], 0);
        keys.forEach((key, i) => { team.set(assignment[i], key); inferred.push({side, championKey: key, role: assignment[i]}); });
    }
    infer(ally, input.unknownAlly, "ally");
    infer(enemy, input.unknownEnemy, "enemy");
    if ([...ally.values()].some(key => [...enemy.values()].includes(key)))
        throw new Error("双方英雄重复（仅支持召唤师峡谷常规选人）");
    const config = {ignoreChampionWinrates: false, riskLevel: "medium" as const, minGames: 100};
    if (input.timingOnly) {
        const covered = [ally, enemy].every(team => team.size === 5 && [...team].every(([role, key]) => {
            const stats = full.championData[key]?.statsByRole[role];
            return stats && stats.statsByTime.length >= 5 && stats.statsByTime.slice(0, 5).every(t => t.games > 0);
        }));
        if (!covered) return {scaling: null};
        const curve = (a: Map<Role, string>, b: Map<Role, string>) =>
            analyzeDraftExtra(dataset, full, a, b, config).ratingByTime.map(t => t.totalRating);
        return {scaling: {ally: curve(ally, enemy), enemy: curve(enemy, ally)}, inferred};
    }
    const unavailable = new Set<string>([...(input.bans ?? []).map(String),
        ...(input.unavailable ?? []).map(String), ...ally.values(), ...enemy.values()]);
    const owned = input.owned ? new Set(input.owned.map(String)) : null;
    const name = (key: string) => dataset.championData[key]?.i18n?.zh_CN?.name ?? dataset.championData[key]?.name ?? key;
    const candidates = new Map(ally);
    if (input.replaceRole && input.role !== undefined) {
        const previous = candidates.get(input.role);
        candidates.delete(input.role);
        if (previous) unavailable.delete(previous);
    }
    const allSuggestions = getSuggestions(dataset, full, candidates, new Map(enemy), config);
    const suggestions = allSuggestions.filter(s => !unavailable.has(s.championKey)
        && (input.role === undefined || s.role === input.role)
        && (!owned || owned.has(s.championKey))).slice(0, 10).map(s => ({
            championKey: s.championKey, name: name(s.championKey), role: s.role,
            winrate: s.draftResult.winrate,
            games: dataset.championData[s.championKey].statsByRole[s.role].games,
            championWinrate: dataset.championData[s.championKey].statsByRole[s.role].wins /
                dataset.championData[s.championKey].statsByRole[s.role].games,
            reasons: {champions: s.draftResult.allyChampionRating.championResults.find(c => c.championKey === s.championKey)?.rating ?? 0,
                synergy: s.draftResult.allyDuoRating.duoResults.filter(c => c.championKeyA === s.championKey || c.championKeyB === s.championKey).reduce((sum, c) => sum + c.rating, 0),
                matchup: s.draftResult.matchupRating.matchupResults.filter(c => c.championKeyA === s.championKey).reduce((sum, c) => sum + c.rating, 0)},
            pairings: s.draftResult.allyDuoRating.duoResults.filter(c => (c.championKeyA === s.championKey || c.championKeyB === s.championKey) && c.games > 0).sort((a,b) => b.rating - a.rating),
            counters: s.draftResult.matchupRating.matchupResults.filter(c => c.championKeyA === s.championKey && c.games > 0).sort((a,b) => b.rating - a.rating),
        }));
    const enemySuggestions = getSuggestions(dataset, full, new Map(enemy), new Map(ally), config);
    return {
        source: "DraftGap", date: dataset.date, fullDate: full.date, patch: dataset.version, warnings, inferred,
        teams: {ally: [...ally].map(([role, championKey]) => ({role, championKey})),
                enemy: [...enemy].map(([role, championKey]) => ({role, championKey}))},
        coverage: {matchup: Object.values(full.championData).some(c => Object.values(c.statsByRole).some(s => Object.values(s.matchup).some(m => Object.keys(m).length > 0))),
                   synergy: Object.values(full.championData).some(c => Object.values(c.statsByRole).some(s => Object.values(s.synergy).some(m => Object.keys(m).length > 0)))},
        estimate: analyzeDraft(dataset, full, ally, enemy, config).winrate,
        suggestions,
        bans: getBanSuggestions(full, enemySuggestions, unavailable).slice(0, 5)
            .map(s => ({...s, name: name(s.championKey)})),
        damage: getTeamDamageDistribution(full, ally),
        timing: analyzeDraftExtra(dataset, full, ally, enemy, config).ratingByTime
            .map(t => t.totalRating),
    };
}

if (require.main === module) {
    try { process.stdout.write(JSON.stringify(run(JSON.parse(readFileSync(0, "utf8"))))); }
    catch (error) { process.stderr.write(String(error)); process.exitCode = 1; }
}
