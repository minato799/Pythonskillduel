from __future__ import annotations

import json
import os
import queue
import random
import socket
import sys
import threading
import time
from copy import deepcopy
from enum import StrEnum, auto
from textwrap import dedent
from typing import Any, Iterable, Literal, TypedDict

from player import Player
from skils import Deck, Skill, chose_skill

DEFAULT_PORT = 5555
DEFAULT_CHAT_PORT = DEFAULT_PORT + 1

MAX_ROOM_CLIENTS = 10

BOLD = "\033[1m"
DIM = "\033[90m"
BLACK = "\033[30m"
WHITE = "\033[97m"
CYAN = "\033[96m"
YELLOW = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
GREEN = "\033[92m"

BG_BLACK = "\033[40m"
BG_CYAN = "\033[46m"
BG_YELLOW = "\033[43m"
BG_WHITE = "\033[47m"

RESET = f"\033[0m{BG_BLACK}{WHITE}"


EMOTE_CATEGORIES = [
    ("1", "👋 开始", ["哈喽", "向你问好，我的朋友", "祝好运，玩开心"]),
    ("2", "🏁 结束", ["感谢带来这场比赛", "打得不错，我的朋友", "GG！"]),
    ("3", "👍 优秀", ["谢谢", "漂亮的卡组", "感谢"]),
    ("4", "💦 差劲", ["哎哟", "那是个错误", "抱歉"]),
    ("5", "🎉 欢呼", ["漂亮！", "打得不错", "那还挺酷"]),
    ("6", "😏 嘲讽", ["你在打什么注意？", "哇哈哈哈！", "你在开玩笑吗？"]),
    ("7", "⏳ 批评", ["zzz", "该你了", "轮到我了吗？"]),
    ("8", "📢 宣告", ["好痛！", "我们绝不投降！", "该死！"]),
    (
        "9",
        "🎖️ 专属",
        [
            "看啊，看啊，这是谁来了？",
            "来日再会",
            "生有涯，艺无涯",
            "英勇献身的好日子",
            "你好，同志",
            "义重如山岳，死轻如鸿毛",
            "一场光荣的战斗",
            "沙漠之狐向您致敬",
            "赴死之时",
            "人有失手，马有失蹄！",
            "统治吧！不列颠尼亚！",
            "幸运之神，眷顾勇者！",
        ],
    ),
]
EMOTE_MAP = {f"{cid}{idx}": phrase for cid, _, phrases in EMOTE_CATEGORIES for idx, phrase in enumerate(phrases, 1)}


class GlobalInputManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._target_q = None
        self._active = threading.Event()
        self._started = False

    def _loop(self):
        while True:
            self._active.wait()
            try:
                line = sys.stdin.readline()
            except Exception:
                val = None
            else:
                val = None if not line else line.rstrip("\r\n")
            with self._lock:
                q = self._target_q
            if q is not None:
                q.put(val)
            if val is None:
                break

    def attach(self):
        q = queue.Queue()
        with self._lock:
            self._target_q = q
        self._active.set()
        if not self._started:
            self._started = True
            threading.Thread(target=self._loop, daemon=True).start()
        return q

    def detach(self):
        with self._lock:
            self._target_q = None
        self._active.clear()


INPUT_MGR = GlobalInputManager()


def get_local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def clear_screen():
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")
        print(f"{BG_BLACK}{WHITE}\033[3J\033[2J\033[H", end="", flush=True)
    else:
        print(f"{BG_BLACK}{WHITE}" + ("\n" * 50), end="", flush=True)


def get_max_actions(round_num: int):
    return min((round_num - 1) // 2 + 1, 3)
    # return {
    #     1: 1,
    #     2: 1,
    #     3: 2,
    #     4: 2,
    # }.get(round_num, 3)


def get_live_preview(skill: Skill, player: Player, other: Player):
    player = deepcopy(player)
    other = deepcopy(other)
    player_before = deepcopy(player)
    other_before = deepcopy(other)
    cost = (player >> other).use_skill(skill)

    effects = []
    if other_before.hp - other.hp:
        effects.append(f"{other_before.hp - other.hp} 伤")
    if other_before.mp - other.mp:
        effects.append(f"对方扣除 {other_before.mp - other.mp} MP")
    if player.hp - player_before.hp:
        effects.append(f"{player.hp - player_before.hp:+} HP")
    if player.mp - player_before.mp:
        effects.append(f"{player.mp - player_before.mp:+} MP")
    if len(player.skills) - len(player_before.skills):
        effects.append(f"{len(player.skills) - len(player_before.skills):+} 技能")
    if len(other_before.public_skill_slots) - len(other.public_skill_slots):
        effects.append(f"窥 {len(other_before.public_skill_slots) - len(other.public_skill_slots)} 牌")

    if cost < 0:
        cost_str = f" (加{-cost}次数)"
    elif cost == 0:
        cost_str = " (不耗次数)"
    elif cost == 1:
        cost_str = ""
    else:
        cost_str = f" ({cost}费)"

    return f"→ {BOLD}{' / '.join(effects) if effects else '无效果'}{cost_str}{RESET}"


class GamePhase(StrEnum):
    COMBAT = auto()
    ENDED = auto()


class GameState:
    MAX_ROUNDS = 12

    def __init__(self, p1: Player | None = None, p2: Player | None = None):
        self.p1 = p1 if p1 is not None else Player("玩家 1")
        self.p2 = p2 if p2 is not None else Player("玩家 2")
        self.reset()

    def reset(self):
        self.first_player = random.choice([0, 1])
        self.active_player = self.first_player
        self.turns_played = 0
        self.actions_left = 1
        self.surrender_by = None
        self.last_draw = ""
        self.last_action_log = ""
        self.last_emote_banner = ""
        self.phase: GamePhase = GamePhase.COMBAT
        self.begin_turn(first=True)

    @property
    def round_num(self):
        return (self.turns_played // 2) + 1

    @property
    def max_actions(self):
        return get_max_actions(self.round_num)

    def evaluate_active_player(self) -> tuple[Player, Player]:
        p = self.p1 if self.active_player == 0 else self.p2
        opp = self.p2 if self.active_player == 0 else self.p1
        return p, opp

    def begin_turn(self, first=False):
        p, _ = self.evaluate_active_player()
        self.actions_left = self.max_actions

        drawn = p.draw_skill()
        if drawn:
            self.last_draw = f"✨ 本回合获得: {drawn}"
        else:
            self.last_draw = f"⚠️ 技能栏已满 ({len(p.skills)}/{p.MAX_SKILLS})，未抽取新技能"

        if first:
            first_name = self.p1.name if self.first_player == 0 else self.p2.name
            self.last_action_log = f"🎲 随机先手: 本局由 {first_name} 先攻！"

    def apply_skill(self, skill_idx: int):
        p, opp = self.evaluate_active_player()

        chosen = p.pop_skill(skill_idx)
        cost = (p >> opp).use_skill(chosen)
        self.actions_left -= cost
        self.last_action_log = f"⚡ {p.name} 使用了 {chosen}"

        if not (p.alive and opp.alive):
            self.phase = GamePhase.ENDED
        elif self.actions_left <= 0 or not p.skills:
            self.end_turn()

    def end_turn(self):
        p, opp = self.evaluate_active_player()

        p.mp += 1
        self.turns_played += 1
        if not (p.alive and opp.alive) or self.turns_played >= self.MAX_ROUNDS * 2:
            self.phase = GamePhase.ENDED
            return
        self.active_player ^= 1  # = not self.active_player
        self.begin_turn(first=False)

    def surrender(self, player_idx):
        self.surrender_by = player_idx
        p = self.p1 if player_idx == 0 else self.p2
        p.hp = 0
        self.phase = GamePhase.ENDED

    def to_snapshot(self, viewer_role, *, spectators_count=0, pending_swap=None, queue_len=0) -> GameSnapshot:
        return {
            "self": deepcopy(self),
            "viewer_role": viewer_role,
            "spectators_count": spectators_count,
            "pending_swap": pending_swap,
            "queue_len": queue_len,
        }


class GameSnapshot(TypedDict):
    self: GameState
    viewer_role: Literal[0, 1, 2]  # 几个魔法常量 作用未知
    spectators_count: int
    pending_swap: Any | None  # 代码看不懂，我也不知道这里应该是什么数据类型
    queue_len: int


class BaseGame:
    def __init__(self, game_state: GameState | None = None) -> None:
        self.game_state = game_state if game_state is not None else GameState()

    def build_header(self, extra_tag="") -> str:
        turn_badge = (
            f"{BG_CYAN}{BLACK}{BOLD} {self.game_state.p1.name} {RESET}"
            if self.game_state.active_player == 0
            else f"{BG_YELLOW}{BLACK}{BOLD} {self.game_state.p2.name} {RESET}"
        )
        action_info = (
            f"  |  剩余出招: {BOLD}{self.game_state.actions_left}/{self.game_state.max_actions}{RESET}"
            if self.game_state.actions_left is not None
            else ""
        )
        lines = [
            f"{DIM}{'=' * 52}{RESET}",
            f"{BOLD}第 {self.game_state.round_num}/{self.game_state.MAX_ROUNDS} 回合{RESET}"
            + f"  |  当前行动: {turn_badge}{action_info}{extra_tag}",
            f"{DIM}{'=' * 52}{RESET}",
            f"  {CYAN}{self.game_state.p1.name:<12}{RESET}"
            + f" HP: {BOLD}{self.game_state.p1.hp}{RESET}/{self.game_state.p1.MAX_HP}"
            + f"   MP: {BOLD}{self.game_state.p1.mp}{RESET}/{self.game_state.p1.MAX_MP}",
            f"  {YELLOW}{self.game_state.p2.name:<12}{RESET}"
            + f" HP: {BOLD}{self.game_state.p2.hp}{RESET}/{self.game_state.p2.MAX_HP}"
            + f"   MP: {BOLD}{self.game_state.p2.mp}{RESET}/{self.game_state.p2.MAX_MP}",
            f"{DIM}{'-' * 52}{RESET}",
        ]
        return "\n".join(lines)

    def _build_skill_display(self, p: Player, *, indexed=False) -> list[str]:
        if not p.skills:
            return [f"  {DIM}(暂无技能){RESET}"]

        return [
            (
                "  "
                + "    ".join(
                    f"{DIM}{f'{idx + 1}' if indexed else '•'}{RESET} {p.skills[idx].name}"
                    f"{f'{MAGENTA}[明]{RESET}' if (idx < len(p.public_skill_slots) and p.public_skill_slots[idx]) else ''}"
                    for idx in range(row_start, min(row_start + 3, len(p.skills)))
                )
            )
            for row_start in range(0, len(p.skills), 3)
        ]

    def build_skill_slots(self, p: Player, title="你的技能栏") -> str:
        lines = [f"{BOLD}{title} ({len(p.skills)}/{p.MAX_SKILLS}):{RESET}"]
        lines.extend(self._build_skill_display(p))
        lines.append(f"{DIM}{'-' * 52}{RESET}")
        return "\n".join(lines)

    def build_skill_slots_interactive(self, p: Player, opp: Player, title="你的技能栏") -> str:
        lines = [f"{BOLD}{title} ({len(p.skills)}/{p.MAX_SKILLS}):{RESET}"]
        lines.extend(self._build_skill_display(p, indexed=True))

        unique_in_hand = list(dict.fromkeys(p.skills))
        if unique_in_hand:
            lines.append(f"{DIM}{'-' * 52}{RESET}")
            lines.append(f"{BOLD}手牌效果 {DIM}(当前 {p.mp} MP){RESET}:")
            lines.extend(f"  {sk.name}  {DIM}{sk.description}{RESET} {get_live_preview(sk, p, opp)}" for sk in unique_in_hand)

        lines.append(f"{DIM}{'-' * 52}{RESET}")
        return "\n".join(lines)

    def build_opp_intel_view(self, opp: Player, p: Player):
        total = len(opp.skills)
        revealed = [sk for sk, k in zip(opp.skills, opp.public_skill_slots) if k]
        hidden_cnt = total - len(revealed)
        lines = [
            f"{BOLD}🔍 敌方情报 — {opp.name} (手牌 {total}/{opp.MAX_SKILLS}，已探明 {len(revealed)} 张):{RESET}",
            f"{DIM}{'-' * 52}{RESET}",
        ]
        if total == 0:
            lines.append(f"  {DIM}(敌方当前无手牌){RESET}")
        else:
            if revealed:
                lines.append(f"  {MAGENTA}已探明技能:{RESET}")
                lines.extend(
                    f"    • {BOLD}{sk.name}{RESET}  {DIM}{sk.description}{RESET} {get_live_preview(sk, opp, p)}"
                    for sk in revealed
                )
            else:
                lines.append(f"  {DIM}(尚未探明任何敌方技能，可使用 👁️ 侦察 获取情报){RESET}")
            if hidden_cnt > 0:
                lines.append(f"  {DIM}未知暗牌: 🎴 × {hidden_cnt} 张{RESET}")
        lines.append(f"{DIM}{'-' * 52}{RESET}")
        lines.append(f"{BOLD}按 [I] 或直接按 [Enter] 返回己方手牌视图{RESET}")
        return "\n".join(lines)

    def main_loop(self):
        raise NotImplementedError


class GameAI(BaseGame):
    def __init__(self, game_state: GameState | None = None) -> None:
        super().__init__(
            game_state
            if game_state is not None
            else GameState(
                Player("玩家 (你)"),
                Player("🤖 AI 对手"),
            )
        )

    def main_loop(self):
        clear_screen()
        print(build_rules_block(f"最多 {self.game_state.MAX_ROUNDS} 回合 · 挑战智能 AI", "玩家 (你)", "🤖 AI 对手"))
        input(f"{BOLD}按 Enter 开始...{RESET}")

        while True:
            self.game_state.reset()
            show_intel = False

            def render_ai(emote_cat=None, picking=False):
                clear_screen()
                print(render_snapshot(game.to_snapshot(0), show_intel=show_intel))
                if picking:
                    print(build_emote_menu(emote_cat))

            while game.phase == "combat":
                if game.active_player == 0:
                    render_ai()
                    if show_intel:
                        cmd = input().strip()
                        if cmd.upper() in ("I", ""):
                            show_intel = False
                        continue

                    valid = [str(i + 1) for i in range(len(game.skills[0]))]
                    sk_choice = input(
                        f"技能 {BOLD}[1-{len(game.skills[0])}]{RESET}，{BOLD}[0]{RESET} 结束，{CYAN}[I]{RESET} 情报，{YELLOW}[E]{RESET} 表情，{RED}[Q]{RESET} 投降: "
                    ).strip()
                    while sk_choice not in valid and sk_choice.upper() not in ("0", "Q", "I", "E"):
                        sk_choice = input(f"{RED}无效输入，请选择 1-{len(game.skills[0])}、0、I、E 或 Q: {RESET}").strip()

                    if sk_choice.upper() == "I":
                        show_intel = True
                    elif sk_choice.upper() == "E":
                        chosen_emote = pick_emote_local(render_ai)
                        if chosen_emote:
                            game.last_emote_banner = f"{game.p1_name}: “{chosen_emote}”"
                            if random.random() < 0.7:
                                ai_reply = random.choice(list(EMOTE_MAP.values()))
                                game.last_emote_banner += f"   |   {game.p2_name}: “{ai_reply}”"
                    elif sk_choice.upper() == "Q":
                        game.surrender(0)
                    elif sk_choice == "0":
                        game.end_turn()
                    else:
                        game.apply_skill(int(sk_choice) - 1)
                else:
                    show_intel = False
                    render_ai()
                    print(f"{YELLOW}🤖 AI 正在思考策略...{RESET}")
                    time.sleep(0.85)
                    unk = sum(1 for k in game.known[0] if not k)
                    idx = ai_choose_next_skill(
                        game.skills[1],
                        game.hp[1],
                        game.mp[1],
                        game.hp[0],
                        game.mp[0],
                        game.actions_left,
                        game.round_num,
                        game.max_actions,
                        unknown_opp_cnt=unk,
                    )
                    if idx is None:
                        game.end_turn()
                    else:
                        game.apply_skill(idx)
                        if random.random() < 0.25:
                            game.last_emote_banner = f"{game.p2_name}: “{random.choice(list(EMOTE_MAP.values()))}”"
                        render_ai()
                        print(f"{YELLOW}🤖 AI 行动中...{RESET}")
                        time.sleep(0.7)

            render_ai()
            choice = input(f"输入 {BOLD}R{RESET} 再来一局，直接按 {BOLD}Enter{RESET} 返回主菜单: ").strip().lower()
            if choice != "r":
                break


class GameLocal(BaseGame): ...


class GameLAN(BaseGame): ...


def build_rules_block(mode_subtitle, p1_label="玩家 1", p2_label="玩家 2"):
    lines = [
        f"{DIM}{'=' * 48}{RESET}",
        f"{BOLD}          ⚔️  随 机 技 能 对 决  ⚔️{RESET}",
        f"{DIM}           {mode_subtitle}{RESET}",
        f"{DIM}{'=' * 48}{RESET}",
        f"  初始: {BOLD}{START_HP}{RESET} HP / {BOLD}{START_MP}{RESET} MP / {BOLD}{START_SKILLS}{RESET} 技能 (上限 {MAX_SKILLS})",
        f"  出招: 第 1–3 回合 {BOLD}1{RESET} 次，第 4+ 回合 {BOLD}2{RESET} 次",
        f"  指令: {CYAN}I{RESET} 敌方情报 | {YELLOW}E{RESET} 战术表情 | {MAGENTA}C{RESET} 聊天 | {RED}Q{RESET} 投降",
        f"  联机: {GREEN}/join{RESET} 申请上场 | {GREEN}/y{RESET} 同意 | {GREEN}/spec{RESET} 观战\n",
        f"{BOLD}技能一览{RESET}",
    ]
    for name, desc in SKILLS.items():
        lines.append(f"  {name}  {DIM}{desc}{RESET}")
    lines.append(f"{DIM}{'-' * 48}{RESET}")
    return "\n".join(lines)


def build_end_screen(p1_hp, p1_mp, p2_hp, p2_mp, round_num, p1_name="玩家 1", p2_name="玩家 2", surrender_by=None):
    if surrender_by == 0:
        banner = f"             {BG_YELLOW}{BLACK}{BOLD}   🏳️ {p1_name} 投降 · {p2_name} 获胜   {RESET}\n"
    elif surrender_by == 1:
        banner = f"             {BG_CYAN}{BLACK}{BOLD}   🏳️ {p2_name} 投降 · {p1_name} 获胜   {RESET}\n"
    elif p1_hp == p2_hp:
        banner = f"             {BG_WHITE}{BLACK}{BOLD}   🤝 势均力敌 · 平局   {RESET}\n"
    elif p1_hp > p2_hp:
        banner = f"             {BG_CYAN}{BLACK}{BOLD}   🏆 {p1_name} 获得胜利   {RESET}\n"
    else:
        banner = f"             {BG_YELLOW}{BLACK}{BOLD}   🏆 {p2_name} 获得胜利   {RESET}\n"

    lines = [
        f"{DIM}{'=' * 52}{RESET}",
        f"{BOLD}                 🏁  对 决 结 束  🏁{RESET}",
        f"{DIM}                 共进行 {round_num} / {MAX_ROUNDS} 回合{RESET}",
        f"{DIM}{'=' * 52}{RESET}\n",
        banner,
        f"{BOLD}最终战绩{RESET}",
        f"  {CYAN}{p1_name:<12}{RESET} 剩余 HP: {BOLD}{max(0, p1_hp)}{RESET}   剩余 MP: {BOLD}{p1_mp}{RESET}",
        f"  {YELLOW}{p2_name:<12}{RESET} 剩余 HP: {BOLD}{max(0, p2_hp)}{RESET}   剩余 MP: {BOLD}{p2_mp}{RESET}\n",
        f"{DIM}{'-' * 52}{RESET}",
    ]
    return "\n".join(lines)


def build_emote_menu(cat_id=None):
    if not cat_id:
        lines = [f"{BOLD}选择表情类型 {DIM}(可直接输入两位如 62、910 秒发，回车取消){RESET}:"]
        row1 = [f"{YELLOW}[{cid}]{RESET}{cname}" for cid, cname, _ in EMOTE_CATEGORIES[:5]]
        row2 = [f"{YELLOW}[{cid}]{RESET}{cname}" for cid, cname, _ in EMOTE_CATEGORIES[5:]]
        lines.append("  " + "  ".join(row1))
        lines.append("  " + "  ".join(row2))
        return "\n".join(lines)

    for cid, cname, phrases in EMOTE_CATEGORIES:
        if cid == cat_id:
            lines = [f"{BOLD}{cname} — 选择台词 {DIM}(回车取消){RESET}:"]
            for idx, p in enumerate(phrases, 1):
                lines.append(f"  {YELLOW}[{idx}]{RESET} {p}")
            return "\n".join(lines)
    return ""


def get_emote_prompt(cat_id):
    if not cat_id:
        return "选择类型 [1-9] (或组合如 910): "
    for cid, _, phrases in EMOTE_CATEGORIES:
        if cid == cat_id:
            return f"选择台词 [1-{len(phrases)}]: "
    return "选择台词: "


def pick_emote_local(render_fn):
    cat = None
    while True:
        render_fn(emote_cat=cat, picking=True)
        raw = input(f"{YELLOW}{get_emote_prompt(cat)}{RESET}").strip()
        if not raw:
            return None
        if cat is None:
            if raw in EMOTE_MAP:
                return EMOTE_MAP[raw]
            if any(c == raw for c, _, _ in EMOTE_CATEGORIES):
                cat = raw
                continue
            return None
        else:
            code = f"{cat}{raw}"
            return EMOTE_MAP.get(code)


def render_snapshot(snap, chat_history=None, show_intel=False):
    phase = snap["phase"]
    role = snap["viewer_role"]
    spec_cnt = snap.get("spectators_count", 0)
    spec_tag = f"  |  👁️ 观战: {BOLD}{spec_cnt}{RESET}" if spec_cnt > 0 else ""
    q_cnt = snap.get("queue_len", 0)
    q_tag = f" (排队 {q_cnt} 人)" if q_cnt > 1 else ""

    if phase == "lobby":
        lines = [
            build_rules_block(f"最多 {MAX_ROUNDS} 回合 · 联机对战室", snap["p1_name"], snap["p2_name"]),
            f"  对战席: {CYAN}{BOLD}{snap['p1_name']}{RESET}  VS  {YELLOW}{BOLD}{snap['p2_name']}{RESET}{spec_tag}",
        ]
        if snap.get("last_emote_banner"):
            lines.append(f"  {BG_YELLOW}{BLACK}{BOLD} {snap['last_emote_banner']} {RESET}")
        if snap.get("pending_swap"):
            lines.append(f"  {GREEN}{BOLD}🔔 {snap['pending_swap']} 申请加入对战席！{q_tag}{RESET}")
        if chat_history:
            lines.append(f"{DIM}--- 房间聊天 ---{RESET}")
            for s, txt in chat_history[-6:]:
                lines.append(f"  {MAGENTA}{s}{RESET}: {txt}")
        lines.append(f"{DIM}{'-' * 52}{RESET}")
        return "\n".join(lines)

    if phase == "ended":
        lines = [
            build_end_screen(
                snap["hp"][0],
                snap["mp"][0],
                snap["hp"][1],
                snap["mp"][1],
                snap["round_num"],
                snap["p1_name"],
                snap["p2_name"],
                snap["surrender_by"],
            ),
            f"  对战席: {CYAN}{BOLD}{snap['p1_name']}{RESET}  VS  {YELLOW}{BOLD}{snap['p2_name']}{RESET}{spec_tag}",
        ]
        if snap.get("last_emote_banner"):
            lines.append(f"  {BG_YELLOW}{BLACK}{BOLD} {snap['last_emote_banner']} {RESET}")
        if snap.get("pending_swap"):
            lines.append(f"  {GREEN}{BOLD}🔔 {snap['pending_swap']} 申请替换上场！{q_tag}{RESET}")
        if chat_history:
            lines.append(f"{DIM}--- 赛后聊天 ---{RESET}")
            for s, txt in chat_history[-6:]:
                lines.append(f"  {MAGENTA}{s}{RESET}: {txt}")
        lines.append(f"{DIM}{'-' * 52}{RESET}")
        return "\n".join(lines)

    active = snap["active_player"]
    lines = [
        build_header(
            snap["round_num"],
            active,
            snap["hp"][0],
            snap["mp"][0],
            snap["hp"][1],
            snap["mp"][1],
            snap["p1_name"],
            snap["p2_name"],
            snap["actions_left"],
            snap["max_actions"],
            extra_tag=spec_tag,
        )
    ]
    if snap.get("last_emote_banner"):
        lines.append(f"{BG_YELLOW}{BLACK}{BOLD} {snap['last_emote_banner']} {RESET}")
    if snap.get("last_action_log"):
        lines.append(f"{BOLD}{snap['last_action_log']}{RESET}")
    if snap.get("last_draw") and role == active:
        lines.append(f"{CYAN}{BOLD}{snap['last_draw']}{RESET}")
    if snap.get("pending_swap"):
        lines.append(f"{GREEN}{BOLD}🔔 {snap['pending_swap']} 申请下局替换上场！{q_tag}{RESET}")
    lines.append(f"{DIM}{'-' * 52}{RESET}")

    if role == 0:
        if show_intel:
            lines.append(build_opp_intel_view(snap["p2_name"], snap["p2_skills"], snap.get("p2_known", []), snap["mp"][1]))
        else:
            known_cnt = sum(1 for k in snap.get("p2_known", []) if k)
            lines.append(
                build_skill_slots(
                    snap["p1_skills"], snap["mp"][0], "你的技能栏", interactive=(active == 0), known_flags=snap.get("p1_known")
                )
            )
            lines.append(f"{DIM}敌方情报: 已探明 {known_cnt}/{len(snap['p2_skills'])} 张 (按 [I] 切换查看){RESET}")
    elif role == 1:
        if show_intel:
            lines.append(build_opp_intel_view(snap["p1_name"], snap["p1_skills"], snap.get("p1_known", []), snap["mp"][0]))
        else:
            known_cnt = sum(1 for k in snap.get("p1_known", []) if k)
            lines.append(
                build_skill_slots(
                    snap["p2_skills"], snap["mp"][1], "你的技能栏", interactive=(active == 1), known_flags=snap.get("p2_known")
                )
            )
            lines.append(f"{DIM}敌方情报: 已探明 {known_cnt}/{len(snap['p1_skills'])} 张 (按 [I] 切换查看){RESET}")
    else:
        lines.append(
            build_skill_slots(
                snap["p1_skills"],
                snap["mp"][0],
                f"{snap['p1_name']} 的技能栏",
                interactive=False,
                known_flags=snap.get("p1_known"),
            )
        )
        lines.append(
            build_skill_slots(
                snap["p2_skills"],
                snap["mp"][1],
                f"{snap['p2_name']} 的技能栏",
                interactive=False,
                known_flags=snap.get("p2_known"),
            )
        )

    if chat_history:
        lines.append(f"{DIM}--- 最近聊天 ---{RESET}")
        for s, txt in chat_history[-4:]:
            lines.append(f"  {MAGENTA}{s}{RESET}: {txt}")
        lines.append(f"{DIM}{'-' * 52}{RESET}")
    return "\n".join(lines)


def simulate_action(skill_name, ai_hp, ai_mp, p_hp, p_mp):
    if skill_name == "⚔️ 攻击":
        p_hp -= ai_mp
    elif skill_name == "💥 重击":
        p_hp -= ai_mp + 3
        ai_mp = max(0, ai_mp - 2)
    elif skill_name == "⚡ 冲击":
        p_hp -= 5
    elif skill_name == "📜 计划":
        ai_mp += min(3, MAX_MP - ai_mp)
    elif skill_name == "💚 治疗":
        ai_hp += min((ai_mp // 2) + 2, MAX_HP - ai_hp)
    elif skill_name == "💣 爆破":
        dmg = max(1, ai_mp // 2)
        p_hp -= dmg
        ai_hp += min(dmg, MAX_HP - ai_hp)
    elif skill_name == "🌀 掠夺":
        stolen = min(1, p_mp)
        p_mp -= stolen
        ai_mp += min(stolen, MAX_MP - ai_mp)
    elif skill_name == "👁️ 侦察":
        p_hp -= 2
    return ai_hp, ai_mp, p_hp, p_mp


def evaluate_state(ai_hp, ai_mp, p_hp, p_mp, cards_spent, round_num, max_actions, intel_bonus=0.0):
    if p_hp <= 0:
        return 10000.0 - cards_spent

    rounds_left = MAX_ROUNDS - round_num
    opp_lethal_risk = (p_mp + 3) * (2 if round_num >= 3 else 1)
    danger_bonus = 2.0 if ai_hp <= opp_lethal_risk else 1.0
    hp_weight = (3.2 if ai_hp <= 9 else (2.3 if ai_hp <= 15 else 1.6)) * danger_bonus
    opp_hp_weight = 2.6 if p_hp <= 10 else 2.0
    mp_weight = max(0.2, min(1.8, rounds_left * 0.25))

    card_cost = 3.8 if max_actions == 1 else 3.0
    if round_num >= MAX_ROUNDS - 1:
        card_cost = 0.5

    return ai_hp * hp_weight - p_hp * opp_hp_weight + (ai_mp - p_mp * 0.7) * mp_weight + intel_bonus - cards_spent * card_cost


def ai_choose_next_skill(ai_skills, ai_hp, ai_mp, p_hp, p_mp, actions_left, round_num, max_actions, unknown_opp_cnt=0):
    if not ai_skills or actions_left <= 0:
        return None

    best_score = evaluate_state(ai_hp, ai_mp, p_hp, p_mp, 0, round_num, max_actions)
    best_first_idx = None
    has_lethal = False

    def dfs(remaining_indices, cur_ai_hp, cur_ai_mp, cur_p_hp, cur_p_mp, acts, spent, first_idx, intel_gain):
        nonlocal best_score, best_first_idx, has_lethal
        if spent > 0:
            if cur_p_hp <= 0:
                has_lethal = True
            score = evaluate_state(cur_ai_hp, cur_ai_mp, cur_p_hp, cur_p_mp, spent, round_num, max_actions, intel_gain)
            if score > best_score:
                best_score = score
                best_first_idx = first_idx

        if acts == 0 or cur_p_hp <= 0:
            return

        seen_types = set()
        for idx in remaining_indices:
            sk = ai_skills[idx]
            if sk in ("🎁 补给", "👁️ 侦察") or sk in seen_types:
                continue
            seen_types.add(sk)

            n_ai_hp, n_ai_mp, n_p_hp, n_p_mp = simulate_action(sk, cur_ai_hp, cur_ai_mp, cur_p_hp, cur_p_mp)
            next_rem = [i for i in remaining_indices if i != idx]
            dfs(
                next_rem,
                n_ai_hp,
                n_ai_mp,
                n_p_hp,
                n_p_mp,
                acts - 1,
                spent + 1,
                idx if first_idx is None else first_idx,
                intel_gain,
            )

    dfs(list(range(len(ai_skills))), ai_hp, ai_mp, p_hp, p_mp, actions_left, 0, None, 0.0)
    if not has_lethal:
        if "👁️ 侦察" in ai_skills and (p_hp <= 2 or unknown_opp_cnt > 0):
            return ai_skills.index("👁️ 侦察")
        if "🎁 补给" in ai_skills and len(ai_skills) <= MAX_SKILLS - 2:
            return ai_skills.index("🎁 补给")
    return best_first_idx


def run_local_2p_mode():
    clear_screen()
    print(build_rules_block(f"最多 {MAX_ROUNDS} 回合 · 同屏双人对决"))
    input(f"{BOLD}按 Enter 开始...{RESET}")

    game = GameState()
    while True:
        game.reset()
        last_turn = -1
        show_intel = False
        while game.phase == "combat":
            p = game.active_player
            p_name = game.p1_name if p == 0 else game.p2_name
            if game.turns_played != last_turn:
                last_turn = game.turns_played
                show_intel = False
                turn_color = CYAN if p == 0 else YELLOW
                clear_screen()
                print(
                    build_header(
                        game.round_num,
                        p,
                        game.hp[0],
                        game.mp[0],
                        game.hp[1],
                        game.mp[1],
                        game.p1_name,
                        game.p2_name,
                    )
                )
                input(f"请将屏幕交给 {turn_color}{BOLD}{p_name}{RESET}，准备好后按 {BOLD}Enter{RESET} 查看手牌...")

            def render_2p(emote_cat=None, picking=False):
                clear_screen()
                print(render_snapshot(game.to_snapshot(p), show_intel=show_intel))
                if picking:
                    print(build_emote_menu(emote_cat))

            render_2p()
            if show_intel:
                cmd = input().strip()
                if cmd.upper() in ("I", ""):
                    show_intel = False
                continue

            valid = [str(i + 1) for i in range(len(game.skills[p]))]
            sk_choice = input(
                f"技能 {BOLD}[1-{len(game.skills[p])}]{RESET}，{BOLD}[0]{RESET} 结束，{CYAN}[I]{RESET} 情报，{YELLOW}[E]{RESET} 表情: "
            ).strip()
            while sk_choice not in valid and sk_choice.upper() not in ("0", "I", "E"):
                sk_choice = input(f"{RED}无效输入，请选择 1-{len(game.skills[p])}、0、I 或 E: {RESET}").strip()

            if sk_choice.upper() == "I":
                show_intel = True
            elif sk_choice.upper() == "E":
                chosen_emote = pick_emote_local(render_2p)
                if chosen_emote:
                    game.last_emote_banner = f"{p_name}: “{chosen_emote}”"
            elif sk_choice == "0":
                game.end_turn()
            else:
                game.apply_skill(int(sk_choice) - 1)

        clear_screen()
        print(render_snapshot(game.to_snapshot(0)))
        choice = input(f"输入 {BOLD}R{RESET} 再来一局，直接按 {BOLD}Enter{RESET} 返回主菜单: ").strip().lower()
        if choice != "r":
            break


class ClientSession:
    def __init__(self, cid, conn, addr, name, event_q):
        self.cid = cid
        self.conn = conn
        self.addr = addr
        self.name = name
        self.event_q = event_q
        self.alive = True
        self.last_pong = time.time()
        try:
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        except Exception:
            pass
        threading.Thread(target=self._recv_loop, daemon=True).start()

    def _mark_disconnected(self):
        if self.alive:
            self.alive = False
            self.event_q.put(("disconnect", self.cid, None))

    def _recv_loop(self):
        try:
            rfile = self.conn.makefile("r", encoding="utf-8")
            for line in rfile:
                if not line:
                    break
                if len(line) > 4096:
                    continue
                try:
                    msg = json.loads(line)
                except Exception:
                    continue
                if msg.get("type") == "pong":
                    self.last_pong = time.time()
                    continue
                self.event_q.put(("net", self.cid, msg))
        except Exception:
            pass
        self._mark_disconnected()

    def send(self, obj):
        if not self.alive:
            return
        try:
            self.conn.sendall((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception:
            self._mark_disconnected()


def prompt_port(default_port=DEFAULT_PORT):
    while True:
        raw = input(f"请输入端口号 {DIM}(直接回车使用默认){RESET}: ").strip()
        if not raw:
            return default_port
        if raw.isdigit() and 1 <= int(raw) <= 65535:
            return int(raw)
        print(f"{RED}端口号无效，请输入 1–65535 之间的数字。{RESET}")


def run_host_mode():
    local_ip = get_local_ip()
    clear_screen()
    print(f"{DIM}{'=' * 48}{RESET}")
    print(f"{BOLD}            ⚔️  创 建 联 机 房 间  ⚔️{RESET}")
    print(f"{DIM}{'=' * 48}{RESET}\n")
    print(f"  本机 IP: {CYAN}{BOLD}{local_ip}{RESET}")
    port = prompt_port(DEFAULT_PORT)

    clear_screen()
    print(f"{DIM}{'=' * 48}{RESET}")
    print(f"{BOLD}            ⚔️  房 间 已 创 建  ⚔️{RESET}")
    print(f"{DIM}{'=' * 48}{RESET}\n")
    print(f"  IP 地址: {CYAN}{BOLD}{local_ip}{RESET}")
    print(f"  端口号:  {CYAN}{BOLD}{port}{RESET}\n")
    print(f"{DIM}支持 1 名对手 + 多名观战者加入 (按 Ctrl+C 关闭)...{RESET}")

    stop_event = threading.Event()
    event_q = queue.Queue()
    sessions = {}
    seats = [0, None]
    next_cid = 1

    try:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", port))
        srv.listen(MAX_ROOM_CLIENTS)
    except OSError as e:
        print(f"\n{RED}创建房间失败: {e}{RESET}")
        input(f"{DIM}按 Enter 返回主菜单...{RESET}")
        return

    def accept_loop():
        nonlocal next_cid
        while not stop_event.is_set():
            try:
                conn, addr = srv.accept()
                if len(sessions) >= MAX_ROOM_CLIENTS:
                    try:
                        conn.sendall(
                            (json.dumps({"type": "close", "reason": "房间人数已满。"}, ensure_ascii=False) + "\n").encode(
                                "utf-8"
                            )
                        )
                        conn.close()
                    except Exception:
                        pass
                    continue
                cid = next_cid
                next_cid += 1
                event_q.put(("connect", cid, (conn, addr)))
            except Exception:
                break

    def ping_loop():
        while not stop_event.is_set():
            time.sleep(5)
            now = time.time()
            for s in list(sessions.values()):
                if now - s.last_pong > 18:
                    try:
                        s.conn.close()
                    except Exception:
                        pass
                    s._mark_disconnected()
                else:
                    s.send({"type": "ping"})

    threading.Thread(target=accept_loop, daemon=True).start()
    threading.Thread(target=ping_loop, daemon=True).start()

    stdin_q = INPUT_MGR.attach()

    def stdin_forwarder():
        while not stop_event.is_set():
            try:
                line = stdin_q.get(timeout=0.2)
            except queue.Empty:
                continue
            event_q.put(("stdin", 0, line))

    threading.Thread(target=stdin_forwarder, daemon=True).start()

    game = GameState("房主", "(空位)")
    game.phase = "lobby"
    chat_history = []
    host_submode = None
    host_emote_cat = None
    host_show_intel = False
    swap_queue = []

    def get_role(cid):
        if seats[0] == cid:
            return 0
        if seats[1] == cid:
            return 1
        return 2

    def get_spectators():
        return [s for s in sessions.values() if get_role(s.cid) == 2 and s.alive]

    def sync_names():
        game.p1_name = "房主" if seats[0] == 0 else (sessions[seats[0]].name if seats[0] in sessions else "(空位)")
        game.p2_name = "房主" if seats[1] == 0 else (sessions[seats[1]].name if seats[1] in sessions else "(等待加入)")

    def broadcast_chat(sender, text):
        chat_history.append((sender, text))
        for s in list(sessions.values()):
            s.send({"type": "chat", "sender": sender, "text": text})

    def promote_next_in_queue():
        while swap_queue:
            next_cid_req = swap_queue.pop(0)
            if next_cid_req in sessions and get_role(next_cid_req) == 2:
                return next_cid_req
        return None

    def render_all():
        sync_names()
        specs = get_spectators()
        while swap_queue and (swap_queue[0] not in sessions or get_role(swap_queue[0]) != 2):
            swap_queue.pop(0)
        req_name = sessions[swap_queue[0]].name if swap_queue else None
        host_role = get_role(0)

        clear_screen()
        print(
            render_snapshot(
                game.to_snapshot(host_role, spectators_count=len(specs), pending_swap=req_name, queue_len=len(swap_queue)),
                chat_history,
                show_intel=host_show_intel,
            )
        )
        if host_show_intel and game.phase == "combat":
            pass
        elif host_submode == "emote":
            print(build_emote_menu(host_emote_cat))
            print(f"{YELLOW}{get_emote_prompt(host_emote_cat)}{RESET}", end="", flush=True)
        elif game.phase == "lobby":
            if seats[0] is not None and seats[1] is not None:
                print(f"{BOLD}按 [Enter] 开始，打字聊天，{YELLOW}E{RESET} 表情，/spec 观战，{RED}[Q]{RESET} 关闭房间{RESET}")
            else:
                print(f"{DIM}等待对手入座... (打字聊天 / E 表情 / /join 入座 / Q 关闭房间){RESET}")
            if req_name:
                print(f"{GREEN}输入 /y 同意 {req_name} 上场，或 /n 拒绝{RESET}")
        elif game.phase == "combat":
            if host_role in (0, 1) and game.active_player == host_role:
                if host_submode == "chat":
                    print(f"{MAGENTA}💬 聊天消息 (直接回车取消): {RESET}", end="", flush=True)
                else:
                    my_len = len(game.skills[host_role])
                    print(
                        f"技能 {BOLD}[1-{my_len}]{RESET}，{BOLD}[0]{RESET} 结束，{CYAN}[I]{RESET} 情报，{YELLOW}[E]{RESET} 表情，{MAGENTA}[C]{RESET} 聊天，{RED}[Q]{RESET} 投降: ",
                        end="",
                        flush=True,
                    )
            elif host_role in (0, 1):
                opp_name = game.p2_name if host_role == 0 else game.p1_name
                print(f"{YELLOW}⏳ 等待 {opp_name} 出招... (打字聊天 / I 情报 / E 表情 / Q 投降 / /y 同意替换){RESET}")
            else:
                print(f"{GREEN}👁️ 房主观战中 (打字聊天 / E 表情 / /join 申请入座 / /y 同意替换){RESET}")
        elif game.phase == "ended":
            print(
                f"输入 {BOLD}R{RESET} 开新局，打字聊天，{YELLOW}E{RESET} 表情，{GREEN}/y{RESET} 同意替换，{GREEN}/spec{RESET} 观战，或 {RED}[Q]{RESET} 关闭"
            )

        for s in list(sessions.values()):
            s.send({
                "type": "state",
                "snapshot": game.to_snapshot(
                    get_role(s.cid),
                    spectators_count=len(specs),
                    pending_swap=req_name,
                    queue_len=len(swap_queue),
                ),
            })

    render_all()

    try:
        while not stop_event.is_set():
            try:
                etype, cid, payload = event_q.get(timeout=0.3)
            except queue.Empty:
                continue

            if etype == "connect":
                conn, addr = payload
                name = f"玩家#{cid} ({addr[0].split('.')[-1]})"
                sess = ClientSession(cid, conn, addr, name, event_q)
                sessions[cid] = sess
                if seats[1] is None and game.phase in ("lobby", "ended"):
                    seats[1] = cid
                    role_label = "玩家 2 (对战席)"
                elif seats[0] is None and game.phase in ("lobby", "ended"):
                    seats[0] = cid
                    role_label = "玩家 1 (对战席)"
                else:
                    role_label = "观战席"
                broadcast_chat("系统", f"{name} 进入了房间 [{role_label}]")
                render_all()

            elif etype == "disconnect":
                sess = sessions.pop(cid, None)
                if sess:
                    if cid in swap_queue:
                        swap_queue.remove(cid)
                    old_role = get_role(cid)
                    if old_role in (0, 1):
                        seats[old_role] = None
                    broadcast_chat("系统", f"{sess.name} 离开了房间")
                    if old_role in (0, 1) and game.phase == "combat":
                        game.surrender(old_role)
                        broadcast_chat("系统", f"{sess.name} 掉线，对手自动获胜")
                    render_all()

            elif etype == "net":
                sess = sessions.get(cid)
                if not sess:
                    continue
                role = get_role(cid)
                mtype = payload.get("type")
                if mtype == "chat":
                    txt = str(payload.get("text", "")).strip()[:200]
                    if txt:
                        broadcast_chat(sess.name, txt)
                        render_all()
                elif mtype == "emote":
                    key = str(payload.get("key", ""))
                    if key in EMOTE_MAP:
                        game.last_emote_banner = f"{sess.name}: “{EMOTE_MAP[key]}”"
                        broadcast_chat(sess.name, EMOTE_MAP[key])
                        render_all()
                elif mtype == "request_swap" and role == 2:
                    if game.phase != "combat" and (seats[0] is None or seats[1] is None):
                        empty_idx = 1 if seats[1] is None else 0
                        seats[empty_idx] = cid
                        broadcast_chat("系统", f"{sess.name} 加入了对战席")
                        render_all()
                    elif cid not in swap_queue:
                        swap_queue.append(cid)
                        broadcast_chat("系统", f"{sess.name} 申请替换进入对战席 (队列第 {len(swap_queue)} 位)")
                        render_all()
                elif mtype == "approve_swap" and role in (0, 1):
                    next_cid_req = promote_next_in_queue()
                    if next_cid_req:
                        req_sess = sessions[next_cid_req]
                        if game.phase != "combat":
                            seats[role] = next_cid_req
                            broadcast_chat("系统", f"席位交接：{req_sess.name} 上场，{sess.name} 转为观战")
                            render_all()
                        else:
                            swap_queue.insert(0, next_cid_req)
                            broadcast_chat("系统", f"已同意 {req_sess.name} 的申请，本局结束后自动交接")
                            render_all()
                elif mtype == "surrender" and role in (0, 1) and game.phase == "combat":
                    game.surrender(role)
                    render_all()
                elif mtype == "action" and role in (0, 1) and game.phase == "combat" and game.active_player == role:
                    val = str(payload.get("value", "")).strip()
                    if val == "0":
                        game.end_turn()
                        render_all()
                    elif val.isdigit() and 1 <= int(val) <= len(game.skills[role]):
                        game.apply_skill(int(val) - 1)
                        render_all()

            elif etype == "stdin":
                if payload is None:
                    break
                line = payload.strip()
                host_role = get_role(0)

                if host_show_intel:
                    if line.upper() in ("I", ""):
                        host_show_intel = False
                    render_all()
                    continue

                if host_submode == "emote":
                    if host_emote_cat is None:
                        if line in EMOTE_MAP:
                            host_submode = None
                            game.last_emote_banner = f"房主: “{EMOTE_MAP[line]}”"
                            broadcast_chat("房主", EMOTE_MAP[line])
                        elif any(c == line for c, _, _ in EMOTE_CATEGORIES):
                            host_emote_cat = line
                        else:
                            host_submode = None
                    else:
                        code = f"{host_emote_cat}{line}"
                        host_submode = None
                        host_emote_cat = None
                        if code in EMOTE_MAP:
                            game.last_emote_banner = f"房主: “{EMOTE_MAP[code]}”"
                            broadcast_chat("房主", EMOTE_MAP[code])
                    render_all()
                    continue

                if game.phase == "lobby":
                    if line.lower() == "q":
                        break
                    elif line.upper() == "E":
                        host_submode = "emote"
                        host_emote_cat = None
                        render_all()
                    elif line.lower() == "/spec" and host_role in (0, 1):
                        seats[host_role] = None
                        next_cid_req = promote_next_in_queue()
                        if next_cid_req:
                            seats[host_role] = next_cid_req
                        broadcast_chat("系统", "房主退居观战席")
                        render_all()
                    elif line.lower() == "/join" and host_role == 2:
                        if seats[0] is None:
                            seats[0] = 0
                            broadcast_chat("系统", "房主回到玩家 1 对战席")
                        elif seats[1] is None:
                            seats[1] = 0
                            broadcast_chat("系统", "房主回到玩家 2 对战席")
                        render_all()
                    elif line.lower() == "/y" and swap_queue:
                        next_cid_req = promote_next_in_queue()
                        if next_cid_req:
                            req_sess = sessions[next_cid_req]
                            target_seat = 1 if seats[1] is None else (0 if seats[0] is None else 1)
                            seats[target_seat] = next_cid_req
                            broadcast_chat("系统", f"房主同意了 {req_sess.name} 的上场申请")
                            render_all()
                    elif line.lower() == "/n" and swap_queue:
                        rej_cid = swap_queue.pop(0)
                        if rej_cid in sessions:
                            broadcast_chat("系统", f"房主婉拒了 {sessions[rej_cid].name} 的上场申请")
                        render_all()
                    elif line == "":
                        if seats[0] is not None and seats[1] is not None:
                            game.reset()
                            render_all()
                    else:
                        broadcast_chat("房主", line[:200])
                        render_all()

                elif game.phase == "combat":
                    if host_role in (0, 1) and game.active_player == host_role:
                        if host_submode == "chat":
                            host_submode = None
                            if line:
                                broadcast_chat("房主", line[:200])
                            render_all()
                        else:
                            if line.upper() == "I":
                                host_show_intel = True
                                render_all()
                            elif line.upper() == "E":
                                host_submode = "emote"
                                host_emote_cat = None
                                render_all()
                            elif line.upper() == "C":
                                host_submode = "chat"
                                render_all()
                            elif line.upper() == "Q":
                                game.surrender(host_role)
                                render_all()
                            elif line == "0":
                                game.end_turn()
                                render_all()
                            elif line.isdigit() and 1 <= int(line) <= len(game.skills[host_role]):
                                game.apply_skill(int(line) - 1)
                                render_all()
                            else:
                                render_all()
                    else:
                        if host_role in (0, 1) and line.upper() == "I":
                            host_show_intel = True
                            render_all()
                        elif line.upper() == "E":
                            host_submode = "emote"
                            host_emote_cat = None
                            render_all()
                        elif host_role in (0, 1) and line.upper() == "Q":
                            game.surrender(host_role)
                            render_all()
                        elif line.lower() == "/y" and swap_queue:
                            broadcast_chat("系统", "已记录替换申请，本局结束后自动交接席位")
                            render_all()
                        elif line:
                            broadcast_chat("房主", line[:200])
                            render_all()

                elif game.phase == "ended":
                    host_show_intel = False
                    if line.lower() == "q":
                        break
                    elif line.upper() == "E":
                        host_submode = "emote"
                        host_emote_cat = None
                        render_all()
                    elif line.lower() == "/spec" and host_role in (0, 1):
                        seats[host_role] = None
                        next_cid_req = promote_next_in_queue()
                        if next_cid_req:
                            seats[host_role] = next_cid_req
                        broadcast_chat("系统", "房主退居观战席")
                        render_all()
                    elif line.lower() == "/join" and host_role == 2:
                        if seats[0] is None:
                            seats[0] = 0
                        elif seats[1] is None:
                            seats[1] = 0
                        broadcast_chat("系统", "房主加入对战席")
                        render_all()
                    elif line.lower() == "/y" and swap_queue:
                        next_cid_req = promote_next_in_queue()
                        if next_cid_req:
                            req_sess = sessions[next_cid_req]
                            target_seat = 1 if seats[1] is None else (0 if seats[0] is None else 1)
                            seats[target_seat] = next_cid_req
                            broadcast_chat("系统", f"席位交接完成：{req_sess.name} 上场")
                            render_all()
                    elif line.lower() == "/n" and swap_queue:
                        swap_queue.pop(0)
                        broadcast_chat("系统", "替换申请已取消")
                        render_all()
                    elif line.lower() == "r":
                        if swap_queue:
                            next_cid_req = promote_next_in_queue()
                            if next_cid_req:
                                req_sess = sessions[next_cid_req]
                                target_seat = 1 if seats[1] is None else (0 if seats[0] is None else 1)
                                seats[target_seat] = next_cid_req
                                broadcast_chat("系统", f"{req_sess.name} 替换上场！")
                        if seats[0] is not None and seats[1] is not None:
                            game.reset()
                        render_all()
                    elif line:
                        broadcast_chat("房主", line[:200])
                        render_all()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        INPUT_MGR.detach()
        for s in list(sessions.values()):
            s.send({"type": "close", "reason": "房主已关闭联机房间。"})
            try:
                s.conn.close()
            except Exception:
                pass
        try:
            srv.close()
        except Exception:
            pass
        print(f"\n{DIM}联机房间已关闭。{RESET}")
        try:
            input(f"{DIM}按 Enter 返回主菜单...{RESET}")
        except Exception:
            pass


def run_join_mode():
    default_ip = get_local_ip()
    clear_screen()
    print(f"{DIM}{'=' * 48}{RESET}")
    print(f"{BOLD}            ⚔️  加 入 联 机 房 间  ⚔️{RESET}")
    print(f"{DIM}{'=' * 48}{RESET}\n")
    server_ip = input(f"请输入房主 IP 地址 {DIM}(直接回车默认本机 {default_ip}){RESET}: ").strip()
    if not server_ip:
        server_ip = default_ip
    port = prompt_port(DEFAULT_PORT)
    print(f"\n{DIM}正在连接 {server_ip}:{port} ...{RESET}")

    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((server_ip, port))
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        except Exception:
            pass
    except OSError as e:
        print(f"{RED}连接失败: {e}{RESET}")
        input(f"{DIM}按 Enter 返回主菜单...{RESET}")
        return

    stop_event = threading.Event()
    event_q = queue.Queue()
    chat_history = []
    latest_snap = None
    client_submode = None
    client_emote_cat = None
    client_show_intel = False
    close_reason = "与房主的连接已断开。"

    def send_obj(obj):
        try:
            sock.sendall((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception:
            stop_event.set()

    def net_reader():
        nonlocal close_reason
        try:
            rfile = sock.makefile("r", encoding="utf-8")
            for line in rfile:
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except Exception:
                    continue
                if msg.get("type") == "ping":
                    send_obj({"type": "pong"})
                    continue
                if msg.get("type") == "close":
                    close_reason = str(msg.get("reason", "房主已关闭房间。"))
                    break
                event_q.put(("net", msg))
        except Exception:
            pass
        event_q.put(("closed", None))

    stdin_q = INPUT_MGR.attach()

    def stdin_forwarder():
        while not stop_event.is_set():
            try:
                line = stdin_q.get(timeout=0.2)
            except queue.Empty:
                continue
            event_q.put(("stdin", line))

    threading.Thread(target=net_reader, daemon=True).start()
    threading.Thread(target=stdin_forwarder, daemon=True).start()

    def render_client():
        if not latest_snap:
            return
        clear_screen()
        phase = latest_snap["phase"]
        role = latest_snap["viewer_role"]
        active = latest_snap["active_player"]
        show_intel = client_show_intel and phase == "combat" and role in (0, 1)

        print(render_snapshot(latest_snap, chat_history, show_intel=show_intel))
        if show_intel:
            return

        if client_submode == "emote":
            print(build_emote_menu(client_emote_cat))
            print(f"{YELLOW}{get_emote_prompt(client_emote_cat)}{RESET}", end="", flush=True)
            return

        if role == 2:
            print(f"{GREEN}👁️ 观战中{RESET}  {DIM}(打字聊天 / E 表情 / /join 申请上场 / /quit 回主页){RESET}")
            return

        my_skills = latest_snap["p1_skills"] if role == 0 else latest_snap["p2_skills"]
        opp_name = latest_snap["p2_name"] if role == 0 else latest_snap["p1_name"]

        if phase == "combat" and active == role:
            if client_submode == "chat":
                print(f"{MAGENTA}💬 聊天消息 (直接回车取消): {RESET}", end="", flush=True)
            else:
                print(
                    f"技能 {BOLD}[1-{len(my_skills)}]{RESET}，{BOLD}[0]{RESET} 结束，{CYAN}[I]{RESET} 情报，{YELLOW}[E]{RESET} 表情，{MAGENTA}[C]{RESET} 聊天，{RED}[Q]{RESET} 投降: ",
                    end="",
                    flush=True,
                )
        elif phase == "combat":
            print(f"{CYAN}⏳ 等待 {opp_name} 出招... (打字聊天 / I 情报 / E 表情 / Q 投降 / /quit 回主页){RESET}")
        elif phase == "lobby":
            if latest_snap.get("pending_swap"):
                print(f"{GREEN}等待开始... (打字聊天 / E 表情 / /y 同意互换 / /quit 回主页){RESET}")
            else:
                print(f"{CYAN}等待房主开始... (打字聊天 / E 表情 / /quit 回主页){RESET}")
        elif phase == "ended":
            if latest_snap.get("pending_swap"):
                print(f"{GREEN}赛后聊天室 (打字聊天 / E 表情 / /y 同意让席 / /quit 回主页){RESET}")
            else:
                print(f"{CYAN}赛后聊天室 (打字聊天 / E 表情 / 等待开新局 / /quit 回主页){RESET}")

    try:
        while not stop_event.is_set():
            try:
                etype, payload = event_q.get(timeout=0.3)
            except queue.Empty:
                continue

            if etype == "closed":
                break
            elif etype == "net":
                mtype = payload.get("type")
                if mtype == "state":
                    latest_snap = payload["snapshot"]
                    if latest_snap["phase"] != "combat":
                        client_show_intel = False
                    render_client()
                elif mtype == "chat":
                    chat_history.append((payload.get("sender", ""), payload.get("text", "")))
                    render_client()
            elif etype == "stdin":
                if payload is None:
                    break
                line = payload.strip()
                if not latest_snap:
                    continue

                phase = latest_snap["phase"]
                role = latest_snap["viewer_role"]
                active = latest_snap["active_player"]

                if line.lower() == "/quit":
                    break

                if client_show_intel and phase == "combat" and role in (0, 1):
                    if line.upper() in ("I", ""):
                        client_show_intel = False
                    render_client()
                    continue

                if client_submode == "emote":
                    if client_emote_cat is None:
                        if line in EMOTE_MAP:
                            client_submode = None
                            send_obj({"type": "emote", "key": line})
                        elif any(c == line for c, _, _ in EMOTE_CATEGORIES):
                            client_emote_cat = line
                        else:
                            client_submode = None
                    else:
                        code = f"{client_emote_cat}{line}"
                        client_submode = None
                        client_emote_cat = None
                        if code in EMOTE_MAP:
                            send_obj({"type": "emote", "key": code})
                    render_client()
                    continue

                if role == 2:
                    if line.upper() == "E":
                        client_submode = "emote"
                        client_emote_cat = None
                        render_client()
                    elif line.lower() == "/join":
                        send_obj({"type": "request_swap"})
                    elif line:
                        send_obj({"type": "chat", "text": line[:200]})
                    continue

                my_skills = latest_snap["p1_skills"] if role == 0 else latest_snap["p2_skills"]

                if phase == "combat" and active == role:
                    if client_submode == "chat":
                        client_submode = None
                        if line:
                            send_obj({"type": "chat", "text": line[:200]})
                        render_client()
                    else:
                        if line.upper() == "I":
                            client_show_intel = True
                            render_client()
                        elif line.upper() == "E":
                            client_submode = "emote"
                            client_emote_cat = None
                            render_client()
                        elif line.upper() == "C":
                            client_submode = "chat"
                            render_client()
                        elif line.upper() == "Q":
                            send_obj({"type": "surrender"})
                        elif line == "0" or (line.isdigit() and 1 <= int(line) <= len(my_skills)):
                            send_obj({"type": "action", "value": line})
                        else:
                            render_client()
                else:
                    if phase == "combat" and line.upper() == "I":
                        client_show_intel = True
                        render_client()
                    elif line.upper() == "E":
                        client_submode = "emote"
                        client_emote_cat = None
                        render_client()
                    elif phase == "combat" and line.upper() == "Q":
                        send_obj({"type": "surrender"})
                    elif phase != "combat" and line.lower() == "q":
                        break
                    elif line.lower() == "/y" and latest_snap.get("pending_swap"):
                        send_obj({"type": "approve_swap"})
                    elif line:
                        send_obj({"type": "chat", "text": line[:200]})
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        INPUT_MGR.detach()
        try:
            sock.close()
        except Exception:
            pass
        print(f"\n{YELLOW}{close_reason}{RESET}")
        try:
            input(f"{BOLD}按 Enter 键返回主菜单...{RESET}")
        except Exception:
            pass


def chat_loop(sock, my_name):
    stop = threading.Event()
    rfile = sock.makefile("r", encoding="utf-8")

    def recv_thread():
        try:
            for line in rfile:
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except Exception:
                    continue
                print(f"\n{MAGENTA}[{msg.get('from', '对方')}] {msg.get('text', '')}{RESET}")
                print(f"{BOLD}我: {RESET}", end="", flush=True)
        except Exception:
            pass
        stop.set()

    threading.Thread(target=recv_thread, daemon=True).start()

    print(f"{DIM}{'=' * 48}{RESET}")
    print(f"{BOLD}💬 聊天室已开启{RESET}  {DIM}(输入 /quit 退出){RESET}")
    print(f"{DIM}{'=' * 48}{RESET}")

    while not stop.is_set():
        try:
            text = input(f"{BOLD}我: {RESET}")
        except (EOFError, KeyboardInterrupt):
            break
        if text.strip() == "/quit":
            break
        if not text.strip():
            continue
        try:
            sock.sendall((json.dumps({"from": my_name, "text": text}, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception:
            break

    stop.set()
    print(f"{DIM}聊天结束。{RESET}")
    try:
        input(f"{DIM}按 Enter 返回聊天室菜单...{RESET}")
    except Exception:
        pass


def run_chat_host():
    local_ip = get_local_ip()
    clear_screen()
    print(f"{DIM}{'=' * 48}{RESET}")
    print(f"{BOLD}            💬  创 建 聊 天 房 间  💬{RESET}")
    print(f"{DIM}{'=' * 48}{RESET}\n")
    print(f"  本机 IP: {CYAN}{BOLD}{local_ip}{RESET}")
    port = prompt_port(DEFAULT_CHAT_PORT)

    clear_screen()
    print(f"{DIM}{'=' * 48}{RESET}")
    print(f"{BOLD}            💬  等 待 对 方 加 入  💬{RESET}")
    print(f"{DIM}{'=' * 48}{RESET}\n")
    print(f"  聊天室 IP:   {CYAN}{BOLD}{local_ip}{RESET}")
    print(f"  聊天室端口: {CYAN}{BOLD}{port}{RESET}\n")
    print(f"{DIM}请让对方选择 [5] 聊天室 → [2] 加入聊天房间...{RESET}")

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("0.0.0.0", port))
            srv.listen(1)
            conn, addr = srv.accept()
            with conn:
                print(f"\n{YELLOW}✅ 对方已连接: {addr[0]}{RESET}")
                chat_loop(conn, "房主")
    except (OSError, KeyboardInterrupt) as e:
        print(f"\n{RED}聊天室已关闭: {e}{RESET}")
        input(f"{DIM}按 Enter 返回...{RESET}")


def run_chat_join():
    default_ip = get_local_ip()
    clear_screen()
    print(f"{DIM}{'=' * 48}{RESET}")
    print(f"{BOLD}            💬  加 入 聊 天 房 间  💬{RESET}")
    print(f"{DIM}{'=' * 48}{RESET}\n")
    server_ip = input(f"请输入房主 IP {DIM}(直接回车默认本机 {default_ip}){RESET}: ").strip()
    if not server_ip:
        server_ip = default_ip
    port = prompt_port(DEFAULT_CHAT_PORT)
    print(f"\n{DIM}正在连接 {server_ip}:{port} ...{RESET}")

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.connect((server_ip, port))
            chat_loop(sock, "访客")
    except (OSError, KeyboardInterrupt) as e:
        print(f"{RED}连接失败: {e}{RESET}")
        input(f"{DIM}按 Enter 返回...{RESET}")


def run_chat_mode():
    while True:
        local_ip = get_local_ip()
        clear_screen()
        print(f"{DIM}{'=' * 48}{RESET}")
        print(f"{BOLD}            💬  独 立 聊 天 室  💬{RESET}")
        print(f"{DIM}               IP: {local_ip}{RESET}")
        print(f"{DIM}{'=' * 48}{RESET}\n")
        print(f"  {CYAN}{BOLD}[1]{RESET} 创建聊天房间")
        print(f"  {YELLOW}{BOLD}[2]{RESET} 加入聊天房间")
        print(f"  {DIM}[0] 返回主菜单{RESET}\n")
        choice = input(f"选择 {BOLD}[0-2]{RESET}: ").strip()
        if choice == "1":
            run_chat_host()
        elif choice == "2":
            run_chat_join()
        elif choice == "0":
            break


def main_menu():
    while True:
        local_ip = get_local_ip()
        clear_screen()
        print(f"{DIM}{'=' * 44}{RESET}")
        print(f"{BOLD}         ⚔️  随 机 技 能 对 决  ⚔️{RESET}")
        print(f"{DIM}             IP: {local_ip}{RESET}")
        print(f"{DIM}{'=' * 44}{RESET}\n")

        print(f"  {CYAN}{BOLD}[1]{RESET} 单人模式")
        print(f"  {YELLOW}{BOLD}[2]{RESET} 本地双人")
        print(f"  {CYAN}{BOLD}[3]{RESET} 创建房间")
        print(f"  {YELLOW}{BOLD}[4]{RESET} 加入房间")
        print(f"  {MAGENTA}{BOLD}[5]{RESET} 聊天室")
        print(f"  {DIM}[0] 退出{RESET}\n")

        choice = input(f"选择 {BOLD}[0-5]{RESET}: ").strip()

        if choice == "1":
            run_ai_mode()
        elif choice == "2":
            run_local_2p_mode()
        elif choice == "3":
            run_host_mode()
        elif choice == "4":
            run_join_mode()
        elif choice == "5":
            run_chat_mode()
        elif choice == "0":
            break


if __name__ == "__main__":
    # Enable ANSI colors in Windows terminals
    os.system("")  # noqa: S605, S607

    try:
        main_menu()
    finally:
        print("\033[0m", end="")
