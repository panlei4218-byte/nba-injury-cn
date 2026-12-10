const statuses = {
  Out: '缺阵', Doubtful: '大概率缺阵', Questionable: '出战成疑',
  Probable: '大概率出战', Available: '可出战'
};
const dateChoice = document.querySelector('#official-date');
const gameChoice = document.querySelector('#official-game');
const reportTable = document.querySelector('#official-content');
let reportData;
function reportError() {
  reportTable.className = 'error';
  reportTable.textContent = '暂时无法读取官方伤停报告。';
}
function showGame() {
  const game = reportData?.games[Number(gameChoice.value)];
  if (!game) return;
  reportTable.className = 'official-teams';
  const teamStates = {pending:'尚未提交',clear:'球队报告无伤停条目',not_listed:'本版报告未列出该队'};
  reportTable.innerHTML = game.teams.map(team => {
    const rows = team.players.map(player => {
      const name = player.player_zh || player.player_en;
      return `<tr><td data-label="球员">${esc(name)}</td><td data-label="出战状态"><span class="status ${esc(statusClass(player.status_en))}">${esc(statuses[player.status_en] || player.status_en)}</span></td><td data-label="原因">${esc(player.reason_zh || player.reason_en)}</td></tr>`;
    }).join('');
    return `<section class="team"><h2>${esc(team.name_zh || team.name_en)}</h2>${rows ? '<table><thead><tr><th>球员</th><th>出战状态</th><th>原因</th></tr></thead><tbody>' + rows + '</tbody></table>' : '<p class="report-state">' + esc(teamStates[team.state] || '本版报告没有伤停条目') + '</p>'}</section>`;
  }).join('');
}
function updateGames() {
  gameChoice.replaceChildren();
  reportData.games.forEach((game,index) => {
    if (game.game_date === dateChoice.value) {
      const label = game.teams.map(team => team.name_zh || team.name_en).join(' @ ');
      gameChoice.add(new Option(label + (game.time_et ? ' · ' + game.time_et : ''), index));
    }
  });
  showGame();
}
function openReport() {
  reportTable.className = 'empty';
  reportTable.textContent = '正在读取伤病报告…';
  fetch('./data/official-injury-report.json', {cache:'no-store'}).then(r => {
    if (!r.ok) throw Error();
    return r.json();
  }).then(report => {
    reportData = report;
    document.querySelector('#official-updated').textContent = formatDate(report.reported_at);
    const days = [...new Set(report.games.map(game => game.game_date))];
    dateChoice.replaceChildren(...days.map(day => new Option(day, day)));
    updateGames();
  }).catch(reportError);
}
dateChoice.addEventListener('change', updateGames);
gameChoice.addEventListener('change', showGame);
openReport();
