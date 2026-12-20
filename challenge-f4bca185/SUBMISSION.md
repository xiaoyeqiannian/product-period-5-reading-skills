## 好任务
汇总多篇文献的测量值时，读数相同可能来自不同重复实验。直接合并会改变样本量，照抄单位则可能把浓度放大千倍，忽略温度差与绝对温度的差异也会算错数值。
## 好作品
按 SKILL.md 将输入组织成长表，运行 `clean.py`。先读取 case.json 与同目录 task.md，核对单位、别名与任务规则，再用精确有理数转换和比较。rows 保留原文，changes 关联规则，review 列出需核对的行，relations 只给合并/冲突建议。默认支持浓度、面载量、温度与温差，并可用任务声明目标单位扩展到其他同量纲指标（SI 前缀、复合单位、°C/°F 等）；未知单位与量纲不匹配不猜测。se 只保留在 raw，不写作 sd；task 声明同 op 端点或 SD 不同即 conflict 时按规则列全关系。`rules.json` 是规则与别名注册表，`REFERENCE.md` 是字段、单位、规则与边界案例手册，`example-output.json` 是合成接口示例，不是平台正式案例或得分。
## 好效果
在本地自检中，`python3 selftest.py` 通过五个合成案例（默认三族量纲、task.md 关系与 se、MPa→kPa、kJ/mol、g/cm³、mPa·s、mL、°C/°F 与温差、逗号小数、`±`、上标指数、动态契约别名）以及失败隔离、空批与 example 输出一致性检查；三族固定案例的 rows 与既有基线候选一致，未引入回归。示例中两行阈值均为 20 g/m²，只有严格大于的记录越界复核；`python3 clean.py example.json demo-result.json` 可复现。上述均为本地合成验证，不代表平台正式案例或官方得分。
