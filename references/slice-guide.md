# 第 6 步 · 增强切片

文创大师内置切片大师 v0.2.0 的方案、摆盘分析和路径核验功能。沿用已确认的零件、色区、材料、朝向、装配关系和保护面。只读本次用到的小节。普通 3MF 读写和按盘切片可直接走[原适配器](bambu-adapter.md)。增强分支的 `trial` 内部复用同一个适配器，不重复执行 `slice`。

## 输入与环境

- 按[环境配置](setup.md)核实 Windows 版 Bambu Studio、Python 3.10+、NumPy 1.24 至 2.x。无需另装切片大师。在技能根目录运行下列命令，路径换成项目内实际绝对路径，所有输出用技能目录外的新文件或新目录。找不到拓竹时，在 doctor、plan、stage、trial 使用相同的 `--bambu "已核实的程序路径"`。不要执行模型旁的程序。
- 有 3MF 先执行 `python -B -X utf8 scripts/bambu_project.py inspect --input "原件.3mf" --report "清单.json"`。增强分支只接受可核验的 editable_project。纯路径包不能倒推模型，混合包请找回原工程。保留原盘号和已有摆放，常规改参按[工程副本操作](changes.md)处理。
- STL 以毫米为单位。先核实真实机型、喷嘴、板材、耗材和用途。多件自动摆盘仅适合独立、共用一种耗材和同一支撑策略的零件。原位活动件、需要保留装配坐标或分别用料的部件，先按[分盘规则](slicing-parameters.md#按部件决定朝向分盘参数和支撑)建立保留零件关系及材料映射的可编辑工程。禁止把它们当散件一并重排。

下方的 `doctor`、`profiles`、`plan`、`stage`、`trial`、`deliver` 均在命令前加 `python -B -X utf8 scripts/slice_master.py`。尖括号内替换为实际摘要值。先运行 `doctor`，需要时用 `profiles machine --search "A1 0.4"` 或 `profiles filament --search "PLA Basic @BBL A1"` 查预设。

## 方案与摆盘

以下三种示例按需选一个。局部操作先读[可变层高和接缝](details.md)。涉及接缝先核对实际朝向，打印板后方可能和模型背面不同。

~~~text
plan "原件.3mf" --plates 4 --out "仅第4盘.json"
plan "支架.stl" --machine "Bambu Lab A1 0.4 nozzle" --bed "Textured PEI Plate" --filament "Bambu PLA Basic @BBL A1" --goal speed --out "提速.json"
plan "圆顶.3mf" --object-id 2 --layer-band 10:21.6:0.12 --seam paint --seam-angle 45 --seam-width 6 --out "局部.json"
~~~

1. **确认打印方案。** `plan` 只分析。根据 `review_checks` 查[切片参考库](printing-sources.md)，对照机型、材料、用途，解释原值、建议值、代价和未验证项。只要求分析时在此停止。需要试切时，先让用户确认方案与允许的盘号。多盘改层高曲线须明确同意全部盘，不能扩大已确认的范围。
2. **生成工程。** 用 `stage "局部.json" --accepted <plan_sha256> --out "摆盘目录"`。文件摘要均取上一步输出，仅用于核对版本。STL 调用本机拓竹排盘并导出未切片工程。已有 3MF 保留摆盘。查看 `layout.json` 的盘号和候选工程，按需看 settings 和 changes。原版是 base，有实质改动才有 alternative。
3. **单独验收摆盘和参数。** 对每个候选用适配器 `inspect` 并按[工程回读](bambu-adapter.md#打开工程与回读)打开工程核对，特别留意自动排盘后的背面朝向、尺寸、槽位、支撑拆除空间和活动间隙。展示实际效果，等用户明确验收后才能试切。改过的模型、预设、布局或参数须回到受影响步骤重新核对。不得用新算的摘要代替用户确认。

目标选项 `standard` 沿用现有工艺，`speed` 试较厚层，`quality` 试细层，`light` 试降低填充，`strength` 试增加墙数，`support` 试另一种支撑配置。每次只对比一个备选。只选部分盘或局部细化用 standard。STL 可用 `--orient original` 保留竖直方向，也可逐件指定。支撑参数 `--support` 可选 `auto`、`off`、`normal`、`tree`。自动评分不能证明支撑可拆或配合合格。

## 试切

执行 `trial "摆盘目录/layout.json" --accepted <layout_sha256> --out "试切目录"`。仅按刚验收的工程试切，不重新摆盘。核对各盘的估时、用料和[告警](printing-sources.md#告警与复查)。仅对范围一致、核验通过的候选按提速或省料目标排序。强度、表面质量、拆撑和配合需要看预览或实物。出现问题按[单步回退](slicing-automation.md#单步回退与返回适配器)处理，禁止擅自接管桌面或连续重启。

## 预览与交付

按 comparison.json 各行的 verification 路径找到旁边的 `output/sliced.3mf`，用[原生预览](bambu-adapter.md#打开已有路径预览)检查首层、逐层路径和高风险部位。局部调整核对 observed 的实际层距与每层首个外墙起点。未预览就明示待核对，未命中不承诺效果。

用户验收并选定候选后，执行 `deliver "试切目录/comparison.json" --accepted <comparison_sha256> --choice alternative --out "交付目录"`。选原版时改为 `--choice base`。先给共用的 `01-editable.3mf`，说明可回「准备」页调参，改后重切。再给选中各盘的 `02-plate-XX.gcode` 和清单。试切与交付都不发送打印。发送须回到[第 7 步](../WORKFLOW.md#7-发送打印与实物反馈)，另行核对设备、供料和本轮授权。
