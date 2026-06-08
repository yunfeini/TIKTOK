H5 游戏（暗黑烹饪）

快速说明

- 打开 `index.html` 可在浏览器中运行这个小游戏。它是一个静态前端，演示如何选择食材并应用烹饪操作。图像目前为占位 SVG，后续可替换为文生图生成的图片。

本地运行

1. 进入目录：

```bash
cd TIKTOK/web_game
```

2. 使用简单静态服务器运行（推荐）：

```bash
python -m http.server 8000
# 然后在浏览器打开 http://localhost:8000
```

使用内置后端（FastAPI）运行完整体验：

1. 从项目根运行（确保安装了 `requirements.txt` 中的依赖）：

```bash
# 在工作区根 (含 TIKTOK 包) 下运行
uvicorn backend.app:app --reload --port 8000
```

2. 打开浏览器访问： http://localhost:8000

接口示例（curl）：

```bash
curl -X POST http://localhost:8000/api/make_dish -H "Content-Type: application/json" -d '{"ingredients":["榴莲","海带"], "steps":[{"action":"切","targets":["榴莲"]}]}'
```

说明：后端会调用项目里的 `dark_cooking` 模块，返回 `summary` 与评分结果。

集成后端（可选）

- 前端已经在 `app.js` 中注释了一个示例 POST 到 `/api/make_dish` 的位置。
- 后端应接受 JSON: `{ ingredients:["榴莲",...], steps:[{action:'切', targets:['榴莲']}] }` 并返回菜品结构化摘要。

后续改进建议

- 使用文生图服务把 `assets/` 中的占位图片替换成高质量渲染图。
- 添加动画、拖拽排列菜品、响应式 UI 优化。
- 将前端与 `dark_cooking` Python 模块通过轻量 Flask/FastAPI 接口集成。
