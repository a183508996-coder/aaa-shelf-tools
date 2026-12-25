from math import cos, radians
from pathlib import Path

import bmesh
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from . import file_tools, geometry as geo, shelf_panels, shelf_captions, portable_import, edge_lines, maya_integration, rizom_bridge, tree_json
from . import scene_tools


TITLES = {
    "NORMAL": "按法线选择面", "TOP": "多方向顶面筛选", "STAIRS": "按两点生成阶梯",
    "PIPE": "Quick Pipe", "SCATTER": "沿曲线复制", "DUPLICATE": "重叠模型检查",
    "NAMES": "重名物体检查器", "CLEANER": "网格清理 · 重复面 / 法线",
    "REPLACE": "批量替换 · 匹配位置、缩放和旋转", "NAMESPACE": "命名空间管理",
    "CONSTRAINT": "多边形选择约束", "MATERIAL": "简易材质管理器", "NEARBY": "按距离合并物体",
    "UV_SETS": "UV 集整理", "PATHS": "文件路径检查", "MESH_BUNDLE": "综合工具集",
    "RIZOM": "RizomUV · UV 工作流", "MAX": "导出给 3ds Max", "MAYA_TOOLS": "AAA 综合工具",
}
DIALOGS = set(TITLES) - {"MESH_BUNDLE", "MAYA_TOOLS", "RIZOM", "MAX"}


def paths_in_scene():
    entries = [("图片", data) for data in bpy.data.images if data.source in {"FILE", "MOVIE", "SEQUENCE"}]
    entries += [("库", lib) for lib in bpy.data.libraries]
    return [(kind, data.name, bpy.path.abspath(data.filepath, library=data.library),
             bool(getattr(data, "packed_file", None))) for kind, data in entries if data.filepath]


def edit_face_operation(context, operator):
    started = context.mode == "OBJECT"
    geo.edit_meshes(context)
    if started:
        bpy.ops.mesh.select_all(action="SELECT")
    try:
        return operator()
    finally:
        if started and context.mode == "EDIT_MESH":
            bpy.ops.object.mode_set(mode="OBJECT")


def set_camera_clipping(context):
    factor = context.scene.unit_settings.scale_length or 1.0
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.clip_start = 0.05 / factor
                area.spaces.active.clip_end = 100000.0 / factor
    for obj in context.scene.objects:
        if obj.type == "CAMERA" and obj.data.library is None:
            obj.data.clip_start = 0.05 / factor
            obj.data.clip_end = 100000.0 / factor
            if obj.library is None and not obj.override_library and obj.name in context.view_layer.objects:
                obj.hide_set(True)
                obj.hide_select = True


def convert_image_empty(context):
    targets = [obj for obj in context.selected_editable_objects if obj.type == "EMPTY"
               and obj.empty_display_type == "IMAGE" and obj.data is not None]
    if not targets:
        raise ValueError("请在对象模式选择图片空物体")
    planes = []
    for source in targets:
        image = source.data
        width, height = image.size
        factor = source.empty_display_size / max(width, height, 1)
        x, y = width * factor, height * factor
        dx, dy = source.empty_image_offset
        mesh = bpy.data.meshes.new(source.name + "_纹理面")
        mesh.from_pydata([(x * (dx + u), y * (dy + v), 0) for u, v in
                          [(0, 0), (1, 0), (1, 1), (0, 1)]], [], [(0, 1, 2, 3)])
        uv = mesh.uv_layers.new()
        for loop, coords in zip(uv.data, [(0, 0), (1, 0), (1, 1), (0, 1)]):
            loop.uv = coords
        obj = bpy.data.objects.new(mesh.name, mesh)
        context.collection.objects.link(obj)
        obj.matrix_world = source.matrix_world.copy()
        material = bpy.data.materials.new(image.name)
        material.use_nodes = True
        tree = material.node_tree
        shader = next(node for node in tree.nodes if node.type == "BSDF_PRINCIPLED")
        tex = tree.nodes.new("ShaderNodeTexImage")
        tex.image = image
        tree.links.new(tex.outputs["Color"], shader.inputs["Base Color"])
        tree.links.new(tex.outputs["Alpha"], shader.inputs["Alpha"])
        mesh.materials.append(material)
        planes.append(obj)
    return geo.select_objects(context, planes)


def show_uv(context):
    workspace = next((w for w in bpy.data.workspaces
                      if any(area.ui_type == "UV" and not maya_integration.row_name(area)
                             for screen in w.screens for area in screen.areas)), None)
    if workspace:
        context.window.workspace = workspace
        return
    area = file_tools.workspace_area(context).get("area")
    if area:
        area.ui_type = "UV"


def launch_dialog(layout, tool, label=None):
    if tool == "MATERIAL":
        layout.operator("aaa_shelf.material_manager", text=label or "简易材质管理器")
        return
    button = layout.operator("aaa_shelf.tool", text=label or TITLES.get(tool, tool))
    button.tool = tool


class AAA_MT_dashboard(bpy.types.Menu):
    bl_idname = "AAA_MT_dashboard"
    bl_label = "AAA 综合工具集"

    def draw(self, context):
        layout = self.layout
        for tool, label in (("BOUNDARY", "选择外轮廓边"), ("EDGE_CURVE", "边转换为精确折线"),
                            ("JOIN", "按活动物体名称合并"), ("REPLACE", None), ("NEARBY", None),
                            ("UV_SETS", None), ("MATERIAL", None)):
            launch_dialog(layout, tool, label)
        layout.separator()
        layout.operator("object.texel_density_check", text="测量 Texel Density")
        layout.operator("object.texel_density_set", text="设置 Texel Density")
        layout.operator("uv.smart_project", text="自动展开 UV")
        layout.operator("uv.average_islands_scale", text="统一 UV 岛缩放")
        layout.operator("uv.pack_islands", text="打包 UV 岛")


class AAA_MT_paths(bpy.types.Menu):
    bl_idname = "AAA_MT_paths"
    bl_label = "场景文件路径"

    def draw(self, context):
        layout = self.layout
        layout.operator("file.find_missing_files", text="重新定位丢失的文件")
        paths = paths_in_scene()
        for kind, name, path, packed in paths[:25]:
            layout.label(text=f"{kind} · {name} · {path}", icon="FILE_TICK" if packed or Path(path).exists() else "ERROR")


class AAA_OT_tool(bpy.types.Operator):
    bl_idname = "aaa_shelf.tool"
    bl_label = "AAA 工具"
    bl_options = {"UNDO", "REGISTER"}

    tool: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    option_box: BoolProperty(options={"HIDDEN", "SKIP_SAVE"})
    quad_angle: FloatProperty(name="最大夹角", default=radians(30), min=0, max=radians(180), subtype="ANGLE")
    quad_uv: BoolProperty(name="保留 UV 边界", default=True)
    quad_sharp: BoolProperty(name="保留锐边", default=True)
    quad_material: BoolProperty(name="保留材质边界", default=True)
    reverse_mode: EnumProperty(name="法线操作", items=[("FLIP", "翻转", ""),
                                                       ("OUT", "统一朝外", ""),
                                                       ("IN", "统一朝内", "")])
    mode: EnumProperty(name="操作", items=[("PREVIEW", "预览 / 选择", ""), ("DELETE", "删除重复", ""),
                                         ("NORMALS", "统一法线", "")])
    axis: EnumProperty(name="方向", items=[("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")], default="Z")
    axes: EnumProperty(name="方向", items=[("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")],
                       options={"ENUM_FLAG"}, default={"Z"})
    direction: EnumProperty(name="朝向", items=[("BOTH", "正负朝向", ""), ("POS", "正向", ""), ("NEG", "负向", "")])
    normal_mode: EnumProperty(name="选择方式", items=[
        ("AXIS", "轴向", "按选定坐标轴的方向选择面"),
        ("RELATIVE", "参考面内外侧", "以选中参考面的平均中心判断朝内或朝外"),
    ])
    normal_space: EnumProperty(name="坐标系", items=[
        ("WORLD", "世界", "使用场景的坐标轴"), ("LOCAL", "局部", "使用每个物体自身的坐标轴"),
    ])
    axis_angle: FloatProperty(name="最大夹角", default=radians(25), min=0,
                              max=radians(89.9), subtype="ANGLE")
    relative_angle: FloatProperty(name="最大夹角", default=radians(55), min=0,
                                  max=radians(89.9), subtype="ANGLE")
    relative_side: EnumProperty(name="朝向", items=[
        ("INNER", "朝内", "法线朝向参考中心"), ("OUTER", "朝外", "法线背向参考中心"),
    ])
    main_only: BoolProperty(name="薄板仅选主面", default=True,
                            description="薄板两侧的大面参与筛选，排除薄侧边")
    threshold: FloatProperty(name="法线阈值", default=0.9, min=0, max=1)
    height: FloatProperty(name="高度容差", default=0.05, min=0, precision=4, subtype="DISTANCE")
    extend: BoolProperty(name="保留当前选面", default=False)
    count: IntProperty(name="数量", default=10, min=1, max=1000)
    width: FloatProperty(name="楼梯宽度", default=1, min=0.0001, subtype="DISTANCE")
    alignment: EnumProperty(name="对齐", items=[("LEFT", "左", ""), ("CENTER", "居中", ""), ("RIGHT", "右", "")],
                            default="CENTER")
    keep_profile: BoolProperty(name="保留侧面轮廓")
    radius: FloatProperty(name="管半径", default=0.1, min=0.0001, subtype="DISTANCE")
    resolution: IntProperty(name="截面细分", default=3, min=0, max=12)
    caps: BoolProperty(name="封口", default=True)
    align: BoolProperty(name="沿切线旋转", default=True)
    linked: BoolProperty(name="共享几何数据")
    remove: BoolProperty(name="删除原对象", default=False)
    selected_only: BoolProperty(name="仅检查当前所选", default=False)
    tolerance: FloatProperty(name="重叠容差", default=0.00001, min=0.00000001, precision=7)
    distance: FloatProperty(name="合并距离", min=0.00001, default=0.1, subtype="DISTANCE")
    match_name: StringProperty(name="搜索名称 / 命名空间")
    name: StringProperty(name="新命名空间 / UV 集名称")
    filter_type: EnumProperty(name="面类型", items=[("TRI", "三角面", ""), ("QUAD", "四边面", ""),
                                                  ("NGON", "多边面", ""), ("SMALL", "小面积面", ""),
                                                  ("BOUNDARY", "边界面", ""), ("NONMANIFOLD", "非流形面", "")])
    material: StringProperty(name="材质")
    material_action: EnumProperty(name="动作", items=[("SELECT", "选择使用该材质的物体", ""),
                                                      ("ASSIGN", "赋予所选物体或面", "")])
    exclude_linked: BoolProperty(name="排除引用材质", default=True)

    def invoke(self, context, event):
        if self.option_box and self.tool in {"QUAD", "REVERSE"}:
            title = "四边化选项" if self.tool == "QUAD" else "反转法线选项"
            return context.window_manager.invoke_props_dialog(self, width=360, title=title)
        if self.tool in DIALOGS:
            if self.tool == "UV_SETS" and not self.name:
                self.name = "map1"
            if self.tool == "NORMAL":
                return context.window_manager.invoke_props_dialog(self, width=460, title=TITLES[self.tool],
                                                                  confirm_text="选择面")
            return context.window_manager.invoke_props_dialog(self, width=460, title=TITLES[self.tool])
        return self.execute(context)

    def draw(self, context):
        layout = self.layout
        props = {
            "TOP": ("axes", "threshold", "height"),
            "STAIRS": ("count", "width", "alignment", "keep_profile"),
            "PIPE": ("radius", "resolution", "caps"),
            "SCATTER": ("count", "align", "linked"),
            "DUPLICATE": ("mode", "selected_only"),
            "NAMES": ("match_name",),
            "CLEANER": ("mode", "tolerance", "selected_only"),
            "REPLACE": ("remove", "linked"),
            "NAMESPACE": ("match_name", "name"),
            "CONSTRAINT": ("filter_type", "tolerance"),
            "MATERIAL": ("exclude_linked", "material", "material_action"),
            "NEARBY": ("distance",),
            'UV_SETS': ('name', 'remove'),
            'QUAD': ('quad_angle', 'quad_uv', 'quad_sharp', 'quad_material'),
            'REVERSE': ('reverse_mode',),
        }.get(self.tool, ())
        if self.tool == "NORMAL":
            layout.row().prop(self, "normal_mode", expand=True)
            if self.normal_mode == "RELATIVE":
                layout.label(text="在面选择模式选两个或更多参考面，范围为当前编辑的网格")
                props = ("relative_side", "relative_angle", "main_only", "extend")
            else:
                props = ("normal_space", "axis", "direction", "axis_angle", "extend")
        if self.tool == "DUPLICATE":
            layout.label(text="世界坐标重叠、面拓扑一致，保留排序中的第一个")
        if self.tool == "REPLACE":
            layout.label(text="最后选中的活动对象是样板")
        if self.tool in {"NAMES", "DUPLICATE"}:
            source = context.selected_objects if self.selected_only else context.view_layer.objects
            groups = geo.duplicate_groups(source, "names" if self.tool == "NAMES" else "geometry")
            for group in groups[:10]:
                layout.label(text=" / ".join(obj.name for obj in group), icon="OBJECT_DATA")
        for prop in props:
            if prop == 'material':
                layout.prop_search(self, prop, bpy.data, 'materials')
            else:
                layout.prop(self, prop, expand=prop in {'axis', 'axes', 'alignment', 'relative_side', 'normal_space'})

    def execute(self, context):
        try:
            result = self.run(context)
        except (ValueError, RuntimeError, OSError) as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}
        if isinstance(result, set):
            return result
        if result is not None:
            self.report({"INFO"}, f"匹配 {result} 个面" if self.tool == "NORMAL" else f"处理数量 · {result}")
        return {"FINISHED"}

    def run(self, context):
        tool = self.tool
        if tool == "PASTED":
            count = 0
            for obj in context.scene.objects:
                if obj.library is None and "pasted__" in obj.name:
                    geo.safe_name(obj, obj.name.replace("pasted__", "").strip() or "Object")
                    count += 1
            return count
        if tool == "MULTI_UV":
            return geo.select_objects(context, [obj for obj in context.view_layer.objects
                                                if obj.type == "MESH" and len(obj.data.uv_layers) > 1])
        if tool == "BASE_ORIGIN":
            return geo.bottom_origin(context)
        if tool == "CAMERA":
            return set_camera_clipping(context)
        if tool == "RENAME_GROUP":
            return geo.rename_groups(context)
        if tool == "NETWORK":
            geo.geometry_network(context)
            return None
        if tool == "NORMAL":
            if self.normal_mode == "RELATIVE":
                return geo.select_relative_faces(context, self.relative_side, cos(self.relative_angle),
                                                 self.extend, self.main_only)
            return geo.select_faces(context, ["XYZ".index(self.axis)], self.direction, cos(self.axis_angle),
                                    extend=self.extend, local=self.normal_space == "LOCAL")
        if tool == "TOP":
            return geo.select_faces(context, ["XYZ".index(axis) for axis in self.axes], "POS", self.threshold, self.height)
        if tool == "STAIRS":
            geo.make_stairs(context, self.count, self.width, self.alignment, self.keep_profile)
            return None
        if tool == "SCATTER":
            return geo.scatter(context, self.count, self.align, self.linked)
        if tool == "REPLACE":
            return geo.replace_objects(context, self.remove, self.linked)
        if tool in {"PIPE", "EDGE_CURVE"}:
            objects = context.selected_objects
            selected_curves = [obj for obj in objects if obj.type == "CURVE"]
            if selected_curves and context.mode == "OBJECT" and tool == "PIPE":
                curve_paths = [list(geo.curve_points(obj)) for obj in selected_curves]
                result = [geo.create_poly_curve(context, "Quick Pipe", paths, self.radius)
                          for paths in curve_paths if paths]
                if not result:
                    raise ValueError("请选择包含有效路径的曲线")
            else:
                paths = geo.edge_paths(context)
                bpy.ops.object.mode_set(mode="OBJECT")
                result = [geo.create_poly_curve(context, "Quick Pipe" if tool == "PIPE" else "边折线",
                                                [path[:-1] if path[0] == path[-1] else path],
                                                self.radius if tool == "PIPE" else 0,
                                                cyclic=path[0] == path[-1]) for path in paths]
            if tool == "PIPE":
                for obj in result:
                    obj.data.bevel_resolution = self.resolution
                    obj.data.use_fill_caps = self.caps
            return geo.select_objects(context, result)
        if tool in {"NAMES", "DUPLICATE"}:
            kind = "names" if tool == "NAMES" else "geometry"
            objects = context.selected_objects if self.selected_only else context.view_layer.objects
            groups = geo.duplicate_groups(objects, kind)
            matches = [obj for group in groups
                       for obj in (group if tool == "NAMES" else group[1:])
                       if self.match_name.casefold() in obj.name.casefold()]
            if self.mode == "DELETE" and tool == "DUPLICATE":
                if context.mode != "OBJECT":
                    raise ValueError("请先切换到对象模式")
                editable = [obj for obj in matches if obj.library is None and not obj.override_library
                            and not obj.children]
                if len(editable) < len(matches):
                    self.report({"WARNING"}, "已跳过库对象和仍有子物体的重复项")
                for obj in editable:
                    bpy.data.objects.remove(obj, do_unlink=True)
                return len(editable)
            return geo.select_objects(context, matches)
        if tool == "CLEANER":
            if self.mode == "NORMALS":
                return edit_face_operation(context, lambda: bpy.ops.mesh.normals_make_consistent(inside=False))
            return geo.clean_duplicate_faces(context, self.tolerance, self.selected_only, self.mode == "DELETE")
        if tool == "TRI":
            return edit_face_operation(context, bpy.ops.mesh.quads_convert_to_tris)
        if tool == "QUAD":
            return edit_face_operation(context, lambda: bpy.ops.mesh.tris_convert_to_quads(
                face_threshold=self.quad_angle, shape_threshold=self.quad_angle,
                uvs=self.quad_uv, sharp=self.quad_sharp, materials=self.quad_material))
        if tool == "REVERSE":
            if self.reverse_mode == "FLIP":
                return edit_face_operation(context, bpy.ops.mesh.flip_normals)
            return edit_face_operation(context, lambda: bpy.ops.mesh.normals_make_consistent(
                inside=self.reverse_mode == "IN"))
        if tool == "DUP_FACE":
            if context.mode != "EDIT_MESH":
                raise ValueError("请在编辑模式选择要复制的面")
            before = set(bpy.data.objects)
            bpy.ops.mesh.duplicate()
            bpy.ops.mesh.separate(type="SELECTED")
            bpy.ops.object.mode_set(mode="OBJECT")
            return geo.select_objects(context, list(set(bpy.data.objects) - before))
        if tool == "JOIN":
            return bpy.ops.object.join()
        if tool == "BOUNDARY":
            def boundary():
                return bpy.ops.mesh.region_to_loop()
            geo.edit_meshes(context)
            return boundary()
        if tool == "NAMESPACE":
            match = self.match_name.strip().strip(":")
            if not match:
                raise ValueError("请填写要查找的命名空间")
            prefix = match + ":"
            matches = [obj for obj in context.view_layer.objects if obj.name.startswith(prefix)]
            if self.name.strip():
                new_prefix = self.name.strip().strip(":")
                if not new_prefix:
                    raise ValueError("新命名空间不能为空")
                for obj in matches:
                    if obj.library is None and not obj.override_library:
                        geo.safe_name(obj, new_prefix + ":" + obj.name[len(prefix):])
            return geo.select_objects(context, matches)
        if tool == "CONSTRAINT":
            objects = geo.edit_meshes(context)
            context.tool_settings.mesh_select_mode = (False, False, True)
            count = 0
            for obj in objects:
                bm = bmesh.from_edit_mesh(obj.data)
                for element in (*bm.faces, *bm.edges, *bm.verts):
                    element.select_set(False)
                predicate = {
                    "TRI": lambda face: len(face.verts) == 3, "QUAD": lambda face: len(face.verts) == 4,
                    "NGON": lambda face: len(face.verts) > 4, "SMALL": lambda face: face.calc_area() <= self.tolerance,
                    "BOUNDARY": lambda face: any(edge.is_boundary for edge in face.edges),
                    "NONMANIFOLD": lambda face: any(not edge.is_manifold and not edge.is_boundary for edge in face.edges),
                }[self.filter_type]
                for face in bm.faces:
                    if not face.hide and predicate(face):
                        face.select_set(True)
                        count += 1
                bm.select_flush_mode()
                bmesh.update_edit_mesh(obj.data, destructive=False)
            return count
        if tool == "MATERIAL":
            material = bpy.data.materials.get(self.material)
            if not material or (self.exclude_linked and material.library):
                raise ValueError("请选择材质，或取消排除引用材质")
            if self.material_action == "SELECT":
                objects = [obj for obj in context.view_layer.objects
                           if any(slot.material == material for slot in obj.material_slots)]
                return geo.select_objects(context, objects)
            return geo.material_to_selection(context, material)
        if tool == "LAMBERT":
            meshes = geo.selected_meshes(context)
            if not meshes:
                raise ValueError("请先选择网格")
            material = bpy.data.materials.new("Lambert")
            material.use_nodes = True
            tree = material.node_tree
            tree.nodes.remove(next(node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"))
            diffuse = tree.nodes.new("ShaderNodeBsdfDiffuse")
            output = next(node for node in tree.nodes if node.type == "OUTPUT_MATERIAL")
            tree.links.new(diffuse.outputs[0], output.inputs["Surface"])
            return geo.material_to_selection(context, material)
        if tool == "IMAGE_PLANE":
            return convert_image_empty(context)
        if tool == "NEARBY":
            source = geo.selected_meshes(context)
            active = context.view_layer.objects.active
            if not active or active not in source or context.mode != "OBJECT":
                raise ValueError("请在对象模式选择网格和活动目标")
            cluster = [active]
            remaining = [obj for obj in source if obj != active]
            for anchor in cluster:
                nearby = [obj for obj in remaining
                          if (obj.matrix_world.translation - anchor.matrix_world.translation).length <= self.distance]
                for obj in nearby:
                    remaining.remove(obj)
                cluster.extend(nearby)
            if len(cluster) < 2:
                raise ValueError("所选对象中没有落在合并距离内的对象")
            geo.select_objects(context, cluster)
            return bpy.ops.object.join()
        if tool == "UV_SETS":
            objects = geo.selected_meshes(context)
            if context.mode != "OBJECT" or not self.name.strip():
                raise ValueError("请在对象模式输入有效的 UV 集名称")
            for obj in objects:
                layers = obj.data.uv_layers
                layer = layers.active
                if layer:
                    if self.remove:
                        # Keep the previously active layer through collection reallocation.
                        index = layers.active_index
                        for item in reversed(range(len(layers))):
                            if item != index:
                                layers.remove(layers[item])
                    layers.active.name = self.name.strip()
            return len(objects)
        if tool == "SHOW_UV":
            return show_uv(context)
        if tool == "MAX":
            return bpy.ops.export_scene.fbx("INVOKE_DEFAULT", use_selection=True)
        if tool == "PATHS":
            return bpy.ops.wm.call_menu(name=AAA_MT_paths.bl_idname)
        if tool == "RIZOM":
            return bpy.ops.aaa_shelf.rizom_bridge("EXEC_DEFAULT")
        if tool in {"MESH_BUNDLE", "MAYA_TOOLS"}:
            return bpy.ops.wm.call_menu(name=AAA_MT_dashboard.bl_idname)
        raise ValueError(f"未知工具 · {tool}")


classes = (AAA_MT_dashboard, AAA_MT_paths, AAA_OT_tool, *file_tools.classes,
           *portable_import.classes, *scene_tools.classes)


def register():
    shelf_panels.register()
    edge_lines.register()
    rizom_bridge.register()
    tree_json.register()
    shelf_captions.register()
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    edge_lines.unregister()
    rizom_bridge.unregister()
    tree_json.unregister()
    shelf_captions.unregister()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    shelf_panels.unregister()
