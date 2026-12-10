const statuses = {
  Out: '缺阵', Doubtful: '大概率缺阵', Questionable: '出战成疑',
  Probable: '大概率出战', Available: '可出战'
};
const reasons = {
  'g league - on assignment': '下放发展联盟', 'g league - two-way': '双向合同（发展联盟）',
  'not with team': '未随队', 'return to competition reconditioning': '复出前恢复训练',
  'personal reasons': '个人原因', 'rest': '轮休', 'suspension': '禁赛',
  '5th metatarsal fracture (jones fracture)': '第五跖骨骨折（琼斯骨折）',
  'patellofemoral pain syndrome': '髌股疼痛综合征', 'partially torn hamstring': '腘绳肌部分撕裂',
  'acl repair / surgery': '前交叉韧带修复手术', 'mcl sprain': '内侧副韧带扭伤',
  'mcl tear': '内侧副韧带撕裂', 'plantar fasciitis': '足底筋膜炎',
  'injury management': '伤势管理', 'injury recovery': '伤势恢复', 'face mask': '佩戴面罩',
  'low back': '下背部', 'cervical spine': '颈椎', 'achilles tendon': '跟腱', 'achilles': '跟腱',
  'rotator cuff': '肩袖', 'patellar tendon': '髌腱', 'high ankle': '高位踝关节',
  'great toe': '大脚趾', 'metacarpal': '掌骨', 'ankle': '脚踝', 'knee': '膝盖',
  'elbow': '手肘', 'finger': '手指', 'thumb': '拇指', 'wrist': '手腕', 'hand': '手部',
  'hip': '髋部', 'foot': '脚部', 'toe': '脚趾', 'calf': '小腿', 'heel': '脚跟',
  'hamstring': '腘绳肌', 'adductor': '内收肌', 'shoulder': '肩部', 'meniscus': '半月板',
  'right': '右侧', 'left': '左侧', 'bilateral': '双侧',
  'tightness': '紧绷', 'soreness': '酸痛', 'sprain': '扭伤', 'strain': '拉伤',
  'fracture': '骨折', 'contusion': '挫伤', 'bone bruise': '骨挫伤',
  'surgery': '手术', 'repair': '修复', 'rupture': '断裂', 'tear': '撕裂',
  'arthroscopy': '关节镜手术', 'inflammation': '炎症', 'effusion': '积液',
  'swelling': '肿胀', 'illness': '生病', 'impingement': '撞击', 'splint': '夹板固定',
  'tendinopathy': '肌腱病', 'bursitis': '滑囊炎', 'spasms': '痉挛', 'stress reaction': '应力反应'
};
const escapeRegex = term => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const glossary = new RegExp('(?<![a-z0-9])(?:' + Object.keys(reasons)
  .sort((a,b) => b.length - a.length).map(escapeRegex).join('|') + ')(?![a-z0-9])', 'gi');
function translateReason(input) {
  const text = input.replace(/^Injury\s*\/\s*Illness\s*-\s*/i, '');
  const translated = text.replace(glossary, word => reasons[word.toLowerCase()])
    .replace(/\s*;\s*/g, '；').replace(/\s*\/\s*/g, ' / ')
    .replace(/([\u3400-\u9fff]) +(?=[\u3400-\u9fff])/g, '$1');
  return /[a-z]/i.test(translated) ? input : translated;
}
const official = document.querySelector('#official-report');
const espn = document.querySelector('#espn-report');
const dateChoice = document.querySelector('#official-date');
const gameChoice = document.querySelector('#official-game');
const reportTable = document.querySelector('#official-content');
let reportPromise;
let reportData;
let knownNames = new Map();
function reportError() {
  reportTable.className = 'error';
  reportTable.textContent = '暂时无法读取官方伤停报告。';
  reportPromise = null;
}
function showGame() {
  const game = reportData?.games[Number(gameChoice.value)];
  if (!game) return;
  reportTable.className = 'official-teams';
  const teamStates = {pending:'尚未提交',clear:'球队报告无伤停条目',not_listed:'本版报告未列出该队'};
  reportTable.innerHTML = game.teams.map(team => {
    const rows = team.players.map(player => {
      const name = player.player_zh || knownNames.get(player.player_en.normalize('NFKC').toLowerCase()) || player.player_en;
      return `<tr><td data-label="球员">${esc(name)}</td><td data-label="出战状态"><span class="status ${esc(statusClass(player.status_en))}">${esc(statuses[player.status_en] || player.status_en)}</span></td><td data-label="原因">${esc(translateReason(player.reason_en))}</td></tr>`;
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
  if (reportPromise) return;
  reportTable.className = 'empty';
  reportTable.textContent = '正在读取官方伤停报告…';
  reportPromise = Promise.all([
    fetch('./data/official-injury-report.json', {cache:'no-store'}).then(r => {
      if (!r.ok) throw Error();
      return r.json();
    }),
    espnData.catch(() => ({injuries: []}))
  ]).then(([report, translated]) => {
    reportData = report;
    knownNames = new Map((translated.injuries || []).filter(row => row.player_en && row.player_zh)
      .map(row => [row.player_en.normalize('NFKC').toLowerCase(), row.player_zh]));
    document.querySelector('#official-updated').textContent = formatDate(report.reported_at);
    const pdf = new URL(report.pdf_url);
    if (pdf.protocol === 'https:' && ['ak-static.cms.nba.com','official.nba.com'].includes(pdf.hostname)) {
      document.querySelector('#official-pdf').href = pdf.href;
    }
    const days = [...new Set(report.games.map(game => game.game_date))];
    dateChoice.replaceChildren(...days.map(day => new Option(day, day)));
    updateGames();
  }).catch(reportError);
}
function switchView(showOfficial) {
  official.hidden = !showOfficial;
  espn.hidden = showOfficial;
  document.querySelector('#show-official').setAttribute('aria-pressed', showOfficial);
  document.querySelector('#show-espn').setAttribute('aria-pressed', !showOfficial);
  if (showOfficial) openReport();
}
document.querySelector('#show-official').addEventListener('click', () => switchView(true));
document.querySelector('#show-espn').addEventListener('click', () => switchView(false));
dateChoice.addEventListener('change', updateGames);
gameChoice.addEventListener('change', showGame);
switchView(location.hash === '#official');
