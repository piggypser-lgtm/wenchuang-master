<div align="center">

# 🎨 文创大师 · wenchuang-master

**一张图片 → 一件能真正打印出来的文创产品**

把照片、插画、图案或设计稿，通过和 AI 一步步共创，变成手机支架、笔筒、钥匙扣、解压玩具等可以 3D 打印的实用文创。

[![version](https://img.shields.io/badge/version-1.5.0-blue)](https://github.com/piggypser-lgtm/wenchuang-master/releases/tag/v1.5.0)
![license](https://img.shields.io/badge/license-MIT-green)
![python](https://img.shields.io/badge/python-3.10%2B-yellow)
![skill](https://img.shields.io/badge/AI%20Skill-SKILL.md-purple)

</div>

---

## ✨ 它能做什么

你上传一张图，比如自家的猫、一个吉祥物、一幅插画，告诉 AI 你想把它做成文创。文创大师会带着 AI 助手，像一位有经验的产品设计师一样陪你走完全程：

- 🔍 **认出图里的主体**：确认你想保留哪些特征
- 🧭 **判断能不能做**：从外观、功能、整合、制造四个角度评估可行性
- 💡 **一起想用途**：从 **12 大类、71 个产品原型**里给出方向，也可以继续要更多选项
- 📐 **出图纸**：主视图、多视图、带尺寸的参数图，逐张确认
- 🧱 **建模**：Tripo 生成个性化外观，Blender 代码构建精确的功能结构，两者整合
- ⚙️ **加入互动机构**：从 **15 张经过许可核对的机构卡片**（铰链、卡扣、弹簧夹、可动关节等）中复用成熟结构
- 🖨️ **内置切片大师**　说出想打细的位置或希望藏接缝的方向。文创大师准备可编辑工程，等你确认摆盘和参数，再调用本机 Bambu Studio 试切，交付共用 3MF 和分盘 G-code。

> **核心原则：每一步都要你点头才往下走。** 沉默不算同意，工具运行成功也不算验收。安装软件、付费生成、发送打印都会单独征求你的授权。

---

## 🗺️ 工作流程

```mermaid
flowchart LR
    A[📷 上传图片] --> B[1 确认主体<br/>判断可行性]
    B --> C[2 品类 → 用途<br/>→ 查证参数]
    C --> D[3 主视图 → 多视图<br/>→ 参数图]
    D --> E[4 分工与环境<br/>→ 建模 → 细化]
    E --> F[5 分色拆件<br/>→ 导出]
    F --> G[6 打印方案 → 摆盘与参数<br/>→ 切片 → 预览和交付]
    G --> H[7 授权打印<br/>→ 实物反馈]
    H -.需要调整.-> C
```

每一步都由你确认。比如主视图确认后再生成其他视图，图纸确认后再开始建模。到了切片这一步，你可以先看摆盘、改参数，满意后再试切。

---

## 🚀 快速开始

### 1. 安装

**[下载文创大师 v1.5.0 正式安装包（ZIP）](https://github.com/piggypser-lgtm/wenchuang-master/releases/download/v1.5.0/wenchuang-master-v1.5.0.zip)** · [查看版本说明](https://github.com/piggypser-lgtm/wenchuang-master/releases/tag/v1.5.0)

文创大师已内置切片大师 v0.2.0 的功能，安装这一个包就能从图片做到切片。如果你已经有模型，只想调参和切片，也可以单独使用[切片大师 Skill](https://github.com/piggypser-lgtm/slice-master)。两者可以共存。

**Codex 和 Claude Code（本地安装）**

1. 在下表选一个安装位置。希望在所有项目中使用就选“用户级”，只在一个项目中使用就选“项目级”。如果对应的 `skills` 文件夹还没有，先创建它。

   | 工具 | 用户级 | 项目级（从项目根目录开始） |
   |---|---|---|
   | Codex | `~/.agents/skills/` | `.agents/skills/` |
   | Claude Code | `~/.claude/skills/` | `.claude/skills/` |

   `~` 表示你的用户目录。在 Windows 文件资源管理器的地址栏输入 `%USERPROFILE%` 即可打开。

2. 解压安装 ZIP，找到打开后就能看见 `SKILL.md` 的 **`wenchuang-master` 文件夹**，把这个文件夹整个复制到上一步选好的 `skills` 里。如果解压工具让你直接指定目标目录，选到 `skills` 这一层即可，ZIP 自带下一层 `wenchuang-master`。
3. 打开目标目录，依次进入 `skills → wenchuang-master`，应当就能看到 `SKILL.md`，旁边有 `references` 和 `scripts`。新开一个会话，在 Codex 中输入 `$wenchuang-master`，在 Claude Code 中输入 `/wenchuang-master`。

**Claude 网页版／桌面版**如果提供技能上传入口，可在 **Customize → Skills → + → Upload a skill** 选择安装 ZIP。其他 AI 助手请使用各自的技能安装入口，保留 `wenchuang-master/SKILL.md` 的目录结构。

> 后台切片需要 AI 助手能在你的 Windows 电脑上运行 Python 并调用本机 Bambu Studio。只把 ZIP 上传到云端，无法直接调用你电脑上的切片软件。

### 2. 使用

**从一张图片开始**，上传参考图后可以这样说。

> 使用 $wenchuang-master，把这张图片的视觉特征做成可打印文创。先和我确认主体和想保留的特征，等我确认后再判断可行性，一起讨论用途；后续每步也让我看过成果再继续。

**已有 STL 或可编辑的拓竹 3MF**，可以直接从第 6 步开始。

> 用文创大师把这个模型顶部 10 毫米打细一点，接缝尽量放在背面。先给我看两个方案的摆盘和参数，我确认后再比较两版的打印时间和用料。

### 3. 用自然语言调参数

| 你想要的效果 | 文创大师怎么处理 |
|---|---|
| “怎么摆才能少用点支撑？” | 比较 STL 的摆放方向，结合接触面积、悬空区域和需要保护的表面给出建议。已有工程沿用你的摆盘。 |
| “顶部打细一点，下面还是照旧。” | 用可变层高细化指定高度区间。调整会影响这个零件在该高度的整个截面。 |
| “接缝能不能藏到背面？” | 先确认模型背面朝哪儿，再设置靠后偏好或按方向绘制接缝。试切后抽查每层首个外墙起点，其他轮廓看预览。 |
| “我想早点打完，看看能省多久。” | 保留原方案，再试一套提速参数，对比两版的预计用时、用料和告警。 |

AI 读取本机预设，提出修改建议。你先确认方案，再验收实际摆盘和参数。**Bambu Studio** 负责自动排盘、生成支撑、计算路径和估算用时用料。文创大师在后台调用它，核对输出并解释差异。详见[增强切片流程](references/slice-guide.md)和[切片参考资料](references/printing-sources.md)。

### 4. 增强切片交付的文件怎么用

1. **先打开 `01-editable.3mf`**。多盘默认共用这一份工程，可以回到「准备」页换耗材、改参数。改完后要重新切片。
2. **每个选中的盘对应一份 `02-plate-XX.gcode`**。其中的打印路径已经固定。核对打印机、材料和预览后，再单独决定是否发送打印。生成文件不会启动打印机。

---

## 🧰 需要的环境

只需要准备当前步骤用到的工具。已有模型，直接切片时可以跳过建模环境。

| 阶段 | 需要 | 是否必需 |
|---|---|---|
| 设计（主体到参数图） | 能读图、能展示二维图纸的 AI 助手 | ✅ 必需 |
| 参数查证 | 联网搜索与网页读取 | 推荐 |
| 建模 | [Blender](https://www.blender.org/) + Blender MCP | ✅ 建模时必需 |
| 复杂外观 | [Tripo](https://www.tripo3d.ai/)（插件、MCP 或 CLI） | 可选 |
| 精密部件／几何检查 | CadQuery、Trimesh、3D Print Toolbox、Sand3D 等 | 可选 |
| 切片 | [Bambu Studio](https://bambulab.com/download/studio) | 切片时必需 |
| 增强切片 | Windows、本机 Bambu Studio、Python 3.10+、NumPy 1.24 至 2.x | 仅此分支需要 NumPy，原 3MF 适配器仍只用标准库 |
| 实际打印 | 在线的打印机 + 本次授权 | 打印时必需 |

缺少某个工具时，AI 会先列出具体安装方案（版本、来源、安装位置），**等你同意后才安装**。详见 [环境配置](references/setup.md)。

---

## 📦 包里有什么

```text
wenchuang-master/
├── SKILL.md                  # 技能入口与逐步确认规则
├── WORKFLOW.md               # 完整中文工作流程
├── references/               # 按需查阅的参考文档
│   ├── feasibility.md        #   可行性四项依据
│   ├── co-design.md          #   用途共创
│   ├── product-library.md    #   12 类 71 个产品原型
│   ├── mechanism-library.md  #   机构卡片库
│   ├── toy-mechanisms.md     #   玩具与可动机构
│   ├── multiview-design.md   #   多视图与参数图
│   ├── blender.md            #   Blender 建模与验收
│   ├── tripo.md              #   Tripo 生成流程
│   ├── slicing-*.md          #   切片参数与自动化
│   └── ...
├── scripts/
│   ├── bambu_project.py      # Bambu 项目适配器（inspect / prepare / compare / slice / preview …）
│   ├── bambu_3mf.py          # 3MF 读写
│   ├── slice_master.py       # 方案、摆盘、试切对比与交付
│   ├── read_feasibility.py   # 读取可行性评估依据
│   ├── read_stage.py         # 按阶段读取中文流程
│   ├── check_package.py      # 发布前自检与打包
│   └── tests/                # 单元测试
├── assets/                   # 项目配置模板、微信二维码
└── agents/openai.yaml        # Codex 界面信息
```

AI 只在需要时读取对应的参考小节，不会一次把所有资料都塞进上下文。

### Bambu 项目适配器

`scripts/bambu_project.py` 只用 Python 标准库，可以离线处理 Bambu Studio 的 3MF 工程：

| 命令 | 作用 |
|---|---|
| `inspect` | 读取版本、参数、零件、盘号，生成清单 |
| `prepare` | 定向修改已支持的参数，其余内容保持原样 |
| `compare` | 比较两个工程的配置、对象和分盘差异 |
| `slice` | 对指定盘执行离线切片并检查产物 |
| `preview` | 生成只供查看的预览副本 |
| `open` / `review` | 打开工程；查阅切片告警 |

> Windows 版 Bambu Studio **02.09.02.65** 已用 A1、0.4 mm 喷嘴的四盘工程实测。AI 可以在工程副本里改参数，按你确认的盘号后台切片，再生成保留原 G-code 的独立预览包。02.09.02.62 和 02.09.01.70 继续支持这三项操作。02.08.02.61 已实测可切片。其他版本先在副本上试切。
>
> 打开工程前，AI 先用内置适配器的 `inspect` 检查 3MF。确需接管鼠标键盘时，会说明原因和预计占用时间并征得你同意。你在 Bambu Studio 中看过切片预览并确认后，再单独决定是否发送打印。[适配器说明](references/bambu-adapter.md)

---

## 🧪 检查与打包

用 Python 3.10+ 检查及打包。运行全部单元测试还需 NumPy。在技能包根目录运行：

```bash
# 检查发布清单、编码、相对链接和常见私有信息
python -X utf8 scripts/check_package.py

# 运行单元测试
python -X utf8 -m unittest discover -s scripts/tests -v

# 打包（默认不覆盖已有文件，需要覆盖时加 --overwrite）
python -X utf8 scripts/check_package.py --zip ../wenchuang-master-v1.5.0.zip
```

结构检查通过不代表流程行为正确或模型一定能打印。

---

## 📌 能力边界

为了让你对结果有准确的预期，这里如实说明还没做到的事：

- 已完成：单元测试、在隔离工程副本上的参数准备与离线切片验证
- **尚未完成**：在线生成、跨平台自动控制、实物打印的端到端测试
- 几何检查、切片检查、实物手感与耐用性是三件事，需要分别验证
- 封闭网格和切片预览**不能证明**花瓶不漏水，承重、耐热等都需要实物测试
- 机构卡片中未试打的结论会如实标注，不外推到任意参数

---

## 🤝 参与贡献

欢迎提交新的产品原型、机构卡片或流程改进。提交时请说明：

1. 使用的真实输入（图片、模型或工程）
2. 改动的理由
3. 实际验证到了哪一步（几何、切片还是实物）

新增资源需要同步更新发布清单，并通过 `check_package.py`。

---

## 📄 许可证

本包原创的说明文档和脚本采用 [MIT 许可证](LICENSE)。

外部参考及许可见[第三方声明](THIRD-PARTY-NOTICES.txt)。安装包不含 Bambu Studio、系统预设或第三方 CAD 模型。程序、库、模型、图片及用户素材各自遵循原有许可。

---

## 💬 合作与交流

欢迎扫码交流AI建模和3D打印，或洽谈项目合作。

<img src="assets/wechat-qr.jpg" alt="合作与交流微信二维码" width="280">
