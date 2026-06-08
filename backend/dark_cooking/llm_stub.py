from .models import Guest
import logging
import json
from . import llm_client


logger = logging.getLogger(__name__)


def _coerce_next_day_payload(raw_text: str) -> dict:
    data = json.loads(llm_client._extract_json_payload(raw_text))
    if isinstance(data, list):
        return {'weird_ingredients': data}
    if not isinstance(data, dict):
        raise ValueError(f'Unexpected next_day payload type: {type(data).__name__}')
    return data


def generate_next_day(num_weird: int = None) -> Guest:
    """每日外出带回的物资（每日一批食材）。

    语义变更：该函数不再专注于“客人”，而是代表“我每天出门带回的新外星食材”。
    返回结构与原 Guest 保持兼容（包含 weird_ingredients 列表和 ingredient_profiles），以便前端继续显示食材卡片。
    """
    if llm_client.is_configured():
        try:
            # Ask LLM to produce a guest JSON where each weird ingredient includes taste and texture mappings
            prompt = (
                "你是一个 JSON 生成器，只能输出一个 JSON 对象。\n"
                "输出必须满足以下硬性规则：\n"
                "1. 第一字符必须是 { ，最后一个字符必须是 } 。\n"
                "2. 只允许输出 JSON，不允许输出解释、前后缀、备注、Markdown、```代码块```、思考过程。\n"
                "3. 顶层必须是对象，字段只有 weird_ingredients 和 constraints。\n"
                "4. weird_ingredients 必须是数组；数组每一项必须是对象，且必须包含 name、taste、texture 三个字段。\n"
                "5. taste 和 texture 必须是对象，值必须是 0 到 1 之间的数字。\n"
                "6. constraints 必须是字符串数组，可以为空数组。\n"
                "背景：这是一个外星求生游戏。这里只需要返回今天带回的外星食材，不需要客人姓名、性格、分析说明。\n"
                "内容要求：\n"
                "- 食材名称使用中文，风格怪异、有想象力。\n"
                # "- 至少 3 个食材要明显异形或非常奇特。\n"
                "- 可以在 name 中加入很短的括号描述，但不要在 JSON 外说任何话。\n"
                "输出示例（仅示例格式，不要照抄内容）：\n"
                "{\"weird_ingredients\":[{\"name\":\"荧雾海肠（会轻微发光）\",\"taste\":{\"鲜\":0.7,\"苦\":0.2},\"texture\":{\"滑\":0.8,\"韧\":0.4}}],\"constraints\":[\"必须做熟\"]}\n"
            )
            if isinstance(num_weird, int) and num_weird > 0:
                prompt += f"现在请生成 {num_weird} 个 weird_ingredients。\n"
            else:
                prompt += "现在请生成 4 个 weird_ingredients。\n"
            prompt += "再次强调：只输出一个合法 JSON 对象，除此之外不要输出任何字符。"
            txt = llm_client._call_deepseek(prompt, max_tokens=800)
            data = _coerce_next_day_payload(txt)
            # normalize into Guest and attach ingredient_profiles mapping
            # normalize into Guest-like structure; we only care about weird_ingredients and profiles
            g = Guest(
                name='',
                personality='',
                main_ingredients=data.get('main_ingredients', []),
                weird_ingredients=[],
                constraints=data.get('constraints', []),
            )
            profiles = {}
            wi = data.get('weird_ingredients', [])
            for item in wi:
                if isinstance(item, dict) and 'name' in item:
                    nm = item['name']
                    g.weird_ingredients.append(nm)
                    taste = item.get('taste', {}) if isinstance(item.get('taste', {}), dict) else {}
                    texture = item.get('texture', {}) if isinstance(item.get('texture', {}), dict) else {}
                    # ensure numeric values
                    safe_taste = {}
                    safe_texture = {}
                    for k, v in taste.items():
                        try:
                            safe_taste[k] = min(1.0, max(0.0, float(v)))
                        except Exception:
                            pass
                    for k, v in texture.items():
                        try:
                            safe_texture[k] = min(1.0, max(0.0, float(v)))
                        except Exception:
                            pass
                    profiles[nm] = {'taste': safe_taste, 'texture': safe_texture}
                elif isinstance(item, str):
                    g.weird_ingredients.append(item)
            g.ingredient_profiles = profiles
            return g
        except Exception as exc:
            logger.exception("LLM next_day generation failed, falling back to local stub: %s", exc)

    # Fallback deterministic guest with ingredient_profiles
    base_weird = ["榴莲", "海带", "薄荷糖浆", "生鸡蛋"]
    count = num_weird if (isinstance(num_weird, int) and num_weird > 0) else len(base_weird)
    weirds = list(base_weird)
    # extend by variants if needed
    i = 1
    while len(weirds) < count:
        weirds.append(f"食材_{i}")
        i += 1

    g = Guest(
        name="李毒舌",
        personality="挑剔美食家",
        main_ingredients=["主食材A"],
        weird_ingredients=weirds,
        constraints=["必须是热菜", "必须能看出主食材", "不能浪费任何食材"],
    )
    profiles = {}
    for name in weirds:
        # simple deterministic profiles
        if '薄荷' in name:
            profiles[name] = {'taste': {'甜': 0.6}, 'texture': {'滑': 0.2}}
        elif '鸡蛋' in name or '生鸡蛋' in name:
            profiles[name] = {'taste': {'腥': 0.7}, 'texture': {'黏': 0.2}}
        elif '榴莲' in name:
            profiles[name] = {'taste': {'臭': 0.8}, 'texture': {'软': 0.5}}
        else:
            profiles[name] = {'taste': {'中性': 0.3}, 'texture': {}}
    g.ingredient_profiles = profiles
    return g


def llm_evaluate_text(dish_summary: dict, numeric_scores: dict) -> str:
    """生成带风格的点评文本：优先使用 LLM，失败时回退到本地模板。"""
    if llm_client.is_configured():
        try:
            return llm_client.evaluate_dish_via_llm(dish_summary, numeric_scores)
        except Exception as exc:
            logger.exception("LLM dish evaluation failed, falling back to local template: %s", exc)

    lines = [f"我看到了食材：{', '.join(dish_summary.get('used_ingredients',[]))}。"]
    lines.append("（模拟评价）这道菜在理念上很坚定，但结果令人绝望——我能闻到纸板和潮湿的回忆。")
    lines.append(f"数值判定（越高越好）: {json.dumps(numeric_scores, ensure_ascii=False)}")
    return "\n".join(lines)
