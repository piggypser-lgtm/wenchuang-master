# 文创大师

把图片中的特征做成用户用得上的物件。复杂外观默认用 Tripo，精确功能结构由 Blender 代码构建。简单形体直接用 Blender。各条路线最终都在 Blender 中验收和修改。

## 确认图片主体

首轮只确认图片主体。技能入口已包含本步说明，直接看图。

看全图片，说明打算提取哪个主体、整体还是局部、要保留哪些可见特征。标明版本和仍看不清的部位。缺图请用户上传。多个对象都可能是主体时，请用户选定。遮挡影响识别时，请指明位置或补拍。

展示后给出“满意，进入可行性判断”和“需要调整主体或特征”。等待实际答复。用户改选主体或范围时，更新后再确认。

## 逐步确认与上下文使用

- **逐项验收。** 每个独立成果自检后，展示结果、版本和未验证项。让用户选“满意，进入【具体下一步】”或“需要调整”。收到明确接受再继续。用户提出修改就留在本步，改完再验。
- **沿用已确认的决定。** 版本和范围均相同时，直接引用原结论。沉默、超时、工具成功、询问细节或总体委托都不算验收。安装、对外上传、付费生成和发送打印，各须取得相应授权。遇到疑义查[交互边界](references/interaction.md#必须执行的推进规则)。
- **资料按需读。** 只取当前任务的小节或命中的库条目。同一轮复用已读的完整正文。内容缺失、损坏或来源有变时才定向补读。
- **工具先给摘要。** 列出对象或盘号、版本、关键测量或差异、告警、未验证项及完整产物路径。明细按疑点展开，需人工判断时展示实际图像、几何或路径证据。[Blender 返回](references/blender.md#连接与场景) · [Bambu 报告](references/bambu-adapter.md#按摘要定位明细)
- **长任务接续。** 从[简短记录](references/project-record.md#长任务的续接记录)和当前工程继续，只补本轮缺少的证据。

## 按阶段执行

### 1. 主体与可行性

先完成本页的[主体确认](#确认图片主体)。用户接受后，再判断外观、功能、整合和制造。说明可行条件、缺什么信息或为什么需要拒绝当前目标。用户接受评估后才讨论品类。

**读取依据。** 本轮已有[四项依据](references/feasibility.md#分别评估外观功能整合与制造)就直接复用。首次取文，从本次技能目录运行一次 `python -B scripts/read_feasibility.py`，直接使用返回的 JSON 正文（包括 Unicode 转义）。缺少 Python 时用宿主的 UTF-8 阅读工具只取该节。结构看不清时查[定向补拍](references/feasibility.md#照片看不清结构时定向补拍)。

### 2. 共创用途，确定参数

1. **选品类。** 从[品类库](references/product-library.md#筛选与条目用法)筛选，默认给三个方向和“给我提供更多选项”。用户已有目标，就在指定品类内[继续共创](references/co-design.md#品类探索与继续扩展)。桌搭需求可查[数码收纳与支架](references/desktop-digital-accessories.md#用途共创怎么用)。
2. **定用途。** 主体特征适合时询问是否加入[互动玩法](references/co-design.md#用途方案中的互动与机构共创)。优先复用[实物验证过的机构](references/mechanism-reuse.md#先选成熟核心再适配外围)，选择[满足用途的最少零件方案](references/design-rules.md#机械与可动结构优先选择最少零件方案)。
3. **定参数。** 用途确认后、绘图前[查官方规格或一手测量](references/parameter-research.md#web-access-与资料选择)。标明实测值、设计值和待试验值，请用户确认。

### 3. 先确认主视图，再生成其他视图

1. 展示主视图，等用户确认。
2. 生成其他视图。对照主视图[检查一致性](references/multiview-design.md#主视图先行与一致性检查)，展示整套视图并单独验收。
3. 整套视图获接受后，判断[哪些部位保留、单独生成或由代码重建](references/hybrid-modeling.md#2-整体多视图后的部位拆分判断)。需要取舍时，先让用户确认。
4. 制作并单独验收[带尺寸的参数图](references/multiview-design.md#参数图必需视图与参数依据)，包括主展示视图、正视图、左视图、右视图和顶视图。

### 4. 建模、试样与细化

- **分工和环境。** 图纸验收后，[按部位确认分工和验收点](references/modeling-plan.md#建模分工按对象确认)，再[核验工具环境](references/setup.md#运行前发现能力)。两项分别获接受后才开始建模。
- **Tripo 外观。** 需要去除或单独生成某部位时，先确认[派生主视图，再确认整套输入](references/multiview-design.md#面向-tripo-的派生多视图)。用户接受[生成计划](references/tripo.md#生成前准备与确认)后再生成。候选回 Blender 检查，供用户[保留、比较或重新生成](references/tripo.md#候选保留比较与重新生成)。
- **功能草模。** 通过 Blender MCP 实际执行代码。各路线均按[草模验收](references/blender.md#建模)核实尺寸、接口和装配路径。机械件同时考虑[可打印性与支撑易拆性](references/design-rules.md#代码建模中的可打印性与支撑易拆性)。高风险机构优先做[原尺寸试样](references/modeling-plan.md#试样子流程及返回节点)。
- **细化。** 草模验收后，以还原已确认设计图的外观为最高优先级。使用[低分辨率预览](references/blender.md#细化阶段使用低分辨率预览渲染)，局改按[受影响范围](references/blender.md#局部改动的复查范围)复查。每次交付前做[形体与表面检查](references/blender.md#每次交付前的形体与表面检查)。面数已影响效率、有关节或内部连接时，分别查拓扑优化、机构极限状态或连接根部的检查方法。

### 5. 按已确认色区拆件，再导出

模型整体验收后，确认[拆哪些部位、怎样装回](references/blender.md#按已确认色区拆件)。固定拆件默认采用紧实榫卯，核对[榫槽强度及余量](references/design-rules.md#固定连接与活动配合)。新增拆件须验收分解与复装结果。导出后[回读实际文件](references/blender.md#阶段证据)，核对尺寸、零件、实体与色区。

### 6. 分盘、切片与交付

**受支持的操作一律用包内适配器。** 有 3MF 时先用[适配器](references/bambu-adapter.md#在用户项目运行命令)执行 `inspect --input "<本轮文件.3mf>"`，核对 `file_role`、盘号和版本。纯切片包可预览，改参或重切须找回可编辑工程。禁止用自写脚本、裸 CLI 或 Computer Use 替代受支持操作。

仅对[缺少能力或有证据失败的单步](references/slicing-automation.md#单步回退与返回适配器)换入口，先选免占桌面的方式。确需 Computer Use 接管鼠标键盘，先说明卡在哪一步、原因、预计占用多久、可用的免占用替代方式，取得本轮对应授权再操作。结束即交还桌面，后续支持步骤继续用适配器。

1. **打印方案。** 逐件确认[范围、朝向、分盘和支撑](references/slicing-parameters.md#按部件决定朝向分盘参数和支撑)。多盘默认共用一个可编辑 3MF，沿用已有盘号与摆放。只在用户要求或配置不兼容时分工程。STL 自动摆盘、目标优化、方案对比、可变层高或接缝调整走[增强切片](references/slice-guide.md)。仅在增强切片时，从技能根目录用 `python -B -X utf8 scripts/slice_master.py` 依次运行 `doctor` 和 `plan`。两种流程都需展示方案并等待确认。
2. **摆盘和参数。** 打印方案获接受后，普通流程先核对或建立可编辑工程，需改参时用 [prepare](references/bambu-adapter.md#准备参数变更) 修改副本。增强切片用 `stage` 生成未切片工程和 `layout.json`。对各待验工程执行 `inspect` 和 `open --mode project`，按[回读条件](references/bambu-adapter.md#打开工程与回读)核实实际摆盘和生效参数，请用户单独验收。
3. **执行切片。** 配置获接受后，只切获准的工程和盘。普通工程用 [slice](references/bambu-adapter.md#对已选盘执行切片)。增强切片用 `trial` 读取已验收的 `layout.json`，由它调用同一适配器，不再另跑 `slice`。沿用同条件下的失败与回退记录，按需处理[弹窗](references/bambu.md#弹窗警告与自动处理)。
4. **预览、验收和交付。** 复用本轮核验报告。界面或外部脚本生成的 3MF 用 [inspect / compare](references/bambu-adapter.md#处理切片差异) 核对。按需打开[已有路径](references/bambu-adapter.md#打开已有路径预览)，[检查实际逐层路径、首层和风险部位](references/bambu.md#切片检查)，展示预览、用时、用料、告警和方案差异。用户验收并选定后，增强切片用 `deliver` 提取所选版本。每盘[先列可编辑工程及盘号，再列对应的 G-code](references/bambu.md#每盘切片文件交付)。前者可回「准备」页调参，改后重切受影响盘。后者用于查看路径及另行授权后打印。

### 7. 发送打印与实物反馈

切片检查通过、用户接受结果并另行授权本轮打印后，才[发送并跟踪](references/bambu.md#发送与跟踪)。按[实物反馈](references/bambu.md#实物反馈)调整受影响的步骤。保存采用的图纸、参数、脚本、可编辑模型、对应工程及验证证据，标明未试打的部分。

其他问题查[阶段与问题索引](references/resource-library.md#阶段与问题路由)。按[部件需求选工具](references/modeling-tools.md#按问题选择)，如 CadQuery、SMLib、Sand3D 或 Trimesh。
