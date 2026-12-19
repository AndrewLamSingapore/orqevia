[![ORQEVIA — 协调工作。保留证据。](docs/repository-banner.svg)](https://authority-engine-app.vercel.app/orqevia)

# ORQEVIA · 奥启维亚

> English: [README.md](README.md)

## 宏大愿景——让智能服务于人类

**最大化人类福祉，最小化人类所承担的代价。**

ORQEVIA 致力于通过经过验证的智能促进人类发展，拓展人的潜能，减少可避免的负担，维护人的尊严、自主权与安全。智能是架构基础，经独立验收的成果是交付价值，人类福祉是最终目的。

*衡量智能的真正标准，不在于它有多强大，而在于它能带来多少益处。*

[阅读战略愿景](docs/STRATEGIC-MISSION.md#the-greater-vision--intelligence-in-service-of-humanity)。这是战略承诺，并非已验证的人类福祉成效。

## 初次访问

ORQEVIA 的设计目标是将人的需求转化为可核验的成果。模型上下文协议（MCP）为 AI 连接工具与资源提供标准接口，命令行接口（CLI）支持明确的工程任务；连接本身并不授予执行权限。架构包括 ORQEVIA Core、21 个已登记智能体身份、36 个 Fabric 契约、Academy、Library、God’s Eye、Trust Fabric、DOT 和 ORQEVIA Studio。拟议的成果即服务（RaaS）模式以约定并验收的成果为计费依据，而非模型调用次数；商业运营尚未建立，完整生产 MCP 互操作仍需验证。

[战略方向](https://github.com/AndrewLamSingapore/orqevia/blob/main/docs/STRATEGIC-MISSION.md) · [MCP 与 CLI 验证范围](https://github.com/AndrewLamSingapore/orqevia/blob/main/docs/audits/2026-12-10/CLI-MCP-QUALIFICATION.md)。

ORQEVIA（奥启维亚）用于协调经授权的任务，并查看结果背后的执行证据。可先体验公开演示中的任务规划、决策分析或本地示例应用；开发者也可运行无需 API 密钥的 Python 执行实验室。私有执行需获得授权。

[公开演示](https://authority-engine-app.vercel.app/orqevia) · [本地执行实验室](README.md#independent-local-execution-laboratory) · [系统架构](docs/TOTAL-INTEGRATION-ARCHITECTURE.md)

**当前边界：** 公开演示为说明性体验；本地合成实验可独立运行。私有执行需要授权；独立云端验收尚未确立。

[浏览完整作品集](https://github.com/AndrewLamSingapore/AndrewLamSingapore/blob/main/README.zh-CN.md#精选项目)。


## 体验 MCP 执行与验证

在可独立复现的隔离测试中，MCP 客户端连接 ORQEVIA，执行真实计算并验证回执。

**示例：** 800 个单位，每批 70 个。MCP 工具返回 **12 批，剩余容量 40 个单位**。客户端验证回执、拒绝被篡改的回执，并确认无效输入与未知工具被拒绝。两种受测协议模式及本地回环 HTTP 均已通过。

另一项测试通过真实 MCP stdio 向受控任务接口提交有界文本目标。ORQEVIA 执行一个确定性 SHA-256 任务并生成产物，不调用模型。验证器独立核对结果与产物摘要。MCP 子进程重启后重复请求返回同一任务；修改后的重复请求、越权访问与已撤销凭据均被拒绝。

[查看 2026 年 12 月 17 日通过的 CI 记录](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50049406100) · [复现实验](docs/audits/2026-12-10/CLI-MCP-QUALIFICATION.md) · [任务源码](docs/audits/2026-12-10/qualify_mcp_mission.py)。

这些是隔离环境中的测试，不是公开托管 MCP 服务。批次回执未签名，验证状态为 PARTIAL；生产认证传输、实体主机运行与商业验收仍需分别验证。

### 本地智能、实用工具与可恢复任务

[公开演示](https://authority-engine-app.vercel.app/orqevia) ·
[架构](docs/TOTAL-INTEGRATION-ARCHITECTURE.md) ·
[当前源码状态](ORQEVIA-CURRENT-STATE.md) ·
[问题](https://github.com/AndrewLamSingapore/orqevia/issues) ·
[讨论](https://github.com/AndrewLamSingapore/orqevia/discussions) ·
[Wiki](https://github.com/AndrewLamSingapore/orqevia/wiki) ·
[联系](https://authority-engine-app.vercel.app/contact?source=orqevia&intent=collaboration)

![MIT license](https://img.shields.io/badge/license-MIT-2E8B57?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square)
![PWA](https://img.shields.io/badge/interface-installable_PWA-0A7E8C?style=flat-square)
![Evidence first](https://img.shields.io/badge/design-evidence_first-1F5A73?style=flat-square)

ORQEVIA 是一个智能与执行工作区。它将“观察到的事实”“模型给出的建议”以及“系统被授权执行的操作”三者分开。其结果是：一个用于有界分析、可追溯执行、持久记忆与运营证据的工作环境。

公开演示完全开放。所有者工作区受 Cloudflare Access、TLS 与服务器端会话授权保护。

## 可验证的智能体智能 —— AI × Web3

[Trust Fabric 提案、证据登记册与发布门槛](docs/VERIFIABLE-AGENTIC-INTELLIGENCE.md) · [可移植动作信封源码](app/evidence_product.py) · [Ed25519 验证器源码](app/agent_cert_ed25519.py) · [只读以太坊证据实验室](https://github.com/AndrewLamSingapore/the-portal/blob/main/lib/ethereum-evidence.js)

现有源码组件可供审查；跨仓库互操作、当前运行时签名与区块链锚定仍属未验证或仅为提案。不授予任何钱包权限。JARVIS PRIME 已退役。

## 独立 AI 候选 · 自主人工智能

可选的独立 AI 配置（`ORQEVIA_INDEPENDENT_AI=1`）会强制执行既有的仅本地策略，即使旧配置试图启用云端推理也是如此。请为每个模型角色显式配置经过审查的本地权重与精确的 JSON 允许清单。云端适配器在解析凭证之前即拒绝请求。该有界离线执行实验室无需任何美国或其他托管 AI 服务。仅凭模型名称检查不能确立权重来源；实际的隔离、摘要、许可证、质量与容量资质仍需验证。参见[独立 AI 配置](docs/INDEPENDENT-AI-PROFILE.md)。不会更改任何在线配置。一个明确的中国云端候选方案允许既有且已具备资质的 DeepSeek 直连路由，但需披露并授权成本；离线模式始终优先。其他中国云端适配器需另行资质验证。

## 仅本地推理迁移配置

在隔离的候选安装中设置 `ORQEVIA_LOCAL_ONLY=1`，以阻止云端模型选择、云端队列执行、直接外部推理与 HF QA。既有的本地 Ollama 推理仍受容量与授权检查约束。仅使用端口 11434 上的回环或 Compose Ollama 端点以及经过审查的本地安装模型权重。这是一个迁移配置，并非从所有安装中删除旧代码。请关闭 Ollama 云端功能并强制操作系统/容器出口限制；仅凭主机名检查并不等于网络隔离。在测量内存、热与质量限制之前，请勿更改在线硬件设置或替换模型。推理之外的既有集成需另行审查。用 `python -m unittest discover -s tests -p test_local_inference_policy.py -v` 进行测试。

## 独立本地执行实验室

在一次性检出中使用 Python 3.12 运行（仅标准库；无需 API 密钥或模型权重）：

```sh
python -m scripts.public_execution_lab --quantity 800 --units 70
python -m scripts.public_execution_lab --serve
python -m unittest discover -s tests -p test_public_execution_lab.py -v
```

打开 `http://127.0.0.1:8765/` 可查看可选的本地浏览器界面。它运行一个有界的合成批量计算，在全新的临时 SQLite 账本中调用实际的可移植证据 SDK，校验回执与链，并拒绝被篡改的回执。计算在本地进行，回执未签名，验证为“部分验证（PARTIAL）”。不访问任何私有工作区、主机任务、生产记录或可信签名者。回环服务器并非公开部署，不得暴露到网络。该演示仅证明有界的本地计算与完整性校验，并不证明 ORQEVIA 全部能力的独立运行。

## 公开验证路径

[作品集公开信任中心](https://authority-engine-app.vercel.app/about#trust) · [带日期的公开浏览器审计历史](https://github.com/AndrewLamSingapore/authority-engine/actions/workflows/live-public-browser-evidence.yml) · [生态证据档案](https://github.com/AndrewLamSingapore)。

Authority Engine 的在线浏览器证据流水线使用 Chromium 与 WebKit 捕获其公开生产界面。其固定导航与定期检查记录在 [PR #181](https://github.com/AndrewLamSingapore/authority-engine/pull/181)。这些链接是共享的发现路径，并非声称本仓库的最新部署修订已通过该流水线测试。请分别检查所属项目的源码、当前 CI 与部署。不转移任何私有数据、运行时权限或产品所有权。

## 工作原理 —— 公开引擎与证据

**受控 AI 编排工作区 —— 有界执行、持久记忆、证据回执与经过认证的界面。**

**决策/数据流：** 任务信封 → 权限与范围检查 → 能力选择 → 执行 → 验证与产物回执 → 持久决策历史。

**查看实现：** [系统架构](docs/TOTAL-INTEGRATION-ARCHITECTURE.md)、[当前源码状态](ORQEVIA-CURRENT-STATE.md)、[状态指针](STATUS.md)、[PWA](clients/pwa/README.md)。

**复现并理解其边界：** 公开演示仅作说明用途。请遵循所属验证流程；实际执行需要经授权的主机与运行时回执。不暴露任何私有任务、凭证、运营配置或准入权限。

[公开 CI 历史](https://github.com/AndrewLamSingapore/orqevia/actions) · [已审查源码修订](https://github.com/AndrewLamSingapore/orqevia/tree/2bebfe715e89918ea6bc83061fbebb6b695a7998)。源码、CI、部署与独立结果是不同的事物。公开算法与测试可供审查；私有记录、密钥与受保护运行时内容保持受保护。AI 辅助开发并不等同于无人辅助的原创声明。

## 当前执行模型 —— 2026 年 11 月 6 日

阅读[当前源码状态](ORQEVIA-CURRENT-STATE.md)与[合并资产盘点](docs/ESTATE-SWEEP-20261106.md)。原生能力清单不具主导/汇报权限；桌面端与移动端共享同一 HTTPS 工作区。已暂存的有用工程与依赖更新合并在一起。历史数据、信任边界与恢复证据均被保留。源码事实与实际部署验证仍是分开的。

### 直接执行基础

普通授权目标使用直接任务派发、任务限定模型、共享知识与可恢复的执行记录。能力身份是一份清单，而非强制的管理层级。有界认证、密钥、后果性操作权限与资源容量仍是技术边界。源码发布检查会校验组件哈希与能力身份；历史作品集清单与生成的检查点并不授予运行时权限，也不充当当前发布的关卡。

在线 ABEX 交接文件为工作区根目录下的 `ORQEVIA-CURRENT-STATE.md`。部署回执（而非源码文档）才确立实际运行内容。下方较旧的发布/状态材料在其假设已被所有者任务取代的范围内，仍作为带日期的证据保留。

## 从这里开始

| 你想…… | 前往 |
| --- | --- |
| 了解产品 | [公开演示](https://authority-engine-app.vercel.app/orqevia)；运营工作区需要认证访问 |
| 理解源码 | [系统图](#system-map)、[架构](docs/TOTAL-INTEGRATION-ARCHITECTURE.md) 与 [PWA 指南](clients/pwa/README.md) |
| 查看证据 | [源码状态与状态指针](STATUS.md) 与[本地验证](#local-verification)；源码与 CI 不确立当前部署 |

[浏览项目与源码目录](https://github.com/AndrewLamSingapore/AndrewLamSingapore#selected-work) · [关于 Andrew](https://authority-engine-app.vercel.app/about)

## 有何不同

- **证据是一等输出。** 任务结果、运行时身份、产物、权限与部署状态被分别记录。
- **执行是有界的。** 角色、安全、证据与任务指令始终高于模型输出；敏感操作失败即关闭（fail closed）。
- **运营保持可解释。** 确定性计算、模型贡献与被引用的参考数据被区分呈现。
- **工作区是持久的。** 决策记忆、笔记本、任务历史与产物通过持久存储跨重启保留。
- **界面实用。** 桌面端与可安装的 PWA 界面均保留明确的加载、离线、失败、恢复与访问状态。

## 核心能力

| 领域 | 提供内容 |
| --- | --- |
| 编排 | 任务分解、有界交接、重试与终态结果 |
| 证据 | 执行回执、产物哈希、来源与运行时绑定 |
| 记忆 | 持久决策、可搜索智能体笔记本与有界项目/组织记录 |
| 智能 | 运营遥测、地理空间观察、基于来源的检索与被引用的证据 |
| 安全 | 所有者/成员隔离、凭证保护、支出边界与恢复 |
| 界面 | 认证 PWA、移动端安全布局与后端支撑的运营视图 |

## 系统图

```text
所有者 / 可信设备
        |
   TLS + Access + 会话授权
        |
   ORQEVIA PWA / 界面
        |
   目标与工作流编排
        |
   有界智能体角色 + 证据账本 + 持久记忆
        |
   本地模型 / 兼容云端模型商 / 已批准工具
        |
   结果、回执、产物与回滚状态
```

## 公开生态

- [Authority Engine](https://authority-engine-app.vercel.app/) —— 公开运营智能作品集与证据中心。
- [VELYQUA 产品网站](https://velyqua-website.vercel.app/) 与[应用](https://velyqua.vercel.app/) —— 以软件为先的活水智能，并明确标注研究目标。
- [The Portal](https://the-portal-ten.vercel.app/) —— 引导式个人探索、集体讨论室与开放的智能观测站。
- [Living Worlds](https://living-worlds-andrew-lam-singapore.vercel.app/) —— 受控、持久的世界模拟。
- [The Sky Tablet](https://sky-tablet.vercel.app/) —— 美索不达米亚天文与楔形文字体验。

## 信任与证据

`STATUS.md` 指向[当前源码状态](ORQEVIA-CURRENT-STATE.md)。更早的作品集状态记录作为历史保留。[运营清单](https://github.com/AndrewLamSingapore/orqevia/blob/main/governance/operational-manifest.json) 与[通道契约](governance/CHANNEL_CONTRACT.md) 是带日期的组件与阅读参考；两者都不选择当前架构，也不替代观测到的运行时回执。历史的、合成的与在线的证据始终明确分开。

凭证、生产数据与模型商权益始终处于源码控制之外。部署、回滚与访问控制被有意保留。既有的[快速模型策略](docs/FAST-MODEL-POLICY.md) 禁止缓慢的本地模型并保持推理最大化。

## 本地验证

```powershell
python scripts/validate_canonical.py
python scripts/check_canonical_state.py
python scripts/run_canonical_ci.py
```

请使用隔离的 `ORQEVIA_DATA_DIR` 与 `ORQEVIA_COMPUTE_QUEUE_DB`。PWA 检查见 [clients/pwa/README.md](clients/pwa/README.md)。

## 许可证

MIT。见 [LICENSE](LICENSE)。

## 电影级体验标准

[共享 Authority 电影级设计标准](https://github.com/AndrewLamSingapore/authority-engine/blob/main/docs/CINEMATIC-STANDARD.md) · [电影级展示源码](https://github.com/AndrewLamSingapore/authority-engine/blob/main/src/pages/CinematicShowcase.jsx)。

用[公开演示](https://authority-engine-app.vercel.app/orqevia)进行视觉说明，用官方品牌符号确立身份，用可观察的决策证据建立信任。更丰富的公开插图是一个机会，而非已实现的能力。受保护工作区、认证、运行时权限与运营证据均保持不变；避免在执行控件中加入装饰性动效。

<!-- portfolio-cinematic-alignment-20261202 -->
## 更广阔的旅程 —— 从经验到可能

主动编排与可问责智能；已退役的 JARVIS PRIME 仅为历史。这是 Andrew Lam 更广泛工作中的一章，连接运营经验、应用 AI、科学好奇心与持续的云工程学习。

[关注电影级旅程](https://authority-engine-app.vercel.app/cinematic) · [查看运营证据](https://authority-engine-app.vercel.app/evidence) · [浏览完整 GitHub 作品集](https://github.com/AndrewLamSingapore) · [在领英上联系](https://www.linkedin.com/in/lam-teck-sing-andrew-79886719/)

Sky Tablet 的 Project Genesis 与 Authority Engine 更新后的电影级旅程已在源码中合并；部署与独立验收仍是分开的。每个产品都保留其源码、数据、运行时与发布关卡的所有权。这一叙事对齐并不暗示任何新的私有集成、商业可用性或已验证成果。
<!-- /portfolio-cinematic-alignment-20261202 -->

## 独立可移植证据实验室

[构建并验证独立的 Python 证据实验室](docs/PORTABLE-EXECUTION-LAB.md)。原始 SDK 与一次性计算可在不包含私有运行时的前提下打包在一起。资质验证与机器安装是分开的。