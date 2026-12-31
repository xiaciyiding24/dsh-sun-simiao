# dsh-sun-simiao

**Project links / 项目入口**: [Star this repository / 点 Star](https://github.com/xiaciyiding24/dsh-sun-simiao/stargazers) · [Download release package / 下载插件包](https://github.com/xiaciyiding24/dsh-sun-simiao/releases/download/v0.1.0/dsh-sun-simiao-0.1.0.tgz) · [Release notes / 版本说明](https://github.com/xiaciyiding24/dsh-sun-simiao/releases/tag/v0.1.0)


Runs structured TCM inquiry and report reading, delivers disease/pattern/Western-differential analysis with three medication-safety gates, and ships a 17-tool stdio MCP server.

十问歌结构化问诊与报告解读、辨病辨证与西医鉴别分析，含三道用药安全闸与 17 个 stdio MCP 工具。

For DeepSeek Harness · 适用于 DeepSeek Harness（技能插件 / skill plugin）。

## What it does · 能做什么

The plugin registers one agent skill, `sun-simiao`, with 4 workflows:

本插件注册一个 agent 技能 `sun-simiao`，内含 4 条工作流：

| Flow · 流程 | What it does · 做什么 |
|---|---|
| Inquire 问诊 | Chief complaint → OLD CARTS → Ten Questions → tongue guidance, completeness scorecard and 30 checklists. 主诉→现病史→十问歌→舌象，计分卡与 30 组核对表 · At most three questions per turn |
| Read 解读 | Three-tier reading of lab reports, tongue and skin photos with five-section template. 检查报告/舌象/皮损三档解读与五段模板 · Every reading maps to a reference range |
| Analyze 辨证 | Disease + pattern + Western-differential analysis with the reasoning chain and delivery card. 辨病+辨证+西医鉴别，证型推理链与方案交付卡 · Textbook-anchored; unverified formulas are refused |
| Safeguard 安全 | Three medication-safety gates, emergency red lines, 17 stdio MCP tools, follow-up tracking and KB sync. 三道用药安全闸、急诊红线、17 个 MCP 工具、复诊追踪与知识库同步 · Red line hit → stop online guidance, call 120 |

## Design rules · 设计原则

- Textbook-anchored: no fabricated formulas, dosages or lab values; uncertainty is refused, not guessed. 知识锚定统编教材与药典，不编方药与数值，未确证即拒答。
- Safety gates before advice: red-flag triage, incompatibility and pregnancy checks. 先过安全闸再谈方案：红线初筛、配伍禁忌、妊娠禁忌。
- Educational reference only, never a diagnosis or prescription; emergency red lines route to 120. 仅为教材知识参考，不构成诊断或处方，急诊红线引导 120。
- Family consultation records stay local; Dify credentials are user-supplied. 家庭接诊档案留在本机，Dify 凭证由用户配置。

## Plugin build optimizations · 本次插件化优化

- DSH tool mapping: file, search, shell, web and scheduling operations are routed to the harness tools in `references/dsh-integration.md`. 工具映射：文件、检索、命令行、网页与定时任务统一走 DSH 工具（见 `references/dsh-integration.md`）。
- Environment probe: `scripts/dsh_probe.py` checks Python, required scripts and output writability before a run, and prints a degradation hint as JSON. 环境探测：运行前检查 Python、关键脚本与输出目录可写性，并以 JSON 给出降级提示。
- Fixed output root `孙思邈问诊/` with an `index.md` catalog, plus a declared degradation matrix for unreachable sources. 固定输出根目录 `孙思邈问诊/` 与 `index.md` 索引，并为不可达数据源声明降级矩阵。
- Bilingual market metadata (`locale/en.json`, `locale/zh.json`), detail pages and preview artwork. 中英双语市场元数据、详情页与配图。

## Install · 安装

In DSH: open the plugin market and install **dsh-sun-simiao**, or run:

```bash
dsh plugin add dsh-sun-simiao
```

Requires DSH ≥ 0.3.0-rc.4 and Python 3.9+ for the bundled optional scripts (standard library only). No API keys, no runtime dependencies, no build scripts.

需要 DSH ≥ 0.3.0-rc.4；可选脚本需 Python 3.9+（仅标准库）。零配置、无 API Key、无运行时依赖、无构建脚本。

## Use · 使用

Just ask · 直接对 agent 说：

- 「最近总头晕，帮我问问」 → Structured inquiry with scorecard · 十问歌结构化问诊
- 「这张血常规帮我看看」 → Five-section report reading · 报告五段解读
- 「这个方子里的药有十八反吗」 → Herb compatibility gate · 十八反十九畏核查
- 「孕期能用这味药吗」 → Pregnancy contraindication gate · 妊娠禁忌核查
- 「复诊后效果怎么记」 → 0-10 outcome tracking and KB sync · 疗效追踪与知识库同步

The skill is also model-invocable: it loads automatically when your request matches its triggers. 技能同样可被模型自动调用：命中触发词时自动加载。

## Output · 落盘

All artifacts land in `孙思邈问诊/` inside your workspace · 所有产出写入工作区 `孙思邈问诊/`：

```
孙思邈问诊/
├── records/            # multi-member consultation records · 家庭成员接诊档案
├── reports/            # report reading notes · 报告解读记录
├── plans/              # delivery cards and follow-up tracking · 方案交付卡与复诊追踪
├── kb/                 # Obsidian / Dify / ima sync cache · 知识库同步缓存
└── index.md            # index of everything · 全部产出索引
```

## Structure · 仓库结构

```
index.js                       # cordis bundle entry: skill provider · 技能 provider 入口
cordis.patch.yml               # bundle layer declaration
skills/sun-simiao/    # SKILL.md + references/ + scripts/ + templates/
locale/{en,zh}.json            # market display metadata · 市场展示元数据
docs/                          # detail page + preview artwork · 详情页与配图
assets/                        # raster icon + light/dark preview PNG
screenshots.json               # storefront screenshots · 市场截图声明
icon.svg                       # plugin icon · 插件图标
```

## License

MIT © sun-simiao authors

[![](https://img.shields.io/badge/powered_by-dsh-4D6BFE?style=flat-square&logo=deepseek&logoColor=white)](https://github.com/deepseek-ai/deepseek-harness)
