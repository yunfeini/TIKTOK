import os
import sys
import random
import uuid
from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import List, Optional, Dict, Any

# Ensure package import works when running from backend folder
here = os.path.abspath(os.path.dirname(__file__))
project_root = os.path.abspath(os.path.join(here, '..'))
candidates = [
    project_root,
    os.path.join(project_root, 'TIKTOK'),
    os.path.join(project_root, 'TIKTOK', 'TIKTOK'),
]
found = False
for p in candidates:
    # if the dark_cooking package exists directly under this candidate
    if os.path.isdir(os.path.join(p, 'dark_cooking')):
        if p not in sys.path:
            sys.path.insert(0, p)
        found = True
        break
    # if dark_cooking is under a backend subfolder (backend/dark_cooking)
    if os.path.isdir(os.path.join(p, 'backend', 'dark_cooking')):
        if p not in sys.path:
            sys.path.insert(0, p)
        found = True
        break
if not found:
    if project_root not in sys.path:
        sys.path.insert(0, project_root)

# import from the discovered layout; prefer backend.dark_cooking if available
try:
    from backend.dark_cooking.models import Ingredient as IngredientModel, Step as StepModel
    from backend.dark_cooking.engine import make_dish
    from backend.dark_cooking.scorer import score_dish
except Exception:
    from dark_cooking.models import Ingredient as IngredientModel, Step as StepModel
    from dark_cooking.engine import make_dish
    from dark_cooking.scorer import score_dish

# llm_stub import (support both backend.dark_cooking and dark_cooking layouts)
try:
    from backend.dark_cooking import llm_stub
    from backend.dark_cooking import llm_client
except Exception:
    from dark_cooking import llm_stub
    from dark_cooking import llm_client

import json

# load web_game manifest for mapping ingredient -> asset
MANIFEST_PATH = os.path.normpath(os.path.join(project_root, 'web_game', 'assets', 'manifest.json'))
_manifest_cache = None
def _load_manifest():
    global _manifest_cache
    if _manifest_cache is None:
        try:
            with open(MANIFEST_PATH, 'r', encoding='utf-8') as f:
                _manifest_cache = json.load(f)
        except Exception:
            _manifest_cache = []
    return _manifest_cache


TIME_SLOTS = [
    {"key": "morning", "label": "上午", "missed_feed": -10, "forage_mood": -5},
    {"key": "noon", "label": "中午", "missed_feed": -10, "forage_mood": -5},
    {"key": "night", "label": "晚上", "missed_feed": -20, "forage_mood": -10},
]

REGIONS = {
    "wetland": {
        "name": "湿地水源区",
        "desc": "低毒与易净化食材更多，适合在危险不明时采集。",
        "bias": {"色泽": "中", "香气": "中", "风味": "中", "营养": "中", "毒性": "低"},
        "ranges": {"color": (35, 70), "aroma": (25, 65), "flavor": (30, 65), "nutrition": (25, 65), "toxicity": (-25, 25)},
    },
    "wasteland": {
        "name": "矿化荒原",
        "desc": "高营养与高毒性并存，适合赌一次关键主餐。",
        "bias": {"色泽": "中", "香气": "低", "风味": "中", "营养": "高", "毒性": "高"},
        "ranges": {"color": (25, 65), "aroma": (15, 55), "flavor": (25, 70), "nutrition": (60, 95), "toxicity": (35, 90)},
    },
    "forest": {
        "name": "孢子森林",
        "desc": "香气和风味波动极大，可能做出惊喜料理。",
        "bias": {"色泽": "中", "香气": "波动", "风味": "波动", "营养": "中", "毒性": "中"},
        "ranges": {"color": (30, 75), "aroma": (5, 95), "flavor": (5, 95), "nutrition": (25, 75), "toxicity": (-10, 65)},
    },
    "crystal": {
        "name": "晶体丘陵",
        "desc": "色泽通常很漂亮，但营养与毒性并不稳定。",
        "bias": {"色泽": "高", "香气": "中", "风味": "中", "营养": "不稳", "毒性": "不稳"},
        "ranges": {"color": (70, 100), "aroma": (25, 70), "flavor": (20, 75), "nutrition": (5, 95), "toxicity": (-35, 85)},
    },
}

TOOLS = [
    {"id": "sink", "name": "水池", "action": "洗"},
    {"id": "knife", "name": "刀", "action": "切"},
    {"id": "peeler", "name": "削皮器", "action": "洗"},
    {"id": "oven", "name": "烤箱", "action": "炒"},
    {"id": "pan", "name": "平底锅", "action": "炒"},
    {"id": "blender", "name": "搅拌机", "action": "捣碎"},
    {"id": "fridge", "name": "冰箱", "action": "冷藏"},
    {"id": "steamer", "name": "蒸锅", "action": "蒸"},
    {"id": "fermenter", "name": "发酵箱", "action": "发酵"},
    {"id": "plating", "name": "摆盘", "action": "摆盘"},
]

_game_state = None
_meta_state = {
    "run": 1,
    "samples": 0,
    "owned_items": {},
    "unlocked_shop": False,
    "history": [],
}

SHOP_ITEMS = [
    {
        "id": "detox_serum",
        "name": "净毒凝胶",
        "cost": 2,
        "unlock_run": 2,
        "desc": "一次性道具：显著降低选中食材毒性。",
        "effect": {"toxicity": -35},
    },
    {
        "id": "nutrient_spore",
        "name": "营养孢子粉",
        "cost": 3,
        "unlock_run": 3,
        "desc": "一次性道具：提升选中食材营养与风味。",
        "effect": {"nutrition": 25, "flavor": 10},
    },
    {
        "id": "mood_sugar",
        "name": "安抚糖晶",
        "cost": 3,
        "unlock_run": 3,
        "desc": "一次性道具：改善香气与色泽，投喂时更容易涨心情。",
        "effect": {"aroma": 18, "color": 18},
    },
    {
        "id": "stabilizer",
        "name": "代谢稳定针",
        "cost": 5,
        "unlock_run": 4,
        "desc": "一次性道具：全面改善食材，适合救急。",
        "effect": {"toxicity": -25, "nutrition": 20, "flavor": 12, "aroma": 12, "color": 12},
    },
]

STATIC_REGION_POOLS = {
    "wetland": [
        {"name": "盐雾藻囊", "desc": "半透明水囊，挤压时冒出咸味气泡。", "taste": {"咸": 0.62, "鲜": 0.42}, "texture": {"滑": 0.72, "软": 0.38}, "color": 48, "aroma": 42, "flavor": 46, "nutrition": 44, "toxicity": -8},
        {"name": "浅水玻璃根", "desc": "像玻璃管一样脆，根须里有清亮胶质。", "taste": {"甜": 0.3, "鲜": 0.36}, "texture": {"脆": 0.68, "滑": 0.42}, "color": 62, "aroma": 34, "flavor": 40, "nutrition": 52, "toxicity": 4},
        {"name": "软壳泉菌", "desc": "外壳轻软，内里会渗出温热泉水味。", "taste": {"鲜": 0.58, "苦": 0.18}, "texture": {"软": 0.7, "黏": 0.28}, "color": 44, "aroma": 52, "flavor": 55, "nutrition": 48, "toxicity": -12},
        {"name": "透明泥果", "desc": "看起来像一团会呼吸的清水泥。", "taste": {"酸": 0.24, "甜": 0.34}, "texture": {"黏": 0.62, "滑": 0.66}, "color": 58, "aroma": 28, "flavor": 36, "nutrition": 38, "toxicity": 10},
        {"name": "潮汐盐耳", "desc": "薄如耳廓，靠近火源会卷成螺旋。", "taste": {"咸": 0.7, "鲜": 0.45}, "texture": {"脆": 0.35, "软": 0.44}, "color": 52, "aroma": 48, "flavor": 58, "nutrition": 41, "toxicity": 2},
        {"name": "浮萍晶脑", "desc": "漂在水面的小晶核，内部有缓慢闪烁的纹路。", "taste": {"苦": 0.22, "鲜": 0.5}, "texture": {"硬": 0.42, "滑": 0.45}, "color": 68, "aroma": 36, "flavor": 50, "nutrition": 54, "toxicity": -5},
        {"name": "雾腺芦笋", "desc": "切开后喷出一股淡白雾气。", "taste": {"甜": 0.28, "鲜": 0.46}, "texture": {"脆": 0.5, "滑": 0.24}, "color": 57, "aroma": 58, "flavor": 54, "nutrition": 47, "toxicity": 8},
        {"name": "低鸣螺豆", "desc": "外壳会发出低频嗡鸣，煮熟后安静。", "taste": {"咸": 0.38, "苦": 0.2}, "texture": {"硬": 0.48, "软": 0.22}, "color": 40, "aroma": 39, "flavor": 43, "nutrition": 60, "toxicity": 15},
        {"name": "水银苔衣", "desc": "银色苔膜，洗净后会显出蓝绿色纹理。", "taste": {"苦": 0.32, "鲜": 0.4}, "texture": {"滑": 0.74, "黏": 0.34}, "color": 65, "aroma": 44, "flavor": 39, "nutrition": 35, "toxicity": -18},
        {"name": "温泉泡豆", "desc": "每颗豆子里都有一小口温泉。", "taste": {"甜": 0.42, "咸": 0.18}, "texture": {"软": 0.56, "滑": 0.38}, "color": 46, "aroma": 50, "flavor": 52, "nutrition": 63, "toxicity": 6},
        {"name": "潮膜莲片", "desc": "像莲藕切片，但孔洞会周期性闭合。", "taste": {"鲜": 0.52, "酸": 0.16}, "texture": {"脆": 0.44, "黏": 0.2}, "color": 60, "aroma": 46, "flavor": 57, "nutrition": 50, "toxicity": -3},
        {"name": "净水骨藻", "desc": "细长如骨刺，却会过滤附近污水。", "taste": {"苦": 0.26, "咸": 0.3}, "texture": {"硬": 0.36, "脆": 0.5}, "color": 38, "aroma": 31, "flavor": 34, "nutrition": 45, "toxicity": -24},
    ],
    "wasteland": [
        {"name": "铁锈脂肪块", "desc": "像生锈金属一样的油脂，热处理后会渗红。", "taste": {"咸": 0.45, "腥": 0.38}, "texture": {"软": 0.4, "黏": 0.55}, "color": 42, "aroma": 28, "flavor": 48, "nutrition": 86, "toxicity": 58},
        {"name": "矿脉辣核", "desc": "硬核内部有灼热辣浆。", "taste": {"辣": 0.78, "苦": 0.24}, "texture": {"硬": 0.78, "脆": 0.36}, "color": 54, "aroma": 44, "flavor": 62, "nutrition": 74, "toxicity": 66},
        {"name": "高热晶薯", "desc": "埋在荒原浅层，拿出来还带着余温。", "taste": {"甜": 0.32, "苦": 0.22}, "texture": {"硬": 0.4, "软": 0.36}, "color": 60, "aroma": 38, "flavor": 52, "nutrition": 92, "toxicity": 44},
        {"name": "灰烬蛋白腺", "desc": "轻轻晃动会像灰烬一样沉降。", "taste": {"鲜": 0.55, "臭": 0.28}, "texture": {"黏": 0.48, "软": 0.42}, "color": 31, "aroma": 20, "flavor": 46, "nutrition": 88, "toxicity": 72},
        {"name": "磁砂髓条", "desc": "会吸附刀刃，切开后露出深紫色髓心。", "taste": {"咸": 0.35, "苦": 0.44}, "texture": {"硬": 0.66, "黏": 0.22}, "color": 48, "aroma": 22, "flavor": 40, "nutrition": 80, "toxicity": 62},
        {"name": "裂壳热籽", "desc": "遇水爆裂，喷出焦香粉末。", "taste": {"辣": 0.52, "苦": 0.34}, "texture": {"脆": 0.72, "硬": 0.38}, "color": 56, "aroma": 55, "flavor": 67, "nutrition": 69, "toxicity": 48},
        {"name": "赤盐肉棱", "desc": "不像肉也不像盐，切面却会收缩。", "taste": {"咸": 0.64, "鲜": 0.5}, "texture": {"硬": 0.44, "软": 0.24}, "color": 64, "aroma": 33, "flavor": 60, "nutrition": 84, "toxicity": 54},
        {"name": "辐纹焦瓜", "desc": "表皮有环形辐纹，闻起来像烧焦的瓜糖。", "taste": {"甜": 0.46, "苦": 0.48}, "texture": {"软": 0.5, "黏": 0.2}, "color": 45, "aroma": 47, "flavor": 58, "nutrition": 78, "toxicity": 76},
        {"name": "熔渣海绵", "desc": "吸满矿物热流的多孔块。", "taste": {"咸": 0.28, "酸": 0.42}, "texture": {"软": 0.62, "黏": 0.36}, "color": 36, "aroma": 18, "flavor": 31, "nutrition": 71, "toxicity": 88},
        {"name": "黑曜乳片", "desc": "薄片边缘锋利，受热后流出乳白胶质。", "taste": {"鲜": 0.42, "苦": 0.25}, "texture": {"脆": 0.6, "滑": 0.35}, "color": 59, "aroma": 30, "flavor": 49, "nutrition": 82, "toxicity": 60},
        {"name": "荒原血蜜", "desc": "红色蜜状物，在干燥空气中结成丝。", "taste": {"甜": 0.66, "腥": 0.46}, "texture": {"黏": 0.8, "滑": 0.26}, "color": 65, "aroma": 36, "flavor": 61, "nutrition": 90, "toxicity": 70},
        {"name": "盐化脊芽", "desc": "像脊椎一样分节生长，含盐量惊人。", "taste": {"咸": 0.82, "苦": 0.18}, "texture": {"脆": 0.54, "硬": 0.5}, "color": 39, "aroma": 26, "flavor": 44, "nutrition": 76, "toxicity": 50},
    ],
    "forest": [
        {"name": "笑孢子伞", "desc": "伞盖会轻微颤动，释放甜酸孢子。", "taste": {"甜": 0.52, "酸": 0.44}, "texture": {"软": 0.58, "滑": 0.3}, "color": 52, "aroma": 88, "flavor": 72, "nutrition": 46, "toxicity": 28},
        {"name": "蜜腥叶片", "desc": "闻起来像蜂蜜，嚼开后有淡淡腥味。", "taste": {"甜": 0.68, "腥": 0.36}, "texture": {"脆": 0.42, "软": 0.3}, "color": 49, "aroma": 76, "flavor": 64, "nutrition": 40, "toxicity": 36},
        {"name": "回声浆果", "desc": "咬下去会在口腔里回响三秒。", "taste": {"酸": 0.62, "甜": 0.48}, "texture": {"脆": 0.36, "滑": 0.48}, "color": 70, "aroma": 66, "flavor": 83, "nutrition": 52, "toxicity": 18},
        {"name": "绒毛酸管", "desc": "外层绒毛会吸附香气，管芯很酸。", "taste": {"酸": 0.8, "苦": 0.22}, "texture": {"软": 0.44, "黏": 0.36}, "color": 43, "aroma": 58, "flavor": 69, "nutrition": 37, "toxicity": 42},
        {"name": "梦露菌褶", "desc": "菌褶像半透明帘子，闻久了会犯困。", "taste": {"鲜": 0.5, "甜": 0.22}, "texture": {"滑": 0.68, "软": 0.52}, "color": 61, "aroma": 92, "flavor": 58, "nutrition": 49, "toxicity": 55},
        {"name": "针叶蜜脉", "desc": "针叶中藏着金色蜜脉，切开才会流出。", "taste": {"甜": 0.74, "苦": 0.18}, "texture": {"脆": 0.52, "硬": 0.22}, "color": 57, "aroma": 84, "flavor": 76, "nutrition": 55, "toxicity": 12},
        {"name": "月孢豆荚", "desc": "夜晚发亮的豆荚，白天香气衰减。", "taste": {"鲜": 0.38, "酸": 0.34}, "texture": {"脆": 0.46, "滑": 0.22}, "color": 68, "aroma": 71, "flavor": 60, "nutrition": 62, "toxicity": 24},
        {"name": "粘歌藤肉", "desc": "撕开时像在唱一段很黏的歌。", "taste": {"鲜": 0.44, "臭": 0.25}, "texture": {"黏": 0.82, "软": 0.48}, "color": 39, "aroma": 35, "flavor": 28, "nutrition": 58, "toxicity": 62},
        {"name": "蓝雾蘑心", "desc": "中心有蓝雾循环，蒸后会变得温和。", "taste": {"鲜": 0.6, "苦": 0.26}, "texture": {"软": 0.56, "滑": 0.4}, "color": 72, "aroma": 80, "flavor": 73, "nutrition": 64, "toxicity": 30},
        {"name": "孢糖苔球", "desc": "苔球外甜内苦，香气极不稳定。", "taste": {"甜": 0.58, "苦": 0.5}, "texture": {"软": 0.4, "黏": 0.46}, "color": 47, "aroma": 95, "flavor": 55, "nutrition": 39, "toxicity": 46},
        {"name": "树脂鳃片", "desc": "像鱼鳃又像树脂，受热后香气暴涨。", "taste": {"鲜": 0.66, "咸": 0.22}, "texture": {"滑": 0.34, "硬": 0.28}, "color": 55, "aroma": 63, "flavor": 86, "nutrition": 57, "toxicity": 35},
        {"name": "迷光莓核", "desc": "果核比果肉更香，咀嚼时会发光。", "taste": {"酸": 0.48, "甜": 0.62}, "texture": {"脆": 0.62, "硬": 0.4}, "color": 75, "aroma": 89, "flavor": 91, "nutrition": 44, "toxicity": 22},
    ],
    "crystal": [
        {"name": "棱光糖石", "desc": "像糖又像石头，折射出七种不该出现的颜色。", "taste": {"甜": 0.72, "苦": 0.12}, "texture": {"硬": 0.7, "脆": 0.58}, "color": 96, "aroma": 48, "flavor": 62, "nutrition": 36, "toxicity": 18},
        {"name": "蓝辉脆芽", "desc": "咬碎会闪一下蓝光，味道很干净。", "taste": {"鲜": 0.42, "甜": 0.24}, "texture": {"脆": 0.8, "硬": 0.3}, "color": 90, "aroma": 50, "flavor": 55, "nutrition": 58, "toxicity": -12},
        {"name": "镜面果冻", "desc": "表面能映出玩家的表情，但会延迟半秒。", "taste": {"甜": 0.38, "酸": 0.28}, "texture": {"滑": 0.86, "软": 0.66}, "color": 100, "aroma": 44, "flavor": 48, "nutrition": 42, "toxicity": 35},
        {"name": "折光盐笋", "desc": "晶笋内部有盐线，切片后像透明年轮。", "taste": {"咸": 0.6, "鲜": 0.3}, "texture": {"脆": 0.64, "硬": 0.46}, "color": 88, "aroma": 36, "flavor": 58, "nutrition": 55, "toxicity": 10},
        {"name": "虹膜晶片", "desc": "薄片会根据视线方向改变颜色。", "taste": {"苦": 0.22, "甜": 0.3}, "texture": {"脆": 0.7, "滑": 0.2}, "color": 98, "aroma": 31, "flavor": 36, "nutrition": 28, "toxicity": 64},
        {"name": "光苔琥珀", "desc": "封着发光苔丝的琥珀状块。", "taste": {"甜": 0.5, "鲜": 0.2}, "texture": {"硬": 0.5, "黏": 0.28}, "color": 94, "aroma": 62, "flavor": 61, "nutrition": 72, "toxicity": 42},
        {"name": "紫棱冻髓", "desc": "冰冷的晶髓，离开地面后缓慢融化。", "taste": {"酸": 0.34, "苦": 0.2}, "texture": {"滑": 0.72, "软": 0.38}, "color": 91, "aroma": 40, "flavor": 46, "nutrition": 68, "toxicity": 55},
        {"name": "晶尘蜜核", "desc": "蜜核外覆晶尘，入口先甜后刺。", "taste": {"甜": 0.76, "辣": 0.28}, "texture": {"脆": 0.52, "黏": 0.44}, "color": 97, "aroma": 70, "flavor": 82, "nutrition": 50, "toxicity": 30},
        {"name": "白噪石乳", "desc": "凝固的乳白矿液，靠近耳边会发出白噪。", "taste": {"咸": 0.22, "鲜": 0.46}, "texture": {"滑": 0.6, "软": 0.46}, "color": 86, "aroma": 55, "flavor": 54, "nutrition": 80, "toxicity": -8},
        {"name": "棱线瓜片", "desc": "每片都有几何切面，天然适合摆盘。", "taste": {"甜": 0.44, "酸": 0.2}, "texture": {"脆": 0.66, "滑": 0.18}, "color": 92, "aroma": 46, "flavor": 57, "nutrition": 47, "toxicity": 22},
        {"name": "辉光盐露", "desc": "液态盐露，会在盘底形成光圈。", "taste": {"咸": 0.8, "鲜": 0.25}, "texture": {"滑": 0.4}, "color": 99, "aroma": 37, "flavor": 64, "nutrition": 33, "toxicity": 70},
        {"name": "折射花髓", "desc": "晶体花内部的柔软髓心，香气像冷光。", "taste": {"甜": 0.56, "鲜": 0.34}, "texture": {"软": 0.58, "滑": 0.54}, "color": 95, "aroma": 68, "flavor": 74, "nutrition": 61, "toxicity": 15},
    ],
}


def _clamp(value: float, low: float = 0, high: float = 100) -> int:
    return int(max(low, min(high, round(value))))


def _difficulty() -> dict:
    run = int(_meta_state.get("run", 1))
    if run <= 1:
        return {"missed_multiplier": 1.8, "forage_mood_multiplier": 1.7, "toxicity_multiplier": 1.6, "nutrition_multiplier": 0.55}
    if run == 2:
        return {"missed_multiplier": 1.45, "forage_mood_multiplier": 1.35, "toxicity_multiplier": 1.35, "nutrition_multiplier": 0.7}
    if run == 3:
        return {"missed_multiplier": 1.2, "forage_mood_multiplier": 1.15, "toxicity_multiplier": 1.15, "nutrition_multiplier": 0.85}
    return {"missed_multiplier": 1.0, "forage_mood_multiplier": 1.0, "toxicity_multiplier": 1.0, "nutrition_multiplier": 1.0}


def _new_game_state() -> dict:
    return {
        "day": 1,
        "slot_index": 0,
        "hunger": 100,
        "health": 100,
        "mood": 100,
        "run": _meta_state["run"],
        "samples_earned": 0,
        "inventory": [],
        "region_pools": {},
        "region_pool_source": "pending",
        "pool_initialized": False,
        "last_review": "救援信号已经发出。婕梅尼正在等你决定今天吃什么。",
        "last_cooking_description": "厨房托盘还是空的。先采集食材，再用厨具做一次实验。",
        "last_dish": None,
        "game_over": False,
        "ending": None,
    }


def _ensure_game() -> dict:
    global _game_state
    if _game_state is None:
        _game_state = _new_game_state()
    return _game_state


def _public_state() -> dict:
    state = _ensure_game()
    slot = TIME_SLOTS[state["slot_index"]]
    return {
        **state,
        "time_slot": slot,
        "days_to_rescue": max(0, 33 - state["day"] + 1),
        "regions": REGIONS,
        "tools": TOOLS,
        "meta": _meta_state,
        "shop": _shop_state(),
    }


def _shop_state() -> dict:
    run = int(_meta_state.get("run", 1))
    return {
        "unlocked": bool(_meta_state.get("unlocked_shop")) or run >= 2,
        "samples": _meta_state.get("samples", 0),
        "owned_items": _meta_state.get("owned_items", {}),
        "items": [{**item, "unlocked": run >= item["unlock_run"]} for item in SHOP_ITEMS],
    }


def _advance_turn(state: dict, fed: bool) -> None:
    slot = TIME_SLOTS[state["slot_index"]]
    difficulty = _difficulty()
    if not fed:
        state["hunger"] = _clamp(state["hunger"] + slot["missed_feed"] * difficulty["missed_multiplier"])

    if state["hunger"] <= 0:
        state["game_over"] = True
        state["ending"] = "婕梅尼因能量耗尽而无法继续等待救援。"
        _finish_run(state, "hunger")
        return
    if state["health"] <= 0:
        state["game_over"] = True
        state["ending"] = "婕梅尼的机体被毒性击穿，本周目结束。"
        _finish_run(state, "health")
        return
    if state["mood"] <= 0:
        state["game_over"] = True
        state["ending"] = "婕梅尼拒绝继续配合这场生存实验。"
        _finish_run(state, "mood")
        return

    state["slot_index"] += 1
    if state["slot_index"] >= len(TIME_SLOTS):
        state["slot_index"] = 0
        state["day"] += 1
    if state["day"] > 33:
        state["game_over"] = True
        state["ending"] = "地球救援队抵达。婕梅尼活过了 33 天。"
        _finish_run(state, "rescued")


def _finish_run(state: dict, reason: str) -> None:
    if state.get("run_finished"):
        return
    survived_turns = max(0, (state["day"] - 1) * len(TIME_SLOTS) + state["slot_index"])
    samples = max(1, survived_turns // 2 + len(state.get("last_dish", {}) or {}) // 3)
    if reason == "rescued":
        samples += 12
    state["samples_earned"] = samples
    state["run_finished"] = True
    _meta_state["samples"] = int(_meta_state.get("samples", 0)) + samples
    _meta_state["unlocked_shop"] = True
    _meta_state["history"].append({
        "run": state.get("run", _meta_state["run"]),
        "day": state["day"],
        "slot": TIME_SLOTS[state["slot_index"]]["label"],
        "reason": reason,
        "samples": samples,
    })


def _rand_range(region_key: str, attr: str) -> int:
    low, high = REGIONS[region_key]["ranges"][attr]
    return random.randint(low, high)


def _ingredient_profile(region_key: str, source_profile: dict) -> dict:
    taste = dict((source_profile or {}).get("taste", {}) or {})
    texture = dict((source_profile or {}).get("texture", {}) or {})
    return {
        "taste": taste,
        "texture": texture,
        "color": _rand_range(region_key, "color"),
        "aroma": _rand_range(region_key, "aroma"),
        "flavor": _rand_range(region_key, "flavor"),
        "nutrition": _rand_range(region_key, "nutrition"),
        "toxicity": _rand_range(region_key, "toxicity"),
    }


def _coerce_float(value: Any, default: float = 0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _normalize_generated_ingredient(region_key: str, item: dict) -> dict:
    profile = item.get("profile", {}) if isinstance(item.get("profile", {}), dict) else {}
    taste = item.get("taste", profile.get("taste", {}))
    texture = item.get("texture", profile.get("texture", {}))
    if not isinstance(taste, dict):
        taste = {}
    if not isinstance(texture, dict):
        texture = {}
    return {
        "name": str(item.get("name") or "未命名异星食材"),
        "desc": str(item.get("desc") or item.get("description") or ""),
        "profile": {
            "taste": {str(k): max(0.0, min(1.0, _coerce_float(v))) for k, v in taste.items()},
            "texture": {str(k): max(0.0, min(1.0, _coerce_float(v))) for k, v in texture.items()},
            "color": _clamp(_coerce_float(item.get("color", profile.get("color", _rand_range(region_key, "color"))))),
            "aroma": _clamp(_coerce_float(item.get("aroma", profile.get("aroma", _rand_range(region_key, "aroma"))))),
            "flavor": _clamp(_coerce_float(item.get("flavor", profile.get("flavor", _rand_range(region_key, "flavor"))))),
            "nutrition": _clamp(_coerce_float(item.get("nutrition", profile.get("nutrition", _rand_range(region_key, "nutrition"))))),
            "toxicity": _clamp(_coerce_float(item.get("toxicity", profile.get("toxicity", _rand_range(region_key, "toxicity")))), -50, 100),
        },
    }


def _build_region_pools() -> tuple[dict, str]:
    pools = {}
    for region_key, items in STATIC_REGION_POOLS.items():
        normalized = [_normalize_generated_ingredient(region_key, item) for item in items]
        random.shuffle(normalized)
        pools[region_key] = normalized
    return pools, "static"


def _ensure_region_pools(state: dict) -> None:
    pools = state.get("region_pools") or {}
    if state.get("pool_initialized") and all(pools.get(region_key) for region_key in REGIONS):
        return
    pools, source = _build_region_pools()
    state["region_pools"] = pools
    state["region_pool_source"] = source
    state["pool_initialized"] = True


def _take_region_haul(state: dict, region_key: str, count: int = 3) -> list[dict]:
    _ensure_region_pools(state)
    pools = state.setdefault("region_pools", {})
    pool = pools.get(region_key) or []
    if len(pool) < count:
        refill = [_normalize_generated_ingredient(region_key, item) for item in STATIC_REGION_POOLS.get(region_key, [])]
        random.shuffle(refill)
        pool.extend(refill)
        pools[region_key] = pool
    haul = pool[:count]
    pools[region_key] = pool[count:]
    return haul


def _tool_effect(action: str) -> dict:
    return {
        "洗": {"toxicity": -15, "flavor": -3},
        "切": {"flavor": 8, "aroma": 3},
        "蒸": {"toxicity": -10, "aroma": 8, "nutrition": 4},
        "炒": {"flavor": 10, "nutrition": 5, "toxicity": 5, "color": 8},
        "冷藏": {"color": 8, "nutrition": 5, "aroma": -3},
        "发酵": {"flavor": 15, "aroma": 8, "toxicity": 12},
        "捣碎": {"aroma": 7, "nutrition": 8, "flavor": 4},
        "摆盘": {"color": 12},
    }.get(action, {})


def _score_dimensions(items: list[dict], steps: list[StepModel]) -> dict:
    attrs = {"color": 45, "aroma": 45, "flavor": 45, "nutrition": 35, "toxicity": 20}
    if items:
        attrs = {
            key: sum((item.get("profile", {}) or {}).get(key, attrs[key]) for item in items) / len(items)
            for key in attrs
        }
    for step in steps:
        for key, delta in _tool_effect(step.action).items():
            attrs[key] = attrs.get(key, 0) + delta
    return {
        "色泽": _clamp(attrs["color"]),
        "香气": _clamp(attrs["aroma"]),
        "风味": _clamp(attrs["flavor"]),
        "营养": _clamp(attrs["nutrition"]),
        "毒性": _clamp(attrs["toxicity"], -50, 100),
    }


def _local_girl_review(dimensions: dict, state: dict, selected: list[dict], breakdown: dict) -> str:
    names = "、".join(item["name"] for item in selected) or "空气"
    sensory = []
    if dimensions["香气"] >= 70:
        sensory.append("闻起来至少不像飞船燃料")
    elif dimensions["香气"] <= 30:
        sensory.append("闻起来像被雨泡过的备用电池")
    else:
        sensory.append("味道很陌生，但还没有让我后退")
    if dimensions["色泽"] >= 70:
        sensory.append("颜色漂亮得有点可疑")
    if dimensions["毒性"] >= 70:
        body = "我的舌头边缘在发麻，健康值可能不太同意这顿饭。"
    elif dimensions["毒性"] <= 0:
        body = "核心温度稳定了一点，这东西也许真的能修补我。"
    else:
        body = "身体还能接受，但我会把这次反应记进味觉日志。"
    mood = "我愿意再相信你一次。" if breakdown["心情变化"] >= 0 else "下次叫它晚饭之前，能先问问我的意见吗？"
    return f"{names}做出来以后，{''.join(sensory)}。{body}{mood}"


def _local_cooking_description(dimensions: dict, selected: list[dict], steps: list[StepModel]) -> str:
    names = "、".join(item["name"] for item in selected) or "空气"
    actions = "、".join(step.action for step in steps) or "没有处理"
    return (
        f"托盘记录：{names}经过{actions}后被合成一份异星料理。"
        f"成品色泽 {dimensions['色泽']}，香气 {dimensions['香气']}，风味 {dimensions['风味']}，"
        f"营养 {dimensions['营养']}，毒性 {dimensions['毒性']}。"
    )


def _llm_girl_review(dimensions: dict, state: dict, selected: list[dict], breakdown: dict, dish_summary: dict) -> str:
    prompt = (
        "你是硅基生命体女孩婕梅尼，正在和玩家一起在异星等待救援。只输出你的第一人称评价，不要标题，不要 JSON。\n"
        "评价结构必须三句：第一句即时感官反应；第二句身体反馈并解释饥饿/健康/心情变化；第三句体现你对玩家的态度。\n"
        "语气天真、克制、带一点黑色幽默。不要超过 120 个中文字符。\n"
        f"当前状态：{json.dumps({'hunger': state['hunger'], 'health': state['health'], 'mood': state['mood']}, ensure_ascii=False)}\n"
        f"食材：{json.dumps(selected, ensure_ascii=False)}\n"
        f"料理摘要：{json.dumps(dish_summary, ensure_ascii=False)}\n"
        f"五维与状态变化：{json.dumps({**dimensions, **breakdown}, ensure_ascii=False)}"
    )
    return llm_client._call_deepseek(prompt, max_tokens=320).strip()


def _llm_cooking_description(dimensions: dict, selected: list[dict], steps: list[StepModel], dish_summary: dict) -> str:
    prompt = (
        "你是《吃啥》的厨房实验记录员。只输出一段中文料理过程与最终成品描述，不要标题，不要 JSON。\n"
        "必须描述：食材混合过程、厨具步骤造成的变化、最终成品外观/气味/质地。不要以婕梅尼第一人称说话。\n"
        "风格是异星料理实验记录，具体、可视化，控制在 150 个中文字符以内。\n"
        f"食材：{json.dumps(selected, ensure_ascii=False)}\n"
        f"步骤：{json.dumps([{'action': s.action, 'targets': s.targets} for s in steps], ensure_ascii=False)}\n"
        f"成品五维：{json.dumps(dimensions, ensure_ascii=False)}\n"
        f"引擎摘要：{json.dumps(dish_summary, ensure_ascii=False)}"
    )
    return llm_client._call_deepseek(prompt, max_tokens=360).strip()

app = FastAPI(title='Dark Cooking API')
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# serve the static web_game folder under /static to avoid shadowing API routes
static_dir = os.path.join(os.path.dirname(__file__), '..', 'web_game')
static_dir = os.path.normpath(static_dir)
if os.path.isdir(static_dir):
    app.mount('/static', StaticFiles(directory=static_dir, html=True), name='web')


# Serve index at root for convenience (serve file if present, else redirect)
@app.get('/')
async def root_index():
    index_path = os.path.join(static_dir, 'index.html')
    if os.path.exists(index_path):
        return FileResponse(index_path, media_type='text/html')
    return RedirectResponse(url='/static/index.html')


@app.get('/favicon.ico')
async def favicon():
    # Serve a project-provided favicon if present, else fallback to guest.svg
    try:
        fav = os.path.join(static_dir, 'assets', 'favicon.svg')
        if os.path.exists(fav):
            return FileResponse(fav, media_type='image/svg+xml')
        fallback = os.path.join(static_dir, 'assets', 'guest.svg')
        if os.path.exists(fallback):
            return FileResponse(fallback)
    except Exception:
        pass
    return RedirectResponse(url='/static/assets/guest.svg')


class StepIn(BaseModel):
    action: str
    targets: Optional[List[str]] = None


class MakeDishRequest(BaseModel):
    ingredients: List[str]
    steps: Optional[List[StepIn]] = []


class ForageRequest(BaseModel):
    region: str


class FeedRequest(BaseModel):
    ingredient_ids: List[str]
    steps: Optional[List[StepIn]] = []


class BuyItemRequest(BaseModel):
    item_id: str


class UseItemRequest(BaseModel):
    item_id: str
    ingredient_id: str


@app.post('/api/make_dish')
async def api_make_dish(req: MakeDishRequest):
    # construct Ingredient objects with minimal info; engine.make_dish will fill taste/texture
    ings = [IngredientModel(name=n) for n in req.ingredients]
    steps = [StepModel(action=s.action, targets=s.targets or []) for s in req.steps or []]

    dish = make_dish(ings, steps)
    final_score, breakdown = score_dish(dish)

    return {
        'score': final_score,
        'breakdown': breakdown,
        'summary': dish.summary,
    }


@app.post('/api/game/start')
async def api_game_start():
    global _game_state
    if _game_state and _game_state.get("game_over"):
        _meta_state["run"] = int(_meta_state.get("run", 1)) + 1
    _game_state = _new_game_state()
    _ensure_region_pools(_game_state)
    return _public_state()


@app.get('/api/game/state')
async def api_game_state():
    return _public_state()


@app.post('/api/game/shop/buy')
async def api_shop_buy(req: BuyItemRequest):
    item = next((entry for entry in SHOP_ITEMS if entry["id"] == req.item_id), None)
    if not item:
        return _public_state()
    if int(_meta_state.get("run", 1)) < item["unlock_run"]:
        return _public_state()
    if int(_meta_state.get("samples", 0)) < item["cost"]:
        return _public_state()
    _meta_state["samples"] -= item["cost"]
    owned = _meta_state.setdefault("owned_items", {})
    owned[item["id"]] = int(owned.get(item["id"], 0)) + 1
    return _public_state()


@app.post('/api/game/item/use')
async def api_use_item(req: UseItemRequest):
    state = _ensure_game()
    owned = _meta_state.setdefault("owned_items", {})
    if int(owned.get(req.item_id, 0)) <= 0:
        return _public_state()
    item = next((entry for entry in SHOP_ITEMS if entry["id"] == req.item_id), None)
    if not item:
        return _public_state()
    target = next((entry for entry in state.get("inventory", []) if entry["id"] == req.ingredient_id), None)
    if not target:
        return _public_state()
    profile = target.setdefault("profile", {})
    for key, delta in item["effect"].items():
        low = -50 if key == "toxicity" else 0
        profile[key] = _clamp(_coerce_float(profile.get(key, 0)) + delta, low, 100)
    target["desc"] = (target.get("desc", "") + f" 已使用{item['name']}改良。").strip()
    owned[req.item_id] = int(owned.get(req.item_id, 0)) - 1
    state["last_review"] = f"{item['name']}已用于{target['name']}，这份食材的风险被重新校准。"
    return _public_state()


@app.post('/api/game/forage')
async def api_game_forage(req: ForageRequest):
    state = _ensure_game()
    if state["game_over"]:
        return _public_state()
    region_key = req.region if req.region in REGIONS else "wetland"
    haul_items = _take_region_haul(state, region_key, 3)
    manifest = _load_manifest()
    file_map = {entry.get('name'): entry.get('file') for entry in manifest}
    new_items = []
    for haul_item in haul_items:
        name = haul_item["name"]
        file = file_map.get(name)
        profile = haul_item.get("profile") or _ingredient_profile(region_key, haul_item.get("profile", {}))
        item = {
            "id": str(uuid.uuid4()),
            "name": name,
            "desc": haul_item.get("desc", ""),
            "image": f"/assets/{file}" if file else "/assets/guest.svg",
            "region": region_key,
            "region_name": REGIONS[region_key]["name"],
            "profile": profile,
        }
        state["inventory"].append(item)
        new_items.append(item)

    slot = TIME_SLOTS[state["slot_index"]]
    state["mood"] = _clamp(state["mood"] + slot["forage_mood"] * _difficulty()["forage_mood_multiplier"])
    state["last_review"] = f"婕梅尼从{REGIONS[region_key]['name']}带回了 {len(new_items)} 份食材，心情下降了 {abs(slot['forage_mood'])} 点。"
    _advance_turn(state, fed=False)
    return {**_public_state(), "haul": new_items}


@app.post('/api/game/companion')
async def api_game_companion():
    state = _ensure_game()
    if state["game_over"]:
        return _public_state()
    state["mood"] = _clamp(state["mood"] + 10)
    state["last_review"] = "你陪婕梅尼玩了一会儿。她的硅基瞳孔亮了一点，但这一回合没有吃东西。"
    _advance_turn(state, fed=False)
    return _public_state()


@app.post('/api/game/feed')
async def api_game_feed(req: FeedRequest):
    state = _ensure_game()
    if state["game_over"]:
        return _public_state()

    selected = [item for item in state["inventory"] if item["id"] in set(req.ingredient_ids)]
    steps = [StepModel(action=s.action, targets=s.targets or []) for s in (req.steps or [])]
    dimensions = _score_dimensions(selected, steps)
    ings = []
    for item in selected:
        profile = item.get("profile", {}) or {}
        ings.append(IngredientModel(
            name=item["name"],
            taste=profile.get("taste", {}) or {},
            texture=profile.get("texture", {}) or {},
            dangerous=dimensions["毒性"] >= 80,
        ))
    dish = make_dish(ings, steps)
    score = _clamp((dimensions["色泽"] + dimensions["香气"] + dimensions["风味"]) / 3)
    difficulty = _difficulty()
    nutrition_gain = max(0, round(dimensions["营养"] / 5 * difficulty["nutrition_multiplier"]))
    toxicity = dimensions["毒性"] * difficulty["toxicity_multiplier"]
    health_delta = -round(toxicity / 4) if toxicity > 0 else round(abs(toxicity) / 5)
    mood_food_avg = (dimensions["色泽"] + dimensions["香气"] + dimensions["风味"]) / 3
    mood_delta = 15 if mood_food_avg > 90 else 6 if mood_food_avg > 60 else -5

    state["hunger"] = _clamp(state["hunger"] + nutrition_gain)
    state["health"] = _clamp(state["health"] + health_delta)
    state["mood"] = _clamp(state["mood"] + mood_delta)

    breakdown = {
        **dimensions,
        "饥饿变化": nutrition_gain,
        "健康变化": health_delta,
        "心情变化": mood_delta,
    }
    try:
        review = _llm_girl_review(dimensions, state, selected, breakdown, dish.summary)
    except Exception:
        review = _local_girl_review(dimensions, state, selected, breakdown)
    try:
        cooking_description = _llm_cooking_description(dimensions, selected, steps, dish.summary)
    except Exception:
        cooking_description = _local_cooking_description(dimensions, selected, steps)
    state["last_review"] = review
    state["last_cooking_description"] = cooking_description
    state["last_dish"] = {
        "final_image": "/assets/final_placeholder.svg",
        "score": score,
        "breakdown": breakdown,
        "review": review,
        "girl_review": review,
        "cooking_description": cooking_description,
        "used_ingredients": [item["id"] for item in selected],
    }
    used_ids = set(req.ingredient_ids)
    state["inventory"] = [item for item in state["inventory"] if item["id"] not in used_ids]
    _advance_turn(state, fed=True)
    return {**_public_state(), "dish": state["last_dish"]}


@app.get('/api/next_day')
async def api_next_day(num: Optional[int] = None):
    # call llm_stub to generate today's haul and profiles
    # call renamed function to generate today's haul
    g = llm_stub.generate_next_day(num_weird=num)
    manifest = _load_manifest()
    # build mapping name->file
    file_map = {entry.get('name'): entry.get('file') for entry in manifest}
    ingredients = []
    for name in g.weird_ingredients:
        file = file_map.get(name)
        img = f"/assets/{file}" if file else "/assets/guest.svg"
        profile = getattr(g, 'ingredient_profiles', {}).get(name, {})
        ingredients.append({'name': name, 'image': img, 'profile': profile})

    # Return only the daily haul (no guest name/personality)
    return {
        'ingredients': ingredients,
        'constraints': g.constraints,
        'haul_image': '/assets/guest.svg'
    }


class SnapshotRequest(BaseModel):
    ingredients: List[str]
    steps: Optional[List[StepIn]] = []


@app.post('/api/stage_snapshot')
async def api_stage_snapshot(req: SnapshotRequest):
    # create partial dish for snapshot
    ings = [IngredientModel(name=n) for n in req.ingredients]
    steps = [StepModel(action=s.action, targets=s.targets or []) for s in (req.steps or [])]
    dish = make_dish(ings, steps)
    # return a placeholder stage image and partial summary
    return {'stage_image': '/assets/stage_placeholder.svg', 'summary': dish.summary}


class FinalizeRequest(BaseModel):
    ingredients: List[str]
    steps: Optional[List[StepIn]] = []


@app.post('/api/finalize')
async def api_finalize(req: FinalizeRequest):
    ings = [IngredientModel(name=n) for n in req.ingredients]
    steps = [StepModel(action=s.action, targets=s.targets or []) for s in (req.steps or [])]
    dish = make_dish(ings, steps)
    final_score, breakdown = score_dish(dish)
    # get LLM evaluation (may be stubbed)
    review = llm_stub.llm_evaluate_text(dish.summary, breakdown)
    # detect obvious toxicity: ingredient flagged dangerous or very strong 臭/腥
    toxic = False
    try:
        for ing in dish.ingredients:
            if getattr(ing, 'dangerous', False):
                toxic = True
                break
            t = getattr(ing, 'taste', {}) or {}
            if t.get('臭', 0.0) >= 0.8 or t.get('腥', 0.0) >= 0.8:
                toxic = True
                break
            # name-based heuristic
            if '毒' in (getattr(ing, 'name', '') or ''):
                toxic = True
                break
    except Exception:
        toxic = False

    return {
        'final_image': '/assets/final_placeholder.svg',
        'summary': dish.summary,
        'score': final_score,
        'breakdown': breakdown,
        'review': review,
        'girl_review': review,
        'toxic': toxic,
    }


if __name__ == '__main__':
    import uvicorn
    uvicorn.run('backend.app:app', host='0.0.0.0', port=8000, reload=True)
