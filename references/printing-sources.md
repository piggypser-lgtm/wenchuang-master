# 文创大师 · 切片资料来源与用途

沿用[文创大师 v1.4.3 的资料编号](https://github.com/piggypser-lgtm/wenchuang-master/blob/v1.4.3/references/resource-library.md)，只收录切片相关的摘要、复核要点与原文入口。下表将参数来源、设计参考和实际试切分开。生成方案时，工具从本地文件选取相关提示。外部原文供按需核查，不会随每次切片联网下载。

| 来源 | 解决什么问题 | 怎么用，有何限制 |
| --- | --- | --- |
| R8 · [拓竹 BBL 预设](https://github.com/bambulab/BambuStudio/tree/master/resources/profiles/BBL) | 这台机器能用什么工艺、耗材和打印板？ | STL 从本机安装版读取机型、耗材和工艺，解析继承关系。在线主分支可能与本机不同。 |
| R8 · [Bambu Studio 文档](https://wiki.bambulab.com/en/software/bambu-studio)、[质量排查](https://wiki.bambulab.com/en/knowledge-sharing/common-print-quality-problem)、[命令行](https://github.com/bambulab/BambuStudio/wiki/Command-Line-Usage)、[3MF 读写实现](https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Format/bbs_3mf.cpp) | 如何指定盘号、识别工程覆盖项、解释警告？ | 按安装版本查证。[版本及问题记录](https://github.com/bambulab/BambuStudio)可作线索。以本机实际回读、预览与运行结果复核。 |
| R1 · [劳伦斯伯克利国家实验室 3D 打印知识库](https://3dprinting.lbl.gov/3d-printing-knowledge-base) | 换个方向受力会怎样？悬空处能否跨过去？配合是否要先试？ | 复核层间受力、桥接、装配和试样。该知识库标注 BETA，不提供本机通用公差或强度保证。 |
| R2 · [Prusa 打印设计指南](https://help.prusa3d.com/article/modeling-with-3d-printing-in-mind_164135) | 换朝向能否减少支撑？接触面会不会留下痕迹？ | 提供 FDM 朝向、支撑、分件与配合思路。必要时提出改模建议，保留原件。 |
| R2 · [Prusa 材料指南](https://help.prusa3d.com/category/material-guide_220) | 换材料后要重新考虑哪些特性？ | 用于比较材料类别、用途和准备条件。不可照搬其他设备的温度、速度或间隙。 |
| R8 · 所用耗材与打印板厂家的产品指南、技术数据表（TDS） | 某一卷料能否搭配这块板？要不要干燥？ | 按品牌、系列和板型查官网，记录具体链接和版本。没有确切资料就标明待核实。 |
| 项目文件和本次 Bambu Studio 结果 | 实际用的哪套参数？预计耗时和用料是多少？ | 读取原工程、对象设置、分盘结果和告警。估算值可比较，外观、强度和拆支撑要看预览或实物。 |
| 开发参考 · [Bambu Studio Advisor MCP v1.1.0](https://github.com/JohanRouyer/BambuStudio-Advisor-MCP/tree/v1.1.0) | 预设如何逐级解析？方向和指标怎么比较？ | 借鉴实现思路，运行时无需启动该服务。参见[第三方声明](../THIRD-PARTY-NOTICES.txt)。 |

## 方案复核

以下各节首段供方案摘要按需读取。编号表示查证路径，不能据此声称已读在线原文。只有核过原文才引用其具体结论，无法访问时标明缺口。

### STL 摆放
R1、R2、R8 · 核对本机预设。六向初选后，再看受力方向、外观面和首层接触。

接地面积是几何估算。结合打印板、首层轮廓和可用空间判断。倾斜摆放可能更合适。受力件要检查负载是否容易沿层间拉开。悬垂角先确认测量基准。桥接提示可由原朝向触发，分清 current 和 chosen 的 bridge_pct，并检查入选方向的两端支点和跨度。

### 可变层高与接缝
R8 · 核对对象、最终摆放、原有标记和喷嘴范围。用模型外墙层距和起点复查切片结果，预览其他轮廓。

高度曲线的序号按工程构建顺序确定。参阅拓竹的 [3MF 读写](https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Format/bbs_3mf.cpp)、[层高曲线](https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Slicing.cpp)、[三角面标记](https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/TriangleSelector.cpp)和[接缝选择](https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/GCode/SeamPlacer.cpp)。本工具根据用户确认的区间或扇区写入工程副本，具体落层和接缝位置由本机切片器决定。

### 已有工程
R8 · 核对所选盘的对象设置、材料槽和局部覆盖，保留原摆放。

先区分可编辑工程、混合文件和纯打印路径。逐件核对层高、墙数、填充和支撑。遇到手涂支撑、修改器或多料分区，查看详细清单和预览，不能用全局开关替代局部标记。

### 支撑和配合
R1、R2 · 先看支撑能否取出，保护精细件、配合面和活动间隙，必要时先试配。

比较换方向、免支撑、普通与树状支撑。看工具入口和拆除路径，尽量避开爪尖、榫槽、薄壁及活动结构。孔槽和运动件要分清单边与总间隙。尺寸不确定时建议打印原尺寸小样，不整体缩放。若需分件或改结构，说明原因，等用户决定。

### 强度
R1、R2 · 先核对实际受力与层纹方向，再看加墙是否有用，强度仍需试打。

墙数增加会影响时间和用料，不能从切片结果推算产品承载能力。若卡扣从根部反复开裂，建议回到结构设计检查过渡和变形空间。

### 材料与板材
R2、R8 · 按具体耗材和板型核对兼容性、温度和干燥条件，保留未确认项。

材料大类只用于初筛。核对当前预设、实际料卷与板材厂家的要求。发生冲突时先查清型号和适用范围，不能用相近产品的参数直接覆盖工程。

### 参数与试切
工具规则 · 标清原值、候选值、调整理由和代价。用同条件试切比较时间和用料。

例如在设备范围内，提速方案可以试较厚层，曲面台阶可能更明显。省料方案可试降低稀疏填充，要看顶部承托。保细节可试更薄层，同一模型可能耗时更久。候选值来自工具规则，不能归为厂家推荐。原值已达到目标范围时保留一套。

### 告警与复查
R8 · 定位盘号、对象与原始提示。对照本机版本和实际预览，查明问题后再决定是否重切。

支撑风险回查「支撑和配合」，附着、翘边或换料问题回查「材料与板材」。保留无法确认的差异和告警。出现阻断问题时不把结果当作合格文件交付。
