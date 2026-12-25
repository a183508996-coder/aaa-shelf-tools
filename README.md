# AAA Shelf Tools for Blender

在 Maya Workflow Kit 的顶部 Shelf 使用 AAA 按建模流程排列的工具。保留短中文标签，文件交换、检查、UV、拓扑编辑、曲线与变形、材质、收尾分别用分隔线区分。包含变圆、材质管理、批量导出、UV 集整理，以及一组已映射到 Blender 和 Maya Workflow Kit 的建模工具。

## 安装

[在另一台电脑安装 AAA · 中文详细指南](docs/installation-zh-CN.md)

适用 **Blender 5.2 LTS 和 5.3**。本次安装包已在 Windows 的 Blender 5.2.2 验证。代码、资源路径和内置字体不依赖 Windows 本机字体，macOS 和 Linux 尚未实机验证。

1. 在 Blender 中安装并启用 Maya Workflow Kit 0.34.0 和 LoopTools 4.7.7。
2. 从发布页下载 AAA Shelf Tools 的 ZIP。在 Blender 中选择「编辑 → 偏好设置 → 获取扩展 → 从磁盘安装」。
3. 启用 AAA Shelf Tools 后，点击插件设置中的「导入 AAA 工具架」，切换到 Maya 模式并打开 AAA 标签。

独立的树 JSON 导出扩展也在同一发布页。安装后，从「文件 → 导出 → 树摆放 JSON」使用。

[下载两个独立安装包](https://github.com/a183508996-coder/aaa-shelf-tools/releases/tag/v1.5.6)


## 使用

| Shelf 标签 | 操作 |
| --- | --- |
| **边线** | 默认关闭。点击开启后，在物体模式显示所有可见网格，硬边用实线，软边用虚线。可在原生 3D 视图的 `N → AAA → 软硬边线型` 中改为只显示选中网格。视图叠加层需开启，关闭普通线框可避免实线重叠。 |
| **变圆** | 在网格编辑模式选择一个边环或一组相连顶点，打开面板后点 **对齐**。闭合边环对齐为圆，开放边链保留首尾并对齐为圆弧，选中的面只处理边界。展开 **选项** 可以指定直径或弧角。 |
| **材质** | 打开 3D 视图的 **N → AAA → 简易材质管理器**，可边选模型边使用面板。从列表选一个材质，再点 **赋予材质** 或 **查看材质**。勾选多个材质后可批量选择使用它们的对象。在编辑模式只赋予选中的面。对象模式会先隔离被未选中对象共享的网格数据。编辑模式下，网格仍被未选中对象共享时会跳过。 |
| **批导出** | 在对象模式选择模型或模型组，选目录及 FBX／OBJ，再选 **单独导出** 或 **合并导出**。启用预览图时只选一个模型组，并在视口里对准它。默认保留已有同名导出文件及其配套文件。 |
| **UV集** | GZHJ 入口只打开 UV 集管理。在对象模式选择网格，输入目标名称，默认是 `map1`。点击处理后会保留第一套 UV 的坐标，重命名并删除该网格的其余 UV 集。 |
| **去重** | 根据世界坐标、连边和面拓扑找重复网格。先用预览检查，再按需删除；库对象和仍带子物体的对象会跳过。 |
| **网格修** | 在容差范围内查找重合面，可以预览、删除重合面或统一法线。 |
| **改名** | 在物体模式选父级组或物体。按组模式为每个组的直接子物体单独编号，分段模式组合前缀、主体、编号和后缀，查找替换模式修改所选名称中的指定文字。预览包含重名时自动添加的后缀。点 **应用改名** 提交。 |
| **优化** | 可分别勾选清理当前场景的空集合和 Maya 默认命名的空组，以及当前文件中零引用的材质。确认前显示数量。 |
| **法线选** | 按世界／局部坐标轴筛选，或用两个以上参考面筛选朝内／朝外的面。见[参考面选择步骤](docs/installation-zh-CN.md#用参考面选朝内或朝外的面)。 |

按钮的完整名称和说明可以悬停查看。批量引用使用 `.blend` 库引用。

## RizomUV 桥接

1. 在物体模式选中网格，点击 AAA 中的「外部UV」，打开右侧 **N → RizomUV → RizomUV 桥接**。首次使用可自动检测 RizomUV，也可以手动选择本机的 RizomUV 程序文件。桥接目录留空时使用 Blender 当前版本的配置目录。
2. 点击「发送到 RizomUV」。扩展为本次交换创建一个文件夹，写入 OBJ 和 bridge.lua，然后启动本机 RizomUV。
3. 在 RizomUV 展开或排列 UV，按 Ctrl+S 保存当前的 result.obj，再回 Blender 点击「取回 UV」。结果会写入原网格发送时的活动 UV 集。发送到取回期间请保留面的顶点顺序和拓扑。每个网格往返一套 UV。

已在 Windows 的 RizomUV Virtual Spaces 2025.0 验证发送、排列、保存和取回。Ctrl+1 在 Maya 键位下切换独立显示，并优先于雕刻模式的同键笔刷预设。

## 导出树 JSON

点击文件交换组的「JSON」，选择米或厘米。选中的树优先导出，未选中对象时按 ZYTree 名称或集合查找树。使用世界变换，位置转换为 Y 轴朝上，旋转按 XYZW 写入，缩放按 100 表示原尺寸。位置单位不会改变旋转和缩放。

## 从源码构建和测试

在仓库根目录构建 Blender 扩展，构建后的 ZIP 位于 `dist`。

```sh
blender --command extension build --source-dir aaa_shelf_tools --output-dir dist
```

本地回归测试会在临时 Blender 配置中离线安装三个扩展，验证导入、重启、变圆、共享网格、去重和导出。

```sh
python tests/test_install.py --blender /path/to/blender --maya-kit /path/to/maya-workflow-kit-0.34.0.zip --looptools /path/to/looptools-4.7.7.zip --extension-zip dist/aaa_shelf_tools-1.5.6.zip
```

独立扩展复用同一个导出模块。构建时，将 `aaa_shelf_tools/tree_json.py` 复制为临时目录中的 `__init__.py`，再将 `standalone/tree_json/blender_manifest.toml` 和 `LICENSE` 复制到同一目录，运行 `blender --command extension build --source-dir <临时目录>`。

## 依赖和许可

- Maya Workflow Kit 0.34.0。[发布页](https://github.com/5hyuns/maya-workflow-kit-for-blender/releases/tag/v0.34.0)
- LoopTools 4.7.7。[Blender 扩展页](https://extensions.blender.org/add-ons/looptools/)
- AAA Shelf Tools 与配套 Blender 图标采用 GPL-3.0-or-later。中文字体源自 Noto Sans SC，按 SIL Open Font License 1.1 分发。[GPL 许可](LICENSE) · [资源说明](aaa_shelf_tools/ASSET-NOTICES.txt) · [字体许可](aaa_shelf_tools/fonts/OFL.txt)
