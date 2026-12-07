import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
import queue
import random
import socket
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext, simpledialog
import traceback
import wave

try:
    import winsound
except ImportError:
    winsound = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
PROFILE_PATH = os.path.join(BASE_DIR, "duel_profile.json")
LOG_PATH = os.path.join(BASE_DIR, "duel_debug.log")
SFX_DIR = os.path.join(BASE_DIR, "duel_sfx")

# ==================== 滚动监测日志 ====================
logger = logging.getLogger("DuelGame")
logger.setLevel(logging.INFO)
if not logger.handlers:
    _fh = RotatingFileHandler(LOG_PATH, maxBytes=256 * 1024, backupCount=1, encoding="utf-8")
    _fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S"))
    logger.addHandler(_fh)


def _log_uncaught(exc_type, exc_value, exc_tb):
    logger.error("Uncaught exception:\n" + "".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
    sys.__excepthook__(exc_type, exc_value, exc_tb)


sys.excepthook = _log_uncaught

# ==================== 全局常量与数据配置 ====================
DEFAULT_PORT = 5555
DEFAULT_CHAT_PORT = DEFAULT_PORT + 1
MAX_ROUNDS = 12
MAX_HP = 25
MAX_MP = 12
START_HP = 20
START_MP = 1
START_SKILLS = 4
MAX_SKILLS = 9
MAX_ROOM_CLIENTS = 10
MAX_EQUIPPED_EMOTES = 10

CARD_BASE_CW = 112
CARD_BASE_CH = 152

BG_MAIN, BG_PANEL, BG_ELEVATED = "#111215", "#181A1F", "#21242B"
BG_CARD, BG_CARD_ACTIVE = "#24272F", "#2E323C"
BORDER_SUBTLE, BORDER_STRONG = "#2D3139", "#4B5563"
FG_TEXT, FG_SUB, FG_DIM = "#F3F4F6", "#9CA3AF", "#6B7280"
ACCENT_PRIMARY, ACCENT_HP, ACCENT_MP = "#E5E7EB", "#34D399", "#60A5FA"
ACCENT_WARN, ACCENT_DANGER, ACCENT_INTEL = "#FBBF24", "#F87171", "#A78BFA"

BOT_PERSONAS = [
    ("里奥", "Leo"), ("伊凡", "Ethan"), ("查理", "Chloe"), ("诺亚", "Noah"),
    ("卢卡", "Lucas"), ("玛雅", "Maya"), ("里昂", "Liam"), ("佐娅", "Zoe"),
    ("伊文", "Evan"), ("米娅", "Mia"), ("欧文", "Owen"), ("诺娅", "Nora"),
]

SKILL_DB = {
    "⚔️ 攻击": {"name": ("⚔️ 攻击", "⚔️ Attack"), "tag": ("常规", "Normal"), "desc": ("造成等同当前\nMP 的伤害", "Deal damage\nequal to MP"), "color": "#93C5FD"},
    "💥 重击": {"name": ("💥 重击", "💥 Heavy"), "tag": ("-2 MP", "-2 MP"), "desc": ("造成 MP + 3\n点爆发伤害", "Deal MP + 3\nburst damage"), "color": "#FCA5A5"},
    "⚡ 冲击": {"name": ("⚡ 冲击", "⚡ Shock"), "tag": ("常规", "Normal"), "desc": ("固定造成\n5 点伤害", "Deal a fixed\n5 damage"), "color": "#FCD34D"},
    "📜 计划": {"name": ("📜 计划", "📜 Plan"), "tag": ("蓄能", "Charge"), "desc": ("MP +3\n(上限 12)", "Gain +3 MP\n(Max 12)"), "color": "#C4B5FD"},
    "💚 治疗": {"name": ("💚 治疗", "💚 Heal"), "tag": ("回复", "Heal"), "desc": ("回复 MP÷2+2\n点生命值", "Restore\nMP÷2 + 2 HP"), "color": "#6EE7B7"},
    "💣 爆破": {"name": ("💣 爆破", "💣 Blast"), "tag": ("换血/重铸", "Drain/Reforge"), "desc": ("换血(留敌5HP)\n敌≤5或己≥20重铸", "Drain (min 5 HP)\nReforge if ≤5/≥20"), "color": "#FDBA74"},
    "🌀 掠夺": {"name": ("🌀 掠夺", "🌀 Steal"), "tag": ("干扰", "Disrupt"), "desc": ("偷取对手\n1 点 MP", "Steal 1 MP\nfrom opponent"), "color": "#67E8F9"},
    "🎁 补给": {"name": ("🎁 补给", "🎁 Supply"), "tag": ("免费", "Free"), "desc": ("抽 2 张其他技能\n(不耗出招次数)", "Draw 2 other\nskills (Free)"), "color": "#F9A8D4"},
    "👁️ 侦察": {"name": ("👁️ 侦察", "👁️ Scout"), "tag": ("免费", "Free"), "desc": ("2伤+窥2牌\n全明牌时抽1牌", "2 dmg + peek 2\nDraw 1 if revealed"), "color": "#A5B4FC"},
}
SKILL_NAMES = list(SKILL_DB.keys())

EMOTE_CATS = [
    ("1", ("👋 开始", "👋 Greet"), [("哈喽", "Hello there"), ("向你问好，我的朋友", "Greetings, my friend"), ("祝好运，玩开心", "Good luck, have fun")]),
    ("2", ("🏁 结束", "🏁 End"), [("感谢带来这场比赛", "Thanks for the game"), ("打得不错，我的朋友", "Well played, my friend"), ("GG！", "GG!")]),
    ("3", ("👍 优秀", "👍 Praise"), [("谢谢", "Thank you"), ("漂亮的卡组", "Nice deck"), ("感谢", "Appreciated")]),
    ("4", ("💦 差劲", "💦 Oops"), [("哎哟", "Oops"), ("那是个错误", "That was a mistake"), ("抱歉", "Sorry")]),
    ("5", ("🎉 欢呼", "🎉 Cheer"), [("漂亮！", "Brilliant!"), ("打得不错", "Well played"), ("那还挺酷", "That's pretty cool")]),
    ("6", ("😏 嘲讽", "😏 Taunt"), [("你在打什么注意？", "What are you planning?"), ("哇哈哈哈！", "Bwahahaha!"), ("你在开玩笑吗？", "Are you kidding me?")]),
    ("7", ("⏳ 批评", "⏳ Hurry"), [("zzz", "zzz"), ("该你了", "Your turn"), ("轮到我了吗？", "Is it my turn yet?")]),
    ("8", ("📢 宣告", "📢 Declare"), [("好痛！", "Ouch!"), ("我们绝不投降！", "We will never surrender!"), ("该死！", "Curse it!")]),
    ("9", ("🎖️ 专属", "🎖️ Special"), [
        ("看啊，看啊，这是谁来了？", "Look who has arrived!"), ("来日再会", "Until we meet again"),
        ("生有涯，艺无涯", "Life is short, art is long"), ("英勇献身的好日子", "A good day to die bravely"),
        ("你好，同志", "Greetings, comrade"), ("义重如山岳，死轻如鸿毛", "Duty is heavier than a mountain"),
        ("一场光荣的战斗", "A glorious battle"), ("沙漠之狐向您致敬", "The Desert Fox salutes you"),
        ("赴死之时", "The hour of fate"), ("人有失手，马有失蹄！", "Even masters stumble!"),
        ("统治吧！不列颠尼亚！", "Rule, Britannia!"), ("幸运之神，眷顾勇者！", "Fortune favors the bold!"),
    ]),
]

EMOTE_ZH_TO_EN = {zh: en for _, _, pairs in EMOTE_CATS for zh, en in pairs}
EMOTE_EN_TO_ZH = {en: zh for _, _, pairs in EMOTE_CATS for zh, en in pairs}
ALL_EMOTES_ZH = list(EMOTE_ZH_TO_EN.keys())

I18N = {
    "app_title": ("随机技能对决", "Random Skill Duel"),
    "menu_title": ("随 机 技 能 对 决", "RANDOM SKILL DUEL"),
    "sound_on": ("🔊 音效", "🔊 SFX On"),
    "sound_off": ("🔇 静音", "🔇 Muted"),
    "nickname_label": ("玩家昵称", "Nickname"),
    "ai_diff_label": ("训练强度", "Bot Level"),
    "diff_easy": ("轻松", "Easy"),
    "diff_normal": ("标准", "Normal"),
    "diff_hard": ("高手", "Hard"),
    "mode_header": ("对局模式", "Modes"),
    "mode_ai": ("训练模式", "Training Mode"),
    "mode_2p": ("本地双人", "Local 2P"),
    "mode_host": ("创建联机房间", "Host Room"),
    "mode_join": ("加入联机房间", "Join Room"),
    "mode_chat": ("独立聊天室", "Chat Room"),
    "skill_table_hdr": ("技能简表", "Skill Sheet"),
    "emote_cfg_btn": ("战术表情 ({cur}/{max})", "Emotes ({cur}/{max})"),
    "back_menu": ("返回菜单", "Menu"),
    "surrender": ("投降", "Surrender"),
    "history_btn": ("📜 战报", "📜 Log"),
    "emote_btn": ("💬 表情 ({cur}) {arrow}", "💬 Emotes ({cur}) {arrow}"),
    "opp_mp": ("敌方 MP", "Foe MP"),
    "hp_duel": ("HP 对决", "HP DUEL"),
    "ready": ("准备就绪", "Ready"),
    "hand_hint_act": ("拖入中央战场或单击出牌 · 按住 1-9 预览手牌", "Drag to arena or click · Hold 1-9 to peek"),
    "hand_hint_spec": ("观战模式 · 按住 1-9 预览手牌", "Spectator · Hold 1-9 to peek"),
    "hand_hint_wait": ("等待对手 · 按住 1-9 预览手牌", "Opponent's turn · Hold 1-9 to peek"),
    "hand_hint_mull": ("点击勾选要替换的起手牌（可不选）· 按住 1-9 预览", "Click cards to replace (optional) · Hold 1-9 to peek"),
    "mull_confirm": ("确认换牌 ({cnt} 张)", "Confirm ({cnt})"),
    "mull_wait_opp": ("已锁定起手，等待对手换牌...", "Locked in, waiting for opponent..."),
    "mull_banner": ("开局调度 · 选择要替换的起手牌", "Mulligan · Select cards to replace"),
    "mull_badge": ("替换", "Swap"),
    "end_turn": ("结束回合 (+1 MP)", "End Turn (+1 MP)"),
    "mp_title": ("指挥点", "Mana"),
    "room_chat": ("房间聊天", "Room Chat"),
    "send": ("发送", "Send"),
    "no_cards": ("当前无可用手牌", "No cards in hand"),
    "exposed": ("已暴露", "Revealed"),
    "release_badge": ("松开释放", "Release"),
    "cast_badge": ("已释放", "Cast"),
    "round_fmt": ("第 {r} / {max_r} 回合{warn}{spec}", "Round {r} / {max_r}{warn}{spec}"),
    "round_ot_fmt": ("加时第 {ot} 轮 (第 {r} 回合) · 本轮扣 {dmg} HP{spec}", "Overtime +{ot} (R{r}) · -{dmg} HP{spec}"),
    "final_round": (" · 常规终局", " · Reg Final"),
    "near_end": (" · 临近加时", " · Near OT"),
    "spec_cnt": (" · 观战 {cnt}", " · Spec {cnt}"),
    "turn_fmt": ("行动方：{name}", "Turn: {name}"),
    "wait_start": ("等待开始", "Lobby"),
    "mull_phase": ("开局换牌", "Mulligan"),
    "game_over": ("对局结束", "Ended"),
    "actions_fmt": ("出招：{left}/{max}", "Plays: {left}/{max}"),
    "lobby_prep": ("联机准备", "Lobby"),
    "switch_view": ("切换视角", "Switch View"),
    "pass_btn": ("请将操作权交给【{name}】\n\n点击查看手牌", "Pass device to [{name}]\n\nClick to view hand"),
    "intel_spec": ("观战全览：共 {cnt} 张手牌", "Spectator: {cnt} cards"),
    "intel_normal": ("敌方情报：已破译 {rev} 张 · 暗牌 {hid} 张", "Foe Intel: {rev} revealed · {hid} hidden"),
    "opp_no_cards": ("敌方当前无手牌", "Opponent has no cards"),
    "play_again": ("再来一局", "Play Again"),
    "stats_fmt": ("训练: {aw}胜 {al}负 {ad}平  |  联机: {ow}胜 {ol}负 {od}平  |  IP: {ip}", "Training: {aw}W {al}L {ad}D  |  Online: {ow}W {ol}L {od}D  |  IP: {ip}"),
    "surrender_q": (("确认投降", "确定要认输并结束本局吗？"), ("Surrender", "Surrender this match?")),
    "player_def": ("玩家", "Player"),
    "host_def": ("房主", "Host"),
    "guest_def": ("访客", "Guest"),
    "p1_def": ("玩家 1", "Player 1"),
    "p2_def": ("玩家 2", "Player 2"),
    "cast_slot_idle": ("释放区", "Cast Zone"),
    "history_title": ("完整战报", "Battle Log"),
    "history_empty": ("暂无记录", "No records yet"),
    "dlg_host": ("创建房间", "Host Room"),
    "dlg_join": ("加入房间", "Join Room"),
    "dlg_chat": ("加入聊天室", "Join Chat"),
    "dlg_port": ("端口号：", "Port:"),
    "dlg_ip": ("房主 IP：", "Host IP:"),
    "dlg_err": ("连接失败", "Connection Error"),
    "dlg_disc": ("已断开连接", "Disconnected"),
    "dlg_closed": ("房主已关闭房间。", "Host closed the room."),
    "dlg_full": ("房间已满。", "Room is full."),
}


def tr(key, lang="zh", **kw):
    pair = I18N.get(key, (key, key))
    val = pair[1 if lang == "en" else 0]
    return val.format(**kw) if kw else val


def sk_name(sk_key, lang="zh"):
    meta = SKILL_DB.get(sk_key)
    return meta["name"][1 if lang == "en" else 0] if meta else sk_key


def emote_text(phrase_key, lang="zh"):
    return EMOTE_ZH_TO_EN.get(phrase_key, phrase_key) if lang == "en" else EMOTE_EN_TO_ZH.get(phrase_key, phrase_key)


# ==================== 柔和 WAV 音效生成器与跨平台播放 ====================
class SoundFX:
    _ready = False
    _files = {}

    @classmethod
    def ensure_wavs(cls):
        if cls._ready:
            return
        cls._ready = True
        try:
            os.makedirs(SFX_DIR, exist_ok=True)
            specs = {
                "cast": [(320, 480, 0.08, 0.22)],
                "heavy": [(190, 95, 0.16, 0.32), (130, 75, 0.14, 0.28)],
                "heal": [(523, 523, 0.07, 0.20), (659, 659, 0.07, 0.20), (784, 784, 0.11, 0.22)],
                "buff": [(440, 660, 0.11, 0.20)],
                "turn": [(360, 360, 0.06, 0.16)],
                "win": [(523, 523, 0.09, 0.22), (659, 659, 0.09, 0.22), (784, 784, 0.09, 0.22), (1046, 1046, 0.18, 0.25)],
                "loss": [(392, 370, 0.12, 0.20), (330, 290, 0.22, 0.20)],
            }
            sr = 22050
            for name, notes in specs.items():
                path = os.path.join(SFX_DIR, f"{name}.wav")
                cls._files[name] = path
                if os.path.exists(path):
                    continue
                frames = bytearray()
                for f_start, f_end, dur, amp in notes:
                    total = int(sr * dur)
                    for i in range(total):
                        t = i / sr
                        prog = i / max(1, total)
                        env = math.sin(math.pi * min(1.0, prog * 6.0)) if prog < 0.16 else (1.0 - prog) ** 1.4
                        freq = f_start + (f_end - f_start) * prog
                        val = math.sin(2 * math.pi * freq * t) * 0.75 + math.sin(4 * math.pi * freq * t) * 0.25
                        sample = int(max(-32767, min(32767, val * env * amp * 32767)))
                        frames.extend(struct.pack("<h", sample))
                with wave.open(path, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sr)
                    wf.writeframes(frames)
        except Exception as e:
            logger.warning(f"SFX init skipped: {e}")

    @classmethod
    def play(cls, kind, enabled=True, root=None):
        if not enabled:
            return
        cls.ensure_wavs()
        path = cls._files.get(kind)
        if not path or not os.path.exists(path):
            return
        if winsound is not None and sys.platform.startswith("win"):
            try:
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            except Exception:
                pass
        elif sys.platform == "darwin":
            threading.Thread(target=lambda: subprocess.run(["afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), daemon=True).start()
        elif root is not None:
            try:
                root.after(0, root.bell)
            except Exception:
                pass


# ==================== 本地档案持久化 ====================
def load_profile():
    data = {
        "nickname": "", "last_ip": "", "lang": "zh", "ai_diff": "normal", "sound": True,
        "stats": {"ai": {"win": 0, "loss": 0, "draw": 0}, "online": {"win": 0, "loss": 0, "draw": 0}},
    }
    try:
        if os.path.exists(PROFILE_PATH):
            with open(PROFILE_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                data["nickname"] = str(raw.get("nickname", ""))[:16]
                data["last_ip"] = str(raw.get("last_ip", ""))[:64]
                if raw.get("lang") in ("zh", "en"):
                    data["lang"] = raw["lang"]
                if raw.get("ai_diff") in ("easy", "normal", "hard"):
                    data["ai_diff"] = raw["ai_diff"]
                if isinstance(raw.get("sound"), bool):
                    data["sound"] = raw["sound"]
                for mk in ("ai", "online"):
                    if isinstance(raw.get("stats", {}).get(mk), dict):
                        for rk in ("win", "loss", "draw"):
                            v = raw["stats"][mk].get(rk, 0)
                            if isinstance(v, int) and v >= 0:
                                data["stats"][mk][rk] = v
    except Exception as e:
        logger.warning(f"Profile load failed: {e}")
    return data


def save_profile(data):
    try:
        with open(PROFILE_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning(f"Profile save failed: {e}")


def get_local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def get_max_actions(round_num):
    return min(2, (round_num - 1) // 3 + 1)


def get_overtime_damage(round_num):
    """超出第12回合后指数扣血：第13回合扣1，14扣2，15扣4..."""
    if round_num <= MAX_ROUNDS:
        return 0
    return 1 << (round_num - MAX_ROUNDS - 1)


def draw_skill(exclude=None):
    pool = [s for s in SKILL_NAMES if s != exclude] if exclude else SKILL_NAMES
    return random.choice(pool)


def deal_initial_skills():
    deck = SKILL_NAMES * 2
    random.shuffle(deck)
    return deck[:START_SKILLS]


def can_demo_reforge(my_hp, opp_hp):
    return (opp_hp <= 5) or (my_hp >= 20)


def get_live_preview(sk, my_mp, my_hp=START_HP, opp_hp=START_HP, has_unk=True, lang="zh"):
    en = (lang == "en")
    if sk == "⚔️ 攻击":
        return f"{my_mp} DMG" if en else f"{my_mp} 伤"
    if sk == "💥 重击":
        return f"{my_mp + 3} DMG" if en else f"{my_mp + 3} 伤"
    if sk == "⚡ 冲击":
        return "5 DMG" if en else "5 伤"
    if sk == "📜 计划":
        return f"+{min(3, MAX_MP - my_mp)} MP"
    if sk == "💚 治疗":
        return f"+{(my_mp // 2) + 2} HP"
    if sk == "💣 爆破":
        if can_demo_reforge(my_hp, opp_hp):
            return "Reforge" if en else "免费重铸"
        v = max(1, my_mp // 2)
        return f"{v}DMG/+{v}HP" if en else f"{v}伤/+{v}血"
    if sk == "🌀 掠夺":
        return "Steal 1 MP" if en else "偷 1 MP"
    if sk == "🎁 补给":
        return "+2 Skills" if en else "+2 技能"
    if sk == "👁️ 侦察":
        return ("2DMG+Peek2" if has_unk else "2DMG+Draw1") if en else ("2伤+窥2牌" if has_unk else "2伤+抽1牌")
    return ""


# ==================== 技能结算逻辑 ====================
def apply_skill_effect(sk, me, opp, lang="zh"):
    if sk == "⚔️ 攻击":
        opp["hp"] -= me["mp"]
        return True, "", "", "cast"
    if sk == "💥 重击":
        opp["hp"] -= me["mp"] + 3
        me["mp"] = max(0, me["mp"] - 2)
        return True, "", "", "heavy"
    if sk == "⚡ 冲击":
        opp["hp"] -= 5
        return True, "", "", "heavy"
    if sk == "📜 计划":
        me["mp"] += min(3, MAX_MP - me["mp"])
        return True, "", "", "buff"
    if sk == "💚 治疗":
        me["hp"] += min((me["mp"] // 2) + 2, MAX_HP - me["hp"])
        return True, "", "", "heal"
    if sk == "💣 爆破":
        if can_demo_reforge(me["hp"], opp["hp"]):
            new_sk = draw_skill(exclude="💣 爆破")
            if len(me["skills"]) < MAX_SKILLS:
                me["skills"].append(new_sk)
                me["known"].append(False)
                me["new_flags"].append(True)
            d = sk_name(new_sk, lang)
            return False, (f"Reforged: [{d}]" if lang == "en" else f"爆破重铸：【{d}】"), ("reforged [💣 Blast]" if lang == "en" else "触发【💣 爆破】重铸"), "buff"
        dmg = max(1, me["mp"] // 2)
        opp["hp"] = max(5, opp["hp"] - dmg)
        me["hp"] += min(dmg, MAX_HP - me["hp"])
        return True, "", "", "heal"
    if sk == "🌀 掠夺":
        stolen = min(1, opp["mp"])
        opp["mp"] -= stolen
        me["mp"] += min(stolen, MAX_MP - me["mp"])
        return True, "", "", "buff"
    if sk == "🎁 补给":
        gained = []
        for _ in range(2):
            if len(me["skills"]) >= MAX_SKILLS:
                break
            s = draw_skill(exclude="🎁 补给")
            me["skills"].append(s)
            me["known"].append(False)
            me["new_flags"].append(True)
            gained.append(sk_name(s, lang))
        priv = (f"Drew: {', '.join(gained)}" if gained else "Hand full") if lang == "en" else (f"补给：{'、'.join(gained)}" if gained else "手牌已满")
        return False, priv, "", "buff"
    if sk == "👁️ 侦察":
        opp["hp"] -= 2
        unk = [i for i, k in enumerate(opp["known"]) if not k]
        if unk:
            for idx in random.sample(unk, min(2, len(unk))):
                opp["known"][idx] = True
            return False, "", "", "cast"
        if len(me["skills"]) < MAX_SKILLS:
            s = draw_skill(exclude="👁️ 侦察")
            me["skills"].append(s)
            me["known"].append(False)
            me["new_flags"].append(True)
            d = sk_name(s, lang)
            return False, (f"Scout bonus: [{d}]" if lang == "en" else f"侦察摸牌：【{d}】"), ("triggered Scout draw" if lang == "en" else "侦察触发额外摸牌"), "buff"
        return False, "", "", "cast"
    return True, "", "", "cast"


# ==================== 游戏状态机（含精准换牌 + 加时指数扣血） ====================
class GameState:
    def __init__(self, p1_name="玩家 1", p2_name="玩家 2", lang="zh"):
        self.names = [p1_name, p2_name]
        self.lang = lang
        self.reset()

    def reset(self):
        self.players = [
            {"hp": START_HP, "mp": START_MP, "skills": deal_initial_skills(), "known": [False] * START_SKILLS, "new_flags": [False] * START_SKILLS},
            {"hp": START_HP, "mp": START_MP, "skills": deal_initial_skills(), "known": [False] * START_SKILLS, "new_flags": [False] * START_SKILLS},
        ]
        self.first_player = random.choice([0, 1])
        self.active_player = self.first_player
        self.turns_played = 0
        self.actions_left = 1
        self.surrender_by = None
        self.last_draw = ""
        self.last_action_log = tr("mull_banner", self.lang)
        self.last_emote_banner = ""
        self.last_played_card = None
        self.play_seq = 0
        self.history_logs = []
        self.mulligan_done = [False, False]
        self.phase = "mulligan"

    def submit_mulligan(self, p, indices):
        """精准替换玩家 p 选中的起手牌下标列表"""
        if self.phase != "mulligan" or p not in (0, 1) or self.mulligan_done[p]:
            return
        sks = self.players[p]["skills"]
        valid = sorted({i for i in indices if 0 <= i < len(sks)})
        for i in valid:
            old_sk = sks[i]
            sks[i] = draw_skill(exclude=old_sk)
            self.players[p]["new_flags"][i] = True
        self.mulligan_done[p] = True
        cnt = len(valid)
        self._log(f"[Mulligan] {self.names[p]} swapped {cnt} card(s)" if self.lang == "en" else f"[调度] {self.names[p]} 替换了 {cnt} 张起手牌")
        if all(self.mulligan_done):
            self.phase = "combat"
            self.begin_turn(first=True)

    @property
    def round_num(self):
        return (self.turns_played // 2) + 1

    @property
    def max_actions(self):
        return get_max_actions(self.round_num)

    def _log(self, text):
        self.history_logs.append(text)
        if len(self.history_logs) > 100:
            self.history_logs = self.history_logs[-100:]

    def clear_new_flags(self, p):
        self.players[p]["new_flags"] = [False] * len(self.players[p]["skills"])

    def begin_turn(self, first=False):
        p = self.active_player
        self.actions_left = self.max_actions
        self.clear_new_flags(p)
        if first:
            fn = self.names[self.first_player]
            self.last_draw = "First skips Turn 1 draw" if self.lang == "en" else "先手首回合少抽 1 张"
            self.last_action_log = f"{fn} goes first" if self.lang == "en" else f"{fn} 先攻"
            self._log(f"[R1] {self.last_action_log}")
            return

        # 超过12回合：轮到谁的回合开始时扣谁的指数血
        ot_dmg = get_overtime_damage(self.round_num)
        ot_note = ""
        if ot_dmg > 0:
            self.players[p]["hp"] -= ot_dmg
            ot_note = f"Overtime -{ot_dmg} HP! " if self.lang == "en" else f"加时扣 {ot_dmg} HP！"
            self._log(f"[OT R{self.round_num}] {self.names[p]} -{ot_dmg} HP ({max(0, self.players[p]['hp'])} HP)")
            if self.players[p]["hp"] <= 0:
                self.phase = "ended"
                self.last_action_log = f"{self.names[p]} fell to Overtime (-{ot_dmg} HP)" if self.lang == "en" else f"{self.names[p]} 承受加时扣血倒下 (-{ot_dmg} HP)"
                self._log(f"=== {self.get_winner_info()[1]} ===")
                return

        if len(self.players[p]["skills"]) < MAX_SKILLS:
            drawn = draw_skill()
            self.players[p]["skills"].append(drawn)
            self.players[p]["known"].append(False)
            self.players[p]["new_flags"].append(True)
            d = sk_name(drawn, self.lang)
            self.last_draw = f"{ot_note}Drew: {d}" if self.lang == "en" else f"{ot_note}抽牌：{d}"
        else:
            self.last_draw = f"{ot_note}Hand Full ({MAX_SKILLS})" if self.lang == "en" else f"{ot_note}手牌已满 ({MAX_SKILLS})"

    def apply_skill(self, idx):
        p = self.active_player
        me, enemy = self.players[p], self.players[1 - p]
        if self.phase != "combat" or not (0 <= idx < len(me["skills"])):
            return
        self.clear_new_flags(p)
        chosen = me["skills"].pop(idx)
        me["known"].pop(idx)
        me["new_flags"].pop(idx)

        p_name = self.names[p]
        mp_b, my_hp_b, opp_hp_b = me["mp"], me["hp"], enemy["hp"]
        unk_b = any(not k for k in enemy["known"])
        consume, priv, pub, sfx = apply_skill_effect(chosen, me, enemy, self.lang)

        self.play_seq += 1
        self.last_played_card = {
            "skill": chosen, "by_idx": p, "by_name": p_name, "mp_at_cast": mp_b,
            "my_hp_at_cast": my_hp_b, "opp_hp_at_cast": opp_hp_b, "has_unk_at_cast": unk_b,
            "sfx": sfx, "seq": self.play_seq,
        }
        disp = sk_name(chosen, self.lang)
        self.last_action_log = f"{p_name} {pub}" if pub else (f"{p_name} cast [{disp}]" if self.lang == "en" else f"{p_name} 打出【{disp}】")
        self._log(f"[R{self.round_num}] {self.last_action_log} ({max(0, self.players[0]['hp'])}HP vs {max(0, self.players[1]['hp'])}HP)")
        if priv:
            self.last_draw = priv
        if consume:
            self.actions_left -= 1

        if me["hp"] <= 0 or enemy["hp"] <= 0:
            self.phase = "ended"
            self._log(f"=== {self.get_winner_info()[1]} ===")
        elif self.actions_left <= 0 or not me["skills"]:
            self.end_turn()

    def end_turn(self):
        if self.phase != "combat":
            return
        p = self.active_player
        self.clear_new_flags(p)
        self.players[p]["mp"] = min(MAX_MP, self.players[p]["mp"] + 1)
        self.turns_played += 1
        if self.players[0]["hp"] <= 0 or self.players[1]["hp"] <= 0:
            self.phase = "ended"
            self._log(f"=== {self.get_winner_info()[1]} ===")
            return
        self.active_player = 1 - p
        self.begin_turn(first=False)

    def surrender(self, p):
        self.surrender_by = p
        self.players[p]["hp"] = 0
        self.phase = "ended"
        self._log(f"=== {self.get_winner_info()[1]} ===")

    def get_winner_info(self):
        en = (self.lang == "en")
        if self.surrender_by in (0, 1):
            w = 1 - self.surrender_by
            return w, (f"{self.names[self.surrender_by]} surrendered · {self.names[w]} Wins!" if en else f"{self.names[self.surrender_by]} 投降 · {self.names[w]} 获胜")
        hp0, hp1 = self.players[0]["hp"], self.players[1]["hp"]
        if hp0 != hp1:
            w = 0 if hp0 > hp1 else 1
            return w, (f"{self.names[w]} Wins!" if en else f"{self.names[w]} 获胜")
        return None, ("Draw · Equal HP" if en else "双方同时倒下 · 平局")

    def to_snapshot(self, viewer_role, spec_cnt=0, pending_swap=None):
        def masked_skills(r):
            pd = self.players[r]
            return list(pd["skills"]) if (viewer_role in (r, 2)) else [sk if pd["known"][i] else "???" for i, sk in enumerate(pd["skills"])]

        def masked_new(r):
            pd = self.players[r]
            return list(pd["new_flags"]) if (viewer_role in (r, 2)) else [False] * len(pd["skills"])

        w_idx, w_txt = self.get_winner_info() if self.phase == "ended" else (None, "")
        return {
            "phase": self.phase, "round_num": self.round_num, "active_player": self.active_player,
            "actions_left": self.actions_left, "max_actions": self.max_actions,
            "mulligan_done": list(self.mulligan_done),
            "hp": [self.players[0]["hp"], self.players[1]["hp"]],
            "mp": [self.players[0]["mp"], self.players[1]["mp"]],
            "names": list(self.names),
            "skills": [masked_skills(0), masked_skills(1)],
            "known": [list(self.players[0]["known"]), list(self.players[1]["known"])],
            "new_flags": [masked_new(0), masked_new(1)],
            "winner_idx": w_idx, "winner_text": w_txt,
            "last_draw": self.last_draw if viewer_role in (self.active_player, 2) else "",
            "last_action_log": self.last_action_log, "last_emote_banner": self.last_emote_banner,
            "last_played_card": dict(self.last_played_card) if self.last_played_card else None,
            "history_logs": list(self.history_logs), "viewer_role": viewer_role,
            "spectators_count": spec_cnt, "pending_swap": pending_swap,
        }


# ==================== 训练对手 AI 评估引擎 ====================
def ai_choose_mulligan(ai_skills):
    """智能决定替换哪些卡手起手牌（如重复牌或过早的💥重击/💚治疗）"""
    seen = set()
    to_swap = []
    for i, sk in enumerate(ai_skills):
        if sk in seen or sk in ("💥 重击", "💚 治疗"):
            to_swap.append(i)
        else:
            seen.add(sk)
    return to_swap


def ai_choose_next_skill(ai_skills, ai_hp, ai_mp, p_hp, p_mp, acts_left, r_num, max_acts, unk_cnt=0, diff="normal", known_human=None):
    if not ai_skills or acts_left <= 0:
        return None
    if diff == "easy":
        if random.random() < 0.45:
            return random.randrange(len(ai_skills))
        if acts_left == 1 and random.random() < 0.3:
            return None

    def sim(sk, ah, am, ph, pm):
        if sk == "⚔️ 攻击":
            ph -= am
        elif sk == "💥 重击":
            ph -= am + 3
            am = max(0, am - 2)
        elif sk == "⚡ 冲击":
            ph -= 5
        elif sk == "📜 计划":
            am += min(3, MAX_MP - am)
        elif sk == "💚 治疗":
            ah += min((am // 2) + 2, MAX_HP - ah)
        elif sk == "💣 爆破" and not can_demo_reforge(ah, ph):
            d = max(1, am // 2)
            ph, ah = max(5, ph - d), ah + min(d, MAX_HP - ah)
        elif sk == "🌀 掠夺":
            st = min(1, pm)
            pm, am = pm - st, am + min(st, MAX_MP - am)
        elif sk == "👁️ 侦察":
            ph -= 2
        return ah, am, ph, pm

    next_ot = get_overtime_damage(r_num + 1)

    def eval_s(ah, am, ph, pm, spent):
        if ph <= 0:
            return 10000.0 - spent
        danger = 2.2 if ah <= (pm + 3) * (2 if r_num >= 3 else 1) + next_ot else 1.0
        hp_w = (3.4 if (ah <= 9 or next_ot > 0) else (2.3 if ah <= 15 else 1.6)) * danger
        mp_w = max(0.4, min(1.8, (MAX_ROUNDS - r_num + 2) * 0.25))
        c_cost = 0.5 if r_num >= MAX_ROUNDS else (3.8 if max_acts == 1 else 3.0)
        return ah * hp_w - ph * (2.8 if ph <= 10 else 2.0) + (am - pm * 0.7) * mp_w - spent * c_cost

    best_score, best_idx, lethal = eval_s(ai_hp, ai_mp, p_hp, p_mp, 0), None, False
    threat = 0.0
    if diff == "hard" and known_human:
        threat = (2.2 if "💥 重击" in known_human else 0.0) + (1.4 if "⚡ 冲击" in known_human else 0.0)

    def dfs(rem, ah, am, ph, pm, acts, spent, first):
        nonlocal best_score, best_idx, lethal
        if spent > 0:
            if ph <= 0:
                lethal = True
            sc = eval_s(ah, am, ph, pm, spent) - (threat if (diff == "hard" and ah <= p_mp + 4 + next_ot) else 0.0)
            if sc > best_score:
                best_score, best_idx = sc, first
        if acts == 0 or ph <= 0:
            return
        seen = set()
        for i in rem:
            sk = ai_skills[i]
            if sk in ("🎁 补给", "👁️ 侦察") or sk in seen or (sk == "💣 爆破" and can_demo_reforge(ah, ph)):
                continue
            seen.add(sk)
            nah, nam, nph, npm = sim(sk, ah, am, ph, pm)
            dfs([x for x in rem if x != i], nah, nam, nph, npm, acts - 1, spent + 1, i if first is None else first)

    dfs(list(range(len(ai_skills))), ai_hp, ai_mp, p_hp, p_mp, acts_left, 0, None)
    if not lethal:
        if "👁️ 侦察" in ai_skills and (p_hp <= 2 or unk_cnt > 0 or len(ai_skills) <= 4):
            return ai_skills.index("👁️ 侦察")
        if "🎁 补给" in ai_skills and len(ai_skills) <= MAX_SKILLS - 2:
            return ai_skills.index("🎁 补给")
        if "💣 爆破" in ai_skills and can_demo_reforge(ai_hp, p_hp) and len(ai_skills) <= 5:
            return ai_skills.index("💣 爆破")
    return best_idx


# ==================== 通用网络会话封装 ====================
class JsonSocketPeer:
    def __init__(self, conn, on_msg, on_close):
        self.conn = conn
        self.on_msg = on_msg
        self.on_close = on_close
        self.alive = True
        self.last_pong = time.time()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        try:
            for line in self.conn.makefile("r", encoding="utf-8"):
                if not line:
                    break
                if len(line) <= 4096:
                    msg = json.loads(line)
                    if msg.get("type") == "pong":
                        self.last_pong = time.time()
                    else:
                        self.on_msg(msg)
        except Exception:
            pass
        if self.alive:
            self.alive = False
            self.on_close()

    def send(self, obj):
        if not self.alive:
            return
        try:
            self.conn.sendall((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception:
            if self.alive:
                self.alive = False
                self.on_close()

    def close(self):
        self.alive = False
        try:
            self.conn.close()
        except Exception:
            pass


# ==================== 卡牌绘制与扇形手牌画布 ====================
def _rot_pts(pts, cx, cy, deg):
    if abs(deg) < 0.05:
        return pts
    rad = math.radians(deg)
    ca, sa = math.cos(rad), math.sin(rad)
    out = []
    for i in range(0, len(pts), 2):
        dx, dy = pts[i] - cx, pts[i + 1] - cy
        out.extend([cx + dx * ca - dy * sa, cy + dx * sa + dy * ca])
    return out


def draw_round_rect(canvas, x1, y1, x2, y2, cx=None, cy=None, deg=0.0, r=8, **kw):
    r = max(2, min(r, int((x2 - x1) / 3), int((y2 - y1) / 3)))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    if cx is not None and abs(deg) >= 0.05:
        pts = _rot_pts(pts, cx, cy, deg)
    return canvas.create_polygon(pts, smooth=True, **kw)


def render_card_face(canvas, sk, mp_val, x1, y1, x2, y2, deg=0.0, active=True, focus=False, badge=None, is_known=False, is_new=False, is_selected=False, my_hp=START_HP, opp_hp=START_HP, has_unk=True, lang="zh"):
    idx = 1 if lang == "en" else 0
    meta = SKILL_DB.get(sk, {"name": (sk, sk), "tag": ("技能", "Skill"), "desc": ("", ""), "color": ACCENT_PRIMARY})
    tint = meta["color"]
    parts = meta["name"][idx].split(" ", 1)
    icon_c, title_c = parts[0], (parts[1] if len(parts) > 1 else parts[0])
    cw, ch = x2 - x1, y2 - y1
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0

    def rp(px, py):
        if abs(deg) < 0.05:
            return px, py
        rad = math.radians(deg)
        dx, dy = px - cx, py - cy
        return cx + dx * math.cos(rad) - dy * math.sin(rad), cy + dx * math.sin(rad) + dy * math.cos(rad)

    sh = 6 if (focus or is_selected) else 2
    draw_round_rect(canvas, x1 + sh, y1 + sh, x2 + sh, y2 + sh, cx, cy, deg, r=8, fill="#060709", outline="")
    fill_c = "#2B2418" if is_selected else (BG_CARD_ACTIVE if focus else (BG_CARD if active else "#17191E"))
    b_col = ACCENT_WARN if is_selected else (tint if badge else (FG_TEXT if focus else (BORDER_STRONG if active else BORDER_SUBTLE)))
    draw_round_rect(canvas, x1, y1, x2, y2, cx, cy, deg, r=8, fill=fill_c, outline=b_col, width=2 if (focus or is_selected) else 1)

    eff_badge = tr("mull_badge", lang) if is_selected else badge
    tx, ty = rp(x1 + 9, y1 + 11)
    canvas.create_text(tx, ty, text=eff_badge or meta["tag"][idx], font=("Microsoft YaHei UI", 8, "bold"), fill=ACCENT_WARN if is_selected else (tint if (active or focus) else FG_DIM), anchor="w")
    if is_new or is_known:
        nx, ny = rp(x2 - 9, y1 + 11)
        canvas.create_text(nx, ny, text="NEW" if is_new else tr("exposed", lang), font=("Microsoft YaHei UI", 7, "bold"), fill=ACCENT_WARN if is_new else ACCENT_INTEL, anchor="e")

    ix, iy = rp(cx, y1 + ch * 0.28)
    canvas.create_text(ix, iy, text=icon_c, font=("Segoe UI Emoji", 16), fill=FG_TEXT if (active or focus) else FG_DIM)
    ttx, tty = rp(cx, y1 + ch * 0.44)
    canvas.create_text(ttx, tty, text=title_c, font=("Microsoft YaHei UI", 9, "bold"), fill=FG_TEXT if (active or focus) else FG_SUB)

    lx1, ly1 = rp(x1 + 9, y1 + ch * 0.525)
    lx2, ly2 = rp(x2 - 9, y1 + ch * 0.525)
    canvas.create_line(lx1, ly1, lx2, ly2, fill=BORDER_SUBTLE, width=1)

    dx, dy = rp(cx, y1 + ch * 0.675)
    canvas.create_text(dx, dy, text=meta["desc"][idx], width=int(cw - 18), font=("Microsoft YaHei UI", 8), fill=FG_TEXT if focus else (FG_SUB if active else FG_DIM), justify="center")

    prev = get_live_preview(sk, mp_val, my_hp, opp_hp, has_unk, lang)
    p_bg = ACCENT_WARN if is_selected else (tint if badge else (FG_TEXT if focus else BG_PANEL))
    p_fg = BG_MAIN if (focus or is_selected) else (tint if active else FG_DIM)
    draw_round_rect(canvas, x1 + 9, y2 - 23, x2 - 9, y2 - 6, cx, cy, deg, r=4, fill=p_bg, outline="")
    px, py = rp(cx, y2 - 14.5)
    canvas.create_text(px, py, text=prev, font=("Microsoft YaHei UI", 8, "bold"), fill=p_fg)


class FloatingWindowCard(tk.Canvas):
    def __init__(self, master):
        super().__init__(master, bg=BG_MAIN, highlightthickness=0, bd=0)
        self.visible = False

    def show_card(self, sk, mp_val, rx, ry, active=True, ready=False, is_known=False, is_new=False, ctx=None, lang="zh"):
        ctx = ctx or {}
        rw, rh = max(self.master.winfo_width(), 640), max(self.master.winfo_height(), 480)
        px = max(4, min(rw - CARD_BASE_CW - 10, int(rx - CARD_BASE_CW / 2)))
        py = max(4, min(rh - CARD_BASE_CH - 10, int(ry - CARD_BASE_CH / 2)))
        if not self.visible:
            self.configure(width=CARD_BASE_CW + 10, height=CARD_BASE_CH + 10)
            self.visible = True
        self.delete("all")
        render_card_face(self, sk, mp_val, 2, 2, 2 + CARD_BASE_CW, 2 + CARD_BASE_CH, 0.0, active, True, tr("release_badge", lang) if ready else None, is_known, is_new, False, ctx.get("my_hp", START_HP), ctx.get("opp_hp", START_HP), ctx.get("has_unk", True), lang)
        self.place(x=px, y=py)
        tk.Misc.lift(self)

    def hide_card(self):
        if self.visible:
            self.visible = False
            self.place_forget()


class DraggableHandCanvas(tk.Canvas):
    def __init__(self, parent, on_play, floating_card, is_drop_fn, on_drag_vis):
        super().__init__(parent, bg=BG_MAIN, highlightthickness=0, bd=0)
        self.on_play, self.floating_card, self.is_drop_fn, self.on_drag_vis = on_play, floating_card, is_drop_fn, on_drag_vis
        self.skills, self.my_mp, self.known, self.new_f, self.lang, self.clickable = [], 0, [], [], "zh", False
        self.select_mode = False
        self.selected_set = set()
        self.ctx = {"my_hp": START_HP, "opp_hp": START_HP, "has_unk": True}
        self.rects, self.hovered_idx, self.key_peek_idx, self.drag_idx, self.is_dragging = [], None, None, None, False
        self.start_rx = self.start_ry = 0
        self.anim_state, self.anim_job = {}, None

        self.bind("<Configure>", lambda e: self._kick())
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set_key_peek(self, idx):
        if idx != self.key_peek_idx:
            self.key_peek_idx = idx
            self._kick()

    def _kick(self):
        if self.anim_job is None:
            self.anim_job = self.after(16, self._step)

    def _reset_drag(self):
        self.drag_idx = self.hovered_idx = None
        self.is_dragging = False
        self.floating_card.hide_card()
        self.configure(cursor="arrow")
        self.on_drag_vis(False, False)

    def set_hand(self, skills, mp, known, new_f, clickable, ctx, lang, select_mode=False, selected_set=None):
        self.skills, self.my_mp, self.known, self.new_f, self.clickable, self.ctx, self.lang = list(skills), mp, list(known), list(new_f), clickable, dict(ctx), lang
        self.select_mode = select_mode
        self.selected_set = set(selected_set) if selected_set else set()
        if not clickable or select_mode:
            self._reset_drag()
        self.anim_state = {k: v for k, v in self.anim_state.items() if k < len(self.skills)}
        self._kick()

    def _hit(self, x, y):
        for idx, x1, y1, x2, y2 in reversed(self.rects):
            if x1 <= x <= x2 and y1 <= y <= y2:
                return idx
        return None

    def _on_motion(self, e):
        if self.drag_idx is None:
            h = self._hit(e.x, e.y)
            if h != self.hovered_idx:
                self.hovered_idx = h
                self.configure(cursor="hand2" if h is not None else "arrow")
                self._kick()

    def _on_leave(self, _):
        if self.drag_idx is None and self.hovered_idx is not None:
            self.hovered_idx = None
            self.configure(cursor="arrow")
            self._kick()

    def _on_press(self, e):
        h = self._hit(e.x, e.y)
        if h is not None and h < len(self.skills):
            self.drag_idx, self.start_rx, self.start_ry, self.is_dragging = h, e.x_root, e.y_root, False
            self.configure(cursor="hand2" if self.select_mode else "fleur")
            self._kick()

    def _on_drag(self, e):
        if self.select_mode or self.drag_idx is None or self.drag_idx >= len(self.skills):
            return
        if not self.is_dragging and (abs(e.x_root - self.start_rx) > 6 or abs(e.y_root - self.start_ry) > 6):
            self.is_dragging = True
            self._render()
        if self.is_dragging:
            top = self.winfo_toplevel()
            rx, ry = e.x_root - top.winfo_rootx(), e.y_root - top.winfo_rooty()
            ready = self.clickable and self.is_drop_fn(rx, ry)
            self.floating_card.show_card(self.skills[self.drag_idx], self.my_mp, rx, ry, self.clickable, ready, self.drag_idx < len(self.known) and self.known[self.drag_idx], self.drag_idx < len(self.new_f) and self.new_f[self.drag_idx], self.ctx, self.lang)
            self.on_drag_vis(True, ready)

    def _on_release(self, e):
        if self.drag_idx is None:
            return
        idx, was_drag = self.drag_idx, self.is_dragging
        top = self.winfo_toplevel()
        dropped = self.is_drop_fn(e.x_root - top.winfo_rootx(), e.y_root - top.winfo_rooty())
        self._reset_drag()
        if self.clickable and idx < len(self.skills) and ((was_drag and dropped) or not was_drag):
            self.on_play(idx)
        else:
            self._kick()

    def _step(self):
        self.anim_job = None
        if self._render():
            self.anim_job = self.after(16, self._step)

    def _render(self):
        self.delete("all")
        self.rects.clear()
        w, h = max(self.winfo_width(), 540), max(self.winfo_height(), 205)
        if not self.skills:
            self.create_text(w / 2, h / 2, text=tr("no_cards", self.lang), font=("Microsoft YaHei UI", 11), fill=FG_DIM)
            return False

        n = len(self.skills)
        span = min(w - 56, n * 96)
        step_x = 0 if n == 1 else span / float(n - 1)
        mid = (n - 1) / 2.0
        max_ang, arc_drop = min(16.0, n * 1.9), min(26.0, n * 2.8)

        focus_idx = self.drag_idx if self.drag_idx is not None else (self.key_peek_idx if (self.key_peek_idx is not None and self.key_peek_idx < n) else self.hovered_idx)
        order = list(range(n))
        if focus_idx is not None and focus_idx in order:
            order.remove(focus_idx)
            order.append(focus_idx)

        moving = False
        base_cy = max(32.0 + CARD_BASE_CH / 2.0, h * 0.50)
        boxes = {}
        for i in range(n):
            is_f = (i == focus_idx)
            is_sel = (i in self.selected_set)
            norm = 0.0 if n == 1 else (i - mid) / max(1.0, mid)
            tcx = (w / 2.0) + (i - mid) * step_x
            lift = 20.0 if is_sel else (18.0 if (is_f and not (self.is_dragging and i == self.drag_idx)) else 0.0)
            tcy = (base_cy - lift) if lift > 0 else (base_cy + (norm ** 2) * arc_drop)
            tang = 0.0 if (is_sel or (is_f and not (self.is_dragging and i == self.drag_idx))) else (norm * max_ang)

            st = self.anim_state.setdefault(i, {"cx": tcx, "cy": tcy, "ang": tang})
            dx, dy, da = tcx - st["cx"], tcy - st["cy"], tang - st["ang"]
            if abs(dx) > 0.4 or abs(dy) > 0.4 or abs(da) > 0.15:
                st["cx"] += dx * 0.34
                st["cy"] += dy * 0.34
                st["ang"] += da * 0.34
                moving = True
            else:
                st["cx"], st["cy"], st["ang"] = tcx, tcy, tang

            x1 = max(6.0, min(w - CARD_BASE_CW - 6.0, st["cx"] - CARD_BASE_CW / 2))
            y1 = max(6.0, min(h - CARD_BASE_CH - 6.0, st["cy"] - CARD_BASE_CH / 2))
            boxes[i] = (x1, y1, x1 + CARD_BASE_CW, y1 + CARD_BASE_CH, st["ang"], is_f, is_sel)

        for i in range(n):
            self.rects.append((i, boxes[i][0], boxes[i][1], boxes[i][2], boxes[i][3]))

        for i in order:
            x1, y1, x2, y2, ang, is_f, is_sel = boxes[i]
            if self.is_dragging and i == self.drag_idx:
                draw_round_rect(self, x1 + 6, y1 + 6, x2 - 6, y2 - 6, r=8, fill="#15171C", outline=BORDER_SUBTLE)
                continue
            render_card_face(self, self.skills[i], self.my_mp, x1, y1, x2, y2, ang, self.clickable, is_f, None, i < len(self.known) and self.known[i], i < len(self.new_f) and self.new_f[i], is_sel, self.ctx.get("my_hp", START_HP), self.ctx.get("opp_hp", START_HP), self.ctx.get("has_unk", True), self.lang)
        return moving


# ==================== 控件工厂函数 ====================
def mk_btn(parent, text, cmd, bg=BG_ELEVATED, fg=FG_TEXT, size=9, bold=True, **kw):
    return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, font=("Microsoft YaHei UI", size, "bold" if bold else "normal"), relief="flat", cursor="hand2", activebackground=FG_TEXT, activeforeground=BG_MAIN, **kw)


def mk_lbl(parent, text, bg=BG_PANEL, fg=FG_TEXT, size=9, bold=False, **kw):
    return tk.Label(parent, text=text, bg=bg, fg=fg, font=("Microsoft YaHei UI", size, "bold" if bold else "normal"), **kw)


# ==================== 主应用 ====================
class DuelApp:
    def __init__(self, root):
        self.root = root
        self.profile = load_profile()
        self.lang = self.profile.get("lang", "zh")
        self.ai_diff = self.profile.get("ai_diff", "normal")
        self.sound_on = self.profile.get("sound", True)

        self.root.title(tr("app_title", self.lang))
        self.root.geometry("1160x760")
        self.root.minsize(1000, 680)
        self.root.configure(bg=BG_MAIN)
        self.root.report_callback_exception = _log_uncaught

        self.mode = None
        self.game = None
        self.event_q = queue.Queue()
        self.stop_event = threading.Event()
        self.jobs = []

        self.equipped_emotes = list(ALL_EMOTES_ZH[:MAX_EQUIPPED_EMOTES])
        self.emote_open = False
        self.srv_sock = None
        self.client_peer = None
        self.sessions = {}
        self.seats = [0, None]
        self.next_cid = 1
        self.swap_queue = []
        self.latest_snap = None
        self.pass_pending = False
        self.local_last_turn = -1
        self.local_mull_step = 0
        self.mull_selected = set()
        self.last_play_seq = 0
        self.cast_hide_job = None
        self.recorded = False
        self.prev_hp = {"my": START_HP, "opp": START_HP}
        self._held_keys = set()

        self.root.bind_all("<KeyPress>", self._on_key_press)
        self.root.bind_all("<KeyRelease>", self._on_key_release)
        SoundFX.ensure_wavs()
        logger.info("DuelApp initialized.")
        self.show_menu()

    # ==================== 键盘按住 1-9 查看手牌 ====================
    def _on_key_press(self, event):
        if isinstance(event.widget, tk.Entry):
            return
        ch = event.char
        if ch in "123456789" and hasattr(self, "hand_canvas") and self.hand_canvas.winfo_exists():
            self._held_keys.add(ch)
            self.hand_canvas.set_key_peek(int(ch) - 1)

    def _on_key_release(self, event):
        ch = event.char
        if ch in self._held_keys:
            self._held_keys.discard(ch)
            if hasattr(self, "hand_canvas") and self.hand_canvas.winfo_exists():
                nxt = (int(sorted(self._held_keys)[-1]) - 1) if self._held_keys else None
                self.hand_canvas.set_key_peek(nxt)

    def _save_nick(self, *_):
        if hasattr(self, "nick_var"):
            n = self.nick_var.get().strip()[:16]
            if n != self.profile.get("nickname", ""):
                self.profile["nickname"] = n
                save_profile(self.profile)

    def get_nick(self, fallback):
        self._save_nick()
        n = self.profile.get("nickname", "").strip()
        return n if n else fallback

    def sched(self, ms, fn):
        j = self.root.after(ms, fn)
        self.jobs.append(j)
        return j

    def cleanup_net(self):
        self.stop_event.set()
        for j in self.jobs:
            try:
                self.root.after_cancel(j)
            except Exception:
                pass
        self.jobs.clear()
        self.cast_hide_job = None
        for p in list(self.sessions.values()):
            p.send({"type": "close", "reason": tr("dlg_closed", self.lang)})
            p.close()
        self.sessions.clear()
        if self.srv_sock:
            try:
                self.srv_sock.close()
            except Exception:
                pass
            self.srv_sock = None
        if self.client_peer:
            self.client_peer.close()
            self.client_peer = None

    def clear_root(self):
        self._held_keys.clear()
        for w in self.root.winfo_children():
            w.destroy()

    # ==================== 主菜单（极简技能简表） ====================
    def show_menu(self):
        self._save_nick()
        self.cleanup_net()
        self.mode = None
        self.clear_root()
        self.root.title(tr("app_title", self.lang))

        box = tk.Frame(self.root, bg=BG_MAIN)
        box.pack(expand=True, fill="both", padx=36, pady=22)

        hdr = tk.Frame(box, bg=BG_MAIN)
        hdr.pack(fill="x", pady=(0, 14))
        mk_lbl(hdr, tr("menu_title", self.lang), BG_MAIN, FG_TEXT, 22, True).pack(side="left")
        a_s, o_s = self.profile["stats"]["ai"], self.profile["stats"]["online"]
        mk_lbl(hdr, tr("stats_fmt", self.lang, aw=a_s["win"], al=a_s["loss"], ad=a_s["draw"], ow=o_s["win"], ol=o_s["loss"], od=o_s["draw"], ip=get_local_ip()), BG_MAIN, ACCENT_HP, 9, True).pack(side="right", pady=8)

        body = tk.Frame(box, bg=BG_MAIN)
        body.pack(expand=True, fill="both")

        left = tk.Frame(body, bg=BG_PANEL, padx=22, pady=16, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        left.pack(side="left", fill="y", padx=(0, 20))

        t_row = tk.Frame(left, bg=BG_PANEL)
        t_row.pack(fill="x", pady=(0, 10))
        mk_btn(t_row, "中文 / EN", self._toggle_lang, BG_CARD_ACTIVE, ACCENT_MP, 8, True, padx=8, pady=3).pack(side="left")
        mk_btn(t_row, tr("sound_on" if self.sound_on else "sound_off", self.lang), self._toggle_sfx, BG_CARD_ACTIVE, ACCENT_HP if self.sound_on else FG_DIM, 8, True, padx=8, pady=3).pack(side="right")

        mk_lbl(left, tr("nickname_label", self.lang), BG_PANEL, FG_SUB, 9, True).pack(anchor="w", pady=(0, 4))
        self.nick_var = tk.StringVar(value=self.profile.get("nickname", ""))
        ne = tk.Entry(left, textvariable=self.nick_var, font=("Microsoft YaHei UI", 10, "bold"), bg=BG_ELEVATED, fg=FG_TEXT, insertbackground="white", relief="flat", width=22)
        ne.pack(fill="x", ipady=5, pady=(0, 10))
        ne.bind("<FocusOut>", self._save_nick)
        ne.bind("<Return>", self._save_nick)

        mk_lbl(left, tr("ai_diff_label", self.lang), BG_PANEL, FG_SUB, 9, True).pack(anchor="w", pady=(0, 4))
        d_row = tk.Frame(left, bg=BG_PANEL)
        d_row.pack(fill="x", pady=(0, 12))
        for dk in ("easy", "normal", "hard"):
            act = (self.ai_diff == dk)
            mk_btn(d_row, tr(f"diff_{dk}", self.lang), lambda d=dk: self._set_diff(d), ACCENT_WARN if act else BG_ELEVATED, BG_MAIN if act else FG_SUB, 8, True, pady=4).pack(side="left", expand=True, fill="x", padx=2)

        mk_lbl(left, tr("mode_header", self.lang), BG_PANEL, FG_SUB, 9, True).pack(anchor="w", pady=(0, 6))
        for key, fn in [("mode_ai", self.start_ai_mode), ("mode_2p", self.start_local_2p), ("mode_host", self.start_host), ("mode_join", self.start_join), ("mode_chat", self.show_chat_menu)]:
            mk_btn(left, tr(key, self.lang), fn, BG_ELEVATED, FG_TEXT, 10, True, width=22, pady=7).pack(pady=3)

        tk.Frame(left, bg=BORDER_SUBTLE, height=1).pack(fill="x", pady=8)
        self.btn_emote_cfg = mk_btn(left, tr("emote_cfg_btn", self.lang, cur=len(self.equipped_emotes), max=MAX_EQUIPPED_EMOTES), self.open_emote_dialog, BG_CARD_ACTIVE, ACCENT_WARN, 9, True, width=22, pady=7)
        self.btn_emote_cfg.pack(pady=2)

        right = tk.Frame(body, bg=BG_PANEL, padx=22, pady=18, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        right.pack(side="left", expand=True, fill="both")
        mk_lbl(right, tr("skill_table_hdr", self.lang), BG_PANEL, FG_SUB, 11, True).pack(anchor="w", pady=(0, 10))

        grid = tk.Frame(right, bg=BG_PANEL)
        grid.pack(expand=True, fill="both")
        idx = 1 if self.lang == "en" else 0
        for i, (_, meta) in enumerate(SKILL_DB.items()):
            r, c = divmod(i, 3)
            grid.columnconfigure(c, weight=1)
            grid.rowconfigure(r, weight=1)
            card = tk.Frame(grid, bg=BG_ELEVATED, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=10)
            card.grid(row=r, column=c, sticky="nsew", padx=5, pady=5)
            top = tk.Frame(card, bg=BG_ELEVATED)
            top.pack(fill="x")
            mk_lbl(top, meta["name"][idx], BG_ELEVATED, FG_TEXT, 10, True).pack(side="left")
            mk_lbl(top, meta["tag"][idx], BG_ELEVATED, meta["color"], 8, True).pack(side="right")
            mk_lbl(card, meta["desc"][idx].replace("\n", " "), BG_ELEVATED, FG_SUB, 9, False, anchor="w", justify="left", wraplength=200).pack(fill="x", pady=(6, 0))

    def _toggle_lang(self):
        self._save_nick()
        self.lang = "en" if self.lang == "zh" else "zh"
        self.profile["lang"] = self.lang
        save_profile(self.profile)
        self.show_menu()

    def _toggle_sfx(self):
        self._save_nick()
        self.sound_on = not self.sound_on
        self.profile["sound"] = self.sound_on
        save_profile(self.profile)
        if self.sound_on:
            SoundFX.play("turn", True, self.root)
        self.show_menu()

    def _set_diff(self, d):
        self._save_nick()
        self.ai_diff = d
        self.profile["ai_diff"] = d
        save_profile(self.profile)
        self.show_menu()

    def open_emote_dialog(self):
        win = tk.Toplevel(self.root)
        win.title(tr("emote_cfg_btn", self.lang, cur=len(self.equipped_emotes), max=MAX_EQUIPPED_EMOTES))
        win.geometry("680x480")
        win.configure(bg=BG_PANEL)
        win.transient(self.root)
        win.grab_set()

        top = tk.Frame(win, bg=BG_PANEL, padx=16, pady=10)
        top.pack(fill="x")
        lbl_cnt = mk_lbl(top, f"{len(self.equipped_emotes)} / {MAX_EQUIPPED_EMOTES}", BG_PANEL, ACCENT_WARN, 11, True)
        lbl_cnt.pack(side="left")
        mk_btn(top, "OK", win.destroy, FG_TEXT, BG_MAIN, 9, True, padx=14, pady=4).pack(side="right")

        body = tk.Frame(win, bg=BG_PANEL, padx=16, pady=6)
        body.pack(expand=True, fill="both")
        left = tk.Frame(body, bg=BG_MAIN, padx=10, pady=10)
        left.pack(side="left", expand=True, fill="both", padx=(0, 10))
        cat_bar = tk.Frame(left, bg=BG_MAIN)
        cat_bar.pack(fill="x", pady=(0, 8))
        pool = tk.Frame(left, bg=BG_MAIN)
        pool.pack(expand=True, fill="both")
        right = tk.Frame(body, bg=BG_MAIN, width=250, padx=10, pady=10)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        eq_box = tk.Frame(right, bg=BG_MAIN)
        eq_box.pack(expand=True, fill="both")
        cur_cat = ["1"]

        def refresh():
            lbl_cnt.configure(text=f"{len(self.equipped_emotes)} / {MAX_EQUIPPED_EMOTES}")
            if hasattr(self, "btn_emote_cfg") and self.btn_emote_cfg.winfo_exists():
                self.btn_emote_cfg.configure(text=tr("emote_cfg_btn", self.lang, cur=len(self.equipped_emotes), max=MAX_EQUIPPED_EMOTES))
            for w in eq_box.winfo_children():
                w.destroy()
            for i, pk in enumerate(self.equipped_emotes):
                mk_btn(eq_box, f"{i + 1}. {emote_text(pk, self.lang)}", lambda p=pk: (self.equipped_emotes.remove(p), refresh()), BG_ELEVATED, FG_TEXT, 9, False, anchor="w", padx=8, pady=4).pack(fill="x", pady=2)
            render_cat(cur_cat[0])

        def render_cat(cid):
            cur_cat[0] = cid
            for w in pool.winfo_children():
                w.destroy()
            for c_id, _, pairs in EMOTE_CATS:
                if c_id == cid:
                    for zh_p, en_p in pairs:
                        eq = zh_p in self.equipped_emotes
                        mk_btn(pool, f"{'✓ ' if eq else '+ '}{en_p if self.lang == 'en' else zh_p}", lambda p=zh_p: (self.equipped_emotes.append(p), refresh()) if (not eq and len(self.equipped_emotes) < MAX_EQUIPPED_EMOTES) else None, BG_CARD_ACTIVE if eq else BG_ELEVATED, ACCENT_HP if eq else FG_TEXT, 9, False, anchor="w", padx=10, pady=5).pack(fill="x", pady=2)

        for i, (cid, cp, _) in enumerate(EMOTE_CATS):
            r, c = divmod(i, 5)
            mk_btn(cat_bar, cp[1 if self.lang == "en" else 0], lambda c_id=cid: render_cat(c_id), BG_ELEVATED, FG_TEXT, 8, True, padx=6, pady=4).grid(row=r, column=c, padx=2, pady=2, sticky="ew")
        refresh()

    # ==================== 主战场 UI ====================
    def build_arena(self, with_chat=False):
        self._save_nick()
        self.clear_root()
        self.last_play_seq = 0
        self.emote_open = False
        self.recorded = False
        self.mull_selected = set()
        self.prev_hp = {"my": START_HP, "opp": START_HP}

        r_box = tk.Frame(self.root, bg=BG_MAIN)
        r_box.pack(expand=True, fill="both", padx=14, pady=10)
        self.arena_left = tk.Frame(r_box, bg=BG_MAIN)
        self.arena_left.pack(side="left", expand=True, fill="both")

        top = tk.Frame(self.arena_left, bg=BG_PANEL, padx=12, pady=7, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        top.pack(fill="x", pady=(0, 6))
        self.lbl_round = mk_lbl(top, "", BG_PANEL, FG_TEXT, 10, True)
        self.lbl_round.pack(side="left")
        self.lbl_turn = mk_lbl(top, "", BG_PANEL, FG_SUB, 10, True)
        self.lbl_turn.pack(side="left", padx=12)
        self.lbl_actions = mk_lbl(top, "", BG_PANEL, ACCENT_HP, 10, True)
        self.lbl_actions.pack(side="left", padx=4)

        mk_btn(top, tr("back_menu", self.lang), self.show_menu, BG_ELEVATED, FG_SUB, 9, False, padx=8, pady=2).pack(side="right", padx=(4, 0))
        self.btn_surrender = mk_btn(top, tr("surrender", self.lang), self.on_surrender, BG_ELEVATED, ACCENT_DANGER, 9, False, padx=8, pady=2)
        self.btn_surrender.pack(side="right", padx=4)
        mk_btn(top, tr("history_btn", self.lang), self.open_history, BG_ELEVATED, ACCENT_MP, 9, True, padx=8, pady=2).pack(side="right", padx=4)
        self.btn_emote = mk_btn(top, tr("emote_btn", self.lang, cur=len(self.equipped_emotes), arrow="▾"), self._toggle_emote_bar, BG_ELEVATED, ACCENT_WARN, 9, True, padx=10, pady=2)
        self.btn_emote.pack(side="right", padx=4)

        self.emote_bar = tk.Frame(self.arena_left, bg=BG_ELEVATED, padx=10, pady=6, highlightbackground=ACCENT_WARN, highlightthickness=1)
        grid = tk.Frame(self.emote_bar, bg=BG_ELEVATED)
        grid.pack(fill="x")
        for c in range(5):
            grid.columnconfigure(c, weight=1)
        for i, pk in enumerate(self.equipped_emotes):
            r, c = divmod(i, 5)
            mk_btn(grid, emote_text(pk, self.lang), lambda p=pk: (self._toggle_emote_bar(), self.on_emote(p)), BG_CARD, FG_TEXT, 9, False, padx=8, pady=4).grid(row=r, column=c, padx=3, pady=2, sticky="ew")

        opp_z = tk.Frame(self.arena_left, bg=BG_PANEL, padx=12, pady=7, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        opp_z.pack(fill="x", pady=(0, 8))
        intel_s = tk.Frame(opp_z, bg=BG_PANEL)
        intel_s.pack(side="left", expand=True, fill="both")
        self.lbl_intel = mk_lbl(intel_s, "", BG_PANEL, ACCENT_INTEL, 9, True, anchor="w")
        self.lbl_intel.pack(anchor="w", pady=(0, 4))
        self.opp_cards = tk.Frame(intel_s, bg=BG_PANEL)
        self.opp_cards.pack(anchor="w")

        omp_b = tk.Frame(opp_z, bg=BG_ELEVATED, padx=12, pady=6, highlightbackground=ACCENT_WARN, highlightthickness=1)
        omp_b.pack(side="right", padx=(12, 0))
        mk_lbl(omp_b, tr("opp_mp", self.lang), BG_ELEVATED, FG_SUB, 8, True).pack()
        self.lbl_opp_mp = mk_lbl(omp_b, f"1 / {MAX_MP}", BG_ELEVATED, ACCENT_WARN, 12, True)
        self.lbl_opp_mp.pack()

        self.center_zone = tk.Frame(self.arena_left, bg=BG_PANEL, padx=14, pady=10, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        self.center_zone.pack(fill="x", pady=(0, 8))
        a_row = tk.Frame(self.center_zone, bg=BG_PANEL)
        a_row.pack(fill="x")
        info_c = tk.Frame(a_row, bg=BG_PANEL)
        info_c.pack(side="left", expand=True, fill="both", padx=(0, 12))

        self.hp_arena = tk.Frame(info_c, bg=BG_ELEVATED, padx=14, pady=8, highlightbackground=BORDER_STRONG, highlightthickness=1)
        self.hp_arena.pack(fill="x", pady=(0, 8))
        self.opp_hp_b = self._mk_hp_block(self.hp_arena, "left")
        self.opp_hp_b["f"].pack(side="left", expand=True, fill="x")
        vs = tk.Frame(self.hp_arena, bg=BG_ELEVATED, padx=12)
        vs.pack(side="left")
        mk_lbl(vs, tr("hp_duel", self.lang), BG_ELEVATED, FG_DIM, 8, True).pack()
        mk_lbl(vs, "VS", BG_ELEVATED, ACCENT_DANGER, 13, True).pack()
        self.my_hp_b = self._mk_hp_block(self.hp_arena, "right")
        self.my_hp_b["f"].pack(side="right", expand=True, fill="x")

        self.lbl_emote_b = mk_lbl(info_c, "", BG_ELEVATED, ACCENT_WARN, 9, True, padx=10, pady=2)
        self.lbl_log = mk_lbl(info_c, tr("ready", self.lang), BG_PANEL, FG_TEXT, 11, True)
        self.lbl_log.pack(pady=(6, 2))
        self.lbl_draw = mk_lbl(info_c, "", BG_PANEL, ACCENT_MP, 9, True)
        self.lbl_draw.pack()

        slot_b = tk.Frame(a_row, bg=BG_MAIN, width=CARD_BASE_CW + 20, height=CARD_BASE_CH + 24, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        slot_b.pack(side="right")
        slot_b.pack_propagate(False)
        self.cast_canvas = tk.Canvas(slot_b, width=CARD_BASE_CW + 16, height=CARD_BASE_CH + 20, bg=BG_MAIN, highlightthickness=0)
        self.cast_canvas.pack(expand=True)
        self._draw_idle_slot()

        self.net_bar = tk.Frame(self.arena_left, bg=BG_ELEVATED, padx=12, pady=6, highlightbackground=BORDER_STRONG, highlightthickness=1)
        self.lbl_net = mk_lbl(self.net_bar, "", BG_ELEVATED, FG_TEXT, 9, True)
        self.lbl_net.pack(side="left")
        self.net_btns = tk.Frame(self.net_bar, bg=BG_ELEVATED)
        self.net_btns.pack(side="right")

        self.my_zone = tk.Frame(self.arena_left, bg=BG_MAIN, pady=2)
        self.my_zone.pack(expand=True, fill="both")
        my_top = tk.Frame(self.my_zone, bg=BG_PANEL, padx=12, pady=6, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        my_top.pack(fill="x", pady=(0, 4))
        self.lbl_hint = mk_lbl(my_top, tr("hand_hint_act", self.lang), BG_PANEL, FG_SUB, 9)
        self.lbl_hint.pack(side="left")
        self.btn_end = mk_btn(my_top, tr("end_turn", self.lang), self.on_end_turn, FG_TEXT, BG_MAIN, 9, True, padx=12, pady=4)
        self.btn_end.pack(side="right", padx=4)

        stage = tk.Frame(self.my_zone, bg=BG_MAIN)
        stage.pack(expand=True, fill="both")
        mp_p = tk.Frame(stage, bg=BG_PANEL, width=96, padx=8, pady=10, highlightbackground=ACCENT_MP, highlightthickness=1)
        mp_p.pack(side="left", fill="y", padx=(0, 8), pady=4)
        mp_p.pack_propagate(False)
        mk_lbl(mp_p, tr("mp_title", self.lang), BG_PANEL, FG_SUB, 9, True).pack()
        mk_lbl(mp_p, "MP", BG_PANEL, ACCENT_MP, 8, True).pack()
        self.lbl_my_mp = mk_lbl(mp_p, "1", BG_PANEL, ACCENT_MP, 22, True)
        self.lbl_my_mp.pack(pady=(2, 0))
        mk_lbl(mp_p, f"/ {MAX_MP}", BG_PANEL, FG_DIM, 9).pack(pady=(0, 6))
        self.mp_pips = tk.Canvas(mp_p, width=56, height=130, bg=BG_PANEL, highlightthickness=0)
        self.mp_pips.pack(expand=True, fill="y")

        self.hand_area = tk.Frame(stage, bg=BG_MAIN)
        self.hand_area.pack(side="left", expand=True, fill="both")
        self.float_card = FloatingWindowCard(self.root)
        self.hand_canvas = DraggableHandCanvas(self.hand_area, self.on_card_interact, self.float_card, self._in_arena_drop, lambda d, r: self.center_zone.configure(highlightbackground=(ACCENT_HP if r else ACCENT_WARN) if d else BORDER_SUBTLE, highlightthickness=2 if d else 1))
        self.hand_canvas.pack(expand=True, fill="both")
        self.overlay_frame = tk.Frame(self.hand_area, bg=BG_MAIN)

        if with_chat:
            cp = tk.Frame(r_box, bg=BG_PANEL, width=260, padx=12, pady=12, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
            cp.pack(side="right", fill="y", padx=(12, 0))
            cp.pack_propagate(False)
            mk_lbl(cp, tr("room_chat", self.lang), BG_PANEL, FG_SUB, 10, True).pack(anchor="w", pady=(0, 8))
            self.chat_txt = scrolledtext.ScrolledText(cp, font=("Microsoft YaHei UI", 9), bg=BG_MAIN, fg=FG_TEXT, relief="flat", state="disabled", wrap="word")
            self.chat_txt.pack(expand=True, fill="both", pady=(0, 8))
            ir = tk.Frame(cp, bg=BG_PANEL)
            ir.pack(fill="x")
            self.chat_ent = tk.Entry(ir, font=("Microsoft YaHei UI", 10), bg=BG_ELEVATED, fg=FG_TEXT, insertbackground="white", relief="flat")
            self.chat_ent.pack(side="left", expand=True, fill="x", ipady=5, padx=(0, 6))
            self.chat_ent.bind("<Return>", lambda e: self.on_send_chat())
            mk_btn(ir, tr("send", self.lang), self.on_send_chat, FG_TEXT, BG_MAIN, 9, True, padx=10, pady=4).pack(side="right")
        else:
            self.chat_txt = self.chat_ent = None

    def _mk_hp_block(self, parent, align):
        f = tk.Frame(parent, bg=BG_ELEVATED)
        tr_f = tk.Frame(f, bg=BG_ELEVATED)
        tr_f.pack(fill="x")
        ln = mk_lbl(tr_f, "", BG_ELEVATED, FG_TEXT, 10, True)
        lh = mk_lbl(tr_f, "", BG_ELEVATED, ACCENT_HP, 11, True)
        (ln.pack(side="left"), lh.pack(side="right")) if align == "left" else (lh.pack(side="left"), ln.pack(side="right"))
        hc = tk.Canvas(f, height=11, bg=BG_MAIN, highlightthickness=0)
        hc.pack(fill="x", pady=(4, 0))
        hc._r, hc._c, hc._a = 0.8, ACCENT_HP, align
        hc.bind("<Configure>", lambda e, c=hc: self._redraw_hp(c))
        return {"f": f, "n": ln, "h": lh, "c": hc}

    def _redraw_hp(self, c):
        w, h = max(60, c.winfo_width()), max(8, int(c.cget("height")))
        c.delete("all")
        fw = int(w * c._r)
        c.create_rectangle(0 if c._a == "left" else w - fw, 0, fw if c._a == "left" else w, h, fill=c._c, width=0)

    def _upd_hp(self, b, name, val):
        b["n"].configure(text=name)
        cl = max(0, val)
        col = ACCENT_DANGER if cl <= 5 else (ACCENT_WARN if cl <= 13 else ACCENT_HP)
        b["h"].configure(text=f"{cl} / {MAX_HP} HP", fg=col)
        b["c"]._r, b["c"]._c = max(0.0, min(1.0, cl / MAX_HP)), col
        self._redraw_hp(b["c"])

    def _upd_mp_pips(self, val):
        self.lbl_my_mp.configure(text=str(val))
        c = self.mp_pips
        c.delete("all")
        w, h = max(40, int(c.cget("width"))), max(100, c.winfo_height() if c.winfo_height() > 20 else int(c.cget("height")))
        ph = max(5, (h - (MAX_MP - 1) * 3) / MAX_MP)
        for i in range(MAX_MP):
            y2 = h - i * (ph + 3)
            f = i < val
            c.create_rectangle(6, y2 - ph, w - 6, y2, fill=ACCENT_MP if f else "#1E222B", outline=ACCENT_MP if f else BORDER_SUBTLE)

    def _draw_idle_slot(self):
        if hasattr(self, "cast_canvas") and self.cast_canvas.winfo_exists():
            self.cast_canvas.delete("all")
            draw_round_rect(self.cast_canvas, 8, 16, 8 + CARD_BASE_CW, 16 + CARD_BASE_CH, r=8, fill="#14161A", outline=BORDER_SUBTLE)
            self.cast_canvas.create_text((CARD_BASE_CW + 16) / 2, (CARD_BASE_CH + 28) / 2, text=tr("cast_slot_idle", self.lang), font=("Microsoft YaHei UI", 8), fill=FG_DIM)

    def _show_cast_card(self, info):
        if not info or not hasattr(self, "cast_canvas") or not self.cast_canvas.winfo_exists():
            return
        if self.cast_hide_job:
            try:
                self.root.after_cancel(self.cast_hide_job)
            except Exception:
                pass
        self.cast_canvas.delete("all")
        sk = info["skill"]
        self.cast_canvas.create_text((CARD_BASE_CW + 16) / 2, 8, text=info["by_name"], font=("Microsoft YaHei UI", 8, "bold"), fill=SKILL_DB.get(sk, {}).get("color", ACCENT_PRIMARY))
        render_card_face(self.cast_canvas, sk, info["mp_at_cast"], 8, 16, 8 + CARD_BASE_CW, 16 + CARD_BASE_CH, 0.0, True, True, tr("cast_badge", self.lang), False, False, False, info.get("my_hp_at_cast", START_HP), info.get("opp_hp_at_cast", START_HP), info.get("has_unk_at_cast", True), self.lang)
        self.cast_hide_job = self.sched(1200, self._draw_idle_slot)

    def _popup_hp(self, side, delta):
        if delta == 0 or not hasattr(self, "hp_arena") or not self.hp_arena.winfo_exists():
            return
        ax = self.hp_arena.winfo_rootx() - self.root.winfo_rootx()
        ay = self.hp_arena.winfo_rooty() - self.root.winfo_rooty()
        xp = ax + (70 if side == "opp" else max(120, self.hp_arena.winfo_width() - 110))
        lbl = mk_lbl(self.root, f"+{delta}" if delta > 0 else f"{delta}", BG_ELEVATED, ACCENT_HP if delta > 0 else ACCENT_DANGER, 15, True, padx=6, pady=1)
        lbl.place(x=xp, y=ay + 18)
        tk.Misc.lift(lbl)

        def step(f=0):
            if not lbl.winfo_exists():
                return
            if f >= 16:
                lbl.destroy()
            else:
                lbl.place(x=xp, y=ay + 18 - f * 2)
                self.root.after(28, lambda: step(f + 1))

        step()

    def _shake_win(self):
        parts = self.root.geometry().split("+")
        if len(parts) != 3:
            return
        bx, by = int(parts[1]), int(parts[2])
        offs = [(-7, 0), (7, 0), (-5, 2), (5, -2), (0, 0)]

        def step(i=0):
            if i < len(offs):
                self.root.geometry(f"+{bx + offs[i][0]}+{by + offs[i][1]}")
                self.root.after(24, lambda: step(i + 1))

        step()

    def _toggle_emote_bar(self):
        self.emote_open = not self.emote_open
        if self.emote_open:
            self.btn_emote.configure(text=tr("emote_btn", self.lang, cur=len(self.equipped_emotes), arrow="▴"), bg=BG_CARD_ACTIVE)
            sl = self.arena_left.pack_slaves()
            self.emote_bar.pack(fill="x", pady=(0, 6), before=sl[1] if len(sl) >= 2 else None)
        else:
            self.btn_emote.configure(text=tr("emote_btn", self.lang, cur=len(self.equipped_emotes), arrow="▾"), bg=BG_ELEVATED)
            self.emote_bar.pack_forget()

    def _in_arena_drop(self, rx, ry):
        if not hasattr(self, "center_zone") or not self.center_zone.winfo_exists():
            return False
        cx1 = self.center_zone.winfo_rootx() - self.root.winfo_rootx()
        cy1 = self.center_zone.winfo_rooty() - self.root.winfo_rooty()
        return (cx1 - 40 <= rx <= cx1 + self.center_zone.winfo_width() + 40) and (cy1 - 70 <= ry <= cy1 + self.center_zone.winfo_height() + 36)

    def open_history(self):
        logs = (self.latest_snap or {}).get("history_logs", [])
        win = tk.Toplevel(self.root)
        win.title(tr("history_title", self.lang))
        win.geometry("520x420")
        win.configure(bg=BG_PANEL)
        win.transient(self.root)
        txt = scrolledtext.ScrolledText(win, font=("Microsoft YaHei UI", 9), bg=BG_MAIN, fg=FG_TEXT, relief="flat", wrap="word", padx=12, pady=10)
        txt.pack(expand=True, fill="both", padx=14, pady=(14, 8))
        txt.insert("end", "\n".join(logs) if logs else tr("history_empty", self.lang))
        txt.see("end")
        txt.configure(state="disabled")
        mk_btn(win, "OK", win.destroy, FG_TEXT, BG_MAIN, 9, True, padx=16, pady=5).pack(pady=(0, 12))

    def append_chat(self, sender, text):
        if self.chat_txt:
            self.chat_txt.configure(state="normal")
            self.chat_txt.insert("end", f"[{sender}] {text}\n")
            self.chat_txt.see("end")
            self.chat_txt.configure(state="disabled")

    # ==================== 主界面状态刷新 ====================
    def render_snap(self, snap):
        self.latest_snap = snap
        ph, role, act, rn = snap["phase"], snap["viewer_role"], snap["active_player"], snap["round_num"]
        sc = snap.get("spectators_count", 0)
        sp_s = tr("spec_cnt", self.lang, cnt=sc) if sc > 0 else ""

        if rn > MAX_ROUNDS and ph == "combat":
            ot_dmg = get_overtime_damage(rn)
            self.lbl_round.configure(text=tr("round_ot_fmt", self.lang, ot=rn - MAX_ROUNDS, r=rn, dmg=ot_dmg, spec=sp_s), fg=ACCENT_DANGER)
        else:
            warn = (tr("final_round", self.lang) if rn == MAX_ROUNDS else tr("near_end", self.lang)) if (rn >= MAX_ROUNDS - 1 and ph == "combat") else ""
            self.lbl_round.configure(text=tr("round_fmt", self.lang, r=rn, max_r=MAX_ROUNDS, warn=warn, spec=sp_s), fg=ACCENT_DANGER if warn else FG_TEXT)

        if ph == "mulligan":
            self.lbl_turn.configure(text=tr("mull_phase", self.lang), fg=ACCENT_WARN)
            self.lbl_actions.configure(text="")
        else:
            self.lbl_turn.configure(text=tr("turn_fmt", self.lang, name=snap["names"][act]) if ph == "combat" else tr("wait_start" if ph == "lobby" else "game_over", self.lang), fg=FG_TEXT if ph == "combat" else FG_SUB)
            self.lbl_actions.configure(text=tr("actions_fmt", self.lang, left=snap["actions_left"], max=snap["max_actions"]) if ph == "combat" else "")

        mi = 1 if role == 1 else 0
        oi = 1 - mi
        my_sk, opp_sk = snap["skills"][mi], snap["skills"][oi]
        my_kn, opp_kn = snap["known"][mi], snap["known"][oi]
        my_hp, opp_hp = snap["hp"][mi], snap["hp"][oi]
        my_mp, opp_mp = snap["mp"][mi], snap["mp"][oi]

        d_my, d_opp = my_hp - self.prev_hp["my"], opp_hp - self.prev_hp["opp"]
        self.prev_hp = {"my": my_hp, "opp": opp_hp}
        if ph in ("combat", "ended"):
            if d_my != 0:
                self._popup_hp("my", d_my)
                if d_my <= -4:
                    self._shake_win()
            if d_opp != 0:
                self._popup_hp("opp", d_opp)
                if d_opp <= -4:
                    self._shake_win()

        self.lbl_opp_mp.configure(text=f"{opp_mp} / {MAX_MP}")
        self._render_opp_intel(opp_sk, opp_kn, opp_mp, opp_hp, my_hp, role == 2)
        self._upd_hp(self.opp_hp_b, f"{snap['names'][oi]}  ({len(opp_sk)}/{MAX_SKILLS})", opp_hp)
        self._upd_hp(self.my_hp_b, f"({len(my_sk)}/{MAX_SKILLS})  {snap['names'][mi]}", my_hp)
        self._upd_mp_pips(my_mp)

        if snap.get("last_emote_banner"):
            self.lbl_emote_b.configure(text=snap["last_emote_banner"])
            self.lbl_emote_b.pack(fill="x", pady=(0, 2), before=self.lbl_log)
        else:
            self.lbl_emote_b.pack_forget()

        self.lbl_log.configure(text=snap.get("last_action_log") or tr("ready", self.lang))
        self.lbl_draw.configure(text=snap["last_draw"] if (snap.get("last_draw") and role in (act, 2) and ph == "combat") else "")

        played = snap.get("last_played_card")
        if played and played.get("seq", 0) > self.last_play_seq:
            self.last_play_seq = played["seq"]
            SoundFX.play(played.get("sfx", "cast"), self.sound_on, self.root)
            self._show_cast_card(played)
        elif not played:
            self.last_play_seq = 0
            self._draw_idle_slot()

        self.btn_surrender.configure(state="normal" if (ph == "combat" and role in (0, 1)) else "disabled")
        self._render_net_bar(snap)

        if ph == "ended":
            self._record_stat("ai" if self.mode == "ai" else ("online" if self.mode in ("host", "join") else None), 0 if self.mode == "ai" else role, snap.get("winner_idx"))

        # 开局换牌阶段渲染
        if ph == "mulligan":
            self.overlay_frame.pack_forget()
            self.hand_canvas.pack(expand=True, fill="both")
            m_done = snap.get("mulligan_done", [False, False])
            if role in (0, 1) and not m_done[role]:
                self.mull_selected = {i for i in self.mull_selected if i < len(my_sk)}
                self.lbl_hint.configure(text=tr("hand_hint_mull", self.lang), fg=ACCENT_WARN)
                self.btn_end.configure(text=tr("mull_confirm", self.lang, cnt=len(self.mull_selected)), command=self.on_confirm_mulligan, state="normal", bg=ACCENT_WARN, fg=BG_MAIN)
                self.hand_canvas.set_hand(my_sk, my_mp, my_kn, snap["new_flags"][mi], True, {"my_hp": my_hp, "opp_hp": opp_hp, "has_unk": True}, self.lang, select_mode=True, selected_set=self.mull_selected)
            else:
                self.lbl_hint.configure(text=tr("mull_wait_opp", self.lang) if role in (0, 1) else tr("hand_hint_spec", self.lang), fg=FG_DIM)
                self.btn_end.configure(text=tr("end_turn", self.lang), command=self.on_end_turn, state="disabled", bg=FG_TEXT, fg=BG_MAIN)
                self.hand_canvas.set_hand(my_sk, my_mp, my_kn, snap["new_flags"][mi], False, {"my_hp": my_hp, "opp_hp": opp_hp, "has_unk": True}, self.lang)
            return

        # 恢复正常回合结束按钮外观
        self.btn_end.configure(text=tr("end_turn", self.lang), command=self.on_end_turn, bg=FG_TEXT, fg=BG_MAIN)

        if ph in ("lobby", "ended") or (self.mode == "local_2p" and self.pass_pending):
            self.float_card.hide_card()
            self.hand_canvas.pack_forget()
            self.overlay_frame.pack(expand=True, fill="both")
            for w in self.overlay_frame.winfo_children():
                w.destroy()
            self.btn_end.configure(state="disabled")
            if ph == "lobby":
                self.lbl_hint.configure(text=tr("lobby_prep", self.lang))
                mk_lbl(self.overlay_frame, f"{snap['names'][0]}  VS  {snap['names'][1]}\n\nIP: {get_local_ip()}  ·  Port: {getattr(self, 'active_port', DEFAULT_PORT)}", BG_MAIN, FG_TEXT, 12, True).pack(expand=True)
            elif ph == "ended":
                self.lbl_hint.configure(text=tr("game_over", self.lang))
                mk_lbl(self.overlay_frame, snap.get("winner_text") or tr("game_over", self.lang), BG_MAIN, FG_TEXT, 16, True).pack(pady=(24, 8))
                mk_lbl(self.overlay_frame, f"{snap['names'][0]} ({max(0, snap['hp'][0])} HP / {snap['mp'][0]} MP)  ·  {snap['names'][1]} ({max(0, snap['hp'][1])} HP / {snap['mp'][1]} MP)", BG_MAIN, FG_SUB, 10).pack(pady=(0, 20))
                br = tk.Frame(self.overlay_frame, bg=BG_MAIN)
                br.pack()
                if self.mode in ("ai", "local_2p", "host"):
                    mk_btn(br, tr("play_again", self.lang), self.on_restart, FG_TEXT, BG_MAIN, 10, True, padx=20, pady=8).pack(side="left", padx=8)
                mk_btn(br, tr("back_menu", self.lang), self.show_menu, BG_ELEVATED, FG_TEXT, 10, True, padx=20, pady=8).pack(side="left", padx=8)
            else:
                self.lbl_hint.configure(text=tr("switch_view", self.lang))
                mk_btn(self.overlay_frame, tr("pass_btn", self.lang, name=snap["names"][act]), lambda: (setattr(self, "pass_pending", False), self.render_snap(self.game.to_snapshot(self.game.active_player))), BG_ELEVATED, FG_TEXT, 12, True, padx=28, pady=20).pack(expand=True)
            return

        self.overlay_frame.pack_forget()
        self.hand_canvas.pack(expand=True, fill="both")
        can_act = (role in (0, 1)) and (ph == "combat") and (act == role)
        self.btn_end.configure(state="normal" if can_act else "disabled")
        self.lbl_hint.configure(text=tr("hand_hint_act" if can_act else ("hand_hint_spec" if role == 2 else "hand_hint_wait"), self.lang), fg=FG_TEXT if can_act else FG_DIM)
        self.hand_canvas.set_hand(my_sk, my_mp, my_kn, snap["new_flags"][mi], can_act, {"my_hp": my_hp, "opp_hp": opp_hp, "has_unk": any(not k for k in opp_kn)}, self.lang)

    def _record_stat(self, mk, role, w_idx):
        if self.recorded or not mk or role not in (0, 1):
            return
        self.recorded = True
        st = self.profile["stats"][mk]
        if w_idx is None:
            st["draw"] += 1
            SoundFX.play("turn", self.sound_on, self.root)
        elif w_idx == role:
            st["win"] += 1
            SoundFX.play("win", self.sound_on, self.root)
        else:
            st["loss"] += 1
            SoundFX.play("loss", self.sound_on, self.root)
        save_profile(self.profile)

    def _render_opp_intel(self, opp_sk, opp_kn, opp_mp, opp_hp, my_hp, is_spec):
        for w in self.opp_cards.winfo_children():
            w.destroy()
        rev = [sk for i, sk in enumerate(opp_sk) if sk != "???" and (is_spec or (i < len(opp_kn) and opp_kn[i]))]
        hid = len(opp_sk) - len(rev)
        self.lbl_intel.configure(text=tr("intel_spec", self.lang, cnt=len(opp_sk)) if is_spec else tr("intel_normal", self.lang, rev=len(rev), hid=hid), fg=FG_SUB if is_spec else (ACCENT_INTEL if rev else FG_DIM))
        if not opp_sk:
            mk_lbl(self.opp_cards, tr("opp_no_cards", self.lang), BG_PANEL, FG_DIM, 9).pack()
            return
        for sk in rev:
            pill = tk.Frame(self.opp_cards, bg=BG_ELEVATED, highlightbackground=ACCENT_INTEL, highlightthickness=1, padx=8, pady=4)
            pill.pack(side="left", padx=3)
            mk_lbl(pill, sk_name(sk, self.lang), BG_ELEVATED, FG_TEXT, 9, True).pack(anchor="w")
            mk_lbl(pill, get_live_preview(sk, opp_mp, opp_hp, my_hp, True, self.lang), BG_ELEVATED, SKILL_DB.get(sk, {}).get("color", ACCENT_INTEL), 8).pack(anchor="w")
        for _ in range(hid):
            b = tk.Frame(self.opp_cards, bg="#1B1E24", highlightbackground=BORDER_SUBTLE, highlightthickness=1, width=30, height=42)
            b.pack(side="left", padx=2)
            b.pack_propagate(False)
            mk_lbl(b, "?", "#1B1E24", FG_DIM, 9, True).pack(expand=True)

    def _render_net_bar(self, snap):
        for w in self.net_btns.winfo_children():
            w.destroy()
        if self.mode not in ("host", "join"):
            self.net_bar.pack_forget()
            return
        role, ph, pend, en = snap["viewer_role"], snap["phase"], snap.get("pending_swap"), (self.lang == "en")
        msgs = []
        if pend:
            msgs.append(f"{pend} wants to play" if en else f"{pend} 申请上场")
            if role in (0, 1):
                mk_btn(self.net_btns, "Approve" if en else "同意", self.on_approve_swap, FG_TEXT, BG_MAIN, 9, True, padx=8, pady=2).pack(side="left", padx=4)
                if self.mode == "host":
                    mk_btn(self.net_btns, "Decline" if en else "拒绝", self.on_reject_swap, BG_PANEL, ACCENT_DANGER, 9, False, padx=8, pady=2).pack(side="left", padx=4)
        if role == 2:
            msgs.append("Spectating" if en else "观战席")
            mk_btn(self.net_btns, "Join Seat" if en else "申请上场", self.on_request_swap, FG_TEXT, BG_MAIN, 9, True, padx=8, pady=2).pack(side="left", padx=4)
        elif self.mode == "host" and ph not in ("combat", "mulligan"):
            mk_btn(self.net_btns, "Spectate" if en else "退居观战", self.on_host_spec, BG_PANEL, FG_SUB, 9, False, padx=8, pady=2).pack(side="left", padx=4)
        if self.mode == "host" and ph == "lobby":
            rdy = snap["names"][0] != "(空位)" and snap["names"][1] != "(等待加入)"
            msgs.append(("Waiting..." if not rdy else "Ready") if en else ("等待入座..." if not rdy else "已就绪"))
            mk_btn(self.net_btns, "Start" if en else "开始对决", self.on_restart, FG_TEXT if rdy else BG_PANEL, BG_MAIN if rdy else FG_DIM, 9, True, state="normal" if rdy else "disabled", padx=12, pady=2).pack(side="left", padx=4)
        if msgs or self.net_btns.winfo_children():
            self.lbl_net.configure(text=" · ".join(msgs))
            self.net_bar.pack(fill="x", pady=(0, 6), before=self.my_zone)
        else:
            self.net_bar.pack_forget()

    # ==================== 交互动作 ====================
    def on_card_interact(self, idx):
        """开局换牌阶段勾选/取消勾选；正式战斗阶段出牌"""
        if self.latest_snap and self.latest_snap.get("phase") == "mulligan":
            if idx in self.mull_selected:
                self.mull_selected.remove(idx)
            else:
                self.mull_selected.add(idx)
            SoundFX.play("turn", self.sound_on, self.root)
            self.render_snap(self.latest_snap)
            return

        if self.mode in ("ai", "local_2p"):
            self.game.apply_skill(idx)
            self._sync_local()
        elif self.mode == "host" and self._host_role() in (0, 1) and self.game.phase == "combat" and self.game.active_player == self._host_role():
            self.game.apply_skill(idx)
            self._host_broadcast()
        elif self.mode == "join" and self.client_peer:
            self.client_peer.send({"type": "action", "value": str(idx + 1)})

    def on_confirm_mulligan(self):
        if not self.latest_snap or self.latest_snap.get("phase") != "mulligan":
            return
        sel = sorted(self.mull_selected)
        self.mull_selected.clear()
        SoundFX.play("buff", self.sound_on, self.root)
        if self.mode == "ai":
            self.game.submit_mulligan(0, sel)
            self.game.submit_mulligan(1, ai_choose_mulligan(self.game.players[1]["skills"]))
            self._sync_local()
        elif self.mode == "local_2p":
            p = self.local_mull_step
            self.game.submit_mulligan(p, sel)
            if p == 0:
                self.local_mull_step = 1
                self.pass_pending = True
                self.render_snap(self.game.to_snapshot(1))
            else:
                self.local_last_turn = self.game.turns_played
                self.pass_pending = (self.game.active_player != 1)
                self.render_snap(self.game.to_snapshot(self.game.active_player))
        elif self.mode == "host" and self._host_role() in (0, 1):
            self.game.submit_mulligan(self._host_role(), sel)
            self._host_broadcast()
        elif self.mode == "join" and self.client_peer:
            self.client_peer.send({"type": "mulligan", "indices": sel})

    def on_end_turn(self):
        SoundFX.play("turn", self.sound_on, self.root)
        if self.mode in ("ai", "local_2p"):
            self.game.end_turn()
            self._sync_local()
        elif self.mode == "host" and self._host_role() in (0, 1) and self.game.phase == "combat" and self.game.active_player == self._host_role():
            self.game.end_turn()
            self._host_broadcast()
        elif self.mode == "join" and self.client_peer:
            self.client_peer.send({"type": "action", "value": "0"})

    def on_surrender(self):
        title, body = tr("surrender_q", self.lang)
        if not messagebox.askyesno(title, body):
            return
        if self.mode == "ai":
            self.game.surrender(0)
            self._sync_local()
        elif self.mode == "local_2p":
            self.game.surrender(self.game.active_player)
            self._sync_local()
        elif self.mode == "host" and self._host_role() in (0, 1) and self.game.phase == "combat":
            self.game.surrender(self._host_role())
            self._host_broadcast()
        elif self.mode == "join" and self.client_peer:
            self.client_peer.send({"type": "surrender"})

    def on_emote(self, pk):
        dp = emote_text(pk, self.lang)
        if self.mode == "ai":
            self.game.last_emote_banner = f"{self.game.names[0]}: “{dp}”"
            if random.random() < 0.65:
                self.game.last_emote_banner += f"  |  {self.game.names[1]}: “{emote_text(random.choice(ALL_EMOTES_ZH), self.lang)}”"
            self.render_snap(self.game.to_snapshot(0))
        elif self.mode == "local_2p":
            p = self.local_mull_step if self.game.phase == "mulligan" else self.game.active_player
            self.game.last_emote_banner = f"{self.game.names[p]}: “{dp}”"
            self.render_snap(self.game.to_snapshot(p))
        elif self.mode == "host":
            hn = self.get_nick(tr("host_def", self.lang))
            self.game.last_emote_banner = f"{hn}: “{dp}”"
            self._host_chat(hn, dp)
            self._host_broadcast()
        elif self.mode == "join" and self.client_peer:
            self.client_peer.send({"type": "emote", "phrase": pk})

    def on_restart(self):
        self.recorded = False
        self.mull_selected = set()
        self.prev_hp = {"my": START_HP, "opp": START_HP}
        if self.mode == "ai":
            bot = random.choice(BOT_PERSONAS)[1 if self.lang == "en" else 0]
            self.game.names[1] = bot
            self.game.lang = self.lang
            self.game.reset()
            self.last_play_seq = 0
            if random.random() < 0.45:
                self.game.last_emote_banner = f"{bot}: “{emote_text(random.choice(EMOTE_CATS[0][2])[0], self.lang)}”"
            self._sync_local()
        elif self.mode == "local_2p":
            self.game.lang = self.lang
            self.game.reset()
            self.local_last_turn = -1
            self.local_mull_step = 0
            self.last_play_seq = 0
            self._sync_local()
        elif self.mode == "host":
            if self.swap_queue:
                nc = self._promote_swap()
                if nc:
                    self.seats[1 if self.seats[1] is None else (0 if self.seats[0] is None else 1)] = nc
            if self.seats[0] is not None and self.seats[1] is not None:
                self.game.lang = self.lang
                self.game.reset()
                self.last_play_seq = 0
                self._host_broadcast()

    # ==================== 训练模式（拟人对手） ====================
    def start_ai_mode(self):
        self.cleanup_net()
        self.mode = "ai"
        bot = random.choice(BOT_PERSONAS)[1 if self.lang == "en" else 0]
        self.game = GameState(self.get_nick(tr("player_def", self.lang)), bot, self.lang)
        if random.random() < 0.45:
            greet = random.choice(EMOTE_CATS[0][2])[0]
            self.game.last_emote_banner = f"{bot}: “{emote_text(greet, self.lang)}”"
        self.build_arena(False)
        self._sync_local()

    def _sync_local(self):
        if self.mode == "ai":
            self.render_snap(self.game.to_snapshot(0))
            if self.game.phase == "combat" and self.game.active_player == 1:
                self.sched(1250, self._ai_step)
        elif self.mode == "local_2p":
            if self.game.phase == "mulligan":
                self.render_snap(self.game.to_snapshot(self.local_mull_step))
                return
            if self.game.phase == "combat" and self.game.turns_played != self.local_last_turn:
                self.local_last_turn = self.game.turns_played
                self.pass_pending = True
            self.render_snap(self.game.to_snapshot(self.game.active_player))

    def _ai_step(self):
        if self.mode != "ai" or self.game.phase != "combat" or self.game.active_player != 1:
            return
        ai_p, hu_p = self.game.players[1], self.game.players[0]
        unk = sum(1 for k in hu_p["known"] if not k)
        known_h = [sk for i, sk in enumerate(hu_p["skills"]) if i < len(hu_p["known"]) and hu_p["known"][i]]
        idx = ai_choose_next_skill(ai_p["skills"], ai_p["hp"], ai_p["mp"], hu_p["hp"], hu_p["mp"], self.game.actions_left, self.game.round_num, self.game.max_actions, unk, self.ai_diff, known_h)
        if idx is None:
            self.game.end_turn()
        else:
            sk = ai_p["skills"][idx]
            self.game.apply_skill(idx)
            if random.random() < 0.25:
                pool = EMOTE_CATS[4][2] if sk in ("💥 重击", "⚡ 冲击") else (EMOTE_CATS[7][2] if ai_p["hp"] <= 6 else EMOTE_CATS[5][2])
                self.game.last_emote_banner = f"{self.game.names[1]}: “{emote_text(random.choice(pool)[0], self.lang)}”"
        self._sync_local()

    def start_local_2p(self):
        self.cleanup_net()
        self.mode = "local_2p"
        self.game = GameState(tr("p1_def", self.lang), tr("p2_def", self.lang), self.lang)
        self.local_last_turn = -1
        self.local_mull_step = 0
        self.build_arena(False)
        self._sync_local()

    # ==================== 联机对战（房主 / 客户端） ====================
    def start_host(self):
        hn = self.get_nick(tr("host_def", self.lang))
        port = simpledialog.askinteger(tr("dlg_host", self.lang), tr("dlg_port", self.lang), initialvalue=DEFAULT_PORT, minvalue=1, maxvalue=65535, parent=self.root)
        if not port:
            return
        self.cleanup_net()
        self.stop_event.clear()
        self.event_q = queue.Queue()
        self.active_port, self.host_name = port, hn
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("0.0.0.0", port))
            srv.listen(MAX_ROOM_CLIENTS)
            self.srv_sock = srv
        except OSError as e:
            logger.error(f"Host bind failed: {e}")
            messagebox.showerror(tr("dlg_err", self.lang), str(e))
            return

        self.mode, self.seats, self.next_cid, self.swap_queue = "host", [0, None], 1, []
        self.game = GameState(hn, "(等待加入)", self.lang)
        self.game.phase = "lobby"
        self.build_arena(True)
        self.append_chat("System" if self.lang == "en" else "系统", f"IP: {get_local_ip()} Port: {port}")

        def accept_loop():
            while not self.stop_event.is_set() and self.srv_sock:
                try:
                    c, a = self.srv_sock.accept()
                    if len(self.sessions) >= MAX_ROOM_CLIENTS:
                        c.sendall((json.dumps({"type": "close", "reason": tr("dlg_full", self.lang)}) + "\n").encode("utf-8"))
                        c.close()
                        continue
                    cid = self.next_cid
                    self.next_cid += 1
                    self.event_q.put(("conn", cid, (c, a)))
                except Exception:
                    break

        def ping_loop():
            while not self.stop_event.is_set():
                time.sleep(5)
                now = time.time()
                for s in list(self.sessions.values()):
                    if now - s.last_pong > 18:
                        s.close()
                    else:
                        s.send({"type": "ping"})

        threading.Thread(target=accept_loop, daemon=True).start()
        threading.Thread(target=ping_loop, daemon=True).start()
        self._host_broadcast()
        self._poll_host()

    def _host_role(self, cid=0):
        return 0 if self.seats[0] == cid else (1 if self.seats[1] == cid else 2)

    def _host_chat(self, sender, text):
        self.append_chat(sender, text)
        for s in list(self.sessions.values()):
            s.send({"type": "chat", "sender": sender, "text": text})

    def _promote_swap(self):
        while self.swap_queue:
            c = self.swap_queue.pop(0)
            if c in self.sessions and self._host_role(c) == 2:
                return c
        return None

    def _host_broadcast(self):
        hn = getattr(self, "host_name", tr("host_def", self.lang))
        self.game.names[0] = hn if self.seats[0] == 0 else (self.sessions[self.seats[0]].name if self.seats[0] in self.sessions else "(空位)")
        self.game.names[1] = hn if self.seats[1] == 0 else (self.sessions[self.seats[1]].name if self.seats[1] in self.sessions else "(等待加入)")
        specs = [s for s in self.sessions.values() if self._host_role(s.cid) == 2 and s.alive]
        while self.swap_queue and (self.swap_queue[0] not in self.sessions or self._host_role(self.swap_queue[0]) != 2):
            self.swap_queue.pop(0)
        req = self.sessions[self.swap_queue[0]].name if self.swap_queue else None
        self.render_snap(self.game.to_snapshot(self._host_role(0), len(specs), req))
        for s in list(self.sessions.values()):
            s.send({"type": "state", "snapshot": self.game.to_snapshot(self._host_role(s.cid), len(specs), req)})

    def _poll_host(self):
        if self.mode != "host":
            return
        dirty = False
        sl = "System" if self.lang == "en" else "系统"
        while True:
            try:
                et, cid, pl = self.event_q.get_nowait()
            except queue.Empty:
                break
            dirty = True
            if et == "conn":
                c, a = pl
                nm = f"Player#{cid} ({a[0].split('.')[-1]})"
                peer = JsonSocketPeer(c, lambda m, i=cid: self.event_q.put(("net", i, m)), lambda i=cid: self.event_q.put(("disc", i, None)))
                peer.cid, peer.name = cid, nm
                self.sessions[cid] = peer
                if self.seats[1] is None and self.game.phase in ("lobby", "ended"):
                    self.seats[1] = cid
                elif self.seats[0] is None and self.game.phase in ("lobby", "ended"):
                    self.seats[0] = cid
                self._host_chat(sl, f"{nm} joined")
            elif et == "disc":
                s = self.sessions.pop(cid, None)
                if s:
                    if cid in self.swap_queue:
                        self.swap_queue.remove(cid)
                    r = self._host_role(cid)
                    if r in (0, 1):
                        self.seats[r] = None
                    self._host_chat(sl, f"{s.name} left")
                    if r in (0, 1) and self.game.phase in ("combat", "mulligan"):
                        self.game.surrender(r)
            elif et == "net" and cid in self.sessions:
                s, r, mt = self.sessions[cid], self._host_role(cid), pl.get("type")
                if mt == "hello" and pl.get("nickname"):
                    s.name = f"{str(pl['nickname']).strip()[:16]} (#{cid})"
                elif mt == "chat" and pl.get("text"):
                    self._host_chat(s.name, str(pl["text"]).strip()[:200])
                elif mt == "emote" and (pl.get("phrase") in EMOTE_ZH_TO_EN or pl.get("phrase") in EMOTE_EN_TO_ZH):
                    dp = emote_text(pl["phrase"], self.lang)
                    self.game.last_emote_banner = f"{s.name}: “{dp}”"
                    self._host_chat(s.name, dp)
                elif mt == "mulligan" and r in (0, 1) and self.game.phase == "mulligan":
                    idxs = pl.get("indices", [])
                    if isinstance(idxs, list):
                        self.game.submit_mulligan(r, [x for x in idxs if isinstance(x, int)])
                elif mt == "request_swap" and r == 2:
                    if self.game.phase not in ("combat", "mulligan") and (self.seats[0] is None or self.seats[1] is None):
                        self.seats[1 if self.seats[1] is None else 0] = cid
                    elif cid not in self.swap_queue:
                        self.swap_queue.append(cid)
                elif mt == "approve_swap" and r in (0, 1):
                    nxt = self._promote_swap()
                    if nxt and self.game.phase not in ("combat", "mulligan"):
                        self.seats[r] = nxt
                elif mt == "surrender" and r in (0, 1) and self.game.phase in ("combat", "mulligan"):
                    self.game.surrender(r)
                elif mt == "action" and r in (0, 1) and self.game.phase == "combat" and self.game.active_player == r:
                    v = str(pl.get("value", ""))
                    if v == "0":
                        self.game.end_turn()
                    elif v.isdigit() and 1 <= int(v) <= len(self.game.players[r]["skills"]):
                        self.game.apply_skill(int(v) - 1)
        if dirty:
            self._host_broadcast()
        self.sched(100, self._poll_host)

    def on_approve_swap(self):
        if self.mode == "host":
            nxt = self._promote_swap()
            if nxt and self.game.phase not in ("combat", "mulligan"):
                self.seats[1 if self.seats[1] is None else (0 if self.seats[0] is None else 1)] = nxt
                self._host_broadcast()
        elif self.mode == "join" and self.client_peer:
            self.client_peer.send({"type": "approve_swap"})

    def on_reject_swap(self):
        if self.mode == "host" and self.swap_queue:
            self.swap_queue.pop(0)
            self._host_broadcast()

    def on_request_swap(self):
        if self.mode == "host" and self._host_role(0) == 2:
            if self.seats[0] is None:
                self.seats[0] = 0
            elif self.seats[1] is None:
                self.seats[1] = 0
            self._host_broadcast()
        elif self.mode == "join" and self.client_peer:
            self.client_peer.send({"type": "request_swap"})

    def on_host_spec(self):
        if self.mode == "host" and self._host_role(0) in (0, 1):
            r = self._host_role(0)
            self.seats[r] = self._promote_swap()
            self._host_broadcast()

    def start_join(self):
        nick = self.get_nick("")
        ip = simpledialog.askstring(tr("dlg_join", self.lang), tr("dlg_ip", self.lang), initialvalue=self.profile.get("last_ip", ""), parent=self.root)
        if not ip or not ip.strip():
            return
        ip = ip.strip()
        port = simpledialog.askinteger(tr("dlg_join", self.lang), tr("dlg_port", self.lang), initialvalue=DEFAULT_PORT, minvalue=1, maxvalue=65535, parent=self.root)
        if not port:
            return
        self.cleanup_net()
        self.stop_event.clear()
        self.event_q = queue.Queue()
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(5.0)
            sock.connect((ip, port))
            sock.settimeout(None)
        except OSError as e:
            logger.error(f"Join failed {ip}:{port} -> {e}")
            messagebox.showerror(tr("dlg_err", self.lang), f"{ip}:{port}\n{e}")
            return

        self.profile["last_ip"] = ip
        save_profile(self.profile)
        self.mode = "join"
        self.build_arena(True)
        self.append_chat("System" if self.lang == "en" else "系统", f"Connected {ip}:{port}")
        self.client_peer = JsonSocketPeer(sock, lambda m: self.event_q.put(("net", m)), lambda: self.event_q.put(("closed", tr("dlg_disc", self.lang))))
        if nick:
            self.client_peer.send({"type": "hello", "nickname": nick})
        self._poll_client()

    def _poll_client(self):
        if self.mode != "join":
            return
        while True:
            try:
                et, pl = self.event_q.get_nowait()
            except queue.Empty:
                break
            if et == "closed":
                messagebox.showinfo(tr("dlg_disc", self.lang), pl)
                self.show_menu()
                return
            if pl.get("type") == "ping" and self.client_peer:
                self.client_peer.send({"type": "pong"})
            elif pl.get("type") == "close":
                messagebox.showinfo(tr("dlg_disc", self.lang), pl.get("reason", ""))
                self.show_menu()
                return
            elif pl.get("type") == "state":
                sn = pl["snapshot"]
                if sn.get("phase") == "mulligan" and getattr(self, "_last_c_ph", None) != "mulligan":
                    self.recorded = False
                    self.mull_selected = set()
                    self.prev_hp = {"my": START_HP, "opp": START_HP}
                self._last_c_ph = sn.get("phase")
                self.render_snap(sn)
            elif pl.get("type") == "chat":
                self.append_chat(pl.get("sender", ""), pl.get("text", ""))
        self.sched(100, self._poll_client)

    def on_send_chat(self):
        if not self.chat_ent:
            return
        txt = self.chat_ent.get().strip()[:200]
        if not txt:
            return
        self.chat_ent.delete(0, "end")
        if self.mode == "host":
            self._host_chat(self.get_nick(tr("host_def", self.lang)), txt)
        elif self.mode == "join" and self.client_peer:
            self.client_peer.send({"type": "chat", "text": txt})

    # ==================== 独立聊天室 ====================
    def show_chat_menu(self):
        self.cleanup_net()
        self.clear_root()
        box = tk.Frame(self.root, bg=BG_MAIN)
        box.pack(expand=True)
        mk_lbl(box, tr("mode_chat", self.lang), BG_MAIN, FG_TEXT, 18, True).pack(pady=(0, 6))
        mk_lbl(box, f"IP: {get_local_ip()}", BG_MAIN, FG_DIM, 10).pack(pady=(0, 20))
        mk_btn(box, tr("mode_host", self.lang), lambda: self._run_chat(True), BG_ELEVATED, FG_TEXT, 10, True, width=22, pady=10).pack(pady=5)
        mk_btn(box, tr("mode_join", self.lang), lambda: self._run_chat(False), BG_ELEVATED, FG_TEXT, 10, True, width=22, pady=10).pack(pady=5)
        mk_btn(box, tr("back_menu", self.lang), self.show_menu, BG_PANEL, FG_SUB, 10, False, width=22, pady=8).pack(pady=(14, 0))

    def _run_chat(self, is_host):
        ip = get_local_ip()
        if not is_host:
            ip = simpledialog.askstring(tr("dlg_chat", self.lang), tr("dlg_ip", self.lang), initialvalue=self.profile.get("last_ip", ""), parent=self.root)
            if not ip or not ip.strip():
                return
            ip = ip.strip()
        port = simpledialog.askinteger(tr("dlg_chat", self.lang), tr("dlg_port", self.lang), initialvalue=DEFAULT_CHAT_PORT, minvalue=1, maxvalue=65535, parent=self.root)
        if not port:
            return
        self.stop_event.clear()
        self.event_q = queue.Queue()
        self.clear_root()

        wrap = tk.Frame(self.root, bg=BG_MAIN, padx=24, pady=20)
        wrap.pack(expand=True, fill="both")
        top = tk.Frame(wrap, bg=BG_MAIN)
        top.pack(fill="x", pady=(0, 10))
        mk_lbl(top, f"{tr('mode_chat', self.lang)} ({ip}:{port})", BG_MAIN, FG_TEXT, 12, True).pack(side="left")
        mk_btn(top, tr("back_menu", self.lang), self.show_menu, BG_ELEVATED, ACCENT_DANGER, 9, False, padx=12, pady=4).pack(side="right")
        self.chat_txt = scrolledtext.ScrolledText(wrap, font=("Microsoft YaHei UI", 10), bg=BG_PANEL, fg=FG_TEXT, relief="flat", state="disabled", wrap="word")
        self.chat_txt.pack(expand=True, fill="both", pady=(0, 10))
        row = tk.Frame(wrap, bg=BG_MAIN)
        row.pack(fill="x")
        self.chat_ent = tk.Entry(row, font=("Microsoft YaHei UI", 11), bg=BG_ELEVATED, fg=FG_TEXT, insertbackground="white", relief="flat")
        self.chat_ent.pack(side="left", expand=True, fill="x", ipady=6, padx=(0, 8))
        me = self.get_nick(tr("host_def" if is_host else "guest_def", self.lang))

        def send_c():
            t = self.chat_ent.get().strip()
            if t and self.client_peer:
                self.chat_ent.delete(0, "end")
                self.client_peer.send({"from": me, "text": t})
                self.append_chat(me, t)

        self.chat_ent.bind("<Return>", lambda e: send_c())
        mk_btn(row, tr("send", self.lang), send_c, FG_TEXT, BG_MAIN, 10, True, padx=16, pady=6).pack(side="right")

        def worker():
            try:
                if is_host:
                    self.event_q.put(("sys", f"Waiting ({get_local_ip()}:{port})..."))
                    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    srv.bind(("0.0.0.0", port))
                    srv.listen(1)
                    self.srv_sock = srv
                    c, a = srv.accept()
                    self.event_q.put(("sys", f"Connected: {a[0]}"))
                else:
                    c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    c.settimeout(5.0)
                    c.connect((ip, port))
                    c.settimeout(None)
                    self.event_q.put(("sys", "Connected"))
                self.client_peer = JsonSocketPeer(c, lambda m: self.event_q.put(("msg", (m.get("from", "Peer"), m.get("text", "")))), lambda: self.event_q.put(("sys", "Closed")))
            except Exception as e:
                self.event_q.put(("sys", f"Error: {e}"))

        threading.Thread(target=worker, daemon=True).start()

        def poll():
            if self.stop_event.is_set():
                return
            while True:
                try:
                    k, d = self.event_q.get_nowait()
                except queue.Empty:
                    break
                self.append_chat("System" if self.lang == "en" else "系统", d) if k == "sys" else self.append_chat(d[0], d[1])
            self.sched(100, poll)

        poll()


if __name__ == "__main__":
    root = tk.Tk()
    app = DuelApp(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (app.cleanup_net(), root.destroy()))
    root.mainloop()