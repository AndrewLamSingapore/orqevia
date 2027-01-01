[![ORQEVIA — 人类能力加速器](docs/repository-banner.svg)](https://authority-engine-app.vercel.app/orqevia)

# ORQEVIA · 奥启维亚

> English: [README.md](README.md)

## 人类能力加速器

让普通人能够获取、协调和运用超越自身局限的智能。ORQEVIA 是已退役 JARVIS PRIME 的唯一继任平台。

**最大化人类福祉，最小化人类所承担的代价。**

核心采用免费的 MIT 许可证，目标是让老年人、初学者、学生和劳动者无需强制购买 AI 服务即可完成实用任务。无障碍与独立运行仍需验证。[使命与路线图](docs/STRATEGIC-MISSION.md#master-roadmap-and-deployment-gates)。

## 项目身份

ORQEVIA（奥启维亚）是 Andrew Lam 的受治理人工智能编排与智能软件项目，专注于在人类授权下实现可问责执行、持久记忆、证据验证及可恢复工作流。

官方项目来源：[ORQEVIA 源码仓库](https://github.com/AndrewLamSingapore/orqevia) · [公开演示](https://authority-engine-app.vercel.app/orqevia) · [创始人资料](https://github.com/AndrewLamSingapore) · [架构与当前源码状态](ORQEVIA-CURRENT-STATE.md)。

此项目身份仅指本仓库所记录的软件项目，不指其他名称相似的产品。文档明确区分源码能力、实验性研究与生产资质验证。

## 初次访问

ORQEVIA 是一个 Python 框架和经认证的工作空间，旨在将人的目标转化为可核验的成果。以经过验证的智能为核心：模型是可替换的资源，智能体协调工作，应用由智能能力组合而成。ORQEVIA 使用经过验证的操作系统能力，本身不另建操作系统。

规划任务、审视决策或创建本地示例应用。查看成果、执行证据和仍待验证的事项。

[公开演示](https://authority-engine-app.vercel.app/orqevia) · [本地执行实验室](README.md#independent-local-execution-laboratory) · [快速安装、启动与应用](docs/PUBLIC-INSTALLATION.md) · [系统架构](docs/TOTAL-INTEGRATION-ARCHITECTURE.md)

[便携式预发布版 v0.2.0](https://github.com/AndrewLamSingapore/orqevia/releases/tag/portable-v0.2.0) · [下载快速启动 ZIP](https://github.com/AndrewLamSingapore/orqevia/releases/download/portable-v0.2.0/orqevia-quickstart.zip) · [Windows、macOS 与 Linux 自动化验证](https://github.com/AndrewLamSingapore/orqevia/actions/runs/52415476117)。须使用 Python 3.12 或更新版本；仅支持有界的本地合成批次规划实验，不是私有运行时。回执未签名，验证状态为 PARTIAL。独立设备及生产验收仍待完成。

公开演示仅为说明性体验；本地合成实验无需 API 密钥即可运行。私有执行需获授权。独立云端验收和商业运营尚未确立。

[MCP 与 CLI 验证范围](docs/audits/2026-12-10/CLI-MCP-QUALIFICATION.md) · [战略使命与成果即服务方向](docs/STRATEGIC-MISSION.md)

## 体验 MCP 执行与验证

在可独立复现的隔离测试中，MCP 客户端连接 ORQEVIA，执行真实计算并验证回执。

**示例：** 800 个单位，每批 70 个。MCP 工具返回 **12 批，剩余容量 40 个单位**。客户端验证回执、拒绝被篡改的回执，并确认无效输入与未知工具被拒绝。两种受测协议模式及本地回环 HTTP 均已通过。

另一项测试通过真实 MCP stdio 向受控任务接口提交有界文本目标。ORQEVIA 执行一个确定性 SHA-256 任务并生成产物，不调用模型。验证器独立核对结果与产物摘要。MCP 子进程重启后重复请求返回同一任务；修改后的重复请求、越权访问与已撤销凭据均被拒绝。

[查看 2026 年 12 月 17 日通过的 CI 记录](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50049406100) · [复现实验](docs/audits/2026-12-10/CLI-MCP-QUALIFICATION.md) · [任务源码](docs/audits/2026-12-10/qualify_mcp_mission.py)。

这些是隔离环境中的测试，不是公开托管 MCP 服务。批次回执未签名，验证状态为 PARTIAL；生产认证传输、实体主机运行与商业验收仍需分别验证。

### 本地智能、实用工具与可恢复任务

[当前架构与源码状态](ORQEVIA-CURRENT-STATE.md) ·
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

## 资质验证与研究 —— 非生产组件

以下内容为可选源码候选方案，不是现行生产依赖。源码合并或合成测试通过不等于部署或独立验收。参见[生命周期边界](ORQEVIA-CURRENT-STATE.md#source-lifecycle-boundaries)。

### 本地模型基准资质验证

[2027 年 1 月 1 日源码资质验证（PR #1149）](https://github.com/AndrewLamSingapore/orqevia/pull/1149) · [候选版本精确 CI](https://github.com/AndrewLamSingapore/orqevia/actions/runs/53137786312)。消除了五项结构化测试的误判通过；100 对归一化余弦质量数值在 1e-12 误差范围内保持一致。两项小型合成神经网络实验未通过资质门槛。真实开放权重模型对比、设备无障碍及生产延迟验收仍为独立门槛；未启用付费推理或部署。

### 可验证的智能体智能 —— AI × Web3

[Trust Fabric 提案、证据登记册与发布门槛](docs/VERIFIABLE-AGENTIC-INTELLIGENCE.md) · [可移植动作信封源码](app/evidence_product.py) · [Ed25519 验证器源码](app/agent_cert_ed25519.py) · [只读以太坊证据实验室](https://github.com/AndrewLamSingapore/the-portal/blob/main/lib/ethereum-evidence.js)

现有源码组件可供审查；跨仓库互操作、当前运行时签名与区块链锚定仍属未验证或仅为提案。不授予任何钱包权限。

### 独立 AI 候选 · 自主人工智能

参见[独立 AI 配置及中国云端候选方案](docs/INDEPENDENT-AI-PROFILE.md)，以了解当前源码配置、适配器清单、离线优先规则及资质验证门槛。不代表在线配置变更或生产验收。

### 仅本地推理迁移配置

[同一配置文档](docs/INDEPENDENT-AI-PROFILE.md)包含隔离、模型审查和验证说明。这是隔离迁移候选方案，不代表所有安装中的旧代码已被删除。

## 独立本地执行实验室

在一次性检出中使用 Python 3.12 运行（仅标准库；无需 API 密钥或模型权重）：

```sh
python -m scripts.public_execution_lab --quantity 800 --units 70
python -m scripts.public_execution_lab --serve
python -m unittest discover -s tests -p test_public_execution_lab.py -v
```

第一条命令的预期结果为 12 批、剩余容量 40 个单位。实验室校验回执完整性并拒绝被篡改的回执。外部审查者无需 AI 账户即可复现此基线；这不代表外部 AI 互操作已获验证。

打开 `http://127.0.0.1:8765/` 可查看可选的本地浏览器界面。它运行一个有界的合成批量计算，在全新的临时 SQLite 账本中调用实际的可移植证据 SDK，校验回执与链，并拒绝被篡改的回执。计算在本地进行，回执未签名，验证为“部分验证（PARTIAL）”。不访问任何私有工作区、主机任务、生产记录或可信签名者。回环服务器并非公开部署，不得暴露到网络。该演示仅证明有界的本地计算与完整性校验，并不证明 ORQEVIA 全部能力的独立运行。

## 公开验证路径

[作品集公开信任中心](https://authority-engine-app.vercel.app/about#trust) · [带日期的公开浏览器审计历史](https://github.com/AndrewLamSingapore/authority-engine/actions/workflows/live-public-browser-evidence.yml) · [生态证据档案](https://github.com/AndrewLamSingapore)。

Authority Engine 的在线浏览器证据流水线使用 Chromium 与 WebKit 捕获其公开生产界面。其固定导航与定期检查记录在 [PR #181](https://github.com/AndrewLamSingapore/authority-engine/pull/181)。这些链接是共享的发现路径，并非声称本仓库的最新部署修订已通过该流水线测试。请分别检查所属项目的源码、当前 CI 与部署。不转移任何私有数据、运行时权限或产品所有权。

## 工作原理 —— 公开引擎与证据

**受控 AI 编排工作区 —— 有界执行、持久记忆、证据回执与经过认证的界面。**

**决策/数据流：** 任务信封 → 权限与范围检查 → 能力选择 → 执行 → 验证与产物回执 → 持久决策历史。

**查看实现：** [当前架构与源码状态](ORQEVIA-CURRENT-STATE.md)、[状态指针](STATUS.md)、[PWA](clients/pwa/README.md)。

**复现并理解其边界：** 公开演示仅作说明用途。请遵循所属验证流程；实际执行需要经授权的主机与运行时回执。不暴露任何私有任务、凭证、运营配置或准入权限。

[公开 CI 历史](https://github.com/AndrewLamSingapore/orqevia/actions) · [已审查源码修订](https://github.com/AndrewLamSingapore/orqevia/tree/2bebfe715e89918ea6bc83061fbebb6b695a7998)。源码、CI、部署与独立结果是不同的事物。公开算法与测试可供审查；私有记录、密钥与受保护运行时内容保持受保护。AI 辅助开发并不等同于无人辅助的原创声明。

## 当前执行模型 —— 2026 年 11 月 6 日

阅读[当前源码状态](ORQEVIA-CURRENT-STATE.md)与[合并资产盘点](docs/ESTATE-SWEEP-20261106.md)。原生能力清单不具主导/汇报权限；桌面端与移动端共享同一 HTTPS 工作区。已暂存的有用工程与依赖更新合并在一起。历史数据、信任边界与恢复证据均被保留。源码事实与实际部署验证仍是分开的。

### 直接执行基础

普通授权目标使用直接任务派发、任务限定模型、共享知识与可恢复的执行记录。能力身份是一份清单，而非强制的管理层级。有界认证、密钥、后果性操作权限与资源容量仍是技术边界。源码发布检查会校验组件哈希与能力身份；历史作品集清单与生成的检查点并不授予运行时权限，也不充当当前发布的关卡。

在线 ABEX 交接文件为工作区根目录下的 `ORQEVIA-CURRENT-STATE.md`。部署回执（而非源码文档）才确立实际运行内容。历史记录与暂存实验不属于现行架构；参见当前源码状态中的生命周期边界。

## 从这里开始

[系统图](#系统图) · [本地验证](#本地验证) · [PWA 指南](clients/pwa/README.md) · [项目目录](https://github.com/AndrewLamSingapore/AndrewLamSingapore#selected-work) · [关于 Andrew](https://authority-engine-app.vercel.app/about)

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
[电影级旅程](https://authority-engine-app.vercel.app/cinematic) · [运营证据](https://authority-engine-app.vercel.app/evidence) · [领英](https://www.linkedin.com/in/lam-teck-sing-andrew-79886719/)。作品集链接不代表部署或集成已获验证。
<!-- /portfolio-cinematic-alignment-20261202 -->

## 独立可移植证据实验室

[构建并验证独立的 Python 证据实验室](docs/PORTABLE-EXECUTION-LAB.md)。原始 SDK 与一次性计算可在不包含私有运行时的前提下打包在一起。资质验证与机器安装是分开的。
