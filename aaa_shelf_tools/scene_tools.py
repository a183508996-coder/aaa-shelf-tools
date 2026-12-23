"""Rename objects and clean unused scene data."""

from itertools import count
import re

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty


def editable_object(obj):
    return obj.is_editable and not obj.library and not obj.override_library


def name_key(obj):
    return obj.name.casefold(), obj.name


def bounded_name(name, suffix=""):
    # Blender limits ID names to 255 UTF-8 bytes.
    stem = name.encode("utf-8")[:255 - len(suffix)].decode("utf-8", errors="ignore")
    return stem + suffix


def resolve_names(requested):
    changes = {obj: bounded_name(name) for obj, name in requested if name != obj.name}
    changes = {obj: name for obj, name in changes.items() if name != obj.name}
    taken = {obj.name for obj in bpy.data.objects if obj not in changes}
    final = {}
    for obj, name in changes.items():
        if not name.strip() or "\x00" in name:
            raise ValueError(f"改名结果无效 · {obj.name}")
        candidate = name
        for index in count(1):
            if candidate not in taken:
                break
            candidate = bounded_name(name, f"_{index}")
        taken.add(candidate)
        final[obj] = candidate
    return final


class AAA_OT_batch_rename(bpy.types.Operator):
    bl_idname = "aaa_shelf.batch_rename"
    bl_label = "批量改名"
    bl_description = "按组改名、分段改名或查找替换，可先预览结果"
    bl_options = {"UNDO"}

    mode: EnumProperty(items=(
        ("GROUP", "按组改名", ""),
        ("SEGMENTS", "分段改名", ""),
        ("REPLACE", "查找替换", ""),
    ))
    separator: StringProperty(name="分隔符", default="_", options={"TEXTEDIT_UPDATE"})
    prefix: StringProperty(name="前缀", options={"TEXTEDIT_UPDATE"})
    stem: StringProperty(name="主体（留空保留原名）", options={"TEXTEDIT_UPDATE"})
    suffix: StringProperty(name="后缀", options={"TEXTEDIT_UPDATE"})
    numbering: BoolProperty(name="加编号", default=True)
    start: IntProperty(name="起始", min=0, default=1)
    digits: IntProperty(name="位数", min=1, max=8, default=2)
    find: StringProperty(name="查找", options={"TEXTEDIT_UPDATE"})
    replacement: StringProperty(name="替换为", options={"TEXTEDIT_UPDATE"})
    match_case: BoolProperty(name="区分大小写", default=True)

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def invoke(self, context, _event):
        return context.window_manager.invoke_props_dialog(self, width=600, confirm_text="应用改名")

    def requested_names(self, context):
        selected = sorted(context.view_layer.objects.selected, key=name_key)
        if self.mode == "GROUP":
            scene_objects = set(context.scene.objects)
            return [
                (obj, f"{group.name}{self.separator}{index:0{self.digits}d}")
                for group in selected
                for index, obj in enumerate(sorted(
                    (obj for obj in group.children if obj in scene_objects and editable_object(obj)),
                    key=name_key,
                ), self.start)
            ]
        targets = [obj for obj in selected if editable_object(obj)]
        if self.mode == "SEGMENTS":
            return [
                (obj, self.separator.join(part for part in (
                    self.prefix, self.stem or obj.name,
                    f"{index:0{self.digits}d}" if self.numbering else "", self.suffix,
                ) if part))
                for index, obj in enumerate(targets, self.start)
            ]
        if not self.find:
            return [(obj, obj.name) for obj in targets]
        pattern = re.compile(re.escape(self.find), 0 if self.match_case else re.IGNORECASE)
        return [(obj, pattern.sub(lambda _: self.replacement, obj.name)) for obj in targets]

    def draw(self, context):
        layout = self.layout
        layout.row().prop(self, "mode", expand=True)
        fields = layout.column(align=True)
        if self.mode == "GROUP":
            fields.label(text="选择父级组，每组的直接子物体单独编号")
        elif self.mode == "SEGMENTS":
            fields.prop(self, "prefix")
            fields.prop(self, "stem")
            fields.prop(self, "suffix")
            fields.prop(self, "numbering")
        else:
            fields.prop(self, "find")
            fields.prop(self, "replacement")
            fields.prop(self, "match_case")
        if self.mode != "REPLACE":
            fields.prop(self, "separator")
            if self.mode == "GROUP" or self.numbering:
                row = fields.row(align=True)
                row.prop(self, "start")
                row.prop(self, "digits")
        preview = layout.box()
        requested = self.requested_names(context)
        try:
            final = resolve_names(requested)
        except ValueError as error:
            preview.label(text=str(error), icon="ERROR")
            return
        items = [(obj.name, final.get(obj, obj.name)) for obj, _ in requested]
        if not items:
            if self.mode == "GROUP":
                preview.label(text="选择有子物体的组后显示实际预览")
                items = [("Cube", "道具组_01"), ("Cylinder", "道具组_02")]
            elif self.mode == "SEGMENTS":
                preview.label(text="选择物体后显示实际预览")
                items = [("Cube", "SM_Crate_01_LOD0"), ("Cylinder", "SM_Crate_02_LOD0")]
            else:
                preview.label(text="选择物体后显示实际预览")
                items = [("SM_OldTree_01", "SM_Tree_01"), ("SM_OldTree_02", "SM_Tree_02")]
        else:
            preview.label(text=f"预览 · {len(items)} 个物体")
        header = preview.row()
        header.label(text="原名称")
        header.label(text="新名称")
        for original, proposed in items[:6]:
            row = preview.row()
            row.label(text=original)
            row.label(text=proposed or "（空名称）")
        if len(items) > 6:
            preview.label(text=f"另有 {len(items) - 6} 项")

    def execute(self, context):
        try:
            final = resolve_names(self.requested_names(context))
        except ValueError as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}
        if not final:
            self.report({"INFO"}, "没有需要改名的物体")
            return {"CANCELLED"}

        # Vacate the old names first so renaming chains and swaps don't add
        # unexpected Blender suffixes or displace existing objects.
        taken = {obj.name for obj in bpy.data.objects} | set(final.values())
        numbers = count(1)
        for obj in final:
            for number in numbers:
                temporary = f".AAA_Rename_{number}"
                if temporary not in taken:
                    obj.name = temporary
                    break
        for obj, name in final.items():
            obj.name = name
        self.report({"INFO"}, f"已改名 {len(final)} 个物体")
        return {"FINISHED"}


def scene_collections(scene):
    found = set()
    pending = [scene.collection]
    while pending:
        collection = pending.pop()
        if collection not in found:
            found.add(collection)
            pending.extend(collection.children)
    return found


def removable_local(block):
    return not (block.library or block.override_library or block.use_fake_user or block.asset_data)


def empty_groups(scene):
    own = scene_collections(scene)
    shared = set().union(*(scene_collections(other) for other in bpy.data.scenes if other != scene))
    private = {item for item in own - shared if item == scene.collection or removable_local(item)}
    groups = {
        obj for obj in scene.objects
        if obj.type == "EMPTY" and obj.empty_display_type == "PLAIN_AXES"
        and re.fullmatch(r"(?:group|null)\d+(?:\.\d+)?", obj.name, re.IGNORECASE)
        and obj.instance_collection is None and obj.animation_data is None and not obj.constraints
        and not obj.keys() and removable_local(obj)
        and set(obj.users_collection) <= private
        and obj.users == len(obj.users_collection)
        and not obj.children
    }
    candidates = private - {scene.collection}
    owners = bpy.data.user_map(subset=candidates | groups) if candidates or groups else {}
    # Blender also reports the owning scene for view-layer links. Constraint
    # targets can have an extra object owner without an extra counted user.
    groups = {item for item in groups if owners.get(item, set()) <= set(item.users_collection) | {scene}}
    collections = set()
    while candidates:
        ready = {
            item for item in candidates
            if not item.keys() and set(item.objects) <= groups and set(item.children) <= collections
            and owners.get(item, set()) <= private | {scene}
        }
        if not ready:
            break
        collections.update(ready)
        candidates.difference_update(ready)
    return groups, collections


def unused_materials():
    return [material for material in bpy.data.materials
            if material.users == 0 and removable_local(material)]


class AAA_OT_optimize_scene(bpy.types.Operator):
    bl_idname = "aaa_shelf.optimize_scene"
    bl_label = "优化场景"
    bl_description = "预览并清理当前场景的空组，以及当前文件中未使用的材质"
    bl_options = {"UNDO"}

    remove_groups: BoolProperty(name="清理空组", default=True)
    remove_materials: BoolProperty(name="清理未使用材质", default=True)

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def invoke(self, context, _event):
        self._group_count = tuple(map(len, empty_groups(context.scene)))
        self._material_count = len(unused_materials())
        return context.window_manager.invoke_props_dialog(self, width=410, confirm_text="开始清理")

    def draw(self, _context):
        layout = self.layout
        layout.prop(self, "remove_groups")
        objects, collections = self._group_count
        layout.label(text=f"当前场景 · {objects} 个空组，{collections} 个空集合")
        layout.prop(self, "remove_materials")
        layout.label(text=f"当前文件 · {self._material_count} 个零引用材质")

    def execute(self, context):
        groups, collections = empty_groups(context.scene) if self.remove_groups else ((), ())
        materials = unused_materials() if self.remove_materials else ()
        ids = (*groups, *collections, *materials)
        if not ids:
            self.report({"INFO"}, "没有需要清理的项目")
            return {"CANCELLED"}
        bpy.data.batch_remove(ids=ids)
        self.report({"INFO"}, f"已清理 {len(groups)} 个空组、{len(collections)} 个空集合、{len(materials)} 个材质")
        return {"FINISHED"}


classes = (AAA_OT_batch_rename, AAA_OT_optimize_scene)
