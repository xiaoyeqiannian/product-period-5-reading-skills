# 多文档比较与整合 / Comparing and Synthesizing Multiple Research Papers

Bohrium Playground 2026-12（第 5 期）文献阅读赛道 `challenge-95061011` 的
Skill 作品。入口是 [`SKILL.md`](./SKILL.md)，提交说明见
[`SUBMISSION.md`](./SUBMISSION.md)。

## 用途

把多篇研究论文整理成可逐格复核的共同字段比较矩阵，先对 task、metric、units、
material、pollutant、budget 六道条件门做三值判定，再给出带原文定位的综合结论、
冲突清单、缺失项与局限。适用于多文档阅读、方法/结果比较与证据综述，不提供
正式测试答案，也不推断显著性、因果性或跨不相容条件排名。

## 文件

- `SKILL.md`：工作流程、输入输出、预算内的增量交付和证据要求。
- `references/fields.md`：字段字典、六 gate 规则、F1/量表方向规则和审计输入。
- `references/claim.md`：综合结论、比较表与比较门控输出模板。
- `references/checklist.md`：按公开评分维度组织的自查表。
- `references/usage.md`：脚本调用、输入输出、依赖、异常处理和限制。
- `references/minimal-example.md`：明确标注为合成的可复跑示例。
- `references/result-template.json`：运行时未给输出 schema 时的回退模板。
- `scripts/survey_corpus.py`：JSON/Markdown/文本语料的确定性文档与段落清点。
- `scripts/count.py`：报告/研究/臂计数、重复报告、缺失/冲突分母和已知研究交集。
- `scripts/compare.py`：F1 别名/平均方式、量表方向与十进制反向计分比较。
- `scripts/audit.py`：独立登记表上的引文、角色、清单、研究/终点和冲突对审计。
- `scripts/validate_result.py`：`result.json` 契约字段、`case_id` 与定位符自检。
- `GITHUB_URL.txt`：本作品公开目录链接（首行 URL，第二行入口文件）。

## 运行

所有脚本只依赖 Python 3 标准库，评测安装路径为 `/skills/weekly-skill`：

```bash
cd /skills/weekly-skill
python3 scripts/survey_corpus.py /input > /app/work/inventory.json
python3 scripts/count.py < /app/work/arms.json
python3 scripts/compare.py < /app/work/pair.json
python3 scripts/audit.py < /app/work/claim.json
python3 scripts/validate_result.py /app/output/result.json /input/case.json
```

最终把全部 `output_contract` 字段与真实 `case_id` 写入
`/app/output/result.json`。详见 `references/usage.md` 与 `references/checklist.md`。
