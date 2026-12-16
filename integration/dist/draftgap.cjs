var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

// integration/draftgap.ts
var draftgap_exports = {};
__export(draftgap_exports, {
  run: () => run
});
module.exports = __toCommonJS(draftgap_exports);
var import_node_fs = require("node:fs");

// third_party/draftgap/packages/core/src/models/dataset/ChampionRoleData.ts
function defaultChampionRoleData() {
  return {
    games: 0,
    wins: 0,
    matchup: [0, 1, 2, 3, 4].reduce(
      (acc, role) => ({ ...acc, [role]: {} }),
      {}
    ),
    synergy: [0, 1, 2, 3, 4].reduce(
      (acc, role) => ({ ...acc, [role]: {} }),
      {}
    ),
    damageProfile: {
      magic: 0,
      physical: 0,
      true: 0
    },
    statsByTime: Array.from({ length: 7 }, () => ({
      wins: 0,
      games: 0
    }))
  };
}

// third_party/draftgap/packages/core/src/rating/ratings.ts
function ratingToWinrate(d) {
  return 1 / (1 + Math.pow(10, -d / 400));
}
function winrateToRating(w) {
  return -400 * Math.log10(1 / w - 1);
}

// third_party/draftgap/packages/core/src/risk/risk-level.ts
var priorGamesByRiskLevel = {
  "very-low": 3e3,
  low: 2e3,
  medium: 1e3,
  high: 500,
  "very-high": 250
};

// third_party/draftgap/packages/core/src/stats.ts
function addStats(...stats) {
  let wins = 0;
  let games = 0;
  for (const stat of stats) {
    wins += stat.wins;
    games += stat.games;
  }
  return {
    wins,
    games
  };
}
function divideStats(stats, number) {
  return {
    wins: stats.wins / number,
    games: stats.games / number
  };
}
function averageStats(...stats) {
  return divideStats(addStats(...stats), stats.length);
}

// third_party/draftgap/packages/core/src/draft/utils.ts
function getStats(dataset, championKey, role, type, matchupDuoRole, matchupDuoChampionKey) {
  if (!type) {
    return dataset.championData[championKey]?.statsByRole[role] ?? {
      wins: 0,
      games: 0
    };
  }
  if (type === "matchup") {
    matchupDuoRole = matchupDuoRole;
    matchupDuoChampionKey = matchupDuoChampionKey;
    return dataset.championData[championKey]?.statsByRole[role]?.matchup[matchupDuoRole][matchupDuoChampionKey] ?? {
      wins: 0,
      games: 0
    };
  } else {
    matchupDuoRole = matchupDuoRole;
    matchupDuoChampionKey = matchupDuoChampionKey;
    return dataset.championData[championKey]?.statsByRole[role].synergy[matchupDuoRole][matchupDuoChampionKey] ?? {
      wins: 0,
      games: 0
    };
  }
}

// third_party/draftgap/packages/core/src/draft/analysis.ts
function analyzeDraft(dataset, fullDataset, team, enemy, config) {
  const priorGames = priorGamesByRiskLevel[config.riskLevel];
  const allyChampionRating = !config.ignoreChampionWinrates ? analyzeChampions(dataset, fullDataset, team, priorGames) : { totalRating: 0, winrate: 0, championResults: [] };
  const enemyChampionRating = !config.ignoreChampionWinrates ? analyzeChampions(dataset, fullDataset, enemy, priorGames) : { totalRating: 0, winrate: 0, championResults: [] };
  const allyDuoRating = analyzeDuos(fullDataset, team, priorGames);
  const enemyDuoRating = analyzeDuos(fullDataset, enemy, priorGames);
  const matchupRating = analyzeMatchups(fullDataset, team, enemy, priorGames);
  const totalRating = allyChampionRating.totalRating + allyDuoRating.totalRating + matchupRating.totalRating - enemyChampionRating.totalRating - enemyDuoRating.totalRating;
  const winrate = ratingToWinrate(totalRating);
  return {
    allyChampionRating,
    enemyChampionRating,
    allyDuoRating,
    enemyDuoRating,
    matchupRating,
    totalRating,
    winrate
  };
}
function analyzeChampions(dataset, synergyMatchupDataset, team, priorGames) {
  const championResults = [];
  let totalRating = 0;
  for (const [role, championKey] of team) {
    const championResult = analyzeChampion(
      dataset,
      synergyMatchupDataset,
      role,
      championKey,
      priorGames
    );
    championResults.push(championResult);
    totalRating += championResult.rating;
  }
  return {
    championResults,
    totalRating
  };
}
function analyzeChampion(dataset, fullDataset, role, championKey, priorGames) {
  const championData = dataset.championData[championKey];
  const roleData = championData.statsByRole[role];
  const fullChampionData = fullDataset.championData[championKey] ?? {
    ...championData,
    statsByRole: {
      0: defaultChampionRoleData(),
      1: defaultChampionRoleData(),
      2: defaultChampionRoleData(),
      3: defaultChampionRoleData(),
      4: defaultChampionRoleData()
    }
  };
  const fullChampionRoleData = fullChampionData.statsByRole[role];
  const fullChampionRoleWinrate = fullChampionRoleData.games === 0 ? 0.5 : fullChampionRoleData.wins / fullChampionRoleData.games;
  const stats = addStats(
    {
      wins: roleData.wins,
      games: roleData.games
    },
    // Scale prior stats by winrate of expected rating, as we expect the champion to have a similar winrate to the expected rating
    // We estimate the expected rating to be the rank winrate
    {
      wins: priorGames * fullChampionRoleWinrate,
      games: priorGames
    }
    // TOOD: if 30 days has no games, add other prior games
  );
  const rating = winrateToRating(stats.wins / stats.games);
  return {
    role,
    championKey,
    rating,
    wins: roleData.wins,
    games: roleData.games
  };
}
function analyzeDuos(dataset, team, priorGames) {
  const teamEntries = Array.from(team.entries()).sort((a, b) => a[0] - b[0]);
  const duoResults = [];
  let totalRating = 0;
  for (let i = 0; i < teamEntries.length; i++) {
    for (let j = i + 1; j < teamEntries.length; j++) {
      const [role, championKey] = teamEntries[i];
      const [role2, championKey2] = teamEntries[j];
      const roleStats = getStats(dataset, championKey, role);
      const champion2RoleStats = getStats(dataset, championKey2, role2);
      const expectedRating = winrateToRating(
        roleStats.games === 0 ? 0.5 : roleStats.wins / roleStats.games
      ) + winrateToRating(
        champion2RoleStats.games === 0 ? 0.5 : champion2RoleStats.wins / champion2RoleStats.games
      );
      const expectedWinrate = ratingToWinrate(expectedRating);
      const duoStats = getStats(
        dataset,
        championKey,
        role,
        "duo",
        role2,
        championKey2
      );
      const champion2DuoStats = getStats(
        dataset,
        championKey2,
        role2,
        "duo",
        role,
        championKey
      );
      const combinedStats = averageStats(duoStats, champion2DuoStats);
      const adjustedStats = addStats(combinedStats, {
        wins: priorGames * expectedWinrate,
        games: priorGames
      });
      const winrate = adjustedStats.wins / adjustedStats.games;
      const actualRating = winrateToRating(winrate);
      const rating = actualRating - expectedRating;
      duoResults.push({
        roleA: role,
        championKeyA: championKey,
        roleB: role2,
        championKeyB: championKey2,
        rating,
        wins: ratingToWinrate(
          winrateToRating(
            combinedStats.wins / combinedStats.games
          ) - expectedRating
        ) * combinedStats.games,
        games: combinedStats.games
      });
      totalRating += rating;
    }
  }
  return {
    duoResults,
    totalRating
  };
}
function analyzeMatchups(dataset, team, enemy, priorGames) {
  const matchupResults = [];
  let totalRating = 0;
  for (const [allyRole, allyChampionKey] of team) {
    for (const [enemyRole, enemyChampionKey] of enemy) {
      const roleStats = getStats(dataset, allyChampionKey, allyRole);
      const enemyRoleStats = getStats(
        dataset,
        enemyChampionKey,
        enemyRole
      );
      const expectedRating = winrateToRating(
        roleStats.games === 0 ? 0.5 : roleStats.wins / roleStats.games
      ) - winrateToRating(
        enemyRoleStats.games === 0 ? 0.5 : enemyRoleStats.wins / enemyRoleStats.games
      );
      const expectedWinrate = ratingToWinrate(expectedRating);
      const matchupStats = getStats(
        dataset,
        allyChampionKey,
        allyRole,
        "matchup",
        enemyRole,
        enemyChampionKey
      );
      const enemyMatchupStats = getStats(
        dataset,
        enemyChampionKey,
        enemyRole,
        "matchup",
        allyRole,
        allyChampionKey
      );
      const enemyLosses = enemyMatchupStats.games - enemyMatchupStats.wins;
      const wins = (matchupStats.wins + enemyLosses) / 2;
      const games = (matchupStats.games + enemyMatchupStats.games) / 2;
      const adjustedStats = addStats(
        {
          wins,
          games
        },
        {
          wins: priorGames * expectedWinrate,
          games: priorGames
        }
      );
      const winrate = adjustedStats.wins / adjustedStats.games;
      const actualRating = winrateToRating(winrate);
      const rating = actualRating - expectedRating;
      matchupResults.push({
        roleA: allyRole,
        championKeyA: allyChampionKey,
        roleB: enemyRole,
        championKeyB: enemyChampionKey,
        rating,
        wins: ratingToWinrate(
          winrateToRating(wins / games) - expectedRating
        ) * games,
        games
      });
      totalRating += rating;
    }
  }
  return {
    matchupResults,
    totalRating
  };
}

// third_party/draftgap/packages/core/src/models/Role.ts
var Role = {
  Top: 0,
  Jungle: 1,
  Middle: 2,
  Bottom: 3,
  Support: 4
};
var ROLES = [0, 1, 2, 3, 4];
var displayNameByRole = {
  [Role.Top]: "Top",
  [Role.Jungle]: "Jungle",
  [Role.Middle]: "Middle",
  [Role.Bottom]: "Bottom",
  [Role.Support]: "Support"
};

// third_party/draftgap/packages/core/src/draft/suggestions.ts
function getSuggestions(dataset, synergyMatchupDataset, team, enemy, config) {
  const remainingRoles = ROLES.filter((role) => !team.has(role));
  const enemyChampions = new Set(enemy.values());
  const allyChampions = new Set(team.values());
  const suggestions = [];
  for (const championKey of Object.keys(dataset.championData)) {
    if (enemyChampions.has(championKey) || allyChampions.has(championKey))
      continue;
    for (const role of remainingRoles) {
      if (team.has(role)) continue;
      if (getStats(synergyMatchupDataset, championKey, role).games / 30 * 7 < config.minGames)
        continue;
      team.set(role, championKey);
      const draftResult = analyzeDraft(
        dataset,
        synergyMatchupDataset,
        team,
        enemy,
        config
      );
      team.delete(role);
      suggestions.push({
        championKey,
        role,
        draftResult
      });
    }
  }
  return suggestions.sort(
    (a, b) => b.draftResult.winrate - a.draftResult.winrate
  );
}

// third_party/draftgap/packages/core/src/draft/bans.ts
var MIN_ROLE_THREAT = 5e-5;
function getBanSuggestions(dataset, enemySuggestions, unavailable, role) {
  const suggestionsByRole = /* @__PURE__ */ new Map();
  for (const s of enemySuggestions) {
    if (unavailable.has(s.championKey)) continue;
    if (role !== void 0 && s.role !== role) continue;
    suggestionsByRole.set(s.role, [
      ...suggestionsByRole.get(s.role) ?? [],
      s
    ]);
  }
  const threatsByChampion = /* @__PURE__ */ new Map();
  for (const [role2, suggestions] of suggestionsByRole) {
    const games = suggestions.map(
      (s) => getStats(dataset, s.championKey, role2).games
    );
    const totalGames = games.reduce((sum, g) => sum + g, 0);
    if (totalGames === 0) continue;
    const expectedWinrate = suggestions.reduce(
      (sum, s, i) => sum + games[i] / totalGames * s.draftResult.winrate,
      0
    );
    suggestions.forEach((s, i) => {
      const probability = games[i] / totalGames;
      const delta = s.draftResult.winrate - expectedWinrate;
      threatsByChampion.set(s.championKey, [
        ...threatsByChampion.get(s.championKey) ?? [],
        { role: role2, probability, delta, threat: probability * delta }
      ]);
    });
  }
  const banSuggestions = [];
  for (const [championKey, threats] of threatsByChampion) {
    threats.sort((a, b) => b.threat - a.threat);
    const mainThreats = threats.filter((t) => t.threat >= MIN_ROLE_THREAT);
    banSuggestions.push({
      championKey,
      score: threats.reduce((sum, t) => sum + Math.max(0, t.threat), 0),
      threats: mainThreats.length > 0 ? mainThreats : threats.slice(0, 1)
    });
  }
  return banSuggestions.sort((a, b) => b.score - a.score);
}

// third_party/draftgap/packages/core/src/damage-distribution/damage-distribution.ts
function getTeamDamageDistribution(dataset, team) {
  const damageDistribution = {
    magic: 0,
    physical: 0,
    true: 0
  };
  for (const [role, championKey] of team.entries()) {
    const champion = dataset.championData[championKey];
    const championRoleData = champion.statsByRole[role];
    damageDistribution.magic += championRoleData.damageProfile.magic;
    damageDistribution.physical += championRoleData.damageProfile.physical;
    damageDistribution.true += championRoleData.damageProfile.true;
  }
  return damageDistribution;
}

// third_party/draftgap/packages/core/src/draft/extra-analysis.ts
function analyzeDraftExtra(dataset, fullDataset, team, enemy, config) {
  const priorGames = priorGamesByRiskLevel[config.riskLevel];
  const ally = [...team.entries()];
  const teamChampions = ally.map(
    ([role, champion]) => fullDataset.championData[champion]?.statsByRole[role] ?? defaultChampionRoleData()
  );
  return {
    ratingByTime: Array.from({ length: 5 }).map((_, i) => {
      const championTimeRatings = teamChampions.map((champion) => {
        const championTime = champion.statsByTime[i];
        const baseChampionStats = addStats(champion, {
          games: priorGames,
          wins: priorGames * 0.5
        });
        const baseChampionWinrate = baseChampionStats.wins / baseChampionStats.games;
        const baseChampionRating = winrateToRating(baseChampionWinrate);
        const championStats = addStats(championTime, {
          games: priorGames,
          wins: priorGames * baseChampionWinrate
        });
        const championTimeRating = winrateToRating(
          championStats.wins / championStats.games
        );
        return championTimeRating - baseChampionRating;
      });
      const totalRating = championTimeRatings.reduce(
        (acc, rating) => acc + rating,
        0
      );
      return {
        championResults: championTimeRatings.map((rating, i2) => ({
          championKey: ally[i2][1],
          role: ally[i2][0],
          rating
        })),
        totalRating
      };
    })
  };
}

// integration/draftgap.ts
function run(input) {
  const dataset = JSON.parse((0, import_node_fs.readFileSync)(input.datasetPath, "utf8"));
  const full = input.fullDatasetPath && input.fullDatasetPath !== input.datasetPath ? JSON.parse((0, import_node_fs.readFileSync)(input.fullDatasetPath, "utf8")) : dataset;
  for (const data of /* @__PURE__ */ new Set([dataset, full])) {
    if (!data.version || !data.date || !data.championData || !Object.keys(data.championData).length)
      throw new Error("\u9700\u8981\u6709\u6548\u7684 DraftGap \u7EDF\u8BA1\u6570\u636E");
    for (const champion of Object.values(data.championData))
      for (const stats of Object.values(champion.statsByRole))
        if (!stats.matchup || !stats.synergy || !stats.damageProfile || !stats.statsByTime)
          throw new Error("\u6570\u636E\u96C6\u7F3A\u5C11 v5 \u7EDF\u8BA1\u5B57\u6BB5");
  }
  const warnings = [];
  function teamOf(entries = []) {
    const team = /* @__PURE__ */ new Map();
    const used = /* @__PURE__ */ new Set();
    for (const entry of entries) {
      if (!Number.isInteger(entry.role) || entry.role < 0 || entry.role > 4)
        throw new Error("\u4F4D\u7F6E\u5FC5\u987B\u662F 0\u20134");
      const key = String(entry.championKey);
      if (!dataset.championData[key]) {
        warnings.push(`\u6570\u636E\u96C6\u4E2D\u6CA1\u6709\u82F1\u96C4 ${key}`);
        continue;
      }
      if (team.has(entry.role) || used.has(key)) throw new Error("\u961F\u4F0D\u4E2D\u4F4D\u7F6E\u6216\u82F1\u96C4\u91CD\u590D");
      team.set(entry.role, key);
      used.add(key);
    }
    return team;
  }
  const ally = teamOf(input.ally), enemy = teamOf(input.enemy);
  const inferred = [];
  function infer(team, unknown, side) {
    const keys = [...new Set((unknown ?? []).map(String))].filter((key) => dataset.championData[key] && ![...team.values()].includes(key));
    const roles = [0, 1, 2, 3, 4].filter((role) => !team.has(role));
    if (keys.length > roles.length) throw new Error("\u961F\u4F0D\u82F1\u96C4\u6570\u91CF\u8D85\u8FC7\u5269\u4F59\u4F4D\u7F6E");
    let best = -Infinity, assignment = [];
    function search(index, left, picked, score) {
      if (index === keys.length) {
        if (score > best) {
          best = score;
          assignment = picked;
        }
        return;
      }
      const champion = full.championData[keys[index]] ?? dataset.championData[keys[index]];
      const total = Object.values(champion.statsByRole).reduce((sum, stats) => sum + (stats.games || 0), 0);
      for (const role of left) search(
        index + 1,
        left.filter((r) => r !== role),
        [...picked, role],
        score + Math.log(((champion.statsByRole[role]?.games || 0) + 1) / (total + 5))
      );
    }
    search(0, roles, [], 0);
    keys.forEach((key, i) => {
      team.set(assignment[i], key);
      inferred.push({ side, championKey: key, role: assignment[i] });
    });
  }
  infer(ally, input.unknownAlly, "ally");
  infer(enemy, input.unknownEnemy, "enemy");
  if ([...ally.values()].some((key) => [...enemy.values()].includes(key)))
    throw new Error("\u53CC\u65B9\u82F1\u96C4\u91CD\u590D\uFF08\u4EC5\u652F\u6301\u53EC\u5524\u5E08\u5CE1\u8C37\u5E38\u89C4\u9009\u4EBA\uFF09");
  const config = { ignoreChampionWinrates: false, riskLevel: "medium", minGames: 100 };
  if (input.timingOnly) {
    const covered = [ally, enemy].every((team) => team.size === 5 && [...team].every(([role, key]) => {
      const stats = full.championData[key]?.statsByRole[role];
      return stats && stats.statsByTime.length >= 5 && stats.statsByTime.slice(0, 5).every((t) => t.games > 0);
    }));
    if (!covered) return { scaling: null };
    const curve = (a, b) => analyzeDraftExtra(dataset, full, a, b, config).ratingByTime.map((t) => t.totalRating);
    return { scaling: { ally: curve(ally, enemy), enemy: curve(enemy, ally) }, inferred };
  }
  const unavailable = /* @__PURE__ */ new Set([
    ...(input.bans ?? []).map(String),
    ...(input.unavailable ?? []).map(String),
    ...ally.values(),
    ...enemy.values()
  ]);
  const owned = input.owned ? new Set(input.owned.map(String)) : null;
  const name = (key) => dataset.championData[key]?.i18n?.zh_CN?.name ?? dataset.championData[key]?.name ?? key;
  const candidates = new Map(ally);
  if (input.replaceRole && input.role !== void 0) {
    const previous = candidates.get(input.role);
    candidates.delete(input.role);
    if (previous) unavailable.delete(previous);
  }
  const allSuggestions = getSuggestions(dataset, full, candidates, new Map(enemy), config);
  const suggestions = allSuggestions.filter((s) => !unavailable.has(s.championKey) && (input.role === void 0 || s.role === input.role) && (!owned || owned.has(s.championKey))).slice(0, 10).map((s) => ({
    championKey: s.championKey,
    name: name(s.championKey),
    role: s.role,
    winrate: s.draftResult.winrate,
    games: dataset.championData[s.championKey].statsByRole[s.role].games,
    championWinrate: dataset.championData[s.championKey].statsByRole[s.role].wins / dataset.championData[s.championKey].statsByRole[s.role].games,
    reasons: {
      champions: s.draftResult.allyChampionRating.championResults.find((c) => c.championKey === s.championKey)?.rating ?? 0,
      synergy: s.draftResult.allyDuoRating.duoResults.filter((c) => c.championKeyA === s.championKey || c.championKeyB === s.championKey).reduce((sum, c) => sum + c.rating, 0),
      matchup: s.draftResult.matchupRating.matchupResults.filter((c) => c.championKeyA === s.championKey).reduce((sum, c) => sum + c.rating, 0)
    },
    pairings: s.draftResult.allyDuoRating.duoResults.filter((c) => (c.championKeyA === s.championKey || c.championKeyB === s.championKey) && c.games > 0).sort((a, b) => b.rating - a.rating),
    counters: s.draftResult.matchupRating.matchupResults.filter((c) => c.championKeyA === s.championKey && c.games > 0).sort((a, b) => b.rating - a.rating)
  }));
  const enemySuggestions = getSuggestions(dataset, full, new Map(enemy), new Map(ally), config);
  return {
    source: "DraftGap",
    date: dataset.date,
    fullDate: full.date,
    patch: dataset.version,
    warnings,
    inferred,
    teams: {
      ally: [...ally].map(([role, championKey]) => ({ role, championKey })),
      enemy: [...enemy].map(([role, championKey]) => ({ role, championKey }))
    },
    coverage: {
      matchup: Object.values(full.championData).some((c) => Object.values(c.statsByRole).some((s) => Object.values(s.matchup).some((m) => Object.keys(m).length > 0))),
      synergy: Object.values(full.championData).some((c) => Object.values(c.statsByRole).some((s) => Object.values(s.synergy).some((m) => Object.keys(m).length > 0)))
    },
    estimate: analyzeDraft(dataset, full, ally, enemy, config).winrate,
    suggestions,
    bans: getBanSuggestions(full, enemySuggestions, unavailable).slice(0, 5).map((s) => ({ ...s, name: name(s.championKey) })),
    damage: getTeamDamageDistribution(full, ally),
    timing: analyzeDraftExtra(dataset, full, ally, enemy, config).ratingByTime.map((t) => t.totalRating)
  };
}
if (require.main === module) {
  try {
    process.stdout.write(JSON.stringify(run(JSON.parse((0, import_node_fs.readFileSync)(0, "utf8")))));
  } catch (error) {
    process.stderr.write(String(error));
    process.exitCode = 1;
  }
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  run
});
