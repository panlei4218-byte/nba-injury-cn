const statuses = {
  Out: '缺阵', Doubtful: '大概率缺阵', Questionable: '出战成疑',
  Probable: '大概率出战', Available: '可出战'
};
const teamIds = new Map(Object.entries({
  ATL:1610612737, BOS:1610612738, CLE:1610612739, NOP:1610612740, CHI:1610612741,
  DAL:1610612742, DEN:1610612743, GSW:1610612744, HOU:1610612745, LAC:1610612746,
  LAL:1610612747, MIA:1610612748, MIL:1610612749, MIN:1610612750, BKN:1610612751,
  NYK:1610612752, ORL:1610612753, IND:1610612754, PHI:1610612755, PHX:1610612756,
  POR:1610612757, SAC:1610612758, SAS:1610612759, OKC:1610612760, TOR:1610612761,
  UTA:1610612762, MEM:1610612763, WAS:1610612764, DET:1610612765, CHA:1610612766
}));
const teamAliases = new Map(Object.entries({BRK:'BKN', PHO:'PHX', NOL:'NOP', UTH:'UTA'}));
const dateChoice = document.querySelector('#official-date');
const gameChoice = document.querySelector('#official-game');
const reportTable = document.querySelector('#official-content');
let reportData;
function reportError(error) {
  console.error('伤停比赛资料读取或显示失败', error);
  reportTable.className = 'error';
  reportTable.textContent = '暂时无法读取官方伤停报告。';
}
function gameLabel(game) {
  const teams = game.teams.map(team => team.name_zh || team.name_en).join(' @ ');
  return teams + (game.time_et ? ' · ' + game.time_et : '');
}
function renderTeams(game) {
  const teamStates = {pending:'尚未提交',clear:'球队报告无伤停条目',not_listed:'本版报告未列出该队'};
  const codes = (game.matchup || '').split('@').map(code => code.trim().toUpperCase());
  return game.teams.map((team, index) => {
    const code = teamAliases.get(codes[index]) || codes[index];
    const id = teamIds.get(code);
    const logo = id ? `<img class="team-logo" src="https://cdn.nba.com/logos/nba/${id}/primary/L/logo.svg" alt="" width="30" height="30" decoding="async" loading="lazy">` : '';
    const rows = team.players.map(player => {
      const name = player.player_zh || player.player_en;
      const important = player.important === true
        ? '<span class="important-player">（重要）</span>' : '';
      return `<tr><td data-label="球员">${esc(name)}${important}</td><td data-label="出战状态"><span class="status ${esc(statusClass(player.status_en))}">${esc(statuses[player.status_en] || player.status_en)}</span></td><td data-label="原因">${esc(player.reason_zh || player.reason_en)}</td></tr>`;
    }).join('');
    return `<section class="team"><h4>${logo}<span>${esc(team.name_zh || team.name_en)}</span></h4>${rows ? '<table><thead><tr><th>球员</th><th>出战状态</th><th>原因</th></tr></thead><tbody>' + rows + '</tbody></table>' : '<p class="report-state">' + esc(teamStates[team.state] || '本版报告没有伤停条目') + '</p>'}</section>`;
  }).join('');
}
function showGames() {
  const selected = gameChoice.value;
  const games = reportData.games.filter((game, index) =>
    game.game_date === dateChoice.value && (selected === 'all' || String(index) === selected)
  );
  if (!games.length) {
    reportTable.className = 'empty';
    reportTable.textContent = '本版报告没有所选比赛日的对阵。';
    return;
  }
  reportTable.className = 'official-games';
  reportTable.innerHTML = games.map(game => `<section class="official-game">
    <h3>${esc(gameLabel(game))}</h3>
    <div class="official-teams">${renderTeams(game)}</div>
  </section>`).join('');
  for (const logo of reportTable.querySelectorAll('.team-logo')) {
    logo.addEventListener('error', () => logo.remove(), {once:true});
    if (logo.complete && logo.naturalWidth === 0) logo.remove();
  }
}
function updateGames() {
  gameChoice.replaceChildren(new Option('全部比赛', 'all'));
  reportData.games.forEach((game, index) => {
    if (game.game_date === dateChoice.value) {
      gameChoice.add(new Option(gameLabel(game), index));
    }
  });
  showGames();
}
function openReport() {
  reportTable.className = 'empty';
  reportTable.textContent = '正在读取伤病报告…';
  fetch('./data/official-injury-report.json', {cache:'no-store'}).then(r => {
    if (!r.ok) throw Error();
    return r.json();
  }).then(report => {
    reportData = report;
    document.querySelector('#official-updated').textContent =
      report.website_updated_at ? formatDate(report.website_updated_at) : '—';
    const days = [...new Set(report.games.map(game => game.game_date))];
    dateChoice.replaceChildren(...days.map(day => new Option(day, day)));
    updateGames();
  }).catch(reportError);
}
dateChoice.addEventListener('change', updateGames);
gameChoice.addEventListener('change', showGames);
openReport();
