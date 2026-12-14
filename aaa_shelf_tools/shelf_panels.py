import bmesh
import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty

from . import geometry


class AAA_PG_material_row(bpy.types.PropertyGroup):
    material: PointerProperty(type=bpy.types.Material)
    checked: BoolProperty(name="选中材质", default=False)


def refresh_materials(state):
    active = state.items[state.active].material if 0 <= state.active < len(state.items) else None
    checked = {row.material for row in state.items if row.checked and row.material}
    state.items.clear()
    state.active = 0
    for material in sorted(bpy.data.materials, key=lambda item: item.name.casefold()):
        if material.name in {"lambert1", "particleCloud1"}:
            continue
        if state.exclude_linked and (material.library or material.override_library):
            continue
        row = state.items.add()
        row.material = material
        row.checked = material in checked
        if material == active:
            state.active = len(state.items) - 1


def update_material_filter(self, context):
    refresh_materials(self)


class AAA_PG_material_state(bpy.types.PropertyGroup):
    items: CollectionProperty(type=AAA_PG_material_row)
    active: IntProperty(default=0, min=0)
    exclude_linked: BoolProperty(name="排除来自引用的材质", default=True, update=update_material_filter)


def active_materials(state):
    checked = [row.material for row in state.items if row.checked and row.material]
    if checked:
        return checked
    if 0 <= state.active < len(state.items):
        material = state.items[state.active].material
        if material:
            return [material]
    return []


class AAA_UL_material_rows(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.prop(item, "checked", text="")
        if item.material:
            row.label(text=item.material.name, icon="LINKED" if item.material.library else "MATERIAL")
        else:
            row.label(text="材质已删除", icon="ERROR")


class AAA_OT_material_action(bpy.types.Operator):
    bl_idname = "aaa_shelf.material_action"
    bl_label = "材质管理"
    bl_options = {"UNDO", "INTERNAL"}

    action: EnumProperty(items=[("REFRESH", "刷新列表", ""), ("SELECT", "选中材质对象", ""),
                                ("ASSIGN", "赋予材质", ""), ("INSPECT", "查看材质", "")])

    def execute(self, context):
        state = context.window_manager.aaa_shelf_material_state
        if self.action == "REFRESH":
            refresh_materials(state)
            return {"FINISHED"}
        materials = active_materials(state)
        if not materials:
            self.report({"WARNING"}, "请先在列表中选中材质")
            return {"CANCELLED"}
        if self.action in {"ASSIGN", "INSPECT"} and len(materials) != 1:
            self.report({"WARNING"}, "请只选中一个材质")
            return {"CANCELLED"}
        if self.action == "ASSIGN":
            meshes = geometry.selected_meshes(context)
            if not meshes:
                self.report({"WARNING"}, "请先选择网格或网格面")
                return {"CANCELLED"}
            if context.mode == "EDIT_MESH" and not any(
                face.select and not face.hide for obj in meshes for face in bmesh.from_edit_mesh(obj.data).faces
            ):
                self.report({"WARNING"}, "请先选中要赋予材质的面")
                return {"CANCELLED"}
            count = geometry.material_to_selection(context, materials[0])
            if not count:
                self.report({"WARNING"}, "未赋予材质：共享网格请先在对象模式下设为单用户")
                return {"CANCELLED"}
            self.report({"INFO"}, f"已赋予材质 · {count} 个网格")
            return {"FINISHED"}

        users = [obj for obj in context.view_layer.objects
                 if obj.visible_get() and not obj.hide_select and
                 any(slot.material in materials for slot in obj.material_slots)]
        if not users:
            self.report({"WARNING"}, "当前视图层中没有可选择的材质使用对象")
            return {"CANCELLED"}
        if self.action == "SELECT":
            count = geometry.select_objects(context, users)
            self.report({"INFO"}, f"已选中 {count} 个对象")
        else:
            obj = context.view_layer.objects.active
            if obj not in users:
                obj = users[0]
                geometry.select_objects(context, [obj])
            obj.active_material_index = next(index for index, slot in enumerate(obj.material_slots)
                                             if slot.material == materials[0])
            for area in context.screen.areas:
                if area.type == "PROPERTIES":
                    try:
                        area.spaces.active.context = "MATERIAL"
                    except TypeError:
                        continue
                    area.tag_redraw()
        return {"FINISHED"}


class AAA_OT_material_manager(bpy.types.Operator):
    bl_idname = "aaa_shelf.material_manager"
    bl_label = "简易材质管理器"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        refresh_materials(context.window_manager.aaa_shelf_material_state)
        return context.window_manager.invoke_popup(self, width=420)

    def execute(self, context):
        return {"FINISHED"}

    def draw(self, context):
        layout = self.layout
        state = context.window_manager.aaa_shelf_material_state
        layout.label(text="简易材质管理器", icon="MATERIAL")
        layout.prop(state, "exclude_linked")
        layout.label(text="材质列表")
        layout.template_list("AAA_UL_material_rows", "", state, "items", state, "active", rows=11)
        row = layout.row(align=True)
        for action, name, icon in (
            ("REFRESH", "刷新列表", "FILE_REFRESH"),
            ("SELECT", "选中材质对象", "RESTRICT_SELECT_OFF"),
            ("ASSIGN", "赋予材质", "MATERIAL"),
            ("INSPECT", "查看材质", "PROPERTIES"),
        ):
            row.operator("aaa_shelf.material_action", text=name, icon=icon).action = action


def selected_circle_vertices(obj):
    bm = bmesh.from_edit_mesh(obj.data)
    return [vert for vert in bm.verts if vert.select and not vert.hide]


class AAA_OT_circle(bpy.types.Operator):
    bl_idname = "aaa_shelf.circle"
    bl_label = "变圆工具"
    bl_options = {"REGISTER", "UNDO"}

    fit: EnumProperty(name="拟合方式", items=[("best", "最佳拟合", ""), ("inside", "向内拟合", "")])
    custom_diameter: BoolProperty(name="指定直径", default=False)
    diameter: FloatProperty(name="直径", default=2.0, min=0.000001, soft_max=1000, subtype="DISTANCE")
    flatten: BoolProperty(name="平面化", default=True)
    regular: BoolProperty(name="均匀分布", default=True)
    angle: FloatProperty(name="旋转角度", subtype="ANGLE")
    influence: FloatProperty(name="影响强度", default=100, min=0, max=100, subtype="PERCENTAGE")
    lock_x: BoolProperty(name="X")
    lock_y: BoolProperty(name="Y")
    lock_z: BoolProperty(name="Z")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=360, confirm_text="应用变圆")

    def draw(self, context):
        layout = self.layout
        if context.mode != "EDIT_MESH":
            layout.label(text="请在编辑模式选择边环或相连顶点", icon="INFO")
        layout.prop(self, "fit")
        row = layout.row(align=True)
        row.prop(self, "custom_diameter")
        field = row.row(align=True)
        field.enabled = self.custom_diameter
        field.prop(self, "diameter", text="")
        layout.prop(self, "regular")
        layout.prop(self, "flatten")
        layout.prop(self, "angle")
        layout.prop(self, "influence", slider=True)
        locks = layout.row(align=True)
        locks.label(text="锁定轴")
        for name in ("lock_x", "lock_y", "lock_z"):
            locks.prop(self, name, toggle=True, icon="LOCKED" if getattr(self, name) else "UNLOCKED")

    def execute(self, context):
        obj = context.active_object
        if not obj or obj.type != "MESH" or context.mode != "EDIT_MESH":
            self.report({"WARNING"}, "请在网格编辑模式选中边环，或至少三个相连顶点")
            return {"CANCELLED"}
        operator = bpy.ops.mesh.looptools_circle
        if not operator.poll():
            self.report({"WARNING"}, "请在编辑模式启用 LoopTools 并选中网格边环")
            return {"CANCELLED"}
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.index_update()
        selected = selected_circle_vertices(obj)
        if len(selected) < 3:
            self.report({"WARNING"}, "请选择至少三个顶点或一圈边")
            return {"CANCELLED"}
        before = {vert.index: vert.co.copy() for vert in selected}
        try:
            result = operator("EXEC_DEFAULT", fit=self.fit, flatten=self.flatten, regular=self.regular,
                              custom_radius=self.custom_diameter, radius=self.diameter * 0.5,
                              angle=self.angle, influence=self.influence, lock_x=self.lock_x,
                              lock_y=self.lock_y, lock_z=self.lock_z)
        except RuntimeError as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}
        if "FINISHED" not in result:
            return {"CANCELLED"}
        bm = bmesh.from_edit_mesh(obj.data)
        moved = sum((vert.co - before[vert.index]).length_squared > 1.0e-12
                    for vert in bm.verts if vert.index in before)
        if not moved:
            self.report({"INFO"}, "顶点位置未变化，请确认选择了有效边环、直径或影响强度")
        else:
            self.report({"INFO"}, f"已调整 {moved} 个顶点")
        return {"FINISHED"}


class AAA_PG_circle_state(bpy.types.PropertyGroup):
    options: BoolProperty(name="选项")
    fit: EnumProperty(name="拟合方式", items=[("best", "最佳拟合", ""), ("inside", "向内拟合", "")])
    custom_diameter: BoolProperty(name="指定直径")
    diameter: FloatProperty(name="直径", default=2.0, min=0.000001, soft_max=1000, subtype="DISTANCE")
    flatten: BoolProperty(name="平面化", default=True)
    regular: BoolProperty(name="均匀分布", default=True)
    angle: FloatProperty(name="旋转角度", subtype="ANGLE")
    influence: FloatProperty(name="影响强度", default=100, min=0, max=100, subtype="PERCENTAGE")
    lock_x: BoolProperty(name="X")
    lock_y: BoolProperty(name="Y")
    lock_z: BoolProperty(name="Z")
    completed: BoolProperty(default=False)


class AAA_OT_circle_panel_action(bpy.types.Operator):
    bl_idname = "aaa_shelf.circle_panel_action"
    bl_label = "变圆面板操作"
    bl_options = {"INTERNAL"}

    action: EnumProperty(items=[("LOOP", "连续", ""), ("RING", "环形", ""), ("ALIGN", "对齐", "")])

    def execute(self, context):
        state = context.window_manager.aaa_shelf_circle_state
        state.completed = False
        if context.mode != "EDIT_MESH":
            self.report({"WARNING"}, "请先在网格编辑模式选择边或顶点")
            return {"CANCELLED"}
        if self.action in {"LOOP", "RING"}:
            if not any(edge.select and not edge.hide
                       for edge in bmesh.from_edit_mesh(context.active_object.data).edges):
                self.report({"WARNING"}, "请先选择一条边")
                return {"CANCELLED"}
            return bpy.ops.mesh.loop_multi_select(ring=self.action == "RING")
        keys = ("fit", "custom_diameter", "diameter", "flatten", "regular", "angle",
                "influence", "lock_x", "lock_y", "lock_z")
        try:
            result = bpy.ops.aaa_shelf.circle("EXEC_DEFAULT", True, **{key: getattr(state, key) for key in keys})
        except RuntimeError as error:
            self.report({"WARNING"}, str(error))
            return {"CANCELLED"}
        state.completed = "FINISHED" in result
        return result


class AAA_OT_circle_panel(bpy.types.Operator):
    bl_idname = "aaa_shelf.circle_panel"
    bl_label = "顶点变圆"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        context.window_manager.aaa_shelf_circle_state.completed = False
        return context.window_manager.invoke_popup(self, width=300)

    def execute(self, context):
        return {"FINISHED"}

    def draw(self, context):
        state = context.window_manager.aaa_shelf_circle_state
        layout = self.layout
        layout.label(text="顶点变圆", icon="MESH_CIRCLE")
        row = layout.row()
        row.prop(state, "options", text="选项", icon="TRIA_DOWN" if state.options else "TRIA_RIGHT", emboss=False)
        if state.options:
            options = layout.box()
            options.prop(state, "fit")
            row = options.row(align=True)
            row.prop(state, "custom_diameter")
            value = row.row(align=True)
            value.enabled = state.custom_diameter
            value.prop(state, "diameter", text="")
            options.prop(state, "angle")
            row = options.row(align=True)
            row.prop(state, "regular")
            row.prop(state, "flatten")
            options.prop(state, "influence", slider=True)
            locks = options.row(align=True)
            locks.label(text="锁定轴")
            for axis in ("lock_x", "lock_y", "lock_z"):
                locks.prop(state, axis, toggle=True)
        actions = layout.row(align=True)
        select = actions.column(align=True)
        select.operator("aaa_shelf.circle_panel_action", text="连续").action = "LOOP"
        select.operator("aaa_shelf.circle_panel_action", text="环形").action = "RING"
        apply = actions.column()
        apply.scale_y = 2
        apply.operator("aaa_shelf.circle_panel_action", text="对齐", icon="CHECKMARK").action = "ALIGN"
        if context.mode != "EDIT_MESH":
            layout.label(text="在编辑模式选择边环或顶点", icon="INFO")
        layout.progress(factor=1.0 if state.completed else 0.0, type="BAR",
                        text="已对齐" if state.completed else "0%")


def normalize_uv_sets(objects, name):
    processed = 0
    skipped = 0
    for data, group in geometry.mesh_groups(objects).items():
        if not data.uv_layers or data.override_library:
            skipped += 1
            continue
        layers = geometry.writable_mesh(data, group).uv_layers
        for index in range(len(layers) - 1, 0, -1):
            layers.remove(layers[index])
        layers[0].name = name
        layers.active_index = 0
        layers[0].active_render = True
        processed += 1
    return processed, skipped


class AAA_OT_uv_group(bpy.types.Operator):
    bl_idname = "aaa_shelf.uv_group"
    bl_label = "UV 集管理"
    bl_options = {"UNDO", "REGISTER"}

    target_name: StringProperty(name="目标 UV 集", default="map1")
    show_duplicates: BoolProperty(name="显示重复 UV 集")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(
            self, width=420, confirm_text="保留首套并处理选中物体")

    def draw(self, context):
        layout = self.layout
        objects = geometry.selected_meshes(context)
        layout.label(text="选中物体 · " + (", ".join(obj.name for obj in objects[:3]) or "请先选中网格"))
        layout.prop(self, "target_name")
        layout.prop(self, "show_duplicates")
        box = layout.box()
        box.label(text="UV 集列表")
        entries = [(obj.name, layer.name) for obj in objects for layer in obj.data.uv_layers]
        names = ([f"{obj}  ·  {name}" for obj, name in entries] if self.show_duplicates
                 else list(dict.fromkeys(name for _, name in entries)))
        for name in names[:12]:
            box.label(text=name, icon="UV")
        if len(names) > 12:
            box.label(text=f"另有 {len(names) - 12} 项")
        if not names:
            box.label(text="当前选择没有 UV 集")
        layout.label(text="保留第一套 UV，重命名并删除其余 UV 集", icon="INFO")

    def execute(self, context):
        if context.mode != "OBJECT":
            self.report({"WARNING"}, "请在对象模式选择网格后处理 UV 集")
            return {"CANCELLED"}
        objects = geometry.selected_meshes(context)
        if not objects:
            self.report({"WARNING"}, "请先选择网格")
            return {"CANCELLED"}
        count, skipped = normalize_uv_sets(objects, self.target_name.strip() or "map1")
        self.report({"INFO" if count else "WARNING"}, f"处理 {count} 套网格数据，跳过 {skipped} 套")
        return {"FINISHED"} if count else {"CANCELLED"}


classes = (AAA_PG_material_row, AAA_PG_material_state, AAA_UL_material_rows,
           AAA_OT_material_action, AAA_OT_material_manager, AAA_OT_circle,
           AAA_PG_circle_state, AAA_OT_circle_panel_action, AAA_OT_circle_panel, AAA_OT_uv_group)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.aaa_shelf_material_state = PointerProperty(type=AAA_PG_material_state)
    bpy.types.WindowManager.aaa_shelf_circle_state = PointerProperty(type=AAA_PG_circle_state)


def unregister():
    del bpy.types.WindowManager.aaa_shelf_circle_state
    del bpy.types.WindowManager.aaa_shelf_material_state
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)