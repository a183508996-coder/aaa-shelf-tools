import sys

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, PointerProperty
import gpu
from gpu_extras.batch import batch_for_shader
import numpy as np


_handler = None
_shader = None
_batches = {}
_maya_wire = None
_original_highlight = None

VERTEX = """
void main() {
    vec4 here = mvp * vec4(pos, 1.0);
    vec4 there = mvp * vec4(other, 1.0);
    vec2 first = here.xy / max(abs(here.w), 0.00001);
    vec2 second = there.xy / max(abs(there.w), 0.00001);
    distance_px = end_factor * length((first - second) * viewportSize * 0.5);
    soft_edge = dashed;
    gl_Position = here;
    gl_Position.z -= here.w * depthBias;
}
"""

FRAGMENT = """
void main() {
    if (soft_edge > 0.5 && mod(distance_px, dashLength * 2.0) >= dashLength) {
        discard;
    }
    FragColor = lineColor;
}
"""


def shader():
    global _shader
    if _shader is None:
        iface = gpu.types.GPUStageInterfaceInfo("aaa_edge_lines_interface")
        iface.no_perspective("FLOAT", "distance_px")
        iface.flat("FLOAT", "soft_edge")
        info = gpu.types.GPUShaderCreateInfo()
        info.vertex_in(0, "VEC3", "pos")
        info.vertex_in(1, "VEC3", "other")
        info.vertex_in(2, "FLOAT", "end_factor")
        info.vertex_in(3, "FLOAT", "dashed")
        info.vertex_out(iface)
        for kind, name in (("MAT4", "mvp"), ("VEC2", "viewportSize"), ("FLOAT", "depthBias"),
                           ("FLOAT", "dashLength"), ("VEC4", "lineColor")):
            info.push_constant(kind, name)
        info.fragment_out(0, "VEC4", "FragColor")
        info.vertex_source(VERTEX)
        info.fragment_source(FRAGMENT)
        _shader = gpu.shader.create_from_info(info)
    return _shader


def edge_flags(mesh):
    edges = len(mesh.edges)
    markers = np.zeros(edges, dtype=np.bool_)
    attr = mesh.attributes.get("sharp_edge")
    if attr and attr.domain == "EDGE" and len(attr.data) == edges:
        attr.data.foreach_get("value", markers)
    if not mesh.polygons:
        return markers
    loop_edges = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("edge_index", loop_edges)
    usage = np.bincount(loop_edges, minlength=edges)
    # Borders and wire edges have no continuous surface on their other side.
    markers |= usage != 2
    paired = np.flatnonzero(usage == 2)
    corner_normals = mesh.corner_normals
    if len(paired) and len(corner_normals) == len(loop_edges):
        vertices = np.empty(len(mesh.loops), dtype=np.int32)
        mesh.loops.foreach_get("vertex_index", vertices)
        sizes = np.empty(len(mesh.polygons), dtype=np.int32)
        mesh.polygons.foreach_get("loop_total", sizes)
        polygon_ends = np.cumsum(sizes)
        successors = np.arange(1, len(vertices) + 1)
        successors[polygon_ends - 1] = polygon_ends - sizes

        normals = np.empty(len(corner_normals) * 3, dtype=np.float32)
        corner_normals.foreach_get("vector", normals)
        normals = normals.reshape(-1, 3)
        order = np.argsort(loop_edges, kind="stable")
        indices = np.cumsum(usage)[paired] - 2
        first, second = order[indices], order[indices + 1]
        same_direction = vertices[first] == vertices[second]
        second_start = np.where(same_direction, second, successors[second])
        second_end = np.where(same_direction, successors[second], second)
        dot_start = np.einsum("ij,ij->i", normals[first], normals[second_start])
        dot_end = np.einsum("ij,ij->i", normals[successors[first]], normals[second_end])
        markers[paired] |= (dot_start < 0.99998) | (dot_end < 0.99998)
    return markers


def batch_for_object(obj, depsgraph, sh):
    key = obj.session_uid
    if key not in _batches:
        mesh = obj.evaluated_get(depsgraph).data
        count = len(mesh.edges)
        if not count:
            _batches[key] = None
        else:
            coords = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
            mesh.vertices.foreach_get("co", coords)
            indices = np.empty(count * 2, dtype=np.int32)
            mesh.edges.foreach_get("vertices", indices)
            endpoints = coords.reshape(-1, 3)[indices]
            opposite = endpoints.reshape(-1, 2, 3)[:, ::-1].reshape(-1, 3).copy()
            _batches[key] = batch_for_shader(sh, "LINES", {
                "pos": endpoints,
                "other": opposite,
                "end_factor": np.tile(np.array([0, 1], dtype=np.float32), count),
                "dashed": np.repeat(~edge_flags(mesh), 2).astype(np.float32),
            })
    return _batches[key]


def settings(context):
    return getattr(context.window_manager, "aaa_edge_lines", None) if context.window_manager else None


def drawing_enabled(context):
    props = settings(context)
    space = context.space_data
    return (props is not None and props.enabled and context.mode == "OBJECT"
            and space is not None and space.type == "VIEW_3D" and space.overlay.show_overlays
            and space.shading.type != "WIREFRAME")


def shows_object(context, obj):
    opts = settings(context)
    return (obj.type == "MESH"
            and (opts.show_all or obj.select_get(view_layer=context.view_layer))
            and obj.visible_get(view_layer=context.view_layer, viewport=context.space_data))


def draw():
    context = bpy.context
    region = context.region
    view = context.region_data
    if not drawing_enabled(context) or region is None or view is None:
        return
    props = settings(context)
    objects = context.visible_objects if props.show_all else context.selected_objects
    objects = [obj for obj in objects if shows_object(context, obj)]
    if not objects:
        return
    sh = shader()
    depsgraph = context.view_layer.depsgraph
    live = {obj.session_uid for obj in objects}
    for key in _batches.keys() - live:
        del _batches[key]
    old_depth = gpu.state.depth_test_get()
    old_mask = gpu.state.depth_mask_get()
    try:
        gpu.state.depth_test_set("LESS_EQUAL")
        gpu.state.depth_mask_set(False)
        sh.bind()
        sh.uniform_float("viewportSize", (region.width, region.height))
        sh.uniform_float("depthBias", 0.000001)
        sh.uniform_float("dashLength", 3.0 * (context.preferences.system.ui_scale or 1.0))
        for obj in objects:
            batch = batch_for_object(obj, depsgraph, sh)
            if batch is not None:
                active = obj == context.view_layer.objects.active
                selected = obj.select_get(view_layer=context.view_layer)
                color = ((0.28, 1.0, 0.62, 1.0) if active and selected else
                         (0.14, 0.82, 0.49, 1.0) if selected else (0.16, 0.62, 0.46, 1.0))
                sh.uniform_float("lineColor", color)
                sh.uniform_float("mvp", view.perspective_matrix @ obj.matrix_world)
                batch.draw(sh)
    finally:
        gpu.state.depth_mask_set(old_mask)
        gpu.state.depth_test_set(old_depth)


def filter_maya_highlight(context, *args, **kwargs):
    objects, leads, uids = _original_highlight(context, *args, **kwargs)
    if not drawing_enabled(context):
        return objects, leads, uids
    keep = [i for i, obj in enumerate(objects) if not shows_object(context, obj)]
    return ([objects[i] for i in keep], [leads[i] for i in keep], [uids[i] for i in keep])


def attach_maya_filter():
    global _maya_wire, _original_highlight
    module = next((value for name, value in tuple(sys.modules.items())
                   if name.endswith(".allset.ui.selection_wire")), None)
    if module is not None and callable(getattr(module, "_highlight", None)):
        current = module._highlight
        if current is not filter_maya_highlight:
            _maya_wire, _original_highlight = module, current
            module._highlight = filter_maya_highlight
    return 1.0


@persistent
def invalidate(scene, depsgraph):
    for update in depsgraph.updates:
        if isinstance(update.id, bpy.types.Mesh):
            _batches.clear()
            return
        if isinstance(update.id, bpy.types.Object) and update.is_updated_geometry:
            _batches.pop(update.id.original.session_uid, None)


@persistent
def clear_on_load(_data):
    _batches.clear()


def redraw(self, context):
    if context.window_manager:
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()


class AAA_PG_edge_lines(bpy.types.PropertyGroup):
    enabled: BoolProperty(name="软硬边线型", default=False, update=redraw)
    show_all: BoolProperty(name="显示所有可见网格", default=True, update=redraw)


class AAA_OT_toggle_edge_lines(bpy.types.Operator):
    bl_idname = "aaa_edge_lines.toggle"
    bl_label = "切换软硬边线型"
    bl_description = "物体模式显示硬边实线、软边虚线"

    def execute(self, context):
        props = settings(context)
        props.enabled = not props.enabled
        self.report({"INFO"}, "已开启软硬边线型（物体模式）" if props.enabled else "已关闭软硬边线型")
        return {"FINISHED"}


class AAA_PT_edge_lines(bpy.types.Panel):
    bl_idname = "AAA_PT_edge_lines"
    bl_label = "软硬边线型"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AAA"

    def draw(self, context):
        props = settings(context)
        self.layout.prop(props, "enabled", text="显示软硬边线型")
        if props.enabled:
            self.layout.prop(props, "show_all")
            self.layout.label(text="硬边实线 · 软边虚线")
            self.layout.label(text="在物体模式的实体或材质视图中显示")


def draw_view_menu(self, context):
    self.layout.separator()
    self.layout.operator("aaa_edge_lines.toggle", icon="EDGE_SHARP")


classes = (AAA_PG_edge_lines, AAA_OT_toggle_edge_lines, AAA_PT_edge_lines)


def register():
    global _handler
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.aaa_edge_lines = PointerProperty(type=AAA_PG_edge_lines)
    bpy.types.VIEW3D_MT_view.append(draw_view_menu)
    if not bpy.app.background:
        _handler = bpy.types.SpaceView3D.draw_handler_add(draw, (), "WINDOW", "POST_VIEW")
        bpy.app.handlers.depsgraph_update_post.append(invalidate)
        bpy.app.handlers.load_post.append(clear_on_load)
        attach_maya_filter()
        bpy.app.timers.register(attach_maya_filter, persistent=True)


def unregister():
    global _handler, _shader, _maya_wire, _original_highlight
    if bpy.app.timers.is_registered(attach_maya_filter):
        bpy.app.timers.unregister(attach_maya_filter)
    if _maya_wire is not None and _maya_wire._highlight is filter_maya_highlight:
        _maya_wire._highlight = _original_highlight
    _maya_wire = _original_highlight = None
    if _handler is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handler, "WINDOW")
        bpy.app.handlers.depsgraph_update_post.remove(invalidate)
        bpy.app.handlers.load_post.remove(clear_on_load)
        _handler = None
    _batches.clear()
    _shader = None
    bpy.types.VIEW3D_MT_view.remove(draw_view_menu)
    del bpy.types.WindowManager.aaa_edge_lines
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
