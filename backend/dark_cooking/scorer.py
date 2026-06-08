from .models import Dish
from . import llm_client
from typing import Tuple


def _aggregate_tastes(dish: Dish) -> dict:
    agg = {}
    for ing in dish.ingredients:
        for k, v in ing.taste.items():
            agg[k] = agg.get(k, 0.0) + v
    return agg


def _taste_conflict_score(agg_taste: dict) -> float:
    # conflict: presence of opposing peaks, simple heuristic
    # consider pairs: 甜 vs 苦, 甜 vs 酸, 咸 vs 甜
    conflict = 0.0
    conflict += min(agg_taste.get('甜', 0.0), agg_taste.get('苦', 0.0))
    conflict += min(agg_taste.get('甜', 0.0), agg_taste.get('酸', 0.0))
    conflict += min(agg_taste.get('咸', 0.0), agg_taste.get('甜', 0.0))
    # normalize roughly
    return min(1.0, conflict / 2.0)


def _texture_disaster(dish: Dish) -> float:
    # heuristic: many contrasting textures present -> disaster
    textures = {}
    for ing in dish.ingredients:
        for k, v in ing.texture.items():
            textures[k] = textures.get(k, 0.0) + v
    # count strong textures
    strong = sum(1 for v in textures.values() if v > 0.5)
    return min(1.0, strong / 4.0)


def _smell_attack(dish: Dish) -> float:
    # look for high '腥' or high '臭' or fermentation
    s = 0.0
    for ing in dish.ingredients:
        s = max(s, ing.taste.get('腥', 0.0))
        s = max(s, ing.taste.get('臭', 0.0))
        if ing.dangerous:
            s = max(s, 0.8)
    return s


def _appearance_fail(dish: Dish) -> float:
    # simple: many different states and presence of 焦化 or 泥状 reduce appetite
    penalties = 0
    for ing in dish.ingredients:
        if ing.state in ('焦化', '泥状'):
            penalties += 1
    diversity = len({ing.state for ing in dish.ingredients})
    score = min(1.0, (penalties + (diversity - 1) * 0.2) / 3.0)
    return score


def _completion(dish: Dish) -> float:
    # completion low if many ingredients untouched (state == 整块)
    untouched = sum(1 for ing in dish.ingredients if ing.state == '整块')
    n = len(dish.ingredients) or 1
    return 1.0 - (untouched / n)  # 0 if all untouched, 1 if all handled


def score_dish(dish: Dish) -> Tuple[int, dict]:
    """返回 (final_score, breakdown)
    首先尝试调用 LLM（以小女孩视角，固定前缀背景）进行评分，返回 0-100，越高越好。
    如果 LLM 调用失败，回退到本地启发式评分并将其反向映射为 0-100（越高越好）。
    """
    # 尝试通过 LLM 打分（偏向高分为好）
    try:
        llm_score, llm_break = llm_client.score_dish_via_llm(getattr(dish, 'summary', {}), {})
        if isinstance(llm_score, int) and llm_score >= 0:
            return llm_score, llm_break
    except Exception:
        pass
    agg = _aggregate_tastes(dish)
    t_conf = _taste_conflict_score(agg)
    tex = _texture_disaster(dish)
    smell = _smell_attack(dish)
    app = _appearance_fail(dish)
    comp = _completion(dish)

    # Convert to 0-20 where lower = worse（原实现）。计算后将反向映射为越高越好。
    def to20(x):
        return int(round(20 * (1.0 - x)))

    taste_score = to20(t_conf)
    texture_score = to20(tex)
    smell_score = to20(smell)
    appearance_score = to20(app)
    completion_score = to20(comp)

    subtotal = taste_score + texture_score + smell_score + appearance_score + completion_score

    # hidden rules
    # detect "乱做痕迹高": 很多 untouched（低完成度）且步骤简单随机
    random_look = sum(1 for ing in dish.ingredients if ing.state == '整块') > (len(dish.ingredients) / 2)
    if random_look:
        subtotal = min(100, subtotal + 15)

    # reward "认真做出的难吃": 高完成度但依然有很强的冲突/灾难
    dark_completion = (completion_score <= 8) and (taste_score <= 8 or texture_score <= 8)
    if dark_completion:
        subtotal = max(0, subtotal - 15)

    breakdown = {
        'taste': taste_score,
        'texture': texture_score,
        'smell': smell_score,
        'appearance': appearance_score,
        'completion': completion_score,
        'random_look_penalty': 15 if random_look else 0,
        'dark_reward': -15 if dark_completion else 0,
    }
    original_final = int(max(0, min(100, subtotal)))
    # 反向映射：原来越大越差，新的分数应当越高越好
    final = 100 - original_final
    # 将每项分数从 0-20（越低越好）反向为越高越好
    inv_breakdown = {k: (20 - v) if isinstance(v, int) else v for k, v in breakdown.items()}
    return final, inv_breakdown
