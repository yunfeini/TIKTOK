from .models import Ingredient, Step, Dish
from typing import List
import os
import json
import random
from . import llm_client

use_llm_engine = 1

def apply_step(ing: Ingredient, step: Step) -> Ingredient:
    a = step.action

    change_msgs = []

    # LLM-driven path (optional)
    if use_llm_engine:
        try:
            prompt = (
                "请基于给定原料的结构化描述和要执行的烹饪动作，输出一个 JSON 对象，描述对该原料的更新。\n"
                "输入原料字段：name, taste(味道映射), texture(质地映射), temperature, doneness, state, dangerous。\n"
                "返回字段（可选）：state, temperature, doneness, dangerous (bool), taste_deltas (映射), texture_deltas (映射)。\n"
                "不要输出其他文字，仅返回 JSON。\n\n原料JSON:\n{ing}\n\n动作:\n{action}"
            ).format(ing=json.dumps({
                'name': ing.name,
                'taste': ing.taste,
                'texture': ing.texture,
                'temperature': ing.temperature,
                'doneness': ing.doneness,
                'state': ing.state,
                'dangerous': getattr(ing, 'dangerous', False),
            }, ensure_ascii=False), action=a)

            txt = llm_client._call_deepseek(prompt, max_tokens=200)
            data = json.loads(txt)

            if 'state' in data:
                old = ing.state
                ing.state = data['state']
                change_msgs.append(f"state: {old} -> {ing.state}")
            if 'temperature' in data:
                old = ing.temperature
                ing.temperature = data['temperature']
                change_msgs.append(f"temperature: {old} -> {ing.temperature}")
            if 'doneness' in data:
                old = ing.doneness
                ing.doneness = data['doneness']
                change_msgs.append(f"doneness: {old} -> {ing.doneness}")
            if 'dangerous' in data:
                old = getattr(ing, 'dangerous', False)
                ing.dangerous = bool(data['dangerous'])
                change_msgs.append(f"dangerous: {old} -> {ing.dangerous}")
            if 'taste_deltas' in data and isinstance(data['taste_deltas'], dict):
                for k, v in data['taste_deltas'].items():
                    try:
                        dv = float(v)
                    except Exception:
                        continue
                    oldv = ing.taste.get(k, 0.0)
                    newv = min(1.0, max(0.0, oldv + dv))
                    ing.taste[k] = newv
                    change_msgs.append(f"taste[{k}]: {oldv} -> {newv}")
            if 'texture_deltas' in data and isinstance(data['texture_deltas'], dict):
                for k, v in data['texture_deltas'].items():
                    try:
                        dv = float(v)
                    except Exception:
                        continue
                    oldv = ing.texture.get(k, 0.0)
                    newv = min(1.0, max(0.0, oldv + dv))
                    ing.texture[k] = newv
                    change_msgs.append(f"texture[{k}]: {oldv} -> {newv}")

            ing._last_change = '; '.join(change_msgs) if change_msgs else ''
            return ing
        except Exception:
            # fall back to deterministic rules on any error
            pass

    # deterministic fallback (原实现), track changes
    old_state = ing.state
    old_temp = ing.temperature
    old_doneness = ing.doneness
    old_dangerous = getattr(ing, 'dangerous', False)
    old_taste = dict(ing.taste)
    old_texture = dict(ing.texture)

    if a == "切":
        ing.state = "切片"
        for k in ing.taste:
            ing.taste[k] = min(1.0, ing.taste[k] + 0.05)
    elif a == "洗":
        for k in ing.taste:
            ing.taste[k] = max(0.0, ing.taste[k] - 0.05)
    elif a == "煮":
        ing.temperature = "热"
        ing.doneness = "熟" if ing.doneness != "过熟" else ing.doneness
        ing.taste = {k: min(1.0, v + 0.03) for k, v in ing.taste.items()}
    elif a == "炒":
        ing.temperature = "过热"
        ing.state = "焦化" if ing.state != "泥状" else ing.state
        ing.taste["苦"] = min(1.0, ing.taste.get("苦", 0.0) + 0.2)
    elif a == "蒸":
        ing.temperature = "热"
        ing.state = "软"
        ing.texture["滑"] = min(1.0, ing.texture.get("滑", 0.0) + 0.2)
    elif a == "冷藏":
        ing.temperature = "冷"
        ing.taste = {k: max(0.0, v - 0.05) for k, v in ing.taste.items()}
    elif a == "发酵":
        ing.dangerous = True
        ing.taste["酸"] = min(1.0, ing.taste.get("酸", 0.0) + 0.4)
        ing.texture["黏"] = min(1.0, ing.texture.get("黏", 0.0) + 0.3)
    elif a == "捣碎":
        ing.state = "泥状"
        ing.texture = {k: v * 0.6 for k, v in ing.texture.items()}
    elif a == "混合":
        pass
    elif a == "摆盘":
        pass

    # build change messages by comparing old vs new
    if ing.state != old_state:
        change_msgs.append(f"state: {old_state} -> {ing.state}")
    if ing.temperature != old_temp:
        change_msgs.append(f"temperature: {old_temp} -> {ing.temperature}")
    if ing.doneness != old_doneness:
        change_msgs.append(f"doneness: {old_doneness} -> {ing.doneness}")
    if getattr(ing, 'dangerous', False) != old_dangerous:
        change_msgs.append(f"dangerous: {old_dangerous} -> {ing.dangerous}")

    # taste diffs
    keys = set(list(old_taste.keys()) + list(ing.taste.keys()))
    for k in keys:
        oldv = old_taste.get(k, 0.0)
        newv = ing.taste.get(k, 0.0)
        if abs(newv - oldv) > 1e-6:
            change_msgs.append(f"taste[{k}]: {oldv} -> {newv}")

    # texture diffs
    tkeys = set(list(old_texture.keys()) + list(ing.texture.keys()))
    for k in tkeys:
        oldv = old_texture.get(k, 0.0)
        newv = ing.texture.get(k, 0.0)
        if abs(newv - oldv) > 1e-6:
            change_msgs.append(f"texture[{k}]: {oldv} -> {newv}")

    ing._last_change = '; '.join(change_msgs) if change_msgs else ''
    return ing


def make_dish(ingredients: List[Ingredient], steps: List[Step]) -> Dish:
    # ensure each ingredient has a basic taste/texture profile
    taste_keys = ['甜', '咸', '苦', '酸', '鲜', '辣', '腥', '臭']
    texture_keys = ['脆', '滑', '黏', '硬', '软']

    for ing in ingredients:
        # initialize taste if missing or empty
        if not getattr(ing, 'taste', None):
            ing.taste = {k: round(random.uniform(0.0, 0.8), 2) for k in random.sample(taste_keys, k=random.randint(1, 4))}
        # ensure all taste values are floats between 0 and 1
        for k, v in list(ing.taste.items()):
            try:
                ing.taste[k] = min(1.0, max(0.0, float(v)))
            except Exception:
                ing.taste[k] = 0.0

        # initialize texture if missing or empty
        if not getattr(ing, 'texture', None):
            ing.texture = {k: round(random.uniform(0.0, 0.8), 2) for k in random.sample(texture_keys, k=random.randint(0, 3))}
        for k, v in list(ing.texture.items()):
            try:
                ing.texture[k] = min(1.0, max(0.0, float(v)))
            except Exception:
                ing.texture[k] = 0.0

    # optionally add randomized variants to increase quantity and randomness
    if os.getenv('ENGINE_RANDOMIZE_QUANTITY', '1') in ('1', 'true', 'True'):
        try:
            extra = int(os.getenv('ENGINE_EXTRA_INGREDIENTS', '3'))
        except Exception:
            extra = 3
        base_len = len(ingredients)
        for i in range(extra):
            if base_len == 0:
                break
            src = random.choice(ingredients[:base_len])
            # create a small variant with perturbed tastes/textures
            new_taste = {k: min(1.0, max(0.0, v + random.uniform(-0.2, 0.2))) for k, v in src.taste.items()}
            # sometimes add a new random taste key
            if random.random() < 0.3:
                nk = random.choice(taste_keys)
                new_taste[nk] = round(random.uniform(0.0, 0.6), 2)
            new_texture = {k: min(1.0, max(0.0, v + random.uniform(-0.2, 0.2))) for k, v in src.texture.items()}
            if random.random() < 0.2:
                nk = random.choice(texture_keys)
                new_texture[nk] = round(random.uniform(0.0, 0.6), 2)
            new_name = f"{src.name}_var{i+1}"
            new_ing = Ingredient(name=new_name, temperature=src.temperature, doneness=src.doneness, state=src.state, taste=new_taste, texture=new_texture, dangerous=src.dangerous)
            ingredients.append(new_ing)

    # apply steps in order; if a step targets 'all', apply to all
    name_to_ing = {ing.name: ing for ing in ingredients}
    changes = {ing.name: [] for ing in ingredients}
    for step in steps:
        targets = step.targets or ['all']
        if 'all' in targets:
            for ing in name_to_ing.values():
                name_to_ing[ing.name] = apply_step(ing, step)
                last = getattr(ing, '_last_change', '')
                if last:
                    entry = f"{step.action}: {last}"
                    changes[ing.name].append(entry)
                    if os.getenv('ENGINE_VERBOSE', '') in ('1', 'true', 'True'):
                        print(f"[ENGINE] {ing.name} <- {entry}")
        else:
            for t in targets:
                if t in name_to_ing:
                    ing = name_to_ing[t]
                    name_to_ing[t] = apply_step(ing, step)
                    last = getattr(ing, '_last_change', '')
                    if last:
                        entry = f"{step.action}: {last}"
                        changes[t].append(entry)
                        if os.getenv('ENGINE_VERBOSE', '') in ('1', 'true', 'True'):
                            print(f"[ENGINE] {t} <- {entry}")

    dish = Dish(ingredients=list(name_to_ing.values()), steps=steps)
    # build a simple summary for LLM/Scorer
    summary = {
        'used_ingredients': [ing.name for ing in dish.ingredients],
        'steps': [s.action + (':' + ','.join(s.targets) if s.targets else '') for s in steps],
        'states': [{ing.name: (ing.temperature, ing.doneness, ing.state)} for ing in dish.ingredients]
    }
    # include per-ingredient taste and texture snapshots (rounded for readability)
    tastes = {}
    textures = {}
    for ing in dish.ingredients:
        tastes[ing.name] = {k: round(float(v), 2) for k, v in ing.taste.items()}
        textures[ing.name] = {k: round(float(v), 2) for k, v in ing.texture.items()}
    summary['tastes'] = tastes
    summary['textures'] = textures
    # include engine-applied change logs in the summary
    summary['engine_changes'] = changes
    dish.summary = summary
    return dish
