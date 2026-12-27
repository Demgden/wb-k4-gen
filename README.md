# kitten4 .bcm4 基础工作区

一套**自包含*的 kitten4（编程猫）`.bcm4` 作品开发基础设施：
从「起一个新项目」到「生成 + 校验 + 闭环测试」的全套工具、数据与文档
`git clone` 本仓库 → `python tools/scaffold.py 我的作品` → 开工

> AI agent 读者：去读 `AGENTS.md`那是给你的入口。别通读文档，先 `python tools/ask.py orient`，之后按需 `ask.py dsl/law/symptom/task`。详见 `AGENTS.md`
> 更快的方式：`python tools/ask.py orient`（一条命令，30 秒上手，**不用读文档**）。

## 环境要求

Node.js + Python 3，任意 POSIX shell（Windows 用 Git Bash）。

```bash
python tools/scaffold.py 我的作品     # 起项目骨架 projects/我的作品/
cd projects/我的作品 && bash check.sh  # 生成 out/我的作品.bcm4 + 校验
# 把 out/我的作品.bcm4 拖进 kitten4 编辑器即可编辑/运行
```

## 目录地图

```
tools4k4/
├── AGENTS.md               ← AI agent 入口（任务地图 + 命令速查 + 铁律）
├── README.md               ← 本文件
├── docs/
│   ├── block_reference.md  ← 16 条编辑器语义铁律全文（**按需查**，不要通读）
│   └── workflow.md         ← 完整工作流：新项目 / 日常迭代 / 发布前检查 / VM 测试怎么写
├── tools/                  ← 通用工具（与具体作品无关）
│   ├── ask.py              ← ★★agent 查询入口：orient/task/dsl/law/symptom/guard
│   ├── scaffold.py         ← ★一键起新项目（projects/<名字>/ 骨架）
│   ├── gen_mount.js        ← ★通用「信封挂载」库（内容 → 已验证信封）
│   ├── bcm4gen.js          ← 积木 DSL 生成器库
│   ├── template_work.js    ← 从零搭建最小示例（学习 DSL 用）
│   ├── gen_basic.js        ← 生成「空白基础作品」（挂信封、清空脚本）
│   ├── extract_dsl_api.py  ← 从 bcm4gen.js 抽取 DSL API 索引（自动生成）
│   ├── extract_registry.py ← 从编辑器 bundle 抽取积木类型注册表
│   ├── validate_bcm4.py    ← 信封结构校验（schema / 交叉引用 / 类型注册表）
│   ├── check_connections.js← 连接完整性（铁律 4：每块都要有 connections 条目）
│   ├── verify_procedures.py← 过程(函数)定义/调用的 shadows+mutation 校验
│   ├── verify_dsl.py       ← 知识库与实现一致（防止索引对 agent 说谎）
│   ├── kitten4_root.js     ← 工具链定位（项目挪出仓库后仍能找到 tools4k4）
│   ├── bcm4_read.py        ← 反编译任意 .bcm4（人读模式 / --ai 紧凑锚点 / --json 结构化）
│   ├── bcm4_cache.py       ← ★预编译逻辑缓存 + 理解难度索引（面向 AI 代理）
│   ├── bcm4_ai.py          ← ★AI 代理统一入口（缓存/难度/定位/预算/备份/校验闭环）
│   ├── query_block.py      ← ★积木特性速查（字段/输入/影子/真实用例）
│   ├── check_all.sh        ← 通用门禁：信封校验 + 连接完整性（+可选 VM 测试）
│   └── check_repo.sh       ← 仓库自检：知识库一致 + 最小作品生成校验
├── data/
│   ├── block_defs.json     ← 积木影子模板库（编辑器 define_block_xml 全集）
│   ├── block_struct.json   ← 329 个积木的结构摘要
│   ├── editor_block_types.json ← 编辑器积木类型注册表（876 个）
│   ├── dsl_api.json        ← DSL API 索引（自动生成，ask.py dsl 用）
│   └── rules.json          ← 铁律/范式/静默失败（结构化，ask.py law/symptom 用）
├── envelopes/              ← 已验证可打开的信封模板（生成必需，勿删）
│   ├── 球体物理.bcm4       ← 主信封（2 角色；挂载时取「引擎」壳）
│   └── 空白作品.bcm4       ← 最小信封（验证边界用）
├── projects/               ← 你的项目（scaffold.py 生成；.gitkeep 占位）
├── out/                    ← 生成产物与 AI 逻辑缓存 out/ai_cache/（.gitignore 忽略）
└── reference_works/        ← 参考作品索引（INDEX.md；.bcm4 示例已移除，不随仓库分发）
```

## 快速开始

| 场景 | 命令 |
|---|---|
| 起新作品 | `python tools/scaffold.py 我的作品` → 改 `projects/我的作品/content.js` → `bash projects/我的作品/check.sh` |
| 验证最小链路 | `node tools/gen_basic.js` → `bash tools/check_all.sh out/基础.bcm4` |
| 学习 DSL | 读 `tools/template_work.js`（从零搭最小作品）→ `node tools/template_work.js` → `out/我的作品(模板).bcm4` |

```js
const { root: TOOLS_ROOT, requireTool, dataPath } = require("./kitten4_root.js");
const K = requireTool("bcm4gen.js");
```

### 翻译.bcm4（AI 代理首选：预编译缓存 + 难度索引）
python tools/bcm4_ai.py 作品.bcm4 orient                 # 开工第一条：真实常量/难度画像/体检
python tools/bcm4_ai.py 作品.bcm4 index --grade D,C      # 按理解难度看函数（D 级禁止整段读）
python tools/bcm4_ai.py 作品.bcm4 where 关键词 --around 4 # 只读取命中附近
python tools/bcm4_ai.py 作品.bcm4 fn 函数名              # 读单个函数（带难度与调用方）
python tools/bcm4_ai.py 作品.bcm4 snapshot --note 改前    # 改前备份
python tools/bcm4_ai.py 作品.bcm4 guard --after 备份.bcm4 # 改后：校验 + 刷新缓存 + 差异汇总

大作品（几 MB / 几千块）不要整份 dump 或塞进上下文
缓存只留逻辑伪代码、数据表与关系索引（压缩数十倍），并按 A/B/C/D 给出理解难度与阅读建议。
缓存落在 out/ai_cache/，源文件变化后跑 refresh。反编译面向机器还可用
`bcm4_read.py <作品> --ai`（紧凑锚点+行号）或 `--json`（结构化）。

### 人类通读模式
python tools/bcm4_read.py <作品.bcm4>

### 定位定义&调用（AI agent友好）
python tools/bcm4_query.py 作品.bcm4 writes x       # 列表/变量的每个写点
python tools/bcm4_query.py 作品.bcm4 calls 与连接   # 函数被谁调用、传了什么
python tools/bcm4_query.py 作品.bcm4 fn 与连接      # 打印该函数全文 + 调用方
python tools/bcm4_query.py 作品.bcm4 nan            # 除零 + 未初始化共享暂存 体检

### 校验任意作品（发布门禁）
bash tools/check_all.sh out/我的作品.bcm4 [vm_test.py]

### 仓库自检（知识库一致 + 最小作品生成校验）
bash tools/check_repo.sh [--full]

### 空白基础作品（快速验证编辑器链路）
node tools/gen_basic.js

## 仓库瘦身记录（交接索引）

2026-12-27 移除以下过时且体积大的示例（约 14 MB），仓库只保留工具链、数据与信封模板：

- `examples/poorphy/`（刚体物理沙盒完整示例，含 `PoorPhy.bcm4` 4.05 MB、`poorphy_content.js`、`gen.js`、`vm_test_poorphy.py`、`check_all.sh`）
- `reference_works/` 下的 `.bcm4` 参考作品（`florr合卡.bcm4`、`预瞄.bcm4` 及本地副本 `球体物理.bcm4`）

从历史恢复示例：`git show 637add6:examples/poorphy/poorphy_content.js`（其余文件同理，`637add6` 是移除前的最后一个提交）。
需要参考作品时，把本地 `.bcm4` 拷进 `reference_works/` 再跑 `query_block.py --use` / `bcm4_ai.py orient`；`envelopes/` 两个信封仍在，生成器不受影响。
