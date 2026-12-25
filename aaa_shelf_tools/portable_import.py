"""Install the bundled AAA shelf into the enabled Maya Workflow Kit profile."""

from copy import deepcopy
from importlib import import_module
import hashlib
import json
from pathlib import Path

import bpy
from bpy.props import StringProperty

from .maya_integration import restore_rows


# Exact earlier AAA layouts and the user-supplied arrangement before regrouping.
LEGACY_LAYOUTS = {
    "7d6c39c337adc506de4ca081c22241a1058e60b1842b982f88db9f154c76b1fb",
    "834db2a61a9f8a3a70bb4dd4daa80583130c64347005443c9337bc29ea9cfce4",
    "822c3e20a7065759f7f3ffed75a5e5fff314d7f8e0b2c55d252b881f1dc5c326",
    "d1be31f00bda10efffb548bbebc4d52fa5902164fbb909b954eff11a71d62b78",
    "4cd65f5814f2a1b9883f558b53db762299bed23bf6104de390adf6501c1e9e75",
    "2ce08893d8f544904a80da6287fe571a5980a989af61ac7ee48911476bcdbe47",
}


def repair_separator(button):
    action = button.get("action")
    if button.get("type") != "separator" and not (
            isinstance(action, dict) and action.get("type") == "separator"):
        return button
    return {
        **button,
        "type": "separator",
        "label": button.get("label") or "Separator",
        "icon": button.get("icon") or "NONE",
        "action": {"type": "separator"},
    }


def comparable(entry):
    buttons = []
    for item in entry["buttons"]:
        button = dict(repair_separator(item))
        if "icon" in button:
            button["icon"] = Path(button["icon"]).name
        if (button.get("aaa_maya_slot") == 52
                and button.get("tooltip") == "Blender UV 编辑器与 RizomUV 手动 OBJ 交换"):
            button["tooltip"] = "发送网格到 RizomUV，保存后将 UV 取回原模型"
        buttons.append(button)
    return buttons


def layout_fingerprint(buttons):
    normalized = json.dumps(buttons, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def available_maya_addon(context):
    return next((item.module for item in context.preferences.addons if item.module.split(".")[-1] == "allset"), "")


def import_shelf(context):
    maya = available_maya_addon(context)
    if not maya:
        raise ValueError("请先启用 Maya Workflow Kit")
    try:
        bpy.ops.mesh.looptools_circle.get_rna_type()
    except (AttributeError, KeyError, RuntimeError) as error:
        raise ValueError("请先启用 LoopTools 4.7.7") from error
    shelf_store = import_module(maya + ".ui.shelf_store")
    package_dir = Path(__file__).parent
    source = json.loads((package_dir / "shelf.json").read_text(encoding="utf-8"))
    entry = deepcopy(source)
    entry["buttons"] = [repair_separator(item) for item in entry["buttons"]]
    expected = sum(item.get("type") != "separator" for item in entry["buttons"])
    for item in entry["buttons"]:
        icon_ref = item.get("icon", "")
        if not icon_ref or "/" not in icon_ref:
            continue  # A separator or a native Blender icon identifier.
        icon = (package_dir / icon_ref).resolve()
        if not icon.is_relative_to(package_dir.resolve()) or not icon.is_file():
            raise ValueError(f"缺少图标 · {icon.name}")
        item["icon"] = str(icon)
    data = shelf_store.user_data()
    shelves = data["shelves"]
    full = comparable(entry)
    existing = next((item for item in shelves if (item["name"] == source["name"] or
                     item.get("aaa_portable_id") == "aaa-shelf-54")
                     and comparable(item) == full), None)
    legacy = None if existing else next((item for item in shelves
                     if (item["name"] == source["name"] or item.get("aaa_portable_id") == "aaa-shelf-54")
                     and layout_fingerprint(comparable(item)) in LEGACY_LAYOUTS), None)
    output = Path(shelf_store.store_path())
    target = existing or legacy
    if target is not None:
        name = target["name"]
        if legacy:
            backup = output.with_name("shelves-before-workflow-layout.json")
            if output.is_file() and not backup.exists():
                backup.write_bytes(output.read_bytes())
        updated = {**target, "buttons": entry["buttons"]}
        merged = {**data, "shelves": [updated if item is target else item for item in shelves]}
    else:
        taken = {item["name"] for item in shelves}
        name = source["name"]
        suffix = 1
        while name in taken:
            name = f"{source['name']}（导入{suffix}）"
            suffix += 1
        entry.update(name=name, aaa_portable_id="aaa-shelf-54")
        backup = output.with_name("shelves-before-aaa-import.json")
        if output.is_file() and not backup.exists():
            backup.write_bytes(output.read_bytes())
        merged = {**data, "shelves": [*shelves, entry]}
    # Customized tabs and factory extras can contain legacy separators too.
    repaired = {**merged, "shelves": [
        {**shelf, "buttons": [repair_separator(item) for item in shelf["buttons"]]}
        for shelf in merged["shelves"]
    ]}
    if isinstance(merged.get("extra"), dict):
        repaired["extra"] = {
            tab: [repair_separator(item) for item in buttons]
            for tab, buttons in merged["extra"].items()
        }
    if repaired != merged or (existing is not None and updated != existing):
        # Write a single recovery copy before modifying any existing record.
        backup = output.with_name("shelves-before-aaa-compatibility-update.json")
        if output.is_file() and not backup.exists():
            backup.write_bytes(output.read_bytes())
    staged = output.with_suffix(".aaa-import-tmp")
    staged.write_text(json.dumps(repaired, ensure_ascii=False, indent=2), encoding="utf-8")
    staged.replace(output)
    shelf_store.reload_user()

    shelf_store.set_current(context, "USER:" + name)
    context.preferences.is_dirty = True
    if not bpy.app.background:
        restore_rows(context)
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()
    return name, expected


class AAA_OT_import_portable_shelf(bpy.types.Operator):
    bl_idname = "aaa_shelf.import_portable"
    bl_label = "导入 AAA 工具架"
    bl_description = "导入按建模流程排列的 AAA 工具架，保留自定义工具架"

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

    rizom_executable: StringProperty(name="RizomUV 程序", subtype="FILE_PATH")
    rizom_folder: StringProperty(name="桥接目录（可选）", subtype="DIR_PATH")

    def draw(self, context):
        self.layout.operator("aaa_shelf.import_portable", icon="IMPORT")
        self.layout.label(text="载入后，点击 Blender 窗口右上角的 Maya，打开顶部 AAA。")
        box = self.layout.box()
        box.label(text="RizomUV 桥接")
        box.prop(self, "rizom_executable")
        box.operator("aaa_shelf.rizom_detect")
        box.prop(self, "rizom_folder")


classes = (AAA_OT_import_portable_shelf, AAA_AP_portable)
