## 好任务
汇总多篇文献的测量值时，读数相同可能来自不同重复实验。直接合并会改变样本量，照抄单位则可能把浓度放大千倍。
## 好作品
按 SKILL.md 将输入组织成长表，运行 clean.py。先核对单位和别名，再以有理数比较测量和界限。rows 保留原文，changes 关联规则，review 列出需核对的行。只提供合并建议。未知单位不猜测。clean.py 直接兼容常见字段别名和输出契约别名（cleaned_records/change_log/review_queue/result、audit/pending），并在输出契约含未知字段时以 null 标记、保持 partial。REFERENCE.md 是字段、单位、规则与边界案例手册；example-output.json 是合成接口示例，不是平台正式案例或得分。
## 好效果
本地合成对照中，旧脚本把 <0 和 >20 当作落在闭区间 [0,20] 的端点。新版区分严格不等号和含等号的界限。在 Skill 根目录执行 `python3 clean.py example.json demo-result.json`，核对两行的规范界限均为 20 g/m²，只有 >20 进入复核。更新版在不改变该示例和既有三个量纲结果的前提下，补充了字段别名、动态输出契约与异常输入的容错处理。此示例不代表平台结果。
