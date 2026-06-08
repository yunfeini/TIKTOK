# 黑暗料理（原型）

这是一个反向烹饪原型工程，核心玩法为“认真做出难吃的菜”。

快速开始

1. 安装依赖（可选集成 OpenAI）:

```bash
pip install -r requirements.txt
```

2. 设置 OpenAI（若希望使用真实 LLM）:

```bash
# 使用 DEEPSEEK（首选）
export DEEPSEEK_API_KEY="你的_deepseek_api_key"
export DEEPSEEK_ENDPOINT="https://api.deepseek.example/v1/generate"
export DEEPSEEK_MODEL="模型名可选"
# Windows (cmd): set DEEPSEEK_API_KEY=你的_deepseek_api_key & set DEEPSEEK_ENDPOINT=https://api.deepseek.example/v1/generate

# 备选：OpenAI（如果你希望使用 OpenAI，保留此前方式）
# export OPENAI_API_KEY="你的_api_key"
```

3. 运行演示：

```bash
python -m dark_cooking.cli
```

说明

- 若未配置 OpenAI，系统使用本地存根（deterministic stub）。
- `dark_cooking/llm_client.py` 为与 OpenAI 的接口包装，`llm_stub.py` 会优先调用真实 LLM。
