import os
import json
from typing import Any
from .models import Guest
from openai import OpenAI
import requests


def is_configured() -> bool:
    """优先判断 DEEPSEEK 配置是否可用；若不可用，可扩展为检测其他提供商。"""
    return bool(os.getenv('DEEPSEEK_API_KEY') or os.getenv('OPENAI_API_KEY') or os.getenv('DEEPSEEK_FALLBACK_API_KEY'))


def _extract_json_payload(text: str) -> str:
    """兼容模型返回 ```json fenced block 或夹带说明文本的情况。"""
    if not isinstance(text, str):
        raise ValueError('LLM response is not a string')
    stripped = text.strip()
    if not stripped:
        raise ValueError('LLM response is empty')
    if stripped.startswith('```'):
        lines = stripped.splitlines()
        if lines and lines[0].startswith('```'):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith('```'):
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()

    decoder = json.JSONDecoder()
    starts = []
    obj_start = stripped.find('{')
    arr_start = stripped.find('[')
    if obj_start != -1:
        starts.append(obj_start)
    if arr_start != -1:
        starts.append(arr_start)

    for start in sorted(starts):
        try:
            payload, _ = decoder.raw_decode(stripped[start:])
            return json.dumps(payload, ensure_ascii=False)
        except json.JSONDecodeError:
            continue

    return stripped


def _extract_text_from_response_payload(payload: Any) -> str:
    if isinstance(payload, str):
        return payload
    if isinstance(payload, list):
        parts = []
        for item in payload:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get('text'), str):
                parts.append(item['text'])
            elif hasattr(item, 'text') and isinstance(item.text, str):
                parts.append(item.text)
        return "\n".join(parts).strip()
    return ""


def _call_deepseek(prompt: str, max_tokens: int = 400) -> str:
    """使用 OpenAI SDK 调用 DeepSeek（优先），若失败则回退到 requests。

    该实现参考示例：
    client = OpenAI(api_key=os.environ.get('DEEPSEEK_API_KEY'), base_url=os.environ.get('DEEPSEEK_ENDPOINT'))
    response = client.chat.completions.create(...)
    """
    api_key = os.getenv('DEEPSEEK_API_KEY') or os.getenv('OPENAI_API_KEY') or os.getenv('DEEPSEEK_FALLBACK_API_KEY')
    endpoint = os.getenv('DEEPSEEK_ENDPOINT') or os.getenv('OPENAI_BASE_URL') or 'https://api.deepseek.com'
    if not api_key:
        raise RuntimeError('DEEPSEEK_API_KEY not set')

    model = os.getenv('DEEPSEEK_MODEL') or os.getenv('OPENAI_MODEL') or 'deepseek-chat'
    temperature = float(os.getenv('DEEPSEEK_TEMPERATURE', '0.8'))
    endpoint = endpoint.rstrip('/')

    try:
        client = OpenAI(api_key=api_key, base_url=endpoint)
        request_body = {
            'model': model,
            'messages': [
                {"role": "system", "content": ""},
                {"role": "user", "content": prompt},
            ],
            'max_tokens': max_tokens,
            'stream': False,
            'temperature': temperature,
        }
        reasoning_effort = os.getenv('DEEPSEEK_REASONING_EFFORT')
        if reasoning_effort:
            request_body['reasoning_effort'] = reasoning_effort
        if os.getenv('DEEPSEEK_THINKING'):
            request_body['extra_body'] = {"thinking": {"type": os.getenv('DEEPSEEK_THINKING')}}
        response = client.chat.completions.create(**request_body)

        # 优先尝试从 SDK 响应对象中提取 message 文本
        if hasattr(response, 'choices') and len(response.choices) > 0:
            choice = response.choices[0]
            # OpenAI SDK 可能返回结构化 choice.message.content
            if hasattr(choice, 'message') and getattr(choice.message, 'content', None):
                content = _extract_text_from_response_payload(choice.message.content)
                if content:
                    return content
            # 或者直接有 text 字段
            if hasattr(choice, 'text') and choice.text:
                return choice.text

        # 最后回退为字符串化的响应
        return str(response)

    except Exception:
        # 回退到原先的 HTTP 请求方式以保持兼容性
        headers = {
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
        }
        body = {
            'model': model,
            'messages': [
                {'role': 'system', 'content': ''},
                {'role': 'user', 'content': prompt},
            ],
            'max_tokens': max_tokens,
            'temperature': temperature,
        }
        url = endpoint if endpoint.endswith('/chat/completions') else f'{endpoint}/chat/completions'
        resp = requests.post(url, headers=headers, json=body, timeout=30)
        resp.raise_for_status()
        j = resp.json()
        if isinstance(j, dict):
            if isinstance(j.get('choices'), list) and len(j['choices']) > 0:
                c = j['choices'][0]
                if isinstance(c, dict):
                    msg = c.get('message')
                    if isinstance(msg, dict):
                        content = _extract_text_from_response_payload(msg.get('content'))
                        if content:
                            return content
                    delta = c.get('delta')
                    if isinstance(delta, dict):
                        content = _extract_text_from_response_payload(delta.get('content'))
                        if content:
                            return content
            if 'output' in j and isinstance(j['output'], str):
                return j['output']
            if 'text' in j and isinstance(j['text'], str):
                return j['text']
            if 'choices' in j and isinstance(j['choices'], list) and len(j['choices']) > 0:
                c = j['choices'][0]
                if isinstance(c, dict) and 'text' in c:
                    return c['text']
                if isinstance(c, str):
                    return c
        return resp.text


def generate_guest_via_llm() -> Guest:
    prompt = (
        "请生成一个游戏客人的 JSON，字段：name, personality, main_ingredients (字符串数组), "
        "weird_ingredients (字符串数组), constraints (字符串数组)。语言用中文。\n"
        "注意：这是一个外星求生背景，请在 `main_ingredients` 和 `weird_ingredients` 中提供尽可能富有想象力的外星食材名称。\n"
        "- 至少提供8个富有创造力的食材名称（可包含复合词、拟声词或带有短描述），其中至少3个必须非常奇特/异形化。\n"
        "- 对每个奇特食材可在名字后用括号做1-2句简短描述。\n"
        "不要输出多余文字，仅返回严格符合字段要求的 JSON。"
    )
    txt = _call_deepseek(prompt)
    data = json.loads(_extract_json_payload(txt))
    return Guest(
        name=data.get('name', '神秘客人'),
        personality=data.get('personality', '未知'),
        main_ingredients=data.get('main_ingredients', []),
        weird_ingredients=data.get('weird_ingredients', []),
        constraints=data.get('constraints', []),
    )


def evaluate_dish_via_llm(dish_summary: dict, numeric_scores: dict) -> str:
    prompt = (
        "你是一个和我一起在外星坠毁幸存下来的小女孩。为了活下去，我们每天都要试吃这些奇怪的食物。\n"
        "请始终用小女孩第一人称口吻说话，语气可以天真、直接、挑剔一点，但核心是在评价这道菜我敢不敢吃、吃了会不会更容易活下去。\n"
        "请根据以下结构化摘要和数值评分，用中文生成一小段评价：先说我看到或闻到的最明显问题，再给出 1 到 2 句小女孩式结论。\n"
        "只返回纯文本，不要返回 JSON，不要加标题。\n\nSUMMARY:\n{summary}\n\nSCORES:\n{scores}"
    ).format(summary=json.dumps(dish_summary, ensure_ascii=False), scores=json.dumps(numeric_scores, ensure_ascii=False))
    txt = _call_deepseek(prompt, max_tokens=300)
    return txt


def score_dish_via_llm(dish_summary: dict, numeric_scores: dict = None) -> tuple[int, dict]:
    """使用 LLM 从小女孩视角对菜品打分，返回 (score:int 0-100, breakdown:dict)。

    固定前缀背景（必用）：
    - 你是一个和我（叙述者）一起在外星坠毁幸存下来的小女孩。
    - 为了活下去，你每天搜集奇怪的外星食材烹饪，并用自己的主观感受评分，目的是尽量选出能让你们活下去的食物。
    - 请始终以小女孩视角、天真但谨慎的语气进行判断。评分范围0-100，越高越好（100最高）。

    返回要求：只输出一个 JSON 对象，含字段 `score` (整数)、`breakdown` (映射，可以含 taste/texture/smell/appearance/completion 等) 和可选 `note` 简短点评。
    """
    try:
        prefix = (
            "你是一个和我一起在外星坠毁幸存下来的小女孩。为了活下去，我们每天要搜集外星食材烹饪。\n"
            "每次评分请牢记：你要以小女孩的视角评分，尽量鼓励能提高我们存活率的菜品。评分越高越好（100 最好）。\n"
        )

        body = {
            'summary': dish_summary,
            'numeric_scores': numeric_scores or {}
        }
        prompt = (
            prefix
            + "下面是结构化摘要和（可选）数值评分，请基于这些信息给出最终评分和分项说明，返回严格的 JSON：{\"score\": int, \"breakdown\": {...}, \"note\": \"短点评\"}\n\nDATA:\n"
            + json.dumps(body, ensure_ascii=False)
        )
        txt = _call_deepseek(prompt, max_tokens=300)
        # 尝试解析为 JSON
        j = json.loads(_extract_json_payload(txt))
        score = int(j.get('score', 0))
        breakdown = j.get('breakdown', {}) if isinstance(j.get('breakdown', {}), dict) else {}
        return max(0, min(100, score)), breakdown
    except Exception:
        # 若 LLM 路径失败，返回 (-1, {}) 由调用者处理回退
        return -1, {}
