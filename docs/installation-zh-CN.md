# 在另一台电脑安装 AAA Shelf Tools

本指南以 Windows 上的 **Blender 5.2 LTS / 5.3** 和 **AAA Shelf Tools 1.5.6** 为例。本版的安装和基本功能已在 Blender 5.2.2 上验证。macOS 和 Linux 可以按相同的扩展安装流程操作，目前尚未实机验证。

## 一、下载和解压

1. 打开 [v1.5.6 发布页](https://github.com/a183508996-coder/aaa-shelf-tools/releases/tag/v1.5.6)，下载 `aaa_shelf_tools-1.5.6.zip`。
2. 从各自的发布页获取 [Maya Workflow Kit 0.34.0](https://github.com/5hyuns/maya-workflow-kit-for-blender/releases/tag/v0.34.0) 和 [LoopTools](https://extensions.blender.org/add-ons/looptools/)。三个插件安装文件均保持 ZIP 格式。


## 二、在 Blender 里安装三个扩展

1. 在目标电脑打开 Blender，进入 **编辑 → 偏好设置 → 获取扩展**（**Edit → Preferences → Get Extensions**）。
2. 点击面板右上角的小下拉菜单，选择 **从磁盘安装…**（**Install from Disk…**）。
3. 先选 Maya Workflow Kit 的 ZIP。如果安装对话框提供「启用」或「安装后启用」，保持勾选。
4. 回到相同菜单，分别安装 LoopTools 和 AAA Shelf Tools，每次选择一个 ZIP。
5. 在 **偏好设置 → 插件**（**Add-ons**）依次搜索 `Maya Workflow Kit`、`LoopTools` 和 `AAA Shelf Tools`，确认三项都已启用。目标电脑已有同版本的依赖时，确认启用即可。

[Blender 手册的从磁盘安装说明](https://docs.blender.org/manual/en/5.2/editors/preferences/extensions.html)

## 三、导入并打开 AAA 工具架

1. 在 **偏好设置 → 插件** 搜索 **AAA Shelf Tools**，展开该条目，点击 **导入 AAA 工具架**。
2. 回到 Blender 主窗口，点击右上角 **Maya | Blender** 切换区中的 **Maya**。在顶部工具架的标签行点击 **AAA**。若导入提示新建了 **AAA（导入1）** 一类的标签，点击提示中的名称。
3. 在 Blender 的偏好设置中保存偏好设置，尤其是在关闭了自动保存偏好设置时。重启 Blender 后，可再次从右上角切到 Maya 界面查看工具架。
4. 用空白场景做一次简单确认。点击「材质」会打开 3D 视图右侧的 AAA 常驻面板，点击「批导出」会弹出导出窗口。在物体模式保留视口叠加层，点击「边线」应能切换所有可见网格的软硬边显示。「变圆」可进入网格编辑模式，选择边环后打开面板并点「对齐」。

### 用参考面选朝内或朝外的面

1. 在物体模式选中要参与筛选的全部网格，一起进入编辑模式，再切到 **面选择**。
2. 在两块分开的板件上各选一个大面作为参考。四面围合时，优先选相对的两块板，让参考面的平均中心落在围合区域内。
3. 打开 **AAA → 法线选 → 参考面内外侧**。选 **朝内** 查找法线指向参考中心的面，或选 **朝外** 查找法线背向参考中心的面，再点 **选择面**。
4. 想用同一组参考面切换到另一种朝向时，先重新选回原来的参考面，再打开工具切换。默认筛选结果会替换原选区。需要保留参考面时，可以勾选 **保留当前选面**。

**最大夹角** 控制方向容差。薄板场景可保留默认的 **薄板仅选主面**，以过滤窄侧边。需要按固定方向选择时，切换到 **轴向**，再选世界或局部坐标、X／Y／Z 和正负朝向。

## 四、升级和迁移个性化设置

### 目标电脑已装 AAA

- 已有兼容的 Maya Workflow Kit 和 LoopTools 时，可以只下载并安装 [AAA Shelf Tools 1.5.6 扩展 ZIP](https://github.com/a183508996-coder/aaa-shelf-tools/releases/download/v1.5.6/aaa_shelf_tools-1.5.6.zip)。如果曾手动安装本地旧版，先在插件列表停用旧版，再启用新版。
- 升级后再点一次 **导入 AAA 工具架**。识别到旧版默认布局时会应用新的制作流程顺序；已有不同内容的同名工具架会保留，新版会导入到另一个标签。
- 如果以前导入后，滚动工具架出现 `KeyError: 'label'`，用新版的 **导入 AAA 工具架** 修复本机设置里缺字段的旧分隔线。修复时会保留现有的按钮和顺序，并在本机工具架配置目录备份原设置。

### 想保留旧电脑改过的按钮、顺序和自定义工具架

1. 在旧电脑打开 **Blender 偏好设置 → 插件 → Maya Workflow Kit**，展开后点击 **导出设置…**（**Export Settings…**）。如果只迁移工具架，在文件对话框里只勾选 **Shelves**，把 JSON 保存到可复制的位置。
2. 在新电脑装好三个必装扩展。在同一位置点击 **导入设置…**（**Import Settings…**），选择旧电脑导出的 JSON，并只勾选这次要恢复的项目。**导入 Shelves 会替换目标电脑现有的工具架设置**，有自己的工具架时请先导出备份。
3. 导入后切到 Maya 界面检查各标签。设置 JSON 记录的是按钮和图标路径。自定义图片、脚本或引用的外部文件要另行复制，并在新电脑重新指定旧路径失效的项目。需要恢复原版 AAA 图标时，可以再点一次 **导入 AAA 工具架**，切换到导入提示对应的标签。

## 五、迁移包中的可选插件

在单独的 Blender 插件迁移包中，`02-Optional` 里的每个 ZIP 都可以用同一个「从磁盘安装」入口安装。可以按需挑选。

| 插件 | 用途 |
| --- | --- |
| [Bool Tool 2.1.0](https://extensions.blender.org/add-ons/bool-tool/) | 硬表面建模的布尔刀具与快捷操作 |
| [Extra Mesh Objects 0.4.1](https://extensions.blender.org/add-ons/extra-mesh-objects/) | 添加额外的网格基础形状 |
| [Texel Density Checker 2026.1.1](https://extensions.blender.org/add-ons/texel-density-checker/) | 检查和统一 UV 的纹素密度 |
| [Import Autodesk MAX 1.9.2](https://extensions.blender.org/add-ons/io-scene-max/) | 在「文件 → 导入」中导入 `.max` |
| [Maya Scene IO 1.1.0](https://github.com/MenuuTUX/maya-scene-io/releases/tag/v1.1.0) | 在「文件 → 导入 → Maya Scene」中读取 `.ma` 和 `.mb` |

如果还要让 AI 客户端连接 Blender，`03-Blender-MCP` 内的 `blender_mcp.py` 是 Blender 端插件。从「从磁盘安装」选这个 `.py` 文件并启用，回到 3D 视图按 **N**，在 **MCP for Blender** 页查看连接状态。新电脑的 MCP 客户端和桥接服务按项目的 Quickstart 配置。AAA 和模型导入功能只需要前面的扩展。 [MCP for Blender 安装说明](https://github.com/ahujasid/mcp-for-blender#quickstart)

## 六、常见问题

| 现象 | 检查方法 |
| --- | --- |
| ZIP 显示无效或找不到扩展清单 | 先解压最外层迁移包，选择里面单个扩展的 ZIP。 |
| 找不到「导入 AAA 工具架」 | 在「插件」中搜索并展开 **AAA Shelf Tools**，确认已启用。 |
| 导入时提示需要 Maya Workflow Kit 或 LoopTools | 在插件列表确认对应扩展已启用，再次导入。 |
| 顶部看不到 AAA | 在主窗口右上角切到 **Maya**，查看顶部标签；如果已有同名架，查看 **AAA（导入1）** 等新标签。 |
| 「边线」开启后看不到实线／虚线 | 切到物体模式和实体视图，开启 3D 视图叠加层。也可以在原生 3D 视图的 **N → AAA → 软硬边线型** 检查开关。 |
