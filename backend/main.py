import asyncio
import os

import socketio
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from game_manager import (
    GameManager,
    ROLE_NAMES,
    ROLE_IMAGES,
    WOLF_ROLES,
    NIGHT_ORDER,
    STATE_LOBBY,
    STATE_NIGHT,
    STATE_DAY_REPORT,
    STATE_GAME_OVER,
    ROLE_SOI_NGUYEN,
    ROLE_THO_SAN,
)

# ============================================================
# Khởi tạo
# ============================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(BASE_DIR)

app = FastAPI()
sio = socketio.AsyncServer(async_mode="asgi", cors_allowed_origins="*")
combined_app = socketio.ASGIApp(sio, app)

manager = GameManager()

# Serve ảnh thẻ bài
app.mount("/pictures", StaticFiles(directory=os.path.join(PROJECT_DIR, "Picture")), name="pictures")
# Serve frontend
app.mount("/static", StaticFiles(directory=os.path.join(PROJECT_DIR, "frontend")), name="frontend")


@app.get("/")
async def serve_index():
    return FileResponse(os.path.join(PROJECT_DIR, "frontend", "index.html"))


# ============================================================
# Helper: gửi thông tin phòng cho tất cả
# ============================================================
async def emit_room_update(room_id):
    room = manager.get_room(room_id)
    if not room:
        return
    players = manager.get_players_public(room)
    await sio.emit("room_update", {
        "room_id": room_id,
        "players": players,
        "host_sid": room["host_sid"],
        "state": room["state"],
        "roles_config": room["roles_config"],
    }, room=room_id)


# ============================================================
# PHASE ENGINE: Điều khiển luồng game
# ============================================================
async def run_night_step(room_id):
    """Chạy bước đêm hiện tại."""
    room = manager.get_room(room_id)
    if not room or room["state"] != STATE_NIGHT:
        return

    step = manager.get_current_night_step(room_id)
    if step is None:
        # Hết đêm → xử lý kết quả
        await resolve_night_and_transition(room_id)
        return

    info = manager.get_night_action_info(room_id, step)

    if info.get("skip"):
        # Vai trò không tồn tại → skip và chuyển bước
        next_step = manager.advance_night_step(room_id)
        if next_step is None:
            await resolve_night_and_transition(room_id)
        else:
            await run_night_step(room_id)
        return

    # Thông báo cho toàn phòng về phase hiện tại
    step_names = {
        "wolves": "🐺 Bầy Sói đang thức dậy...",
        "seer": "🔮 Tiên Tri đang mở mắt...",
        "guard": "🛡️ Bảo Vệ đang thức dậy...",
        "witch": "🧪 Phù Thủy đang thức dậy...",
    }
    await sio.emit("night_phase_update", {
        "step": step,
        "message": step_names.get(step, ""),
    }, room=room_id)

    # Gửi yêu cầu hành động cho đúng người
    if step == "wolves":
        wolves = info["wolves"]
        for wolf_sid in wolves:
            targets_info = []
            for t_sid in info["targets"]:
                p = room["players"][t_sid]
                targets_info.append({"sid": t_sid, "name": p["name"]})
            await sio.emit("night_action_request", {
                "step": "wolves",
                "targets": targets_info,
                "can_curse": info["can_curse"],
                "wolf_teammates": [
                    {"sid": w, "name": room["players"][w]["name"]}
                    for w in wolves if w != wolf_sid
                ],
            }, to=wolf_sid)

    elif step == "seer":
        seer_sid = info["seer"]
        targets_info = [{"sid": t, "name": room["players"][t]["name"]} for t in info["targets"]]
        await sio.emit("night_action_request", {
            "step": "seer",
            "targets": targets_info,
        }, to=seer_sid)

    elif step == "guard":
        guard_sid = info["guard"]
        targets_info = [{"sid": t, "name": room["players"][t]["name"]} for t in info["targets"]]
        await sio.emit("night_action_request", {
            "step": "guard",
            "targets": targets_info,
        }, to=guard_sid)

    elif step == "witch":
        witch_sid = info["witch"]
        poison_targets = [{"sid": t, "name": room["players"][t]["name"]} for t in info["poison_targets"]]
        await sio.emit("night_action_request", {
            "step": "witch",
            "victim": info["victim"],
            "victim_name": info["victim_name"],
            "can_heal": info["can_heal"],
            "can_poison": info["can_poison"],
            "poison_targets": poison_targets,
        }, to=witch_sid)

    # Auto-timeout: nếu không hành động trong 60s → skip
    await start_night_timeout(room_id, step)


async def start_night_timeout(room_id, step):
    """Timeout cho bước đêm - 60 giây."""
    await asyncio.sleep(60)
    room = manager.get_room(room_id)
    if not room or room["state"] != STATE_NIGHT:
        return
    if step not in room["night_actions_received"]:
        # Timeout → bỏ qua hành động
        room["night_actions_received"].add(step)
        next_step = manager.advance_night_step(room_id)
        if next_step is None:
            await resolve_night_and_transition(room_id)
        else:
            await run_night_step(room_id)


async def resolve_night_and_transition(room_id):
    """Xử lý kết quả đêm và chuyển sang ngày."""
    dead, events = manager.resolve_night(room_id)
    room = manager.get_room(room_id)
    if not room:
        return

    manager.start_day(room_id)

    # Thông báo kết quả đêm
    dead_info = []
    for sid in dead:
        p = room["players"][sid]
        dead_info.append({
            "sid": sid,
            "name": p["name"],
            "role": p["original_role"],
            "role_name": ROLE_NAMES.get(p["original_role"], "?"),
        })

    await sio.emit("day_report", {
        "night_number": room["night_number"],
        "dead": dead_info,
        "message": _build_night_report(dead_info),
    }, room=room_id)

    # Kiểm tra Thợ Săn chết
    hunter = manager.check_hunter_death(room_id, dead)
    if hunter:
        room["state"] = "HUNTER_SHOOT"
        alive_targets = [
            {"sid": sid, "name": room["players"][sid]["name"]}
            for sid, p in room["players"].items()
            if p["alive"] and sid != hunter
        ]
        await sio.emit("hunter_shoot_request", {
            "hunter": hunter,
            "hunter_name": room["players"][hunter]["name"],
            "targets": alive_targets,
        }, room=room_id)
        # Timeout cho thợ săn
        asyncio.create_task(_hunter_timeout(room_id, hunter))
        return

    # Kiểm tra thắng/thua
    winner = manager.check_win_condition(room_id)
    if winner:
        await emit_game_over(room_id, winner)
        return

    # Chuyển sang thảo luận
    await start_discussion_phase(room_id)


async def _hunter_timeout(room_id, hunter_sid):
    """Timeout cho thợ săn bắn - 60s."""
    await asyncio.sleep(60)
    room = manager.get_room(room_id)
    if not room or room["state"] != "HUNTER_SHOOT":
        return
    # Thợ săn không bắn ai → random
    alive = [sid for sid, p in room["players"].items() if p["alive"] and sid != hunter_sid]
    if alive:
        target = random.choice(alive)
        manager.hunter_shoot(room_id, hunter_sid, target)
        await sio.emit("hunter_shot", {
            "hunter_name": room["players"][hunter_sid]["name"],
            "target": target,
            "target_name": room["players"][target]["name"],
        }, room=room_id)

    # Kiểm tra thắng/thua
    winner = manager.check_win_condition(room_id)
    if winner:
        await emit_game_over(room_id, winner)
        return

    await start_discussion_phase(room_id)


import random as _random


async def start_discussion_phase(room_id):
    """Bắt đầu giai đoạn thảo luận."""
    room = manager.get_room(room_id)
    if not room:
        return

    manager.start_discussion(room_id)
    alive = [
        {"sid": sid, "name": room["players"][sid]["name"]}
        for sid, p in room["players"].items() if p["alive"]
    ]

    await sio.emit("day_discussion", {
        "alive_players": alive,
        "duration": 60,
    }, room=room_id)

    # Auto chuyển sang vote sau 60s
    asyncio.create_task(_discussion_timeout(room_id, room["night_number"]))


async def _discussion_timeout(room_id, night_num):
    """Timeout thảo luận → chuyển sang bỏ phiếu."""
    await asyncio.sleep(60)
    room = manager.get_room(room_id)
    if not room or room["state"] != "DAY_DISCUSS" or room["night_number"] != night_num:
        return
    await start_vote_phase(room_id)


async def start_vote_phase(room_id):
    """Bắt đầu bỏ phiếu."""
    room = manager.get_room(room_id)
    if not room:
        return

    manager.start_vote(room_id)
    alive = [
        {"sid": sid, "name": room["players"][sid]["name"]}
        for sid, p in room["players"].items() if p["alive"]
    ]

    await sio.emit("day_vote_start", {
        "alive_players": alive,
        "duration": 30,
    }, room=room_id)

    # Auto resolve sau 30s
    asyncio.create_task(_vote_timeout(room_id, room["night_number"]))


async def _vote_timeout(room_id, night_num):
    """Timeout bỏ phiếu."""
    await asyncio.sleep(30)
    room = manager.get_room(room_id)
    if not room or room["state"] != "DAY_VOTE" or room["night_number"] != night_num:
        return
    await resolve_vote_and_transition(room_id)


async def resolve_vote_and_transition(room_id):
    """Xử lý kết quả vote và chuyển phase."""
    room = manager.get_room(room_id)
    if not room:
        return

    hanged, is_tie = manager.resolve_vote(room_id)

    if is_tie:
        await sio.emit("vote_result", {
            "result": "tie",
            "message": "⚖️ Hòa phiếu! Không ai bị treo cổ.",
        }, room=room_id)
    elif hanged is None:
        await sio.emit("vote_result", {
            "result": "skip",
            "message": "🤝 Dân làng quyết định không treo cổ ai.",
        }, room=room_id)
    else:
        p = room["players"][hanged]
        await sio.emit("vote_result", {
            "result": "hanged",
            "target": hanged,
            "target_name": p["name"],
            "target_role": p["original_role"],
            "target_role_name": ROLE_NAMES.get(p["original_role"], "?"),
            "message": f"🪢 {p['name']} đã bị treo cổ! Họ là {ROLE_NAMES.get(p['original_role'], '?')}.",
        }, room=room_id)

        # Kiểm tra Thợ Săn bị treo cổ
        if p["original_role"] == ROLE_THO_SAN or p["role"] == ROLE_THO_SAN:
            room["state"] = "HUNTER_SHOOT"
            alive_targets = [
                {"sid": sid, "name": room["players"][sid]["name"]}
                for sid, pp in room["players"].items()
                if pp["alive"] and sid != hanged
            ]
            await sio.emit("hunter_shoot_request", {
                "hunter": hanged,
                "hunter_name": p["name"],
                "targets": alive_targets,
            }, room=room_id)
            asyncio.create_task(_hunter_timeout(room_id, hanged))
            return

    # Kiểm tra thắng thua
    winner = manager.check_win_condition(room_id)
    if winner:
        await emit_game_over(room_id, winner)
        return

    # Chuyển sang đêm mới
    await asyncio.sleep(3)
    manager.prepare_new_night(room_id)
    await sio.emit("game_phase", {
        "state": STATE_NIGHT,
        "night_number": room["night_number"],
    }, room=room_id)

    # Bắt đầu bước đầu tiên của đêm
    # Skip bước nếu vai trò không còn sống
    step = manager.get_current_night_step(room_id)
    info = manager.get_night_action_info(room_id, step)
    if info.get("skip"):
        next_step = manager.advance_night_step(room_id)
        if next_step is None:
            await resolve_night_and_transition(room_id)
        else:
            await run_night_step(room_id)
    else:
        await run_night_step(room_id)


async def emit_game_over(room_id, winner):
    """Gửi kết quả game over."""
    roles = manager.get_all_roles_reveal(room_id)
    winner_name = "🐺 Phe Ma Sói" if winner == "wolves" else "🏘️ Phe Dân Làng"
    await sio.emit("game_over", {
        "winner": winner,
        "winner_name": winner_name,
        "all_roles": roles,
    }, room=room_id)


def _build_night_report(dead_info):
    """Tạo thông báo kết quả đêm."""
    if not dead_info:
        return "☀️ Trời sáng, một đêm bình yên. Không ai bị hại!"
    names = ", ".join(d["name"] for d in dead_info)
    return f"☀️ Trời sáng, dân làng phát hiện {names} đã chết trong đêm qua..."


# ============================================================
# Socket.IO Events
# ============================================================

@sio.event
async def connect(sid, environ):
    print(f"✅ Kết nối: {sid}")


@sio.event
async def disconnect(sid):
    print(f"❌ Ngắt kết nối: {sid}")
    room_id, room = manager.find_room_by_sid(sid)
    if room_id:
        manager.leave_room(room_id, sid)
        await emit_room_update(room_id)


@sio.event
async def create_room(sid, data):
    """Tạo phòng mới."""
    name = data.get("name", "Người chơi")
    room_id = manager.create_room(sid, name)
    await sio.enter_room(sid, room_id)
    await sio.emit("room_created", {"room_id": room_id}, to=sid)
    await emit_room_update(room_id)


@sio.event
async def join_room(sid, data):
    """Tham gia phòng."""
    room_id = data.get("room_id", "").upper().strip()
    name = data.get("name", "Người chơi")

    room, error = manager.join_room(room_id, sid, name)
    if error:
        await sio.emit("error", {"message": error}, to=sid)
        return

    await sio.enter_room(sid, room_id)
    await sio.emit("room_joined", {"room_id": room_id}, to=sid)
    await emit_room_update(room_id)


@sio.event
async def update_config(sid, data):
    """Host cập nhật cấu hình vai trò."""
    room_id = data.get("room_id")
    roles_config = data.get("roles_config", {})

    room = manager.get_room(room_id)
    if not room or room["host_sid"] != sid:
        return

    ok, error = manager.set_roles_config(room_id, roles_config)
    if ok:
        await emit_room_update(room_id)


@sio.event
async def start_game(sid, data):
    """Host bắt đầu game."""
    room_id = data.get("room_id")

    player_roles, error = manager.start_game(room_id, sid)
    if error:
        await sio.emit("error", {"message": error}, to=sid)
        return

    room = manager.get_room(room_id)

    # Gửi vai trò riêng cho từng người
    for p_sid, role in player_roles.items():
        await sio.emit("your_role", {
            "role": role,
            "role_name": ROLE_NAMES.get(role, "?"),
            "role_image": ROLE_IMAGES.get(role, ""),
        }, to=p_sid)

    # Thông báo game bắt đầu
    await sio.emit("game_phase", {
        "state": STATE_NIGHT,
        "night_number": 1,
    }, room=room_id)

    # Delay nhỏ để client render xong
    await asyncio.sleep(2)

    # Bắt đầu đêm đầu tiên
    step = manager.get_current_night_step(room_id)
    info = manager.get_night_action_info(room_id, step)
    if info.get("skip"):
        next_step = manager.advance_night_step(room_id)
        if next_step is None:
            await resolve_night_and_transition(room_id)
        else:
            await run_night_step(room_id)
    else:
        await run_night_step(room_id)


@sio.event
async def night_action(sid, data):
    """Nhận hành động ban đêm từ người chơi."""
    room_id_found, room = manager.find_room_by_sid(sid)
    if not room or room["state"] != STATE_NIGHT:
        return

    step = data.get("step")
    room_id = room_id_found

    if step == "wolves":
        target = data.get("target")
        use_curse = data.get("use_curse", False)
        all_voted = manager.process_wolf_action(room_id, sid, target, use_curse)
        if all_voted:
            # Chuyển bước
            next_step = manager.advance_night_step(room_id)
            if next_step is None:
                await resolve_night_and_transition(room_id)
            else:
                await run_night_step(room_id)

    elif step == "seer":
        target = data.get("target")
        is_wolf = manager.process_seer_action(room_id, sid, target)
        target_name = room["players"][target]["name"] if target in room["players"] else "?"
        await sio.emit("seer_result", {
            "target": target,
            "target_name": target_name,
            "is_wolf": is_wolf,
        }, to=sid)
        # Chuyển bước
        next_step = manager.advance_night_step(room_id)
        if next_step is None:
            await resolve_night_and_transition(room_id)
        else:
            await run_night_step(room_id)

    elif step == "guard":
        target = data.get("target")
        manager.process_guard_action(room_id, sid, target)
        next_step = manager.advance_night_step(room_id)
        if next_step is None:
            await resolve_night_and_transition(room_id)
        else:
            await run_night_step(room_id)

    elif step == "witch":
        heal = data.get("heal", False)
        poison_target = data.get("poison_target")
        manager.process_witch_action(room_id, sid, heal, poison_target)
        next_step = manager.advance_night_step(room_id)
        if next_step is None:
            await resolve_night_and_transition(room_id)
        else:
            await run_night_step(room_id)


@sio.event
async def day_vote(sid, data):
    """Nhận phiếu bầu từ người chơi."""
    room_id_found, room = manager.find_room_by_sid(sid)
    if not room or room["state"] != "DAY_VOTE":
        return

    target = data.get("target")  # sid hoặc "skip"
    all_voted, vote_counts = manager.process_vote(room_id_found, sid, target)

    # Gửi cập nhật vote realtime
    vote_display = {}
    for t_sid, count in vote_counts.items():
        if t_sid in room["players"]:
            vote_display[t_sid] = {
                "name": room["players"][t_sid]["name"],
                "count": count,
            }
    await sio.emit("vote_update", {"votes": vote_display}, room=room_id_found)

    if all_voted:
        await resolve_vote_and_transition(room_id_found)


@sio.event
async def hunter_target(sid, data):
    """Thợ Săn chọn mục tiêu bắn."""
    room_id_found, room = manager.find_room_by_sid(sid)
    if not room or room["state"] != "HUNTER_SHOOT":
        return

    target = data.get("target")
    manager.hunter_shoot(room_id_found, sid, target)

    await sio.emit("hunter_shot", {
        "hunter_name": room["players"][sid]["name"],
        "target": target,
        "target_name": room["players"][target]["name"],
    }, room=room_id_found)

    # Kiểm tra thắng/thua
    winner = manager.check_win_condition(room_id_found)
    if winner:
        await emit_game_over(room_id_found, winner)
        return

    # Tiếp tục game
    if room["state"] == STATE_DAY_REPORT or room["state"] == "HUNTER_SHOOT":
        await start_discussion_phase(room_id_found)


@sio.event
async def skip_discussion(sid, data):
    """Host skip thảo luận → chuyển sang vote."""
    room_id = data.get("room_id")
    room = manager.get_room(room_id)
    if not room or room["host_sid"] != sid:
        return
    if room["state"] == "DAY_DISCUSS":
        await start_vote_phase(room_id)


@sio.event
async def play_again(sid, data):
    """Chơi lại."""
    room_id = data.get("room_id")
    room = manager.get_room(room_id)
    if not room or room["host_sid"] != sid:
        return
    manager.reset_room(room_id)
    await emit_room_update(room_id)


# ============================================================
# Main
# ============================================================
if __name__ == "__main__":
    import uvicorn
    import socket

    # Hiển thị IP LAN
    hostname = socket.gethostname()
    local_ip = socket.gethostbyname(hostname)
    print("=" * 50)
    print("🐺 MA SÓI ONLINE SERVER")
    print("=" * 50)
    print(f"🏠 Local:   http://localhost:8000")
    print(f"📡 Mạng LAN: http://{local_ip}:8000")

    # Thử dùng ngrok để tạo link public
    try:
        from pyngrok import ngrok
        public_url = ngrok.connect(8000, "http").public_url
        print(f"🌐 Internet: {public_url}")
        print("👉 Chia sẻ link trên cho bạn bè!")
    except ImportError:
        print("💡 Muốn chơi qua Internet? Cài ngrok: pip install pyngrok")
    except Exception as e:
        print(f"⚠️ Ngrok lỗi: {e}")

    print("=" * 50)
    uvicorn.run(combined_app, host="0.0.0.0", port=8000)