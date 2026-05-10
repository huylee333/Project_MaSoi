// ============================================================
// App.js - UI Logic cho game Ma Sói Online
// ============================================================

// --- State ---
let currentRoomId = null;
let currentPlayers = [];
let isHost = false;
let myRole = null;
let myRoleImage = null;
let myRoleName = null;
let myAlive = true;
let timerInterval = null;
let selectedTarget = null;
let currentVoteCounts = {};

const WOLF_ROLES = ['soi_den', 'soi_nguyen'];

const rolesConfig = {
  soi_den: 0, soi_nguyen: 0, tien_tri: 0,
  bao_ve: 0, phu_thuy: 0, tho_san: 0, nguoi_dan: 0
};

// --- Screen Navigation ---
function showScreen(id) {
  document.querySelectorAll('.screen').forEach(s => s.classList.remove('active'));
  document.getElementById(id).classList.add('active');
}

// --- Toast Notifications ---
function showToast(message, type = 'info') {
  const container = document.getElementById('toast-container');
  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => { toast.style.opacity = '0'; toast.style.transform = 'translateX(100px)'; toast.style.transition = 'all .4s'; }, 3000);
  setTimeout(() => toast.remove(), 3500);
}

// --- Timer ---
function startTimer(seconds, onEnd) {
  clearInterval(timerInterval);
  const el = document.getElementById('game-timer');
  let remaining = seconds;
  el.textContent = remaining + 's';
  timerInterval = setInterval(() => {
    remaining--;
    el.textContent = remaining + 's';
    if (remaining <= 5) el.classList.add('pulse');
    if (remaining <= 0) { clearInterval(timerInterval); el.classList.remove('pulse'); el.textContent = ''; if (onEnd) onEnd(); }
  }, 1000);
}

function stopTimer() { clearInterval(timerInterval); document.getElementById('game-timer').textContent = ''; document.getElementById('game-timer').classList.remove('pulse'); }

// --- Add Log ---
function addLog(msg) {
  const log = document.getElementById('game-log');
  const entry = document.createElement('div');
  entry.className = 'log-entry fade-in';
  entry.textContent = msg;
  log.prepend(entry);
}

// ============================================================
// LOBBY HANDLERS
// ============================================================
function handleCreateRoom() {
  const name = document.getElementById('player-name').value.trim();
  if (!name) { showToast('Vui lòng nhập tên!', 'error'); return; }
  emitCreateRoom(name);
}

function handleJoinRoom() {
  const name = document.getElementById('player-name').value.trim();
  const code = document.getElementById('room-code-input').value.trim().toUpperCase();
  if (!name) { showToast('Vui lòng nhập tên!', 'error'); return; }
  if (!code) { showToast('Vui lòng nhập mã phòng!', 'error'); return; }
  emitJoinRoom(code, name);
}

// ============================================================
// ROOM HANDLERS
// ============================================================
function onRoomCreated(data) {
  currentRoomId = data.room_id;
  isHost = true;
  showScreen('room-screen');
  document.getElementById('room-code-display').textContent = currentRoomId;
  showToast('Tạo phòng thành công!', 'success');
}

function onRoomJoined(data) {
  currentRoomId = data.room_id;
  showScreen('room-screen');
  document.getElementById('room-code-display').textContent = currentRoomId;
  showToast('Đã tham gia phòng!', 'success');
}

function onRoomUpdate(data) {
  currentPlayers = data.players;
  isHost = (data.host_sid === socket.id);

  // Nếu đang ở lobby và nhận update room → có thể là play_again
  if (data.state === 'LOBBY' && document.getElementById('game-screen').classList.contains('active') || document.getElementById('result-screen').classList.contains('active')) {
    showScreen('room-screen');
    document.getElementById('room-code-display').textContent = data.room_id;
    // Reset roles config
    Object.keys(rolesConfig).forEach(k => rolesConfig[k] = 0);
  }

  renderPlayersGrid();
  renderHostConfig();
  updateConfigSummary();

  // Restore saved config
  if (data.roles_config && !isHost) {
    Object.keys(data.roles_config).forEach(k => {
      if (rolesConfig.hasOwnProperty(k)) rolesConfig[k] = data.roles_config[k];
    });
    updateConfigUI();
  }
}

function renderPlayersGrid() {
  const grid = document.getElementById('players-grid');
  grid.innerHTML = '';
  currentPlayers.forEach(p => {
    const slot = document.createElement('div');
    slot.className = 'player-slot filled' + (p.is_host ? ' host' : '');
    const initial = p.name.charAt(0).toUpperCase();
    slot.innerHTML = `
      <div class="player-avatar">${initial}</div>
      <div class="player-name">${escHtml(p.name)}</div>
      ${p.is_host ? '<div class="host-badge">👑 Host</div>' : ''}
    `;
    grid.appendChild(slot);
  });
}

function renderHostConfig() {
  const panel = document.getElementById('host-config-panel');
  const startBtn = document.getElementById('btn-start-game');
  if (isHost) { panel.style.display = 'block'; startBtn.style.display = 'block'; }
  else { panel.style.display = 'none'; startBtn.style.display = 'none'; }
}

function changeRole(role, delta) {
  if (!isHost) return;
  rolesConfig[role] = Math.max(0, (rolesConfig[role] || 0) + delta);
  // Giới hạn: chỉ 1 tiên tri, 1 bảo vệ, 1 phù thủy, 1 thợ săn, 1 sói nguyền
  const singleRoles = ['tien_tri', 'bao_ve', 'phu_thuy', 'tho_san', 'soi_nguyen'];
  if (singleRoles.includes(role)) rolesConfig[role] = Math.min(1, rolesConfig[role]);
  updateConfigUI();
  updateConfigSummary();
  // Gửi config lên server
  emitUpdateConfig(currentRoomId, rolesConfig);
}

function updateConfigUI() {
  Object.keys(rolesConfig).forEach(role => {
    const el = document.getElementById('count-' + role);
    if (el) el.textContent = rolesConfig[role];
  });
}

function updateConfigSummary() {
  const total = Object.values(rolesConfig).reduce((a, b) => a + b, 0);
  const players = currentPlayers.length;
  const el = document.getElementById('config-summary');
  const match = total === players;
  let text = `Tổng vai trò: ${total} / ${players} người chơi ${match ? '✅' : '❌'}`;
  if (players < total) {
    text += `\n⏳ Đang chờ thêm ${total - players} người tham gia...`;
  } else if (total < players && total > 0) {
    text += `\n⚠️ Cần thêm ${players - total} vai trò nữa!`;
  } else if (total === 0) {
    text += `\n💡 Chia sẻ mã phòng cho bạn bè, sau đó chọn vai trò!`;
  }
  el.textContent = text;
  el.style.whiteSpace = 'pre-line';
  el.style.borderColor = match ? 'rgba(102,187,106,0.4)' : 'rgba(239,83,80,0.4)';
  el.style.background = match ? 'rgba(102,187,106,0.08)' : 'rgba(239,83,80,0.08)';
}

function handleStartGame() {
  const total = Object.values(rolesConfig).reduce((a, b) => a + b, 0);
  if (total !== currentPlayers.length) { showToast(`Số vai trò (${total}) phải bằng số người chơi (${currentPlayers.length})!`, 'error'); return; }
  if (total < 3) { showToast('Cần tối thiểu 3 người chơi!', 'error'); return; }
  emitStartGame(currentRoomId);
}

function handleLeaveRoom() {
  window.location.reload();
}

function copyRoomCode() {
  navigator.clipboard.writeText(currentRoomId).then(() => showToast('Đã copy mã phòng!', 'success'));
}

// ============================================================
// GAME PHASE HANDLERS
// ============================================================
function onRoleAssigned(data) {
  myRole = data.role;
  myRoleName = data.role_name;
  myRoleImage = '/pictures/' + data.role_image;
  myAlive = true;
  showScreen('game-screen');

  // Hiển thị modal vai trò
  document.getElementById('modal-role-img').src = myRoleImage;
  document.getElementById('modal-role-name').textContent = myRoleName;
  const isWolf = WOLF_ROLES.includes(myRole);
  document.getElementById('modal-role-team').textContent = isWolf ? '🐺 Phe Ma Sói' : '🏘️ Phe Dân Làng';
  document.getElementById('modal-role-team').style.color = isWolf ? 'var(--wolf-red)' : 'var(--village-blue)';
  document.getElementById('role-modal').classList.add('active');

  // Cập nhật role card
  document.getElementById('my-role-img').src = myRoleImage;
  document.getElementById('my-role-name').textContent = myRoleName;
  const teamEl = document.getElementById('my-role-team');
  teamEl.textContent = isWolf ? '🐺 Phe Ma Sói' : '🏘️ Phe Dân Làng';
  teamEl.className = 'role-team-label ' + (isWolf ? 'wolf' : 'village');
}

function closeRoleModal() {
  document.getElementById('role-modal').classList.remove('active');
}

function onGamePhase(data) {
  const indicator = document.getElementById('phase-indicator');
  if (data.state === 'NIGHT') {
    indicator.innerHTML = `🌙 Đêm ${data.night_number}`;
    indicator.className = 'phase-indicator phase-night';
    addLog(`🌙 Đêm ${data.night_number} bắt đầu...`);
  } else {
    indicator.innerHTML = `☀️ Ngày`;
    indicator.className = 'phase-indicator phase-day';
  }
  renderPlayerBoard();
  hideActionPanel();
}

function onNightPhaseUpdate(data) {
  const hint = document.getElementById('action-hint');
  hint.style.display = 'block';
  hint.textContent = data.message;
  hint.className = data.step === 'wolves' ? 'action-hint wolf-hint' : 'action-hint';
  addLog(data.message);
}

// ============================================================
// NIGHT ACTION REQUESTS
// ============================================================
function onNightActionRequest(data) {
  selectedTarget = null;
  const step = data.step;

  if (step === 'wolves') {
    showActionPanel('🐺 Chọn Nạn Nhân', 'Bầy sói hãy chọn người để cắn đêm nay.', []);
    renderSelectableBoard(data.targets, (target) => { selectedTarget = target; });
    const btns = document.getElementById('action-buttons');
    btns.innerHTML = '';
    const confirmBtn = createBtn('🩸 Cắn Chết', 'btn btn-danger btn-sm', () => {
      if (!selectedTarget) { showToast('Chọn 1 người!', 'error'); return; }
      emitNightAction('wolves', { target: selectedTarget, use_curse: false });
      hideActionPanel(); clearSelectableBoard();
    });
    btns.appendChild(confirmBtn);
    if (data.can_curse) {
      const curseBtn = createBtn('💀 Nguyền Rủa', 'btn btn-purple btn-sm', () => {
        if (!selectedTarget) { showToast('Chọn 1 người!', 'error'); return; }
        emitNightAction('wolves', { target: selectedTarget, use_curse: true });
        hideActionPanel(); clearSelectableBoard();
      });
      btns.appendChild(curseBtn);
    }
    if (data.wolf_teammates && data.wolf_teammates.length > 0) {
      document.getElementById('action-desc').textContent = 'Đồng đội sói: ' + data.wolf_teammates.map(w => w.name).join(', ');
    }
    startTimer(60, null);

  } else if (step === 'seer') {
    showActionPanel('🔮 Soi Người', 'Chọn 1 người để xem họ có phải Sói không.', []);
    renderSelectableBoard(data.targets, (target) => { selectedTarget = target; });
    const btns = document.getElementById('action-buttons');
    btns.innerHTML = '';
    btns.appendChild(createBtn('🔮 Soi', 'btn btn-primary btn-sm', () => {
      if (!selectedTarget) { showToast('Chọn 1 người!', 'error'); return; }
      emitNightAction('seer', { target: selectedTarget });
      hideActionPanel(); clearSelectableBoard();
    }));
    startTimer(60, null);

  } else if (step === 'guard') {
    showActionPanel('🛡️ Bảo Vệ', 'Chọn 1 người để bảo vệ đêm nay.', []);
    renderSelectableBoard(data.targets, (target) => { selectedTarget = target; });
    const btns = document.getElementById('action-buttons');
    btns.innerHTML = '';
    btns.appendChild(createBtn('🛡️ Bảo Vệ', 'btn btn-green btn-sm', () => {
      if (!selectedTarget) { showToast('Chọn 1 người!', 'error'); return; }
      emitNightAction('guard', { target: selectedTarget });
      hideActionPanel(); clearSelectableBoard();
    }));
    startTimer(60, null);

  } else if (step === 'witch') {
    showActionPanel('🧪 Phù Thủy', '', []);
    const btns = document.getElementById('action-buttons');
    btns.innerHTML = '';
    let desc = '';
    if (data.victim_name) {
      desc = `Nạn nhân đêm nay: ${data.victim_name}`;
    } else {
      desc = 'Không có nạn nhân đêm nay.';
    }
    document.getElementById('action-desc').textContent = desc;

    if (data.can_heal && data.victim) {
      btns.appendChild(createBtn('💚 Cứu Sống', 'btn btn-green btn-sm', () => {
        emitNightAction('witch', { heal: true, poison_target: null });
        hideActionPanel(); clearSelectableBoard();
      }));
    }
    if (data.can_poison) {
      renderSelectableBoard(data.poison_targets, (target) => { selectedTarget = target; });
      btns.appendChild(createBtn('☠️ Ném Bình Độc', 'btn btn-purple btn-sm', () => {
        if (!selectedTarget) { showToast('Chọn người để ném bình độc!', 'error'); return; }
        emitNightAction('witch', { heal: false, poison_target: selectedTarget });
        hideActionPanel(); clearSelectableBoard();
      }));
    }
    btns.appendChild(createBtn('😴 Không Làm Gì', 'btn btn-secondary btn-sm', () => {
      emitNightAction('witch', { heal: false, poison_target: null });
      hideActionPanel(); clearSelectableBoard();
    }));
    startTimer(60, null);
  }
}

function onSeerResult(data) {
  const msg = data.is_wolf
    ? `🐺 ${data.target_name} LÀ SÓI!`
    : `✅ ${data.target_name} KHÔNG PHẢI SÓI.`;
  showToast(msg, data.is_wolf ? 'error' : 'success');
  addLog(`🔮 Kết quả soi: ${msg}`);
}

// ============================================================
// DAY PHASE HANDLERS
// ============================================================
function onDayReport(data) {
  stopTimer();
  hideActionPanel();
  clearSelectableBoard();
  const indicator = document.getElementById('phase-indicator');
  indicator.innerHTML = '☀️ Ban Ngày';
  indicator.className = 'phase-indicator phase-day';
  document.getElementById('action-hint').style.display = 'none';

  addLog(data.message);

  // Cập nhật trạng thái chết
  if (data.dead && data.dead.length > 0) {
    data.dead.forEach(d => {
      const p = currentPlayers.find(pp => pp.sid === d.sid);
      if (p) p.alive = false;
      if (d.sid === socket.id) {
        myAlive = false;
        document.getElementById('my-role-card').classList.add('dead');
        document.getElementById('my-role-status').textContent = '💀 Bạn đã chết';
      }
    });
  }
  renderPlayerBoard();

  showToast(data.message, data.dead.length > 0 ? 'error' : 'success');
}

function onHunterShootRequest(data) {
  addLog(`🏹 ${data.hunter_name} là Thợ Săn! Đang chọn người bắn...`);
  if (data.hunter === socket.id) {
    showActionPanel('🏹 Bắn!', 'Bạn là Thợ Săn! Hãy chọn 1 người để bắn theo cùng.', []);
    renderSelectableBoard(data.targets, (target) => { selectedTarget = target; });
    const btns = document.getElementById('action-buttons');
    btns.innerHTML = '';
    btns.appendChild(createBtn('🎯 Bắn', 'btn btn-danger btn-sm', () => {
      if (!selectedTarget) { showToast('Chọn 1 người!', 'error'); return; }
      emitHunterTarget(selectedTarget);
      hideActionPanel(); clearSelectableBoard();
    }));
    startTimer(60, null);
  } else {
    showToast(`🏹 ${data.hunter_name} đang chọn người bắn...`, 'info');
  }
}

function onHunterShot(data) {
  addLog(`🏹 ${data.hunter_name} đã bắn chết ${data.target_name}!`);
  showToast(`🏹 ${data.hunter_name} bắn chết ${data.target_name}!`, 'error');
  const p = currentPlayers.find(pp => pp.sid === data.target);
  if (p) p.alive = false;
  if (data.target === socket.id) {
    myAlive = false;
    document.getElementById('my-role-card').classList.add('dead');
    document.getElementById('my-role-status').textContent = '💀 Bạn đã chết';
  }
  renderPlayerBoard();
}

function onDayDiscussion(data) {
  hideActionPanel();
  clearSelectableBoard();
  addLog('💬 Thời gian thảo luận bắt đầu!');
  const hint = document.getElementById('action-hint');
  hint.style.display = 'block';
  hint.textContent = '💬 Đang thảo luận... Hãy tìm ra Ma Sói!';
  hint.className = 'action-hint';
  startTimer(data.duration, null);

  if (isHost) {
    showActionPanel('💬 Thảo Luận', 'Dân làng đang thảo luận tìm ra Ma Sói.', []);
    const btns = document.getElementById('action-buttons');
    btns.innerHTML = '';
    btns.appendChild(createBtn('⏩ Bỏ Phiếu Ngay', 'btn btn-gold btn-sm', () => {
      emitSkipDiscussion(currentRoomId);
      hideActionPanel();
    }));
  }
}

function onDayVoteStart(data) {
  stopTimer();
  hideActionPanel();
  selectedTarget = null;
  currentVoteCounts = {};
  addLog('🗳️ Bắt đầu bỏ phiếu!');

  const hint = document.getElementById('action-hint');
  hint.style.display = 'block';
  hint.textContent = '🗳️ Bỏ phiếu treo cổ! Chọn người bạn nghi ngờ.';
  hint.className = 'action-hint wolf-hint';

  if (myAlive) {
    renderSelectableBoard(data.alive_players.filter(p => p.sid !== socket.id), (target) => { selectedTarget = target; });
    showActionPanel('🗳️ Bỏ Phiếu', 'Chọn người bạn muốn treo cổ, hoặc bỏ qua.', []);
    const btns = document.getElementById('action-buttons');
    btns.innerHTML = '';
    btns.appendChild(createBtn('🪢 Treo Cổ', 'btn btn-danger btn-sm', () => {
      if (!selectedTarget) { showToast('Chọn 1 người!', 'error'); return; }
      emitDayVote(selectedTarget);
      hideActionPanel(); clearSelectableBoard();
      showToast('Đã bỏ phiếu!', 'success');
    }));
    btns.appendChild(createBtn('🤝 Bỏ Qua', 'btn btn-secondary btn-sm', () => {
      emitDayVote('skip');
      hideActionPanel(); clearSelectableBoard();
      showToast('Bạn chọn bỏ qua.', 'info');
    }));
  }
  startTimer(data.duration, null);
}

function onVoteUpdate(data) {
  currentVoteCounts = data.votes || {};
  renderPlayerBoard();
}

function onVoteResult(data) {
  stopTimer();
  hideActionPanel();
  clearSelectableBoard();
  currentVoteCounts = {};
  addLog(data.message);
  showToast(data.message, data.result === 'hanged' ? 'error' : 'info');

  if (data.result === 'hanged') {
    const p = currentPlayers.find(pp => pp.sid === data.target);
    if (p) p.alive = false;
    if (data.target === socket.id) {
      myAlive = false;
      document.getElementById('my-role-card').classList.add('dead');
      document.getElementById('my-role-status').textContent = '💀 Bạn đã chết';
    }
  }
  renderPlayerBoard();
}

// ============================================================
// GAME OVER
// ============================================================
function onGameOver(data) {
  stopTimer();
  showScreen('result-screen');

  const announcement = document.getElementById('winner-announcement');
  const title = document.getElementById('winner-title');
  const subtitle = document.getElementById('winner-subtitle');

  if (data.winner === 'wolves') {
    announcement.className = 'winner-announcement wolves-win';
    title.textContent = '🐺 Phe Ma Sói Thắng!';
    subtitle.textContent = 'Bóng tối bao trùm ngôi làng...';
  } else {
    announcement.className = 'winner-announcement villagers-win';
    title.textContent = '🏘️ Phe Dân Làng Thắng!';
    subtitle.textContent = 'Ánh sáng đã chiến thắng bóng tối!';
  }

  const reveal = document.getElementById('roles-reveal');
  reveal.innerHTML = '';
  data.all_roles.forEach(r => {
    const isWolf = WOLF_ROLES.includes(r.role);
    const card = document.createElement('div');
    card.className = `reveal-card ${isWolf ? 'wolf-card' : 'village-card'} ${r.alive ? '' : 'dead-card'} fade-in`;
    card.innerHTML = `
      <img src="/pictures/${r.role_image}" alt="${r.role_name}">
      <div class="reveal-name">${escHtml(r.name)}</div>
      <div class="reveal-role">${r.role_name}</div>
      ${!r.alive ? '<div class="reveal-status">💀 Đã chết</div>' : ''}
      ${r.was_cursed ? '<div class="reveal-status" style="color:var(--purple)">🔮 Bị nguyền</div>' : ''}
    `;
    reveal.appendChild(card);
  });

  addLog(`🏆 ${data.winner_name} chiến thắng!`);
}

function handlePlayAgain() {
  emitPlayAgain(currentRoomId);
}

function handleBackToLobby() {
  window.location.reload();
}

// ============================================================
// UI HELPERS
// ============================================================
function renderPlayerBoard() {
  const board = document.getElementById('player-board');
  board.innerHTML = '';
  currentPlayers.forEach(p => {
    const div = document.createElement('div');
    const isDead = !p.alive;
    div.className = 'board-player' + (isDead ? ' dead-player' : '');
    div.dataset.sid = p.sid;
    const initial = p.name.charAt(0).toUpperCase();
    const voteCount = currentVoteCounts[p.sid];
    div.innerHTML = `
      <div class="bp-avatar">${initial}</div>
      <div class="bp-name">${escHtml(p.name)}</div>
      ${isDead ? '<div class="bp-status">💀</div>' : ''}
      ${p.sid === socket.id ? '<div style="font-size:.65rem;color:var(--gold);margin-top:2px">Bạn</div>' : ''}
      ${voteCount ? `<div class="vote-count-badge">${voteCount.count} phiếu</div>` : ''}
    `;
    board.appendChild(div);
  });
}

function renderSelectableBoard(targets, onSelect) {
  renderPlayerBoard();
  const board = document.getElementById('player-board');
  const targetSids = targets.map(t => t.sid);

  board.querySelectorAll('.board-player').forEach(div => {
    const sid = div.dataset.sid;
    if (targetSids.includes(sid)) {
      div.classList.add('selectable');
      div.onclick = () => {
        board.querySelectorAll('.board-player').forEach(d => d.classList.remove('selected'));
        div.classList.add('selected');
        onSelect(sid);
      };
    }
  });
}

function clearSelectableBoard() {
  const board = document.getElementById('player-board');
  board.querySelectorAll('.board-player').forEach(div => {
    div.classList.remove('selectable', 'selected');
    div.onclick = null;
  });
}

function showActionPanel(title, desc, buttons) {
  const panel = document.getElementById('action-panel');
  panel.style.display = 'block';
  document.getElementById('action-title').textContent = title;
  document.getElementById('action-desc').textContent = desc;
}

function hideActionPanel() {
  document.getElementById('action-panel').style.display = 'none';
}

function createBtn(text, className, onclick) {
  const btn = document.createElement('button');
  btn.className = className;
  btn.textContent = text;
  btn.onclick = onclick;
  return btn;
}

function escHtml(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

// Enter key support
document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('player-name').addEventListener('keypress', (e) => {
    if (e.key === 'Enter') handleCreateRoom();
  });
  document.getElementById('room-code-input').addEventListener('keypress', (e) => {
    if (e.key === 'Enter') handleJoinRoom();
  });
});
