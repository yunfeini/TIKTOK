import argparse
import random
from .models import Ingredient, Step
from .engine import make_dish
from .scorer import score_dish
from .llm_stub import generate_next_day, llm_evaluate_text


def generate_test_steps(num_steps=5, seed=None):
    actions = ['切', '洗', '煮', '炒', '蒸', '冷藏', '发酵', '捣碎', '混合', '摆盘']
    if seed is not None:
        random.seed(seed)
        return [Step(action=random.choice(actions), targets=['all']) for _ in range(num_steps)]
    else:
        # deterministic cycle
        return [Step(action=actions[i % len(actions)], targets=['all']) for i in range(num_steps)]


def demo_round(num_ingredients: int = None, steps_count: int = 5, seed: int = None):
    haul = generate_next_day(num_weird=num_ingredients)
    print("今日带回的物资：", ", ".join(haul.weird_ingredients))

    if seed is not None:
        random.seed(seed)

    names = list(guest.weird_ingredients)
    if num_ingredients is not None:
        if num_ingredients <= 0:
            names = []
        elif num_ingredients <= len(names):
            names = names[:num_ingredients]
        else:
            # extend by creating variants of existing ingredients
            base = names or [f"Ingredient{i+1}" for i in range(num_ingredients)]
            while len(names) < num_ingredients:
                src = random.choice(base)
                idx = len(names) - len(base) + 1
                names.append(f"{src}_var{idx}")

    print("使用的食材：", ", ".join(names) if names else "(无)")

    # Build ingredient objects with generated taste and texture profiles
    def make_taste_and_texture(name):
        taste_keys = ['甜', '咸', '苦', '酸', '鲜', '辣', '腥', '臭']
        texture_keys = ['脆', '滑', '黏', '硬', '软']

        # presets with small perturbation
        if '薄荷' in name:
            t = {'甜': round(min(1.0, 0.6 + random.uniform(-0.05, 0.05)), 2)}
            tx = {'滑': round(random.uniform(0.0, 0.3), 2)}
            return t, tx
        if '生鸡蛋' in name or '鸡蛋' in name:
            t = {'腥': round(min(1.0, 0.7 + random.uniform(-0.05, 0.05)), 2)}
            tx = {'黏': round(random.uniform(0.0, 0.4), 2)}
            return t, tx
        if '榴莲' in name:
            t = {'臭': round(min(1.0, 0.8 + random.uniform(-0.05, 0.05)), 2)}
            tx = {'软': round(random.uniform(0.2, 0.7), 2)}
            return t, tx

        # otherwise randomly sample a few taste and texture attributes
        num_tastes = random.randint(1, 3)
        tastes = random.sample(taste_keys, k=num_tastes)
        taste = {k: round(random.uniform(0.0, 0.8), 2) for k in tastes}

        num_textures = random.randint(0, 2)
        textures = random.sample(texture_keys, k=num_textures) if num_textures > 0 else []
        texture = {k: round(random.uniform(0.0, 0.6), 2) for k in textures}
        return taste, texture

    ing_objs = []
    profiles = getattr(haul, 'ingredient_profiles', {}) or {}
    for name in names:
        if name in profiles:
            p = profiles[name]
            taste = p.get('taste', {})
            texture = p.get('texture', {})
            ing_objs.append(Ingredient(name=name, taste=taste, texture=texture))
        else:
            taste, texture = make_taste_and_texture(name)
            ing_objs.append(Ingredient(name=name, taste=taste, texture=texture))

    steps = generate_test_steps(steps_count, seed)
    print('\n生成的测试 steps:')
    for s in steps:
        print('-', s.action, s.targets)

    dish = make_dish(ing_objs, steps)
    final, breakdown = score_dish(dish)
    print('\n结构化摘要：', dish.summary)
    print('\n评分（越高越好）：', final)
    print('细目：', breakdown)
    print('\n客人点评：')
    print(llm_evaluate_text(dish.summary, breakdown))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--num', type=int, default=None, help='要使用的食材数量（<=0 表示无食材）')
    parser.add_argument('--steps', type=int, default=5, help='生成的测试 steps 数量')
    parser.add_argument('--seed', type=int, default=None, help='随机种子（可选）')
    args = parser.parse_args()
    demo_round(num_ingredients=args.num, steps_count=args.steps, seed=args.seed)
