"""Install the bundled AAA shelf into the enabled Maya Workflow Kit profile."""

from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path

import bpy

from .shelf_captions import restore_shelf_rows


def comparable(entry):
    return [{**button, "icon": Path(button.get("icon", "")).name} for button in entry["buttons"]]


def available_maya_addon(context):
    return next((item.module for item in context.preferences.addons if item.module.split(".")[-1] == "allset"), "")


def import_shelf(context):
    maya = available_maya_addon(context)
    if not maya:
        raise ValueError("请先启用 Maya Workflow Kit 0.30.0")
    try:
        bpy.ops.mesh.looptools_circle.get_rna_type()
    except (AttributeError, KeyError, RuntimeError) as error:
        raise ValueError("请先启用 LoopTools 4.7.7") from error
    shelf_store = import_module(maya + ".ui.shelf_store")
    package_dir = Path(__file__).parent
    source = json.loads((package_dir / "shelf.json").read_text(encoding="utf-8"))
    entry = deepcopy(source)
    expected = len(entry["buttons"])
    for item in entry["buttons"]:
        icon = (package_dir / item["icon"]).resolve()
        if not icon.is_relative_to(package_dir.resolve()) or not icon.is_file():
            raise ValueError(f"缺少图标 · {icon.name}")
        item["icon"] = str(icon)
    data = shelf_store.user_data()
    shelves = data["shelves"]
    full = comparable(entry)
    previous = [button for button in full if button["action"]["id"] != "aaa_edge_lines.toggle"]
    existing = next((item for item in shelves if (item["name"] == source["name"] or
                     item.get("aaa_portable_id") == "aaa-shelf-54")
                     and comparable(item) in (full, previous)), None)
    if existing is not None:
        name = existing["name"]
        if len(existing['buttons']) == len(previous):
            existing['buttons'].append(entry['buttons'][-1])
        for installed, bundled in zip(existing['buttons'], entry['buttons'], strict=True):
            installed["icon"] = bundled["icon"]
        shelf_store.save_user()
    else:
        taken = {item["name"] for item in shelves}
        name = source["name"]
        suffix = 1
        while name in taken:
            name = f"{source['name']}（导入{suffix}）"
            suffix += 1
        entry.update(name=name, aaa_portable_id="aaa-shelf-54")
        output = Path(shelf_store.store_path())
        backup = output.with_name("shelves-before-aaa-import.json")
        if output.is_file() and not backup.exists():
            backup.write_bytes(output.read_bytes())
        staged = output.with_suffix(".aaa-import-tmp")
        merged = {**data, "shelves": [*shelves, entry]}
        staged.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        staged.replace(output)
        shelf_store.reload_user()

    shelf_store.set_current(context, "USER:" + name)
    context.preferences.is_dirty = True
    restore_shelf_rows(context)
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()
    return name, expected


class AAA_OT_import_portable_shelf(bpy.types.Operator):
    bl_idname = "aaa_shelf.import_portable"
    bl_label = "导入 AAA 工具架"
    bl_description = "安装 55 个 AAA 按钮、图标和中文标签，保留已有工具架"

    def execute(self, context):
        try:
            name, count = import_shelf(context)
        except (OSError, ValueError, RuntimeError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"已载入 {name} · {count} 个按钮。可在 Maya 工作区顶部使用")
        return {"FINISHED"}


class AAA_AP_portable(bpy.types.AddonPreferences):
    bl_idname = __package__

    def draw(self, context):
        self.layout.operator("aaa_shelf.import_portable", icon="IMPORT")
        self.layout.label(text="载入后，点击 Blender 窗口右上角的 Maya，打开顶部 AAA。")


classes = (AAA_OT_import_portable_shelf, AAA_AP_portable)
