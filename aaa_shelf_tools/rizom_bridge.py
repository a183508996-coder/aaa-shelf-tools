"""RizomUV OBJ/Lua bridge. Import only face-corner UVs into the original meshes."""

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import bpy
from bpy.props import StringProperty
from mathutils import Vector, kdtree

from .file_tools import show_viewport_sidebar
from .geometry import selected_meshes, writable_mesh


def detect_executable():
    candidates = []
    if os.name == "nt":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Rizom Lab") as root:
                for index in range(winreg.QueryInfoKey(root)[0]):
                    name = winreg.EnumKey(root, index)
                    try:
                        with winreg.OpenKey(root, name) as key:
                            path = Path(winreg.QueryValue(key, "rizomuv.exe"))
                            if not path.suffix:
                                path = path.with_suffix(".exe")
                            if path.is_file():
                                version = name.rsplit(" ", 1)[-1].split(".")
                                candidates.append((tuple(int(part) for part in version), path))
                    except (OSError, ValueError):
                        continue
        except OSError:
            pass
    if candidates:
        return max(candidates)[1]
    return shutil.which("rizomuv") or ""


def prefs(context):
    return context.preferences.addons[__package__].preferences


def location(context):
    value = context.window_manager.aaa_rizom_exchange
    if not value:
        raise ValueError("请先发送网格到 RizomUV")
    return Path(value)


def parse_index(value, length):
    index = int(value)
    if index == 0 or not -length <= index <= length:
        raise ValueError("桥接 OBJ 中的顶点或 UV 编号无效")
    return index - 1 if index > 0 else length + index


def read_obj(path):
    positions, uvs, faces = [], [], []
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            parts = line.partition("#")[0].split()
            if not parts:
                continue
            kind, *values = parts
            if kind in {"v", "vt"}:
                width = 3 if kind == "v" else 2
                coords = tuple(float(number) for number in values[:width])
                if len(coords) != width or not all(math.isfinite(number) for number in coords):
                    raise ValueError("桥接 OBJ 中存在无效坐标")
                (positions if kind == "v" else uvs).append(coords)
            elif kind == "f":
                face = []
                for ref in values:
                    ids = ref.split("/")
                    if len(ids) < 2 or not ids[1]:
                        raise ValueError("结果 OBJ 缺少面角 UV")
                    face.append((parse_index(ids[0], len(positions)), parse_index(ids[1], len(uvs))))
                if len(face) < 3 or len({vertex for vertex, _ in face}) != len(face):
                    raise ValueError("桥接 OBJ 包含退化面")
                faces.append(face)
    return positions, uvs, faces


def write_exchange(folder, objects, scene):
    targets = []
    vertex_start = uv_start = 1
    with (folder / "source.obj").open("w", encoding="utf-8") as stream:
        for number, obj in enumerate(objects, 1):
            mesh = obj.data
            uv = mesh.uv_layers.active
            targets.append({"object": obj.session_uid, "mesh": mesh.session_uid,
                            "vertices": len(mesh.vertices), "polygons": len(mesh.polygons),
                            "uv": uv.name if uv else ""})
            stream.write(f"g AAA_{number:04d}\n")
            # Export the original topology with world-space placement, converted to Y-up.
            for vert in mesh.vertices:
                x, y, z = obj.matrix_world @ vert.co
                stream.write(f"v {x:.9g} {z:.9g} {-y:.9g}\n")
            for index in range(len(mesh.loops)):
                u, v = uv.uv[index].vector if uv else (0.0, 0.0)
                stream.write(f"vt {u:.9g} {v:.9g}\n")
            for face in mesh.polygons:
                refs = [f"{mesh.loops[i].vertex_index + vertex_start}/{i + uv_start}" for i in face.loop_indices]
                stream.write(f"f {' '.join(refs)}\n")
            vertex_start += len(mesh.vertices)
            uv_start += len(mesh.loops)
    (folder / "exchange.json").write_text(json.dumps({"scene": scene.session_uid, "objects": targets}), encoding="utf-8")
    source = json.dumps((folder / "source.obj").as_posix(), ensure_ascii=False)
    output = json.dumps((folder / "result.obj").as_posix(), ensure_ascii=False)
    lua = (
        f'ZomLoad({{File={{Path={source}, XYZUVW=true, ImportGroups=true}}, NormalizeUVW=false, __Focus=true}})\n'
        f'ZomSave({{File={{Path={output}, UVWProps=true}}, __UpdateUIObjFileName=true}})\n'
    )
    script = folder / "bridge.lua"
    script.write_text(lua, encoding="utf-8")
    return script


def vertex_map(source, result):
    if len(source) != len(result):
        raise ValueError("顶点数量已改变，无法安全取回 UV")
    tolerance = 1e-5
    if all((Vector(old) - Vector(new)).length <= tolerance for old, new in zip(source, result)):
        return list(range(len(source)))
    tree = kdtree.KDTree(len(source))
    for index, position in enumerate(source):
        tree.insert(position, index)
    tree.balance()
    mapping = []
    for position in result:
        matches = tree.find_range(position, tolerance)
        if len(matches) != 1:
            raise ValueError("结果 OBJ 的顶点位置变化或编号无法唯一对应")
        mapping.append(matches[0][1])
    if len(set(mapping)) != len(mapping):
        raise ValueError("结果 OBJ 的顶点对应关系不是一对一")
    return mapping


def face_cycle(indices):
    start = indices.index(min(indices))
    ordered = indices[start:] + indices[:start]
    reverse = ordered[:1] + ordered[:0:-1]
    return tuple(min(ordered, reverse))


def read_return_uvs(folder):
    sent, _, source_faces = read_obj(folder / "source.obj")
    returned, uv, result_faces = read_obj(folder / "result.obj")
    remap = vertex_map(sent, returned)
    lookup = {}
    for face in result_faces:
        uv_by_vertex = {remap[vertex]: uv[index] for vertex, index in face}
        key = face_cycle(list(uv_by_vertex))
        if key in lookup:
            raise ValueError("结果 OBJ 有重复面，无法唯一识别 UV")
        lookup[key] = uv_by_vertex
    coordinates = []
    for face in source_faces:
        indices = [vertex for vertex, _ in face]
        values = lookup.pop(face_cycle(indices), None)
        if values is None:
            raise ValueError("面拓扑已改变，无法安全取回 UV")
        coordinates.append([values[vertex] for vertex in indices])
    if lookup:
        raise ValueError("结果 OBJ 有额外的面")
    return coordinates


def return_uvs(context, folder):
    session = json.loads((folder / "exchange.json").read_text(encoding="utf-8"))
    if context.scene.session_uid != session["scene"]:
        raise ValueError("请回到发送网格时的场景")
    coordinates = read_return_uvs(folder)
    _, _, expected_faces = read_obj(folder / "source.obj")
    by_uid = {obj.session_uid: obj for obj in context.scene.objects}
    pending = []
    face_offset = vertex_offset = 0
    for entry in session["objects"]:
        obj = by_uid.get(entry["object"])
        if (not obj or obj.type != "MESH" or obj.data.session_uid != entry["mesh"]
                or obj.library or obj.override_library):
            raise ValueError("原对象或网格数据已更换，请重新发送")
        mesh = obj.data
        if len(mesh.vertices) != entry["vertices"] or len(mesh.polygons) != entry["polygons"]:
            raise ValueError(f"{obj.name} 的拓扑已改变，请重新发送")
        if entry["uv"] and entry["uv"] not in mesh.uv_layers:
            raise ValueError(f"{obj.name} 原来的 UV 集已移除或重命名")
        if not entry["uv"] and len(mesh.uv_layers) >= 8:
            raise ValueError(f"{obj.name} 的 UV 集已满")
        data = []
        for face in mesh.polygons:
            expected = expected_faces[face_offset]
            if [vertex for vertex, _ in expected] != [vertex_offset + index for index in face.vertices]:
                raise ValueError(f"{obj.name} 的面顶点顺序已改变，请重新发送")
            data.extend(value for pair in coordinates[face_offset] for value in pair)
            face_offset += 1
        pending.append((obj, entry, data))
        vertex_offset += entry["vertices"]
    for obj, entry, data in pending:
        mesh = writable_mesh(obj.data, [obj])
        uv = mesh.uv_layers.get(entry["uv"]) if entry["uv"] else mesh.uv_layers.new(name="UVMap")
        uv.uv.foreach_set("vector", data)
        mesh.update()
        entry["mesh"], entry["uv"] = obj.data.session_uid, uv.name
    (folder / "exchange.json").write_text(json.dumps(session), encoding="utf-8")
    return len(pending)


class AAA_OT_rizom_detect(bpy.types.Operator):
    bl_idname = "aaa_shelf.rizom_detect"
    bl_label = "检测 RizomUV"

    def execute(self, context):
        path = detect_executable()
        if not path:
            self.report({"WARNING"}, "未找到 RizomUV，请手动选择程序文件")
            return {"CANCELLED"}
        prefs(context).rizom_executable = str(path)
        context.preferences.is_dirty = True
        return {"FINISHED"}


class AAA_OT_rizom_send(bpy.types.Operator):
    bl_idname = "aaa_shelf.rizom_send"
    bl_label = "发送到 RizomUV"

    def execute(self, context):
        if context.mode != "OBJECT":
            self.report({"WARNING"}, "请在物体模式选择要发送的网格")
            return {"CANCELLED"}
        objects = selected_meshes(context)
        if not objects or any(not obj.data.polygons or obj.library or obj.override_library for obj in objects):
            self.report({"WARNING"}, "请选择有面的本地网格")
            return {"CANCELLED"}
        options = prefs(context)
        executable = Path(bpy.path.abspath(options.rizom_executable)) if options.rizom_executable else detect_executable()
        if not executable or not Path(executable).is_file():
            self.report({"WARNING"}, "请指定 RizomUV 程序文件")
            return {"CANCELLED"}
        try:
            parent = (Path(bpy.path.abspath(options.rizom_folder)) if options.rizom_folder else
                      Path(bpy.utils.user_resource("CONFIG", path="aaa_rizom", create=True)))
            parent.mkdir(parents=True, exist_ok=True)
            folder = Path(tempfile.mkdtemp(prefix="exchange-", dir=parent))
            script = write_exchange(folder, objects, context.scene)
            subprocess.Popen([os.fspath(executable), "-cfi", str(script)], cwd=Path(executable).parent)
        except (OSError, ValueError, RuntimeError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        context.window_manager.aaa_rizom_exchange = str(folder)
        self.report({"INFO"}, "在 RizomUV 编辑后按 Ctrl+S，再回 Blender 取回 UV")
        return {"FINISHED"}


class AAA_OT_rizom_receive(bpy.types.Operator):
    bl_idname = "aaa_shelf.rizom_receive"
    bl_label = "取回 UV"
    bl_options = {"UNDO"}

    def execute(self, context):
        if context.mode != "OBJECT":
            self.report({"WARNING"}, "请回到物体模式取回 UV")
            return {"CANCELLED"}
        try:
            folder = location(context)
            if not (folder / "result.obj").is_file():
                raise ValueError("尚无结果 OBJ，请在 RizomUV 保存桥接文件")
            count = return_uvs(context, folder)
        except (OSError, ValueError, RuntimeError) as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"已更新 {count} 个网格的 UV")
        return {"FINISHED"}


class AAA_OT_rizom_bridge(bpy.types.Operator):
    bl_idname = "aaa_shelf.rizom_bridge"
    bl_label = "打开 RizomUV 桥接面板"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        if not show_viewport_sidebar(context, "RizomUV", "AAA_PT_rizom_bridge"):
            self.report({"WARNING"}, "请先打开一个 3D 视图")
            return {"CANCELLED"}
        options = prefs(context)
        if not options.rizom_executable:
            detected = detect_executable()
            if detected:
                options.rizom_executable = os.fspath(detected)
                context.preferences.is_dirty = True
        return {"FINISHED"}


class AAA_PT_rizom_bridge(bpy.types.Panel):
    bl_idname = "AAA_PT_rizom_bridge"
    bl_label = "RizomUV 桥接"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "RizomUV"

    def draw(self, context):
        layout = self.layout
        options = prefs(context)
        settings = layout.column(align=True)
        settings.label(text="RizomUV 程序")
        settings.prop(options, "rizom_executable", text="")
        settings.operator("aaa_shelf.rizom_detect", text="自动检测", icon="FILE_REFRESH")
        layout.prop(options, "rizom_folder")

        actions = layout.column(align=True)
        actions.operator("aaa_shelf.rizom_send", icon="EXPORT")
        actions.operator("aaa_shelf.rizom_receive", icon="IMPORT")
        layout.label(text="在 RizomUV 保存后，回这里取回 UV。")

        folder = context.window_manager.aaa_rizom_exchange
        if folder:
            layout.operator("wm.path_open", text="打开本次桥接文件夹", icon="FILE_FOLDER").filepath = folder
        layout.operator("aaa_shelf.tool", text="打开 Blender UV 编辑器").tool = "SHOW_UV"


classes = (AAA_OT_rizom_detect, AAA_OT_rizom_send, AAA_OT_rizom_receive, AAA_OT_rizom_bridge,
           AAA_PT_rizom_bridge)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.aaa_rizom_exchange = StringProperty(subtype="DIR_PATH", options={"SKIP_SAVE"})


def unregister():
    del bpy.types.WindowManager.aaa_rizom_exchange
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
