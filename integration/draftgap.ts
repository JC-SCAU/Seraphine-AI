// Adapter around the unmodified, MIT-licensed DraftGap statistical engine.
import { readFileSync } from "node:fs";
import { analyzeDraft } from "../third_party/draftgap/packages/core/src/draft/analysis";
import { getSuggestions } from "../third_party/draftgap/packages/core/src/draft/suggestions";
import { getBanSuggestions } from "../third_party/draftgap/packages/core/src/draft/bans";
import { getTeamDamageDistribution } from "../third_party/draftgap/packages/core/src/damage-distribution/damage-distribution";
import { analyzeDraftExtra } from "../third_party/draftgap/packages/core/src/draft/extra-analysis";
import { Dataset, removeRankBias } from "../third_party/draftgap/packages/core/src/models/dataset/Dataset";
import { Role } from "../third_party/draftgap/packages/core/src/models/Role";

export function run(input: any) {
    const dataset: Dataset = JSON.parse(readFileSync(input.datasetPath, "utf8"));
    const full: Dataset = input.fullDatasetPath && input.fullDatasetPath !== input.datasetPath
        ? JSON.parse(readFileSync(input.fullDatasetPath, "utf8")) : dataset;
    for (const data of new Set([dataset, full])) {
        if (data.version !== "5" || !data.championData || !Object.keys(data.championData).length)
            throw new Error("需要 DraftGap v5 数据集");
        removeRankBias(data);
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
    if ([...ally.values()].some(key => [...enemy.values()].includes(key)))
        throw new Error("双方英雄重复（仅支持召唤师峡谷常规选人）");
    const config = {ignoreChampionWinrates: false, riskLevel: "medium" as const, minGames: 100};
    const unavailable = new Set<string>([...(input.bans ?? []).map(String),
        ...(input.unavailable ?? []).map(String), ...ally.values(), ...enemy.values()]);
    const owned = input.owned ? new Set(input.owned.map(String)) : null;
    const name = (key: string) => dataset.championData[key]?.i18n?.zh_CN?.name ?? dataset.championData[key]?.name ?? key;
    const allSuggestions = getSuggestions(dataset, full, new Map(ally), new Map(enemy), config);
    const suggestions = allSuggestions.filter(s => !unavailable.has(s.championKey)
        && (input.role === undefined || s.role === input.role)
        && (!owned || owned.has(s.championKey))).slice(0, 10).map(s => ({
            championKey: s.championKey, name: name(s.championKey), role: s.role,
            winrate: s.draftResult.winrate,
            games: dataset.championData[s.championKey].statsByRole[s.role].games,
            reasons: {champions: s.draftResult.allyChampionRating.totalRating,
                synergy: s.draftResult.allyDuoRating.totalRating,
                matchup: s.draftResult.matchupRating.totalRating},
        }));
    const enemySuggestions = getSuggestions(dataset, full, new Map(enemy), new Map(ally), config);
    return {
        source: "DraftGap", date: dataset.date, warnings,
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
