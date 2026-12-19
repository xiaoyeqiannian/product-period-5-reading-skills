# 论文复现与方法验证 Skill（reproducible-paper-validation）提交说明

## 好任务

本题解决科研阅读与复现中的真实问题：论文正文、附录、代码仓库与运行环境之间经常存在参数默认值不一致、单位/容差口径不清、缺失数据与受控资源无法访问、进程静默失败或产物为空等情况。通用 Agent 容易把这些情况混成一句“复现成功/失败”，或者编造未观察到的数值。本作品把“材料定位—环境配置—参数复原—代码运行—结果比较—复现结论”的闭环做成一份可被 Agent 直接加载的 Skill：要求逐条主张给出原文定位、命令、退出码、原始产物与误差公式，区分 `reproduced` / `partially_reproduced` / `not_reproduced` / `not_evaluable`，并保留不确定性、冲突与失败台账，使他人能够按清单重跑并复核。

## 好作品

入口是 `SKILL.md`：先清点输入（相对路径、大小、SHA-256、可读性），从实际 `case.json` 推导输出契约与案例集合（单例或有序批次，不写死案例数量），为每个案例记录可回溯的 source snapshot、参数来源（`paper_stated` / `code_derived` / `assumed`）、容差与单位归一化公式、参考方向、证据定位、冲突和失败台账，最终输出契约要求的 `result.json`。在继承基线 84405 与 170377 全部流程指令的基础上，版本 1.1 补齐三项已验证缺口：

- **输入契约适配**：`SKILL.md`、`scripts/check_result.py` 与文档按实际契约区分单例（标量 `case_id`）与有序批次（`case_ids`/`cases[].case_id`，含重复 ID），校验无虚构、遗漏、覆盖或占位符，检测重复 JSON 键；单例不强制三例批次字段。
- **静默执行判定**：新增 `scripts/run_capture.py`，分别取证进程返回码、stdout/stderr 是否为空及哈希、产物存在性与零字节标记、产物数值容差检查，区分静默成功、静默失败（非零退出且输出为空）、退出 0 但缺产物、产物数值不符四类真实进程结果，不再由“退出码 0/空 stderr”直接推断成功。
- **相对误差参考方向**：`scripts/compare_values.py` 显式绑定 `paper_reported` 为参考、`computed` 为候选，默认分母 `|paper|`；零参考、边界相等、反向角色与未取整容差比较有确定规则（`error` 未取整、`rounded_error` 仅展示、保留原始文本值）；反向分母给出 `reference_role_warning`。

同时保留并强化官方交付物：

- `SUBMISSION.md`、`README.md`、`references/usage.md`、`references/result-schema.md`、`references/checklist.md`、`references/minimal-example.md` 与 `references/result-template.json`：用途、调用步骤、输入输出、关键方法、限制、失败处理与自查清单。
- `scripts/inventory.py`：确定性输入清单（相对路径、size_bytes、sha256、media_type、readable）。
- `scripts/compare_values.py`、`scripts/run_capture.py`、`scripts/check_result.py`：可复用的比较、执行取证与契约自查工具。
- `GITHUB_URL.txt`：指向公开 GitHub 作品目录，评审无需登录即可打开。

版本 1.3 在 170621（v1.1，平台 71 分）基础上保持 `SKILL.md` 主流程指令不变，只做脚本加固与最小文档同步：

- **严格 JSON 与契约校验**：`scripts/check_result.py` 拒绝 NaN/Infinity 与重复键，支持单例、有序批次与 list 形契约，核对 `input_inventory` 的 `size_bytes`/`sha256` 与实际输入文件一致，并校验契约 `cases[].claims`/`claims` 均有结果行或 `failure_ledger` 记录。
- **确定性环境快照**：新增 `scripts/env_snapshot.py`，记录白名单运行时事实、声明包版本与资源约束核对，生成规范 `content_sha256` 并支持 `--verify`；不导出环境变量或凭证。
- **比较与执行取证加固**：`scripts/compare_values.py` 对 NaN/Infinity/溢出返回 JSON 错误（退出码 2）并给出 `precision_warnings`，保留精确十进制文本；`scripts/run_capture.py` 将超时与启动失败分别登记，避免把超时误记为成功或普通失败。

全部资源均为 UTF-8 文本、Python 3 标准库脚本，无网络依赖、无符号链接与二进制文件，可按包内相对路径直接复用。

## 好效果

本地配对复跑（2026-12-19，本地重建的三例有序批次 transport / refinement / environment，同一模型独立 subagent 隔离运行）：**base（不加载 skill）本地分 41.5 分（实际效果 38.5/40）；加载已交付 Skill（170377）后本地分 90.228 分（实际效果 40/40）**。实际效果提升 +1.5 分（+3.75 pp），本地综合分提升 48.728 分；未解决证据缺口由 base 的 2 项（零字节产物未标记、产物 SHA-256 注册表缺失）降为 0 项。平台正式提交对照：历史基线 84405 为 63.6667 分，170377 为 64.6667 分（+1.0 分）。版本 1.1 对上述三项缺口做确定性修复，并附本地真实进程与契约对照测试；可复用脚本与明确的契约自查使每条主张都能回到输入文件行号与输出目录内产物哈希，便于抽样核对与新案例增量复用。

以上本地测量与对照测试不是平台官方分数；正式成绩以外部 Harbor 评测机对本题固定 3 个案例的实际运行与评分为准，本说明不声称任何新版本官方分数。

## 文件清单与范围

- `SKILL.md`：Skill 入口与完整工作流（含资源、用法与限制）。
- `SUBMISSION.md`、`README.md`、`GITHUB_URL.txt`。
- `scripts/inventory.py`、`scripts/compare_values.py`、`scripts/run_capture.py`、`scripts/env_snapshot.py`、`scripts/check_result.py`。
- `references/usage.md`、`references/result-schema.md`、`references/checklist.md`、`references/result-template.json`、`references/minimal-example.md`。

本提交包只含文本文件，不含账号凭证、API Key 或正式测试答案与正式测试输出。
