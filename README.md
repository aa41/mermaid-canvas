# Mermaid Canvas Skill

一个可移植到 Claude Code、Codex、Cursor、OpenCode 的 Mermaid 分析、校验、生图与无限画布工作流。

它把 Mermaid 视为“语义合同”，把 GPT Image 2 生成图视为“视觉表现层”：先综合分析代码、上下文或 PRD，生成严谨 Mermaid；通过官方 Mermaid CLI 渲染 SVG 验证语法；得到用户明确确认后才允许生图；随后根据调整类型分别调用 `images/generations` 或 `images/edits`；最终把确认图片复制到任务的 `final-images/`。

## 已实现能力

- 分析代码、仓库上下文、PRD、接口说明和自然语言需求。
- 设计流程图、架构图、时序图、状态图、ER 图、类图、Journey、Timeline、Gantt、Mindmap 等 Mermaid 图。
- 通过 `@mermaid-js/mermaid-cli` 实际渲染 `diagram.svg`，用渲染成功作为语法合法性的硬条件。
- Mermaid SVG 完成后设置强制用户确认门；未确认无法调用图片 API。
- 独立配置 GPT Image 2 的 `base_url`、`model`、`api_key`、`api_key_env`、`size`、质量、格式、背景、超时和兼容服务商请求头。
- 首次生图与整体风格调整调用 `POST /images/generations`。
- 局部节点、颜色、强调、排版或蒙版区域调整调用 `POST /images/edits`。
- Mermaid 语义发生变化时强制返回 Mermaid 阶段，不允许只在图片层修改业务逻辑。
- 内置 16 种专业风格提示词，覆盖严肃、科研、学术、医疗、极简、活泼、二次元、Q 版、科幻、等距 3D、蓝图、国风、像素、水彩、深色高端、手绘工作坊。
- 每个任务使用“时间 + 描述”的独立目录，保留 Mermaid、SVG、提示词、图片版本、API 元数据和最终图片。
- 生成独立实现的本地无限画布 HTML，展示“输入 → Mermaid → 优化提示词 → 图片版本 → 最终图片”的关系。
- 启动本地 HTTP Server，支持缩放、平移、节点拖动、连线、缩略图和布局本地保存。
- 提供跨工具安装脚本、运行环境检查和无真实 API 消耗的端到端自测。

## 项目结构

```text
.
├── README.md
├── NOTICE.md
├── install.py
├── install.sh
└── mermaid-canvas/
    ├── SKILL.md
    ├── agents/openai.yaml
    ├── package.json
    ├── assets/
    │   ├── canvas/
    │   ├── config.example.json
    │   ├── mermaid.env.example
    │   ├── mermaid.config.json
    │   └── styles.json
    ├── references/
    └── scripts/
        └── mermaid_canvas.py
```

## 运行依赖

必需：

- Python 3.9 或更高版本。
- 能访问你配置的 OpenAI 或 OpenAI-compatible Images API。

Mermaid 严格校验需要：

- Node.js 20 或更高版本。
- `npx`，或者在技能目录执行过 `npm install`。
- Google Chrome、Chromium、Microsoft Edge，或者 Puppeteer 下载的 `chrome-headless-shell`。

Python CLI 只使用标准库，不要求安装 `openai`、`requests`、Flask 等 Python 包。当前机器若安装了 Codex App，CLI 也会尝试发现 Codex 自带的 Node/npm/npx；其他机器建议正常安装 Node.js。

## 一键安装

### 安装到所有工具的用户级目录

```bash
python3 install.py --targets all --scope user
```

已有旧版本时使用：

```bash
python3 install.py --targets all --scope user --force
```

如果希望每个安装副本都预装固定版本 Mermaid CLI：

```bash
python3 install.py --targets all --scope user --force --install-runtime
```

`--install-runtime` 会在每个目标目录执行 `npm install`，占用空间较大。通常不需要它，因为运行时会用固定版本 `npx @mermaid-js/mermaid-cli@11.16.0` 自动解析；也可只在实际使用的一个目标目录执行 `npm install`。

### 只安装到指定工具

```bash
python3 install.py --targets codex claude --scope user
python3 install.py --targets cursor,opencode --scope user
```

### 安装到某个项目

```bash
python3 install.py \
  --targets all \
  --scope project \
  --project /path/to/your-project
```

安装位置如下：

| 工具 | 用户级 | 项目级 |
| --- | --- | --- |
| Claude Code | `~/.claude/skills/mermaid-canvas` | `<project>/.claude/skills/mermaid-canvas` |
| Codex | `${CODEX_HOME:-~/.codex}/skills/mermaid-canvas` | `<project>/.agents/skills/mermaid-canvas` |
| Cursor | `~/.cursor/skills/mermaid-canvas` | `<project>/.cursor/skills/mermaid-canvas` |
| OpenCode | `${XDG_CONFIG_HOME:-~/.config}/opencode/skills/mermaid-canvas` | `<project>/.opencode/skills/mermaid-canvas` |

安装后重启对应工具或开启新会话。

## 通过自然语言安装

将本目录下载或复制到目标机器后，可直接对 Claude Code、Codex、Cursor 或 OpenCode 说：

```text
请安装当前目录中的 mermaid-canvas skill，同时支持 Claude Code、Codex、Cursor 和 OpenCode。
请执行 python3 install.py --targets all --scope user --force，完成后运行 doctor 检查；不要读取或打印我的 API Key。
```

只安装到当前项目时：

```text
请把当前目录中的 mermaid-canvas skill 安装到当前项目，目标为 claude、codex、cursor、opencode。
请执行 python3 install.py --targets all --scope project --project "$PWD" --force，并验证 SKILL.md 可被发现。
```

如果目标代理无法执行命令，手动把整个 `mermaid-canvas/` 目录复制到上表对应位置即可。

## 配置 GPT Image 2

每个工作区使用独立且私有的环境文件：

```text
<workspace>/.mermaid-canvas/.mermaid.env
```

初始化并在本机交互输入：

```bash
python3 /path/to/mermaid-canvas/scripts/mermaid_canvas.py \
  mermaid-env --workspace "$PWD" --init

python3 /path/to/mermaid-canvas/scripts/mermaid_canvas.py \
  mermaid-env --workspace "$PWD" --interactive
```

交互命令会依次询问 Base URL、Model、API Key、自动尺寸策略、Quality 等。API Key 使用隐藏输入，并尽量把 `.mermaid.env` 权限设置为 `0600`。

也可以通过参数写入（不建议把 API Key 直接写在 shell 历史中）：

```bash
python3 /path/to/mermaid-canvas/scripts/mermaid_canvas.py \
  mermaid-env \
  --workspace "$PWD" \
  --base-url "https://api.openai.com/v1" \
  --model "gpt-image-2" \
  --size auto \
  --size-policy standard \
  --size-fallback standard \
  --size-long-edge 1536 \
  --quality high \
  --output-format png \
  --background opaque
```

生成的 `.mermaid.env`：

```dotenv
MERMAID_CANVAS_BASE_URL=https://api.openai.com/v1
MERMAID_CANVAS_MODEL=gpt-image-2
MERMAID_CANVAS_API_KEY=
MERMAID_CANVAS_SIZE=auto
MERMAID_CANVAS_SIZE_POLICY=standard
MERMAID_CANVAS_SIZE_FALLBACK=standard
MERMAID_CANVAS_SIZE_LONG_EDGE=1536
MERMAID_CANVAS_QUALITY=high
MERMAID_CANVAS_OUTPUT_FORMAT=png
MERMAID_CANVAS_BACKGROUND=opaque
MERMAID_CANVAS_MODERATION=auto
MERMAID_CANVAS_INPUT_FIDELITY=high
MERMAID_CANVAS_TIMEOUT_SECONDS=600
```

复杂兼容服务请求头仍使用 `.mermaid-canvas/config.json` 和 `config --header KEY=VALUE`。真实进程环境变量优先级高于 `.mermaid.env`，`.mermaid.env` 高于 `config.json`。旧版 `.mermaid-canvas/.env` 会在首次读取时自动迁移。

还支持环境覆盖：

- `MERMAID_CANVAS_API_KEY`
- `MERMAID_CANVAS_BASE_URL`
- `MERMAID_CANVAS_MODEL`
- `MERMAID_CANVAS_SIZE`
- `MERMAID_CANVAS_SIZE_POLICY`
- `MERMAID_CANVAS_SIZE_FALLBACK`
- `MERMAID_CANVAS_SIZE_LONG_EDGE`
- `MERMAID_CANVAS_NODE`
- `MERMAID_CANVAS_NPX`
- `MERMAID_CANVAS_BROWSER`
- `PUPPETEER_EXECUTABLE_PATH`
- `MERMAID_CANVAS_ENV_FILE`

## 自动选择横屏、竖屏或方形尺寸

默认不再把尺寸写死为横屏，而是使用：

```dotenv
MERMAID_CANVAS_SIZE=auto
MERMAID_CANVAS_SIZE_POLICY=standard
MERMAID_CANVAS_SIZE_FALLBACK=standard
MERMAID_CANVAS_SIZE_LONG_EDGE=1536
```

CLI 会读取 Mermaid CLI 生成的 `diagram.svg` 的 `viewBox`：

- 宽高比 `>= 1.15`：`1536x1024` 横屏；
- 宽高比 `<= 0.87`：`1024x1536` 竖屏；
- 中间区间：`1024x1024` 方形。

这种 `standard` 策略最适合 OpenAI-compatible 中转服务，因为很多中转只接受三种标准尺寸。可以在生图前查看本任务的选择结果，不会发起 API 请求：

```bash
python3 "$CLI" recommend-size --task "$TASK"
```

若直连服务明确支持任意尺寸，可改为 `MERMAID_CANVAS_SIZE_POLICY=adaptive`。此时会按 SVG 比例计算尺寸、把宽高舍入到 16 的倍数，并把极端比例限制在 `1:3` 到 `3:1`。如果中转服务以 HTTP 400/422 拒绝自适应尺寸，CLI 会自动重试对应方向的标准尺寸。

若某个中转服务尺寸能力不稳定，可使用以下两种固定方案：

- 只固定回退：`MERMAID_CANVAS_SIZE_FALLBACK=1536x1024`；
- 完全关闭自动选择：`MERMAID_CANVAS_SIZE=1536x1024`。

## GPT Image 2 接口规则

默认模型为 `gpt-image-2`，也可以配置固定版本 `gpt-image-2-2026-04-21`。

当前实现按官方 OpenAPI / OpenAI Python SDK 的 Images 接口约束处理：

- 首图和整体风格调整：`POST <base_url>/images/generations`，JSON 请求。
- 局部或蒙版调整：`POST <base_url>/images/edits`，multipart 请求。
- GPT Image 模型默认返回 `data[].b64_json`；兼容代理若返回 `data[].url` 也可下载。
- `gpt-image-2` 支持任意 `WIDTHxHEIGHT`，但宽高都应为 16 的倍数、比例在 1:3 到 3:1 之间，并受服务端像素和边长上限约束；高于 `2560x1440` 属于实验范围，文档给出的最大分辨率包络为 `3840x2160`。
- `gpt-image-2` 不支持透明背景，使用 `opaque` 或 `auto`。
- 图片编辑默认使用 `input_fidelity=high`。
- 编辑输入支持 PNG、WebP、JPEG；可选 mask 必须为 PNG。

兼容服务可通过 `base_url`、自定义 `model` 和重复的 `--header KEY=VALUE` 配置。例如：

```bash
python3 /path/to/mermaid-canvas/scripts/mermaid_canvas.py config \
  --workspace "$PWD" \
  --base-url "https://provider.example/v1" \
  --model "provider-image-model" \
  --header "X-Provider-Project=my-project"
```

## 标准使用流程

正常情况下无需手工执行全部命令，代理读取 `SKILL.md` 后会完成分析、写 Mermaid、运行校验，并在两个关键节点向用户请求确认。下面的命令便于调试或独立使用。

### 1. 创建任务

```bash
CLI=/path/to/mermaid-canvas/scripts/mermaid_canvas.py

TASK=$(python3 "$CLI" init \
  --workspace "$PWD" \
  --description "订单支付时序图" \
  --input-file ./payment-prd.md)
```

短需求也可直接传递：

```bash
TASK=$(python3 "$CLI" init \
  --workspace "$PWD" \
  --description "登录流程" \
  --request "用户使用短信验证码登录，需要覆盖频控、验证码错误和账户冻结。")
```

### 2. 编写并校验 Mermaid

把 Mermaid 写入 `$TASK/diagram.mmd`，审查记录写入 `$TASK/diagram.review.md`，然后执行：

```bash
python3 "$CLI" set-mermaid --task "$TASK" --file "$TASK/diagram.mmd"
python3 "$CLI" validate --task "$TASK"
```

成功后得到：

- `$TASK/diagram.svg`
- `$TASK/diagram.validation.json`

此时代理必须展示 Mermaid 和 SVG，询问用户是否调整。SVG 渲染成功只代表语法合法，不代表业务逻辑一定正确。

### 3. 用户确认 Mermaid

```bash
python3 "$CLI" confirm-mermaid --task "$TASK" --yes
```

CLI 会锁定当前 `diagram.mmd` 的 SHA-256。后续若文件变化，图片命令会拒绝执行，直到重新校验和确认。

### 4. 展示并确认内置风格

生图前必须先向用户展示内置风格，不能静默使用默认风格：

```bash
python3 "$CLI" styles
```

用户明确选择后锁定风格：

```bash
python3 "$CLI" confirm-style \
  --task "$TASK" \
  --style scientific-research \
  --yes
```

Mermaid 确认和风格确认是两个独立门禁。`generate` 与 `restyle` 的 `--style` 如果没有确认或与已确认风格不一致，CLI 会拒绝调用图片 API。

### 5. 首次生图

```bash
python3 "$CLI" generate \
  --task "$TASK" \
  --style scientific-research \
  --extra "中文标签，适合技术评审投屏"
```

生成文件位于：

```text
$TASK/prompts/prompt-v001.md
$TASK/prompts/prompt-v001.json
$TASK/images/image-v001.png
$TASK/images/image-v001.json
```

### 6. 用户复核图片并选择调整方式

整体风格、配色介质或整体构图变化使用 `restyle`，它仍调用 `images/generations`：

```bash
python3 "$CLI" confirm-style \
  --task "$TASK" \
  --style anime-cel \
  --yes

python3 "$CLI" restyle \
  --task "$TASK" \
  --style anime-cel \
  --feedback "保留严谨布局，降低角色元素占比"
```

局部节点、强调色、标签、间距或蒙版区域变化使用 `edit`，它调用 `images/edits`：

```bash
python3 "$CLI" edit \
  --task "$TASK" \
  --instruction "只给支付重试节点增加琥珀色描边，其他内容完全不变"
```

带蒙版：

```bash
python3 "$CLI" edit \
  --task "$TASK" \
  --instruction "只调整蒙版区域中的数据库图标" \
  --mask ./mask.png
```

如果用户要求增加节点、删除步骤、修改箭头、改变时序、调整状态或业务分支，必须重新修改 Mermaid，不应调用图片编辑来掩盖语义变更。

### 6. 最终确认和导出

```bash
python3 "$CLI" confirm-image --task "$TASK" --yes
python3 "$CLI" finalize --task "$TASK"
```

最终图片会复制到：

```text
$TASK/final-images/
```

同时生成 `$TASK/FINAL.md`，CLI 会输出最终图片和目录的绝对路径。

## 内置风格

查看风格列表：

```bash
python3 "$CLI" styles
```

JSON 详情：

```bash
python3 "$CLI" styles --json
```

目前包含：

| Key | 中文 | 典型场景 |
| --- | --- | --- |
| `serious-enterprise` | 严肃企业 | 企业架构、治理、金融、合规 |
| `scientific-research` | 科研论文 | 实验流程、算法、科研系统 |
| `academic-publication` | 学术出版 | 教材、论文、会议演示 |
| `medical-clinical` | 医疗临床 | 临床路径、患者旅程、医疗系统 |
| `minimal-editorial` | 极简编辑 | 战略图、产品叙事、编辑设计 |
| `playful-vibrant` | 活泼明快 | 教育、社区、产品引导 |
| `anime-cel` | 二次元赛璐璐 | 游戏系统、创作者工具、年轻产品 |
| `chibi-kawaii` | Q 版可爱 | 新手教程、家庭与生活方式产品 |
| `cyberpunk-sci-fi` | 赛博科幻 | AI、安全、分布式系统 |
| `isometric-3d` | 等距 3D | 基础设施、部署、平台生态 |
| `blueprint-technical` | 工程蓝图 | 工程、硬件、协议、规格说明 |
| `chinese-ink` | 国风水墨 | 文化产品、知识图谱、战略叙事 |
| `retro-pixel` | 复古像素 | 游戏逻辑、开发者工具、复古计算 |
| `watercolor` | 水彩插画 | 服务设计、教育、可持续主题 |
| `dark-luxury` | 深色高端 | 高端发布、管理层演示 |
| `hand-drawn-workshop` | 手绘工作坊 | 工作坊、复盘、产品发现 |

每个风格都包含“不可改动 Mermaid 拓扑、标签、箭头和分组”的约束，避免只有画风而缺少图表严谨性。

## 工作目录与版本记录

每个工作区使用：

```text
<workspace>/.mermaid-canvas/
├── .mermaid.env
├── config.json
└── YYYYMMDD-HHMMSS-description/
    ├── request.md
    ├── diagram.mmd
    ├── diagram.review.md
    ├── diagram.svg
    ├── diagram.validation.json
    ├── task.json
    ├── prompts/
    ├── images/
    ├── final-images/
    ├── logs/
    └── canvas/
```

每次生图或编辑都会创建新版本，不覆盖旧图。`task.json` 记录操作类型、父版本、风格、用户反馈、提示词文件、响应元数据和当前状态。

状态门如下：

```text
mermaid_draft
  -> mermaid_pending_confirmation
  -> mermaid_confirmed
  -> image_review
  -> image_confirmed
  -> finalized
```

## 无限画布与 HTTP 展示

重新生成画布：

```bash
python3 "$CLI" build-canvas --task "$TASK"
```

后台启动 HTTP Server 并自动打开浏览器：

```bash
python3 "$CLI" serve --task "$TASK"
```

不自动打开浏览器：

```bash
python3 "$CLI" serve --task "$TASK" --no-open --port 8765
```

前台运行：

```bash
python3 "$CLI" serve --task "$TASK" --foreground
```

停止后台 Server：

```bash
python3 "$CLI" stop-server --task "$TASK"
```

画布为纯静态 HTML/CSS/JavaScript，不依赖 React、Vite 或外部 CDN。它会显示：

- 原始输入上下文；
- Mermaid SVG 与源码；
- 每一版优化提示词；
- 每一版生成或编辑图片；
- `generations` / `edits` 关系；
- 用户最终确认图片。

## 运行检查

环境检查：

```bash
python3 "$CLI" doctor --workspace "$PWD"
```

严格要求 Mermaid 运行时可用：

```bash
python3 "$CLI" doctor --workspace "$PWD" --strict
```

安装固定 Mermaid CLI：

```bash
cd /path/to/installed/mermaid-canvas
PUPPETEER_SKIP_DOWNLOAD=true npm install --no-audit --no-fund
```

上面的写法适用于机器已经安装 Chrome、Chromium 或 Edge 的情况。若没有系统浏览器，直接运行 `npm install` 让 Puppeteer下载浏览器，或执行下一条命令。

如果机器没有 Chrome、Chromium 或 Edge，再安装 Puppeteer 浏览器：

```bash
npx puppeteer browsers install chrome-headless-shell
```

Skill 结构验证：

```bash
python3 /path/to/skill-creator/scripts/quick_validate.py ./mermaid-canvas
```

在 Codex 环境中，`skill-creator` 通常位于 `${CODEX_HOME:-~/.codex}/skills/.system/skill-creator/`。

## 安全说明

- 优先使用环境变量保存 API Key。
- CLI 输出配置时会隐藏明文 `api_key`。
- Key 不会写入提示词、任务状态、画布 HTML 或图片元数据。
- `.mermaid.env` 和 `extra_headers` 可能包含服务商敏感字段；不要提交 `.mermaid-canvas/.mermaid.env` 或包含敏感值的 `config.json`。
- `.gitignore` 已默认忽略工作区 `.mermaid-canvas/` 和 `node_modules/`。
- 本地 Server 默认绑定 `127.0.0.1`。只有明确需要局域网访问时才使用 `--host 0.0.0.0`，并自行处理访问控制。
- Mermaid 配置使用 `securityLevel: strict`，并禁止 skill 工作流接受 Mermaid `click` 动作。

## 更新与卸载

从新版本目录覆盖安装：

```bash
python3 install.py --targets all --scope user --force
```

卸载：

```bash
python3 install.py --targets all --scope user --uninstall
```

卸载技能不会删除各项目中的 `.mermaid-canvas/` 任务成果。

## 常见问题

### `Mermaid CLI is unavailable`

安装 Node.js 20+，确认 `node` 与 `npx` 在 PATH，然后执行：

```bash
cd /path/to/installed/mermaid-canvas
PUPPETEER_SKIP_DOWNLOAD=true npm install
npx puppeteer browsers install chrome-headless-shell
python3 scripts/mermaid_canvas.py doctor --strict
```

### Mermaid CLI 首次运行很慢

`npx` 首次需要下载固定版本。已有系统 Chrome/Chromium/Edge 时，CLI 会把其可执行路径交给 Mermaid CLI；没有系统浏览器时还需下载 Puppeteer 浏览器。执行一次本地 `npm install` 可让后续校验直接使用 `node_modules/.bin/mmdc`。

### SVG 能生成，但图的业务逻辑仍不正确

SVG 只证明 Mermaid 语法可渲染。检查 `diagram.review.md`，重新核对边界、箭头方向、分支、失败路径、时序、重试和假设，然后让用户确认。

### 生图提示透明背景错误

`gpt-image-2` 不支持透明背景。执行：

```bash
python3 "$CLI" mermaid-env --workspace "$PWD" --background opaque
```

### 兼容服务返回 URL 而不是 base64

CLI 支持 `data[].url`。为避免向第三方图片地址泄露 Key，只有当图片 URL 与 `base_url` 主机一致时才附加 Authorization。

### 图片调整到底用 generation 还是 edit

- 整体视觉语言、风格、介质、全局构图：`restyle` / `images/generations`。
- 当前图为正确基础，只改局部外观或蒙版区域：`edit` / `images/edits`。
- 节点、边、状态、角色、时序、业务规则变化：修改 Mermaid，重新验证和确认。

## 参考与版权说明

- 风格分类参考了 [YouMind-OpenLab/awesome-gpt-image-2](https://github.com/YouMind-OpenLab/awesome-gpt-image-2) 的社区分类，原项目采用 CC BY 4.0。本项目内置提示词为面向 Mermaid 图表重新编写的原创模板，归属说明见 [NOTICE.md](NOTICE.md)。
- 无限画布工作流和展示概念参考了 [basketikun/infinite-canvas](https://github.com/basketikun/infinite-canvas)。该项目采用 AGPL-3.0；本项目没有复制它的源码、资源、品牌或 UI 实现，而是使用无依赖的独立 HTML/CSS/JavaScript 实现。
- GPT Image 2 模型名和 Images API 字段依据实现时的 [OpenAI OpenAPI](https://github.com/openai/openai-openapi) 与 [openai-python](https://github.com/openai/openai-python) 生成接口核对。

在对外分发或商业使用前，请为本项目选择并补充你希望采用的项目许可证，同时保留 `NOTICE.md` 中的第三方归属。
