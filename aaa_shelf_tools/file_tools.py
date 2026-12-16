import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, IntProperty, StringProperty


def workspace_area(context):
    screen = context.screen
    if screen is None:
        return {}
    candidates = (area for area in screen.areas if area.type == "VIEW_3D")
    view = max(candidates, key=lambda area: area.width * area.height, default=None)
    region = next((part for part in view.regions if part.type == "WINDOW"), None) if view else None
    return {"area": view, "region": region} if region else {}


def show_viewport_sidebar(context, category, panel_id):
    area = context.area
    if area is None or area.type != "VIEW_3D":
        area = workspace_area(context).get("area")
    if area is None or context.window is None:
        return False

    window_id, area_id = context.window.as_pointer(), area.as_pointer()
    attempts = 20

    def reveal():
        nonlocal attempts
        manager = bpy.context.window_manager
        if manager is None or bpy.types.Panel.bl_rna_get_subclass_py(panel_id) is None:
            return None
        window = next((item for item in manager.windows if item.as_pointer() == window_id), None)
        view = next((item for item in window.screen.areas if item.as_pointer() == area_id), None) if window else None
        if view is None or view.type != "VIEW_3D":
            return None
        main = next((region for region in view.regions if region.type == "WINDOW"), None)
        if main is None:
            return None
        with bpy.context.temp_override(window=window, area=view, region=main):
            view.spaces.active.show_region_ui = True
        sidebar = next((region for region in view.regions if region.type == "UI"), None)
        view.tag_redraw()
        if sidebar is not None and sidebar.width > 1:
            try:
                sidebar.active_panel_category = category
            except (AttributeError, TypeError):
                pass  # The sidebar must draw its tabs before Blender allows assignment.
            if sidebar.active_panel_category == category:
                return None
        attempts -= 1
        return 0.05 if attempts else None

    bpy.app.timers.register(reveal)
    return True


def export_stem(name):
    stem = re.sub(r'[<>:"/\\\\|?*\x00-\x1f]', "_", name).strip(" .") or "Model"
    reserved = r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³]"
    if re.fullmatch(reserved, stem.split(".", 1)[0], flags=re.IGNORECASE):
        return "_" + stem
    return stem[:100].rstrip(". ") or "Model"


def output_path(folder, name, extension, reserved, preview, overwrite):
    suffixes = {extension}
    if extension == ".obj":
        suffixes.add(".mtl")
    if preview:
        suffixes.add(".png")
    base = export_stem(name)
    number = 1
    while True:
        stem = base if number == 1 else f"{base}_{number}"
        family = [folder / (stem + suffix) for suffix in suffixes]
        names = {file.name.casefold() for file in family}
        available = not names.intersection(reserved) and not any(file.is_symlink() for file in family)
        if available and (overwrite or not any(file.exists() for file in family)):
            reserved.update(names)
            return folder / (stem + extension)
        number += 1


def export_selection(context, path, kind):
    if kind == "FBX":
        return bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True)
    return bpy.ops.wm.obj_export(filepath=str(path), export_selected_objects=True)


class AAA_OT_batch_file(bpy.types.Operator):
    bl_idname = "aaa_shelf.batch_file"
    bl_label = "批量引用 Blender 场景"
    bl_options = {"UNDO"}

    directory: StringProperty(subtype="DIR_PATH")
    files: CollectionProperty(type=bpy.types.OperatorFileListElement)
    filter_glob: StringProperty(default="*.blend", options={"HIDDEN"})
    editable: BoolProperty(name="可编辑的库覆盖", default=True)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def draw(self, context):
        self.layout.prop(self, "editable")

    def execute(self, context):
        if not self.directory:
            self.report({"ERROR"}, "请选择 .blend 文件所在目录")
            return {"CANCELLED"}
        folder = Path(bpy.path.abspath(self.directory))
        paths = [folder / Path(item.name).name for item in self.files]
        if not paths or any(path.suffix.lower() != ".blend" or not path.is_file() for path in paths):
            self.report({"ERROR"}, "请选择有效的 .blend 文件")
            return {"CANCELLED"}
        count = 0
        for path in paths:
            try:
                result = bpy.ops.allset.create_reference(filepath=str(path), editable=self.editable)
            except RuntimeError as error:
                self.report({"WARNING"}, f"{path.name} · {error}")
            else:
                count += "FINISHED" in result
        self.report({"INFO"}, f"已引用 {count}/{len(paths)} 个文件")
        return {"FINISHED"} if count else {"CANCELLED"}


class AAA_OT_export(bpy.types.Operator):
    bl_idname = "aaa_shelf.export_files"
    bl_label = "模型批量导出"

    directory: StringProperty(subtype="DIR_PATH")
    format: EnumProperty(name="文件格式", items=[("FBX", "FBX", ""), ("OBJ", "OBJ", "")])
    output_mode: EnumProperty(name="导出模式", items=[("GROUP", "合并导出", ""),
                                                        ("SINGLE", "单独导出", "")], default="SINGLE")
    preview: BoolProperty(name="保存工作区预览图", default=False)
    filename: StringProperty(name="合并文件名", default="模型")
    overwrite: BoolProperty(name="允许覆盖同名文件", default=False)

    def invoke(self, context, event):
        if context.mode != "OBJECT":
            self.report({"WARNING"}, "请在对象模式选择模型或组")
            return {"CANCELLED"}
        if not self.directory and bpy.data.filepath:
            self.directory = str(Path(bpy.data.filepath).parent)
        return context.window_manager.invoke_props_dialog(self, width=460, confirm_text="开始导出")

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.prop(self, "directory", text="导出路径")
        layout.prop(self, "format", text="导出格式")
        layout.prop(self, "preview", text="截取预览图")
        if self.preview:
            column = layout.column(align=True)
            column.label(text="截取预览图时，只选一个模型组")
            column.label(text="并让目标模型在当前视图中可见")
        layout.prop(self, "output_mode", expand=True)
        if self.output_mode == "GROUP":
            layout.prop(self, "filename")
        layout.prop(self, "overwrite")

    def execute(self, context):
        from .geometry import select_objects
        if context.mode != "OBJECT":
            self.report({"WARNING"}, "请在对象模式导出")
            return {"CANCELLED"}
        selected = list(context.selected_objects)
        if not selected:
            self.report({"WARNING"}, "请先选择对象")
            return {"CANCELLED"}
        folder = Path(bpy.path.abspath(self.directory)).expanduser()
        if not self.directory or not folder.is_dir():
            self.report({"ERROR"}, "请选择已有的导出目录")
            return {"CANCELLED"}
        active = context.view_layer.objects.active
        selection = set(selected)
        def has_selected_ancestor(obj):
            parent = obj.parent
            while parent is not None:
                if parent in selection:
                    return True
                parent = parent.parent
            return False

        roots = [obj for obj in selected if not has_selected_ancestor(obj)]
        view = workspace_area(context) if self.preview and not bpy.app.background else {}
        if self.preview and (len(roots) != 1 or not context.window or not view):
            self.report({"WARNING"}, "截取预览图需要在 3D 视图中仅选择一个模型组")
            return {"CANCELLED"}
        candidates = [(obj.name, [obj, *obj.children_recursive]) for obj in roots]
        if self.output_mode == "GROUP":
            candidates = [(self.filename, list(dict.fromkeys(obj for _, group in candidates for obj in group)))]
        count = 0
        reserved = set()
        visible = set(context.view_layer.objects)
        failures = []
        try:
            for name, group in candidates:
                path = output_path(folder, name, "." + self.format.lower(), reserved, self.preview, self.overwrite)
                picked = [obj for obj in group if obj in visible and not obj.hide_select and obj.visible_get()]
                if not select_objects(context, picked):
                    failures.append(f"{name} · 没有可导出的可见对象")
                    continue
                try:
                    result = export_selection(context, path, self.format)
                    if "FINISHED" not in result or not path.is_file():
                        failures.append(f"{name} · 导出未完成")
                        continue
                    count += 1
                    if self.preview:
                        with context.temp_override(**view):
                            shot = path.with_suffix(".png")
                            result = bpy.ops.screen.screenshot_area(filepath=str(shot), check_existing=False)
                            if "FINISHED" not in result or not shot.is_file():
                                failures.append(f"{name} · 未生成预览图")
                except (RuntimeError, OSError) as error:
                    failures.append(f"{name} · {error}")
        finally:
            select_objects(context, selected)
            if active and active.name in context.view_layer.objects:
                context.view_layer.objects.active = active
        if failures:
            self.report({"WARNING"}, f"已导出 {count}/{len(candidates)} 个文件 · " + "；".join(failures[:3]))
        else:
            self.report({"INFO"}, f"已导出 {count}/{len(candidates)} 个文件")
        return {"FINISHED"} if count else {"CANCELLED"}


def draco_defaults():
    cli_suffix = Path("node_modules", "@gltf-transform", "cli", "bin", "cli.js")
    roaming = Path(os.environ.get("APPDATA", ""))
    container = roaming / "Blender Foundation" / "Blender" / ".".join(map(str, bpy.app.version[:2]))
    cli_paths = [container / "extensions" / ".user" / "user_default" / "allset" / "aaa_draco" / cli_suffix,
                 roaming / "npm" / cli_suffix]
    cli = next((str(path) for path in cli_paths if path.is_file()), "")
    node = shutil.which("node.exe") or shutil.which("node") or ""
    return node, cli


DRACO_PRESETS = {"DETAIL": (16, 12, 14, 10, 14), "BALANCED": (14, 10, 12, 8, 12),
                 "SMALLER": (12, 8, 10, 8, 12)}
DRACO_BITS = ("position", "normal", "texcoord", "color", "generic")


def apply_preset(self, context):
    values = DRACO_PRESETS.get(self.preset)
    if values:
        for key, value in zip(DRACO_BITS, values):
            setattr(self, key, value)


class AAA_OT_draco(bpy.types.Operator):
    bl_idname = "aaa_shelf.draco"
    bl_label = "GLB Draco 压缩"
    bl_options = {"REGISTER"}

    source: StringProperty(name="输入 GLB", subtype="FILE_PATH")
    destination: StringProperty(name="输出 GLB", subtype="FILE_PATH")
    node: StringProperty(name="Node", subtype="FILE_PATH")
    cli: StringProperty(name="glTF Transform CLI", subtype="FILE_PATH")
    preset: EnumProperty(name="预设", items=[("DETAIL", "细节", ""), ("BALANCED", "均衡", ""),
                                            ("SMALLER", "较小", ""), ("CUSTOM", "自定义", "")],
                         default="BALANCED", update=apply_preset)
    position: IntProperty(name="位置位数", default=14, min=1, max=16)
    normal: IntProperty(name="法线位数", default=10, min=1, max=16)
    texcoord: IntProperty(name="UV 位数", default=12, min=1, max=16)
    color: IntProperty(name="颜色位数", default=8, min=1, max=16)
    generic: IntProperty(name="其他属性位数", default=12, min=1, max=16)
    encode_speed: IntProperty(name="编码速度", default=5, min=0, max=10)
    decode_speed: IntProperty(name="解码速度", default=5, min=0, max=10)
    overwrite: BoolProperty(name="覆盖已有输出文件")

    def invoke(self, context, event):
        node, cli = draco_defaults()
        self.node = self.node or node
        self.cli = self.cli or cli
        return context.window_manager.invoke_props_dialog(self, width=540)

    def draw(self, context):
        layout = self.layout
        for name in ("source", "destination", "node", "cli", "preset"):
            layout.prop(self, name)
        for name in DRACO_BITS + ("encode_speed", "decode_speed"):
            layout.prop(self, name, slider=True)
        layout.prop(self, "overwrite")

    def execute(self, context):
        source = Path(bpy.path.abspath(self.source)).resolve()
        output = (Path(bpy.path.abspath(self.destination)).resolve() if self.destination else
                  source.with_stem(source.stem + "_draco"))
        if source.suffix.lower() != ".glb" or not source.is_file() or output.suffix.lower() != ".glb":
            self.report({"ERROR"}, "请选择有效的 GLB 输入和输出路径")
            return {"CANCELLED"}
        if output == source or (output.exists() and not self.overwrite) or not output.parent.is_dir():
            self.report({"ERROR"}, "请使用不同的输出文件，且输出文件夹须存在")
            return {"CANCELLED"}
        if not Path(self.node).is_file() or not Path(self.cli).is_file():
            self.report({"ERROR"}, "找不到 Node 或 glTF Transform CLI")
            return {"CANCELLED"}
        with TemporaryDirectory(prefix=".aaa-draco-", dir=output.parent) as tmp:
            compressed = Path(tmp) / output.name
            args = [self.node, self.cli, "draco", str(source), str(compressed), "--method", "edgebreaker"]
            for name in DRACO_BITS:
                args.extend((f"--quantize-{name}", str(getattr(self, name))))
            args.extend(("--encode-speed", str(self.encode_speed), "--decode-speed", str(self.decode_speed)))
            try:
                process = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=180)
                if process.returncode or not compressed.is_file():
                    raise ValueError((process.stderr or process.stdout)[-350:].strip())
                if self.overwrite:
                    compressed.replace(output)
                else:
                    os.link(compressed, output)
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
        self.report({"INFO"}, str(output))
        return {"FINISHED"}


classes = (AAA_OT_batch_file, AAA_OT_export, AAA_OT_draco)
