// ============================================================
// Socket.IO Client - Giao tiếp với server
// ============================================================

const socket = io(window.location.origin, {
  transports: ['websocket', 'polling'],
});

// Trạng thái kết nối
socket.on('connect', () => {
  console.log('✅ Connected:', socket.id);
});

socket.on('disconnect', () => {
  console.log('❌ Disconnected');
  showToast('Mất kết nối với server!', 'error');
});

socket.on('connect_error', (err) => {
  console.error('Connection error:', err);
  showToast('Không thể kết nối server!', 'error');
});

// ============================================================
// Emit Events (Client → Server)
// ============================================================

function emitCreateRoom(name) {
  socket.emit('create_room', { name });
}

function emitJoinRoom(roomId, name) {
  socket.emit('join_room', { room_id: roomId, name });
}

function emitUpdateConfig(roomId, rolesConfig) {
  socket.emit('update_config', { room_id: roomId, roles_config: rolesConfig });
}

function emitStartGame(roomId) {
  socket.emit('start_game', { room_id: roomId });
}

function emitNightAction(step, data) {
  socket.emit('night_action', { step, ...data });
}

function emitDayVote(target) {
  socket.emit('day_vote', { target });
}

function emitHunterTarget(target) {
  socket.emit('hunter_target', { target });
}

function emitSkipDiscussion(roomId) {
  socket.emit('skip_discussion', { room_id: roomId });
}

function emitPlayAgain(roomId) {
  socket.emit('play_again', { room_id: roomId });
}

// ============================================================
// Listen Events (Server → Client)
// ============================================================

socket.on('room_created', (data) => {
  console.log('Room created:', data.room_id);
  onRoomCreated(data);
});

socket.on('room_joined', (data) => {
  console.log('Room joined:', data.room_id);
  onRoomJoined(data);
});

socket.on('room_update', (data) => {
  onRoomUpdate(data);
});

socket.on('error', (data) => {
  showToast(data.message, 'error');
});

socket.on('your_role', (data) => {
  onRoleAssigned(data);
});

socket.on('game_phase', (data) => {
  onGamePhase(data);
});

socket.on('night_phase_update', (data) => {
  onNightPhaseUpdate(data);
});

socket.on('night_action_request', (data) => {
  onNightActionRequest(data);
});

socket.on('seer_result', (data) => {
  onSeerResult(data);
});

socket.on('day_report', (data) => {
  onDayReport(data);
});

socket.on('hunter_shoot_request', (data) => {
  onHunterShootRequest(data);
});

socket.on('hunter_shot', (data) => {
  onHunterShot(data);
});

socket.on('day_discussion', (data) => {
  onDayDiscussion(data);
});

socket.on('day_vote_start', (data) => {
  onDayVoteStart(data);
});

socket.on('vote_update', (data) => {
  onVoteUpdate(data);
});

socket.on('vote_result', (data) => {
  onVoteResult(data);
});

socket.on('game_over', (data) => {
  onGameOver(data);
});
