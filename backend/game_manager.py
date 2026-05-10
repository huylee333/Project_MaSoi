import random
import string
import time


# ============================================================
# Hằng số vai trò
# ============================================================
ROLE_SOI_DEN = "soi_den"
ROLE_SOI_NGUYEN = "soi_nguyen"
ROLE_TIEN_TRI = "tien_tri"
ROLE_BAO_VE = "bao_ve"
ROLE_PHU_THUY = "phu_thuy"
ROLE_THO_SAN = "tho_san"
ROLE_NGUOI_DAN = "nguoi_dan"

WOLF_ROLES = {ROLE_SOI_DEN, ROLE_SOI_NGUYEN}

ROLE_NAMES = {
    ROLE_SOI_DEN: "Sói Đen",
    ROLE_SOI_NGUYEN: "Sói Nguyền",
    ROLE_TIEN_TRI: "Tiên Tri",
    ROLE_BAO_VE: "Bảo Vệ",
    ROLE_PHU_THUY: "Phù Thủy",
    ROLE_THO_SAN: "Thợ Săn",
    ROLE_NGUOI_DAN: "Người Dân",
}

ROLE_IMAGES = {
    ROLE_SOI_DEN: "Anh_Soi.png",
    ROLE_SOI_NGUYEN: "Anh_Soi_Nguyen.png",
    ROLE_TIEN_TRI: "Anh_Tien_Tri.png",
    ROLE_BAO_VE: "Anh_Bao_Ve.png",
    ROLE_PHU_THUY: "Anh_Phu_Thuy.png",
    ROLE_THO_SAN: "Anh_Tho_San.png",
    ROLE_NGUOI_DAN: "Anh_Nguoi_Dan.png",
}

# Thứ tự hành động ban đêm
NIGHT_ORDER = ["wolves", "seer", "guard", "witch"]

# ============================================================
# Trạng thái game
# ============================================================
STATE_LOBBY = "LOBBY"
STATE_NIGHT = "NIGHT"
STATE_DAY_REPORT = "DAY_REPORT"
STATE_DAY_DISCUSS = "DAY_DISCUSS"
STATE_DAY_VOTE = "DAY_VOTE"
STATE_HUNTER_SHOOT = "HUNTER_SHOOT"
STATE_GAME_OVER = "GAME_OVER"


def _generate_room_code():
    """Tạo mã phòng 5 ký tự ngẫu nhiên."""
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=5))


class GameManager:
    """Quản lý toàn bộ trạng thái game cho tất cả các phòng."""

    def __init__(self):
        self.rooms = {}  # room_id -> room data

    # --------------------------------------------------------
    # Quản lý phòng
    # --------------------------------------------------------
    def create_room(self, host_sid, host_name):
        """Tạo phòng mới, trả về room_id."""
        room_id = _generate_room_code()
        while room_id in self.rooms:
            room_id = _generate_room_code()

        self.rooms[room_id] = {
            "host_sid": host_sid,
            "players": {
                host_sid: {
                    "name": host_name,
                    "role": None,
                    "original_role": None,
                    "alive": True,
                    "cursed": False,
                }
            },
            "player_order": [host_sid],  # Thứ tự vào phòng
            "roles_config": {},
            "state": STATE_LOBBY,
            "night_number": 0,
            "phase_data": self._empty_phase_data(),
            "night_step_index": 0,  # Bước hiện tại trong NIGHT_ORDER
            "night_actions_received": set(),
            "dead_tonight": [],
            "game_log": [],  # Lịch sử game
            "witch_heal_used": False,
            "witch_poison_used": False,
            "curse_used": False,
        }
        return room_id

    def join_room(self, room_id, sid, player_name):
        """Tham gia phòng. Trả về room data hoặc None."""
        if room_id not in self.rooms:
            return None, "Phòng không tồn tại!"
        room = self.rooms[room_id]
        if room["state"] != STATE_LOBBY:
            return None, "Game đã bắt đầu!"
        if sid in room["players"]:
            return room, None
        room["players"][sid] = {
            "name": player_name,
            "role": None,
            "original_role": None,
            "alive": True,
            "cursed": False,
        }
        room["player_order"].append(sid)
        return room, None

    def leave_room(self, room_id, sid):
        """Rời phòng."""
        if room_id not in self.rooms:
            return
        room = self.rooms[room_id]
        if sid in room["players"]:
            del room["players"][sid]
            if sid in room["player_order"]:
                room["player_order"].remove(sid)
        # Nếu host rời → đổi host
        if room["host_sid"] == sid:
            if room["players"]:
                room["host_sid"] = room["player_order"][0]
            else:
                del self.rooms[room_id]

    def get_room(self, room_id):
        return self.rooms.get(room_id)

    def find_room_by_sid(self, sid):
        """Tìm phòng chứa sid."""
        for room_id, room in self.rooms.items():
            if sid in room["players"]:
                return room_id, room
        return None, None

    def set_roles_config(self, room_id, roles_config):
        """Host thiết lập cấu hình vai trò."""
        room = self.rooms.get(room_id)
        if not room:
            return False, "Phòng không tồn tại!"
        room["roles_config"] = roles_config
        return True, None

    def get_players_public(self, room):
        """Trả về danh sách người chơi (thông tin công khai)."""
        result = []
        for sid in room["player_order"]:
            if sid not in room["players"]:
                continue
            p = room["players"][sid]
            result.append({
                "sid": sid,
                "name": p["name"],
                "alive": p["alive"],
                "is_host": sid == room["host_sid"],
            })
        return result

    # --------------------------------------------------------
    # Bắt đầu game
    # --------------------------------------------------------
    def start_game(self, room_id, host_sid):
        """Host bấm bắt đầu. Trả về (player_roles, error)."""
        room = self.rooms.get(room_id)
        if not room:
            return None, "Phòng không tồn tại!"
        if room["host_sid"] != host_sid:
            return None, "Chỉ host mới được bắt đầu!"
        if room["state"] != STATE_LOBBY:
            return None, "Game đã bắt đầu rồi!"

        config = room["roles_config"]
        total_roles = sum(config.values())
        total_players = len(room["players"])

        if total_roles != total_players:
            return None, f"Số vai trò ({total_roles}) phải bằng số người chơi ({total_players})!"

        # Tạo pool và xáo trộn
        role_pool = []
        for role, count in config.items():
            role_pool.extend([role] * count)
        random.shuffle(role_pool)

        # Gán vai trò
        player_roles = {}
        for i, sid in enumerate(room["player_order"]):
            role = role_pool[i]
            room["players"][sid]["role"] = role
            room["players"][sid]["original_role"] = role
            room["players"][sid]["alive"] = True
            room["players"][sid]["cursed"] = False
            player_roles[sid] = role

        # Reset game state
        room["state"] = STATE_NIGHT
        room["night_number"] = 1
        room["phase_data"] = self._empty_phase_data()
        room["night_step_index"] = 0
        room["night_actions_received"] = set()
        room["dead_tonight"] = []
        room["game_log"] = []
        room["witch_heal_used"] = False
        room["witch_poison_used"] = False
        room["curse_used"] = False

        return player_roles, None

    # --------------------------------------------------------
    # Logic Ban Đêm
    # --------------------------------------------------------
    def get_current_night_step(self, room_id):
        """Trả về bước hiện tại trong đêm."""
        room = self.rooms.get(room_id)
        if not room or room["state"] != STATE_NIGHT:
            return None
        idx = room["night_step_index"]
        if idx >= len(NIGHT_ORDER):
            return None
        return NIGHT_ORDER[idx]

    def get_night_action_info(self, room_id, step):
        """Trả về thông tin cần thiết cho bước đêm hiện tại."""
        room = self.rooms.get(room_id)
        if not room:
            return {}

        alive_players = self._alive_players(room)

        if step == "wolves":
            # Tìm tất cả sói còn sống
            wolves = [sid for sid, p in room["players"].items()
                       if p["alive"] and p["role"] in WOLF_ROLES]
            targets = [sid for sid in alive_players if sid not in wolves]
            has_curse = any(
                room["players"][sid]["role"] == ROLE_SOI_NGUYEN
                and room["players"][sid]["alive"]
                for sid in room["players"]
            )
            return {
                "wolves": wolves,
                "targets": targets,
                "can_curse": has_curse and not room["curse_used"],
            }
        elif step == "seer":
            seer = self._find_alive_role(room, ROLE_TIEN_TRI)
            if not seer:
                return {"skip": True}
            targets = [sid for sid in alive_players if sid != seer]
            return {"seer": seer, "targets": targets}
        elif step == "guard":
            guard = self._find_alive_role(room, ROLE_BAO_VE)
            if not guard:
                return {"skip": True}
            last_guarded = room["phase_data"].get("guard_last")
            targets = [sid for sid in alive_players if sid != last_guarded]
            return {"guard": guard, "targets": targets}
        elif step == "witch":
            witch = self._find_alive_role(room, ROLE_PHU_THUY)
            if not witch:
                return {"skip": True}
            wolf_target = room["phase_data"].get("wolf_target")
            # Kiểm tra nạn nhân có bị bảo vệ không
            guard_target = room["phase_data"].get("guard_target")
            victim_saved_by_guard = (wolf_target == guard_target) if wolf_target and guard_target else False
            
            actual_victim = None
            if wolf_target and not victim_saved_by_guard:
                # Kiểm tra nạn nhân có bị nguyền thay vì giết không
                curse_target = room["phase_data"].get("curse_target")
                if wolf_target != curse_target:
                    actual_victim = wolf_target

            return {
                "witch": witch,
                "victim": actual_victim,
                "victim_name": room["players"][actual_victim]["name"] if actual_victim else None,
                "can_heal": not room["witch_heal_used"] and actual_victim is not None,
                "can_poison": not room["witch_poison_used"],
                "poison_targets": [sid for sid in alive_players if sid != witch],
            }
        return {}

    def process_wolf_action(self, room_id, wolf_sid, target_sid, use_curse=False):
        """Xử lý hành động của sói."""
        room = self.rooms.get(room_id)
        if not room:
            return False

        # Lưu vote của sói này
        if "wolf_votes" not in room["phase_data"]:
            room["phase_data"]["wolf_votes"] = {}
        room["phase_data"]["wolf_votes"][wolf_sid] = target_sid

        # Kiểm tra tất cả sói đã vote chưa
        wolves = [sid for sid, p in room["players"].items()
                   if p["alive"] and p["role"] in WOLF_ROLES]
        all_voted = all(w in room["phase_data"]["wolf_votes"] for w in wolves)

        if all_voted:
            # Tìm target được vote nhiều nhất
            votes = list(room["phase_data"]["wolf_votes"].values())
            target = max(set(votes), key=votes.count)
            room["phase_data"]["wolf_target"] = target

            # Xử lý Sói Nguyền
            if use_curse and not room["curse_used"]:
                soi_nguyen = self._find_alive_role(room, ROLE_SOI_NGUYEN)
                if soi_nguyen:
                    room["phase_data"]["curse_target"] = target
                    room["curse_used"] = True

            room["night_actions_received"].add("wolves")
            return True
        return False

    def process_seer_action(self, room_id, seer_sid, target_sid):
        """Tiên tri soi 1 người. Trả về True nếu là sói."""
        room = self.rooms.get(room_id)
        if not room:
            return None

        target = room["players"].get(target_sid)
        if not target:
            return None

        room["phase_data"]["seer_target"] = target_sid
        room["night_actions_received"].add("seer")

        # Kiểm tra vai trò gốc (nếu bị nguyền vẫn hiện vai gốc? Không - hiện vai hiện tại)
        is_wolf = target["role"] in WOLF_ROLES
        return is_wolf

    def process_guard_action(self, room_id, guard_sid, target_sid):
        """Bảo vệ chọn người bảo vệ."""
        room = self.rooms.get(room_id)
        if not room:
            return False

        room["phase_data"]["guard_target"] = target_sid
        room["night_actions_received"].add("guard")
        return True

    def process_witch_action(self, room_id, witch_sid, heal=False, poison_target=None):
        """Phù thủy quyết định cứu/giết."""
        room = self.rooms.get(room_id)
        if not room:
            return False

        if heal and not room["witch_heal_used"]:
            room["phase_data"]["witch_heal"] = True
            room["witch_heal_used"] = True

        if poison_target and not room["witch_poison_used"]:
            room["phase_data"]["witch_poison_target"] = poison_target
            room["witch_poison_used"] = True

        room["night_actions_received"].add("witch")
        return True

    def resolve_night(self, room_id):
        """Xử lý kết quả đêm. Trả về danh sách người chết và events."""
        room = self.rooms.get(room_id)
        if not room:
            return [], []

        pd = room["phase_data"]
        dead = []
        events = []

        wolf_target = pd.get("wolf_target")
        guard_target = pd.get("guard_target")
        curse_target = pd.get("curse_target")
        witch_heal = pd.get("witch_heal", False)
        witch_poison_target = pd.get("witch_poison_target")

        # 1. Xử lý sói cắn
        if wolf_target:
            saved = False

            # Bị nguyền → không chết, đổi phe
            if wolf_target == curse_target:
                player = room["players"][wolf_target]
                player["cursed"] = True
                player["role"] = ROLE_SOI_DEN  # Trở thành sói
                events.append({
                    "type": "cursed",
                    "target": wolf_target,
                    "name": player["name"],
                })
                saved = True

            # Bảo vệ cứu
            if wolf_target == guard_target and not saved:
                saved = True
                events.append({
                    "type": "guard_saved",
                    "target": wolf_target,
                    "name": room["players"][wolf_target]["name"],
                })

            # Phù thủy cứu
            if witch_heal and not saved:
                saved = True
                events.append({
                    "type": "witch_healed",
                    "target": wolf_target,
                    "name": room["players"][wolf_target]["name"],
                })

            # Nếu không ai cứu → chết
            if not saved:
                room["players"][wolf_target]["alive"] = False
                dead.append(wolf_target)
                events.append({
                    "type": "wolf_kill",
                    "target": wolf_target,
                    "name": room["players"][wolf_target]["name"],
                })

        # 2. Xử lý phù thủy ném bình độc
        if witch_poison_target:
            room["players"][witch_poison_target]["alive"] = False
            if witch_poison_target not in dead:
                dead.append(witch_poison_target)
            events.append({
                "type": "witch_poison",
                "target": witch_poison_target,
                "name": room["players"][witch_poison_target]["name"],
            })

        # Lưu guard_last cho đêm sau
        room["phase_data"]["guard_last"] = guard_target

        room["dead_tonight"] = dead
        room["game_log"].append({
            "night": room["night_number"],
            "dead": [room["players"][sid]["name"] for sid in dead],
            "events": events,
        })

        return dead, events

    def advance_night_step(self, room_id):
        """Chuyển sang bước tiếp theo trong đêm. Trả về step mới hoặc None nếu hết đêm."""
        room = self.rooms.get(room_id)
        if not room:
            return None

        room["night_step_index"] += 1

        # Skip các bước không có người chơi tương ứng
        while room["night_step_index"] < len(NIGHT_ORDER):
            step = NIGHT_ORDER[room["night_step_index"]]
            info = self.get_night_action_info(room_id, step)
            if info.get("skip"):
                room["night_actions_received"].add(step)
                room["night_step_index"] += 1
            else:
                return step

        # Hết đêm
        return None

    # --------------------------------------------------------
    # Logic Ban Ngày
    # --------------------------------------------------------
    def start_day(self, room_id):
        """Chuyển sang ban ngày."""
        room = self.rooms.get(room_id)
        if not room:
            return
        room["state"] = STATE_DAY_REPORT

    def start_discussion(self, room_id):
        """Bắt đầu thảo luận."""
        room = self.rooms.get(room_id)
        if not room:
            return
        room["state"] = STATE_DAY_DISCUSS

    def start_vote(self, room_id):
        """Bắt đầu bỏ phiếu."""
        room = self.rooms.get(room_id)
        if not room:
            return
        room["state"] = STATE_DAY_VOTE
        room["phase_data"]["votes"] = {}

    def process_vote(self, room_id, voter_sid, target_sid):
        """Xử lý 1 phiếu bầu. Trả về (all_voted, vote_counts)."""
        room = self.rooms.get(room_id)
        if not room:
            return False, {}

        room["phase_data"]["votes"][voter_sid] = target_sid

        alive = self._alive_players(room)
        all_voted = all(sid in room["phase_data"]["votes"] for sid in alive)

        # Đếm phiếu
        vote_counts = {}
        for v_target in room["phase_data"]["votes"].values():
            if v_target == "skip":
                continue
            vote_counts[v_target] = vote_counts.get(v_target, 0) + 1

        return all_voted, vote_counts

    def resolve_vote(self, room_id):
        """Xử lý kết quả bỏ phiếu. Trả về (hanged_sid, is_tie)."""
        room = self.rooms.get(room_id)
        if not room:
            return None, True

        votes = room["phase_data"].get("votes", {})
        vote_counts = {}
        skip_count = 0
        for target in votes.values():
            if target == "skip":
                skip_count += 1
                continue
            vote_counts[target] = vote_counts.get(target, 0) + 1

        if not vote_counts:
            return None, False  # Tất cả skip

        max_votes = max(vote_counts.values())

        # Kiểm tra hòa
        top_candidates = [sid for sid, count in vote_counts.items() if count == max_votes]
        
        # Nếu skip nhiều hơn hoặc bằng max votes → không ai chết
        if skip_count >= max_votes:
            return None, False

        if len(top_candidates) > 1:
            return None, True  # Hòa phiếu

        hanged = top_candidates[0]
        room["players"][hanged]["alive"] = False
        return hanged, False

    # --------------------------------------------------------
    # Thợ Săn
    # --------------------------------------------------------
    def check_hunter_death(self, room_id, dead_sids):
        """Kiểm tra Thợ Săn có trong danh sách chết không."""
        room = self.rooms.get(room_id)
        if not room:
            return None

        for sid in dead_sids:
            player = room["players"].get(sid)
            if player and player["role"] == ROLE_THO_SAN:
                return sid
        return None

    def hunter_shoot(self, room_id, hunter_sid, target_sid):
        """Thợ săn bắn chết 1 người."""
        room = self.rooms.get(room_id)
        if not room:
            return None

        room["players"][target_sid]["alive"] = False
        return target_sid

    # --------------------------------------------------------
    # Kiểm tra thắng/thua
    # --------------------------------------------------------
    def check_win_condition(self, room_id):
        """Kiểm tra điều kiện thắng. Trả về 'wolves', 'villagers', hoặc None."""
        room = self.rooms.get(room_id)
        if not room:
            return None

        wolves_alive = sum(
            1 for p in room["players"].values()
            if p["alive"] and p["role"] in WOLF_ROLES
        )
        villagers_alive = sum(
            1 for p in room["players"].values()
            if p["alive"] and p["role"] not in WOLF_ROLES
        )

        if wolves_alive == 0:
            room["state"] = STATE_GAME_OVER
            return "villagers"
        if wolves_alive >= villagers_alive:
            room["state"] = STATE_GAME_OVER
            return "wolves"
        return None

    # --------------------------------------------------------
    # Chuẩn bị đêm mới
    # --------------------------------------------------------
    def prepare_new_night(self, room_id):
        """Chuẩn bị cho đêm mới."""
        room = self.rooms.get(room_id)
        if not room:
            return

        guard_last = room["phase_data"].get("guard_last")
        room["night_number"] += 1
        room["phase_data"] = self._empty_phase_data()
        room["phase_data"]["guard_last"] = guard_last
        room["night_step_index"] = 0
        room["night_actions_received"] = set()
        room["dead_tonight"] = []
        room["state"] = STATE_NIGHT

    # --------------------------------------------------------
    # Tiện ích
    # --------------------------------------------------------
    def _empty_phase_data(self):
        return {
            "wolf_target": None,
            "wolf_votes": {},
            "guard_target": None,
            "guard_last": None,
            "seer_target": None,
            "witch_heal": False,
            "witch_poison_target": None,
            "curse_target": None,
            "votes": {},
        }

    def _alive_players(self, room):
        """Trả về danh sách SID còn sống."""
        return [sid for sid, p in room["players"].items() if p["alive"]]

    def _find_alive_role(self, room, role):
        """Tìm SID người chơi còn sống có vai trò cụ thể."""
        for sid, p in room["players"].items():
            if p["alive"] and p["role"] == role:
                return sid
        return None

    def get_all_roles_reveal(self, room_id):
        """Tiết lộ tất cả vai trò khi game kết thúc."""
        room = self.rooms.get(room_id)
        if not room:
            return []
        result = []
        for sid in room["player_order"]:
            if sid not in room["players"]:
                continue
            p = room["players"][sid]
            result.append({
                "sid": sid,
                "name": p["name"],
                "role": p["original_role"],
                "role_name": ROLE_NAMES.get(p["original_role"], "?"),
                "role_image": ROLE_IMAGES.get(p["original_role"], ""),
                "alive": p["alive"],
                "was_cursed": p["cursed"],
            })
        return result

    def reset_room(self, room_id):
        """Reset phòng về lobby."""
        room = self.rooms.get(room_id)
        if not room:
            return
        room["state"] = STATE_LOBBY
        room["night_number"] = 0
        room["phase_data"] = self._empty_phase_data()
        room["dead_tonight"] = []
        room["game_log"] = []
        room["witch_heal_used"] = False
        room["witch_poison_used"] = False
        room["curse_used"] = False
        for p in room["players"].values():
            p["role"] = None
            p["original_role"] = None
            p["alive"] = True
            p["cursed"] = False