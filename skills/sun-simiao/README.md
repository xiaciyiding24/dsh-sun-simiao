# 孙思邈 · 中西医结合问诊助手（sun-simiao）v1.4.0

> 以唐代药王孙思邈命名的中医智能问诊 skill。具备中医药大学优秀毕业生级别的系统知识 + 西医临床诊断思维，
> 通过对话式问诊与检查报告解读，中西医结合地分析病症并给出治疗参考。
> **所有内容基于统编教材与药典，不构成诊断或处方；内置急诊红线分诊，安全第一。**
> **v1.1.0 看诊强化**：问诊完整度计分卡（<7 分不出结论）、30 组病症确认核对表、自评量表初筛包、
> 方案交付卡、复诊 0–10 分疗效追踪、就诊摘要一键导出（`export`）与复评结果回写（`outcome`）。
> **v1.2.0 知识库维护**：`scripts/kb_sync.py` 一键把知识库同步到 **Obsidian**（双链+索引 MOC）、
> **Dify**（Dataset API 自动建库 upsert）、**ima**（导入包+客户端导入指引）。
> **v1.3.0 MCP Server**：`scripts/mcp_server.py` 以 stdio JSON-RPC 暴露 14 个结构化工具，让 Agent 通过
> MCP 协议直接调用知识库检索、中药/方剂速查、症状路由、急诊红线、相互作用核查、量表计分与接诊档案。
> **v1.4.0 用药安全闸**：新增 3 个工具（共 17 个）——`scan_red_flags` 主诉红线初筛（识别数值阈值与"无胸痛"等否定语境）、
> `check_herb_compatibility` 十八反十九畏核查（支持炮制/品种别名）、`check_pregnancy_safety` 妊娠禁用/慎用核查（附知识库行号出处）。

## 能做什么

| 能力 | 说明 |
|---|---|
| 对话式问诊 | 主诉 → OLD CARTS 现病史 → 十问歌全身采集 → 舌象拍照引导；每轮 ≤3 问，不确定即追问 |
| 报告解读 | 上传化验单/影像/心电/内镜/病理报告照片，逐项对照参考区间，输出"可随访/需专科/需急诊"三档结论 |
| 中西结合分析 | 辨病（中医病名+西医疾病谱）→ 辨证推理链（脏腑/六经/卫气营血/三焦/体质）→ 西医鉴别与红旗排除 |
| 治疗建议 | 治法-经典方（真实组成，药典剂量口径）-中成药-家庭穴位保健-食疗药膳-生活调护双轨方案 |
| 安全分诊 | 卒中/ACS/急腹症/宫外孕/危急值等"立即急诊"清单，命中即终止线上调理并引导 120 |
| 覆盖科室 | 外感热病+心肺脾胃肝肾气血津液肢体经络内科十一系+妇科+儿科+外科皮肤+五官+针灸外治+九体质调理 |
| 接诊档案 | `scripts/consult_record.py` 多家庭成员建档、历次问诊、复评提醒与复诊对比 |

## 快速开始

在支持本 skill 的对话环境中直接说：

- `我不舒服，帮我梳理一下` —— 进入结构化问诊
- `帮我看看这张血常规/CT报告`（附照片/PDF） —— 进入报告解读
- `我是寒湿体质吗？给个调理方案` —— 九体质辨识+调理
- `我现在的药和中药能一起吃吗` —— 中西药相互作用核查（22 文件清单）

命令行档案工具（零依赖，Python ≥3.8）：

```bash
python scripts/consult_record.py new --who 母亲 --sex F --birth 1958 --note "高血压服药"
python scripts/consult_record.py log --who 母亲 --symptoms "胃脘隐痛3月，喜温喜按" \
    --tongue "舌淡苔白" --pattern "脾胃虚寒（参考）" --plan "香砂六君子思路，已嘱面诊" --review 5d
python scripts/consult_record.py review --who 母亲     # 复诊时调取历史对比
python scripts/consult_record.py remind                # 到期待复评清单
python scripts/consult_record.py list
```

知识库三平台维护（v1.2.0）：

```bash
# Obsidian：在你的 vault 里生成带 YAML frontmatter/标签/[[双链]]索引的"孙思邈中医知识库"目录
python scripts/kb_sync.py obsidian --vault "D:/我的vault"          # 本地改过的文件默认不覆盖，--force 才覆盖

# Dify：密钥只走环境变量（在 Dify【知识库→API】创建 Dataset API key），自动建库/更新
export DIFY_BASE_URL=https://api.dify.ai/v1      # 自建版填 http://<host>/v1
export DIFY_API_KEY=dataset-xxxx
python scripts/kb_sync.py dify --dry-run         # 预览将同步的文件
python scripts/kb_sync.py dify                   # upsert 全部文档到「孙思邈中医知识库」

# ima：腾讯 ima 客户端暂无公开上传 API，生成整理好的导入包后在客户端手动导入
python scripts/kb_sync.py ima --out outputs/ima导入包
python scripts/kb_sync.py status                 # 查看三端配置与知识库规模
```

MCP Server（v1.4.0，供支持 MCP 的 Agent 结构化调用，零依赖 stdio）：

```bash
python scripts/mcp_server.py --selftest           # 进程内自检（11 项）
# 在 MCP 客户端配置里注册为 stdio server：command=python args=[.../scripts/mcp_server.py]
```

| 工具 | 作用 |
|---|---|
| kb_list / kb_search / kb_read_file | 知识库 26 篇的浏览、全文检索、按关键词取上下文 |
| lookup_herb / lookup_formula | 中药性味剂量、经典方组成主治（教材口径，未确证即拒答不编造） |
| get_triage | 调取急诊红线全文（接诊第一步） |
| **scan_red_flags** | **v1.4.0：主诉文本→L3 急诊 / L2 面诊 / L1 初筛；识别血压心率发热天数等数值阈值与否定语境；阴性不代表安全** |
| route_symptoms | 症状域 → 应读 references 文件路由 |
| check_interactions | 在用药物对照 22 清单查相互作用 |
| **check_herb_compatibility** | **v1.4.0：十八反十九畏核查（05 第二十节），"法半夏/川贝母"等别名可识别** |
| **check_pregnancy_safety** | **v1.4.0：读取 05 药表 🚫禁用/⚠️慎用 标记并附行号出处；未标注≠安全** |
| scale_score | PHQ-2/GAD-2/NRS/STOP-BANG 初筛计分与处置指引 |
| record_new/log/review/list/remind | 复用 consult_record 的接诊档案管理 |

## 目录结构

```
sun-simiao/
├── SKILL.md                        # 角色+六阶段工作流+知识路由表
├── references/                     # 知识库 26 篇（教材锚定，速查表格式）
│   ├── 01-inquiry-protocol.md      #   问诊协议：十问歌/OLD CARTS/舌象采集
│   ├── 02-safety-triage.md         #   急诊红线与分诊（最高优先级）
│   ├── 03-tcm-foundations.md       #   中医基础：脏腑/病因/舌脉速查/八纲
│   ├── 04-pattern-identification.md#   辨证体系：六经/卫气营血/三焦/气血津液
│   ├── 05-materia-medica.md        #   中药速查（药典剂量口径，毒性/妊娠标记）
│   ├── 06-classic-formulas.md      #   经典方速查（教材真实组成，严禁虚构）
│   ├── 07~14-*.md                  #   中医内科：外感热病+肺/脾胃/心/肝胆/肾/气血津液/肢体经络
│   ├── 15~18-*.md                  #   妇科/儿科/外科皮肤/五官口腔
│   ├── 19-acupuncture-moxibustion.md # 针灸腧穴与家庭外治安全边界
│   ├── 20-western-medicine.md      #   西医问诊/鉴别诊断/慢病路径
│   ├── 21-report-reading.md        #   检验检查报告解读+危急值
│   ├── 22-integrated-treatment.md  #   中西医结合方案卡+药物相互作用
│   ├── 23-diet-lifestyle.md        #   食疗药膳/四季养生/睡眠运动
│   ├── 24-constitution.md          #   九种体质辨识与调理（ZYYXH/T157-2009）
│   ├── 25-case-examples.md         #   完整接诊示例对话
│   └── 26-consult-checklists.md    #   问诊计分卡/病症确认核对表/量表包/交付卡/疗效追踪
├── scripts/consult_record.py       # 接诊档案 CLI：new/log/review/show/export/outcome/list/remind（stdlib）
├── scripts/kb_sync.py              # 知识库维护：obsidian/dify/ima/status（stdlib，Dify 凭证走环境变量）
├── scripts/mcp_server.py           # MCP Server（stdio JSON-RPC，17 工具含 3 道安全闸，stdlib；--selftest 自检）
├── scripts/build_package.py        # 构建专家包（含头像）与技能包（零二进制）
├── tests/                          # 脚本测试+知识库完整性守卫
├── .codebuddy-plugin/plugin.json   # WorkBuddy 专家平台配置
└── agents/sun-simiao.md            # 专家角色卡
```

> **零二进制源目录**：技能上传入口禁传 .png/.pyc 等二进制。本目录已不含任何二进制文件，可直接作为技能上传。
> 头像素材在上一级 `_assets/sun-simiao-expert.png`（专家入口必传素材），运行
> `python scripts/build_package.py` 自检并生成两个包：
> - `sun-simiao-expert.zip` → 【专家·技能·连接器】→【专家】→【创建专家】上传（单一顶层目录+plugin.json+注入头像）
> - `sun-simiao-skill.zip` → 【技能】上传（SKILL.md 在根，零二进制）

## 测试

```bash
python -m pytest tests/ -q    # 脚本功能 + MCP 子进程端到端 + 知识库完整性守卫（文件齐全/来源声明/禁编造占位/行数预算）
```

## 知识来源

全国中医药行业高等教育"十四五"/"十三五"规划教材：《中医基础理论》《中医诊断学》《中药学》《方剂学》《伤寒论讲义》《温病学》《中医内科学》《中医外科学》《中医妇科学》《中医儿科学》《中医耳鼻咽喉科学》《针灸学》《中医养生学》《体质中医药学》；《中华人民共和国药典》2020 年版；中华中医药学会《中医体质分类与判定》(ZYYXH/T157-2009)；《诊断学》《内科学》（人民卫生出版社第 9 版）；国家基层诊疗指南。

## 免责与安全声明

本 skill 为医学教材知识整理与临证思路参考，**不能替代执业医师的面诊、检查与处方**。急重症请立即就医或拨打 120。处方药、针刺、毒性中药、妊娠相关用药必须由线下医师决定。
