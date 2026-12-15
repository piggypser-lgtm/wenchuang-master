# 修改已经存在的拓竹工程

可变层高、接缝靠后和接缝绘制请直接用[局部方案](details.md)。下面的 prepare 用于常规已有字段。

先 inspect 当前文件。读取清单中的 global_settings、对象 metadata、耗材槽位和盘号。给用户看清楚要改的内容和范围。确认后执行。只允许已支持的字段，可查 scripts/bambu_3mf.py 的工艺和耗材白名单。

在新文件中写入改动数组。例子把原本已有的全局填充由 15% 调到 12%，实际值必须来自清单。

~~~json
[{"scope":"global","key":"sparse_infill_density","from":"15%","to":"12%"}]
~~~

对象用 scope 为 object 并额外传入精确的 name。只能修改原工程已经存在且能唯一识别的对象字段。列表字段需要在 from 和 to 中提供同长度的完整数组，只改变指定槽。槽位在界面上从 1 开始。更换耗材预设涉及多项参数，不能只改材料名称或颜色。当前版本不能自动完整替换现有工程的材料预设。

从技能目录运行以下命令。工程和报告都写到技能目录以外的新路径。

~~~text
python -B -X utf8 scripts/bambu_project.py prepare --input "原件.3mf" --changes "改动.json" --output "副本.3mf" --report "改动结果.json"
python -B -X utf8 scripts/bambu_project.py compare --before "原件.3mf" --after "副本.3mf" --report "差异.json"
~~~

核对设置、标记、模型、实例和分盘。按新副本重新 plan。独立修改不会更新旧的 G-code。仅改某一盘且作用范围明确时，可以 --plates 4 这样的方式指定重切盘号。
