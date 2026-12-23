"""Export world-space tree placements in a Y-up tree placement JSON format."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import bpy
from bpy.props import EnumProperty, StringProperty
from bpy_extras.io_utils import ExportHelper
from mathutils import Matrix


TO_Y_UP = Matrix(((1, 0, 0), (0, 0, 1), (0, -1, 0)))
Y_UP_ROTATION = TO_Y_UP.to_quaternion()
BUNDLED = __name__.endswith(".tree_json")


def exportable(obj):
    return obj.type == "MESH" or obj.instance_type == "COLLECTION"


def trees_in_scene(scene):
    def tree_collections(collection):
        if collection.name.casefold().startswith("zytree"):
            yield from collection.all_objects
        else:
            for child in collection.children:
                yield from tree_collections(child)

    trees = set(tree_collections(scene.collection))
    trees.update(obj for obj in scene.objects if obj.name.casefold().startswith("zytree"))
    return {obj for obj in trees if exportable(obj)}


def objects_to_export(context):
    trees = trees_in_scene(context.scene)
    selected = {obj for obj in context.selected_objects if exportable(obj)}
    if selected:
        result = selected & trees if trees else selected
    else:
        result = trees
    return sorted(result, key=lambda obj: obj.name.casefold())


def values(vector, factor=1):
    return [round(value * factor, 6) + 0.0 for value in vector]


def object_record(obj, depsgraph, factor):
    position, rotation, scale = obj.evaluated_get(depsgraph).matrix_world.decompose()
    rotation = Y_UP_ROTATION @ rotation @ Y_UP_ROTATION.inverted()
    rotation.normalize()
    if rotation.w < 0:
        rotation.negate()
    return {
        "Object Name": obj.name,
        "Position": values(TO_Y_UP @ position, factor),
        "Rotation": values((rotation.x, rotation.y, rotation.z, rotation.w)),
        "Scale": values((scale.x, scale.z, scale.y), 100),
    }


def write_json(context, filepath, unit):
    objects = objects_to_export(context)
    if not objects:
        raise ValueError("没有可导出的树。请选中树，或使用 ZYTree 开头的对象或集合。")
    settings = context.scene.unit_settings
    meters = settings.scale_length if settings.system != "NONE" else 1.0
    factor = meters * (100 if unit == "CENTIMETERS" else 1)
    depsgraph = context.evaluated_depsgraph_get()
    data = [object_record(obj, depsgraph, factor) for obj in objects]
    path = Path(bpy.path.abspath(filepath))
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".tree-json-", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return len(objects)


class TreeJSONExport(ExportHelper):
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})
    unit: EnumProperty(
        name="位置单位",
        items=(("METERS", "米", "Position 使用米"), ("CENTIMETERS", "厘米", "Position 使用厘米")),
        default="METERS",
    )

    def draw(self, context):
        self.layout.prop(self, "unit", expand=True)

    def execute(self, context):
        try:
            count = write_json(context, bpy.path.ensure_ext(self.filepath, self.filename_ext), self.unit)
        except (OSError, ValueError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"已导出 {count} 棵树的 JSON")
        return {"FINISHED"}


if BUNDLED:
    class AAA_SHELF_OT_export_tree_json(bpy.types.Operator, TreeJSONExport):
        bl_idname = "aaa_shelf.export_tree_json"
        bl_label = "导出树 JSON"
        bl_description = "按示例格式导出树的名称、世界位置、旋转和缩放"

    operator = AAA_SHELF_OT_export_tree_json
else:
    class AAA_TREE_JSON_OT_export(bpy.types.Operator, TreeJSONExport):
        bl_idname = "export_scene.aaa_tree_json"
        bl_label = "导出树 JSON"
        bl_description = "按示例格式导出树的名称、世界位置、旋转和缩放"

    operator = AAA_TREE_JSON_OT_export


def export_menu(self, context):
    self.layout.operator(operator.bl_idname, text="树摆放 JSON (.json)")


def register():
    bpy.utils.register_class(operator)
    if not BUNDLED:
        bpy.types.TOPBAR_MT_file_export.append(export_menu)


def unregister():
    if not BUNDLED:
        bpy.types.TOPBAR_MT_file_export.remove(export_menu)
    bpy.utils.unregister_class(operator)
