# 论文复现与方法验证 Skill（reproducible-paper-validation）提交说明

## 好任务

本题解决科研阅读与复现中的真实问题：论文正文、附录、代码仓库与运行环境之间经常存在参数默认值不一致、单位/容差口径不清、缺失数据与受控资源无法访问、进程静默失败或产物为空等情况。通用 Agent 容易把这些情况混成一句“复现成功/失败”，或者编造未观察到的数值。本作品把“材料定位—环境配置—参数复原—代码运行—结果比较—复现结论”的闭环做成一份可被 Agent 直接加载的 Skill：要求逐条主张给出原文定位、命令、退出码、原始产物与误差公式，区分 `reproduced` / `partially_reproduced` / `not_reproduced` / `not_evaluable`，并保留不确定性、冲突与失败台账，使他人能够按清单重跑并复核。

## 好作品

入口是 `SKILL.md`：先清点输入（相对路径、大小、SHA-256、可读性），为每个案例记录可回溯的 source snapshot、参数来源（`paper_stated` / `code_derived` / `assumed`）、容差与单位归一化公式、证据定位、冲突和失败台账，最终只输出恰好包含 12 个顶层字段的 `result.json`。在保留继承基线 84405 全部流程指令的基础上，本版本补齐了官方交付要求与可复用文本资源：

- `SUBMISSION.md`、`README.md`、`references/usage.md`、`references/result-schema.md`、`references/checklist.md`、`references/minimal-example.md` 与 `references/result-template.json`：用途、调用步骤、输入输出、关键方法、限制、失败处理与自查清单。
- `scripts/inventory.py`：确定性输入清单（相对路径、size_bytes、sha256、media_type、readable）。
- `scripts/compare_values.py`：显式单位归一化与容差比较（绝对/相对/百分比误差），输出 normalization record 字段。
- `scripts/check_result.py`：本地契约自查，校验 12 个顶层字段、观察到的 `case_id` 顺序、每行必需字段与 `文件:行号` 定位、产物存在性与 SHA-256 注册表，并在失败时给出可写入 `failure_ledger` 的错误。
- `GITHUB_URL.txt`：指向公开 GitHub 作品目录，评审无需登录即可打开。

全部资源均为 UTF-8 文本、Python 3 标准库脚本，无网络依赖、无符号链接与二进制文件，可按包内相对路径直接复用。

## 好效果

本地配对复跑（2026-12-19，本地重建的三例有序批次 transport / refinement / environment，同一模型独立 subagent 隔离运行）：**base（不加载 skill）本地分 41.5 分（实际效果 38.5/40）；加载本 Skill 后本地分 67.478 分（实际效果 40/40）**。实际效果提升 +1.5 分（+3.75 pp），本地综合分提升 25.978 分；未解决证据缺口由 base 的 2 项（零字节产物未标记、产物 SHA-256 注册表缺失）降为 0 项。可复用脚本与明确的契约自查使每条主张都能回到输入文件行号与输出目录内产物哈希，便于抽样核对与新案例增量复用；`references/minimal-example.md` 与本地配对案例展示了调用与输出形态。

以上均为本地测量合同下的对照证据，不是平台官方分数；正式成绩以外部 Harbor 评测机对本题固定 3 个案例的实际运行与评分为准，本说明不声称任何官方分数。

## 文件清单与范围

- `SKILL.md`：Skill 入口与完整工作流（含资源、用法与限制）。
- `SUBMISSION.md`、`README.md`、`GITHUB_URL.txt`。
- `scripts/inventory.py`、`scripts/compare_values.py`、`scripts/check_result.py`。
- `references/usage.md`、`references/result-schema.md`、`references/checklist.md`、`references/result-template.json`、`references/minimal-example.md`。

本提交包只含文本文件，不含账号凭证、API Key 或正式测试答案与正式测试输出。
