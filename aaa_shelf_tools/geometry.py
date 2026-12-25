from collections import defaultdict
from itertools import product
from math import floor
import re

import bmesh
import bpy
import numpy as np
from mathutils import Vector


def selected_meshes(context):
    items = (context.objects_in_mode_unique_data if context.mode == "EDIT_MESH"
             else context.selected_editable_objects)
    return [obj for obj in items if obj.type == "MESH" and obj.visible_get()]


def mesh_groups(objects):
    groups = defaultdict(list)
    for obj in objects:
        groups[obj.data].append(obj)
    return groups


def writable_mesh(data, objects):
    # Keep linked duplicates selected together linked, but leave other users alone.
    if data.library or data.override_library or data.users - int(data.use_fake_user) > len(objects):
        data = data.copy()
        for obj in objects:
            obj.data = data
    return data


def edit_meshes(context):
    if not selected_meshes(context):
        raise ValueError("请先选中网格")
    if context.mode == "OBJECT":
        active = context.view_layer.objects.active
        if active is None or active.type != "MESH" or not active.select_get():
            context.view_layer.objects.active = selected_meshes(context)[0]
        bpy.ops.object.mode_set(mode="EDIT")
    if context.mode != "EDIT_MESH":
        raise ValueError("请使用对象模式或网格编辑模式")
    return selected_meshes(context)


def select_objects(context, objects):
    context.view_layer.update()
    available = set(context.view_layer.objects)
    selected = [obj for obj in objects if obj in available and obj.visible_get() and not obj.hide_select]
    if context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for obj in context.view_layer.objects:
        if obj.select_get():
            obj.select_set(False)
    for obj in selected:
        obj.select_set(True)
    if selected:
        context.view_layer.objects.active = selected[0]
    return len(selected)


def bottom_origin(context):
    objects = selected_meshes(context)
    if not objects or context.mode != "OBJECT":
        raise ValueError("请在对象模式选择网格")
    cursor = context.scene.cursor
    old_location = cursor.location.copy()
    try:
        for obj in objects:
            writable_mesh(obj.data, [obj])
            corners = [obj.matrix_world @ Vector(co) for co in obj.bound_box]
            cursor.location = [
                (min(p[axis] for p in corners) + max(p[axis] for p in corners)) / 2
                for axis in range(2)
            ] + [min(p.z for p in corners)]
            with context.temp_override(active_object=obj, object=obj, selected_objects=[obj],
                                       selected_editable_objects=[obj]):
                result = bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
                if "FINISHED" not in result:
                    raise ValueError(f"无法设置原点 · {obj.name}")
            context.view_layer.update()
    finally:
        cursor.location = old_location
    return len(objects)


def safe_name(obj, desired):
    candidate, suffix = desired, 1
    names = bpy.data.objects
    while (existing := names.get(candidate)) is not None and existing != obj:
        candidate = f"{desired}_{suffix}"
        suffix += 1
    obj.name = candidate


def rename_groups(context):
    count = 0
    for parent in list(context.selected_editable_objects):
        children = sorted((obj for obj in parent.children if obj.library is None), key=lambda obj: obj.name)
        width = max(2, len(str(len(children))))
        for index, obj in enumerate(children, 1):
            safe_name(obj, f"{parent.name}_{index:0{width}d}")
            count += 1
    return count


def canonical_cycle(points):
    first = min(points)
    return min(points[index:] + points[:index] for index, point in enumerate(points) if point == first)


def duplicate_groups(objects, kind):
    groups = defaultdict(list)
    for obj in sorted(objects, key=lambda item: item.name):
        if not obj.visible_get() or obj.hide_select:
            continue
        if kind == "names":
            key = re.sub(r"\.\d{3,}$", "", obj.name.rsplit(":", 1)[-1])
        elif obj.type == "MESH":
            world = obj.matrix_world
            coords = [tuple(round(value, 5) for value in world @ vert.co) for vert in obj.data.vertices]
            edges = tuple(sorted(tuple(sorted(coords[i] for i in edge.vertices))
                                 for edge in obj.data.edges))
            faces = tuple(sorted(canonical_cycle(tuple(coords[i] for i in face.vertices))
                                 for face in obj.data.polygons))
            key = tuple(sorted(coords)), edges, faces
        else:
            continue
        groups[key].append(obj)
    return [group for group in groups.values() if len(group) > 1]


def apply_face_matches(context, matches, extend):
    context.tool_settings.mesh_select_mode = (False, False, True)
    count = 0
    for obj, bm, faces in matches:
        if not extend:
            for elem in (*bm.faces, *bm.edges, *bm.verts):
                elem.select_set(False)
            bm.select_history.clear()
        for face in faces:
            face.select_set(True)
        count += len(faces)
        bm.select_flush_mode()
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
    return count


def select_faces(context, axes, direction, threshold, height=None, extend=False, local=False):
    matches = []
    for obj in edit_meshes(context):
        bm = bmesh.from_edit_mesh(obj.data)
        bm.normal_update()
        normal_matrix = obj.matrix_world.to_3x3().inverted_safe().transposed()
        entries = [(face, face.normal if local else (normal_matrix @ face.normal).normalized(),
                    obj.matrix_world @ face.calc_center_median()) for face in bm.faces if not face.hide]
        selected = set()
        for axis in axes:
            if height is None:
                selected.update(face for face, normal, _ in entries
                            if (abs(normal[axis]) if direction == "BOTH" else
                                  normal[axis] * (-1 if direction == "NEG" else 1)) >= threshold)
            else:
                tops = [(face, point[axis]) for face, normal, point in entries if normal[axis] >= threshold]
                top = max((position for _, position in tops), default=float("-inf"))
                selected.update(face for face, position in tops if position >= top - height)
        matches.append((obj, bm, selected))
    return apply_face_matches(context, matches, extend)


def main_surface_faces(entries):
    remaining = set(entries)
    while remaining:
        pending = [remaining.pop()]
        island = []
        while pending:
            face = pending.pop()
            island.append(face)
            for edge in face.edges:
                for adjacent in edge.link_faces:
                    if adjacent in remaining:
                        remaining.remove(adjacent)
                        pending.append(adjacent)

        normals = np.asarray([entries[face][0] for face in island])
        weights = np.asarray([entries[face][2] for face in island])
        values, vectors = np.linalg.eigh(normals.T @ (normals * weights[:, None]))
        # A thin panel has a strong principal normal even if its sides are
        # made of unequal or triangulated faces. Leave isotropic meshes alone.
        if values[-1] > 2.5 * values[-2] and values[-1] > 0:
            aligned = np.abs(normals @ vectors[:, -1]) >= 0.866
            yield from (face for face, keep in zip(island, aligned) if keep)
        else:
            yield from island


def select_relative_faces(context, side, threshold, extend, main_only):
    if context.mode != "EDIT_MESH" or not context.tool_settings.mesh_select_mode[2]:
        raise ValueError("请先进入面选择模式，选中至少两个参考面")
    meshes = []
    anchors = []
    for obj in edit_meshes(context):
        bm = bmesh.from_edit_mesh(obj.data)
        bm.normal_update()
        linear = obj.matrix_world.to_3x3()
        normal_matrix = linear.inverted_safe().transposed()
        area_factor = abs(linear.determinant())
        entries = {}
        for face in bm.faces:
            if face.hide:
                continue
            normal = normal_matrix @ face.normal
            center = obj.matrix_world @ face.calc_center_median()
            entries[face] = normal.normalized(), center, face.calc_area() * area_factor * normal.length
            if face.select:
                anchors.append(center)
        meshes.append((obj, bm, entries))

    if len(anchors) < 2:
        raise ValueError("请选中至少两个分开的参考面")
    if all((point - anchors[0]).length_squared == 0 for point in anchors[1:]):
        raise ValueError("参考面的中心重合，请换选另一个位置的面")

    reference = sum(anchors, Vector((0, 0, 0))) / len(anchors)
    sign = 1 if side == "INNER" else -1
    matches = []
    for obj, bm, entries in meshes:
        candidates = main_surface_faces(entries) if main_only else entries
        selected = {face for face in candidates
                    if entries[face][0].dot((reference - entries[face][1]).normalized()) * sign >= threshold}
        matches.append((obj, bm, selected))
    return apply_face_matches(context, matches, extend)


def create_poly_curve(context, name, paths, radius=0, cyclic=None):
    splines = []
    for coordinates in paths:
        points = list(coordinates)
        repeated_end = len(points) > 2 and (points[0] - points[-1]).length_squared < 1e-14
        if repeated_end:
            points.pop()
        if len(points) >= 2:
            splines.append((points, repeated_end if cyclic is None else cyclic))
    if not splines:
        raise ValueError("路径至少需要两个不同的点")
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth = radius
    data.bevel_resolution = 3
    data.use_fill_caps = radius > 0
    for points, closed in splines:
        spline = data.splines.new("POLY")
        spline.points.add(len(points) - 1)
        for destination, source in zip(spline.points, points):
            destination.co = (*source, 1.0)
        spline.use_cyclic_u = closed
    obj = bpy.data.objects.new(name, data)
    context.collection.objects.link(obj)
    return obj


def edge_paths(context):
    chains = []
    for obj in edit_meshes(context):
        bm = bmesh.from_edit_mesh(obj.data)
        remaining = {edge for edge in bm.edges if edge.select and not edge.hide}
        adjacency = defaultdict(set)
        for edge in remaining:
            for vert in edge.verts:
                adjacency[vert].add(edge)
        while remaining:
            start_edge = next(iter(remaining))
            start = next((vert for vert, edges in adjacency.items()
                          if len(edges) != 2 and edges.intersection(remaining)), start_edge.verts[0])
            points, vert = [obj.matrix_world @ start.co], start
            while options := adjacency[vert].intersection(remaining):
                edge = min(options, key=lambda edge: edge.index)
                remaining.remove(edge)
                vert = edge.other_vert(vert)
                points.append(obj.matrix_world @ vert.co)
                if vert == start or len(adjacency[vert]) != 2:
                    break
            chains.append(points)
    if not chains:
        raise ValueError("请在网格编辑模式选择边")
    return chains


def curve_points(obj, evaluated=False, depsgraph=None):
    source = obj.evaluated_get(depsgraph) if evaluated else obj
    for spline in source.data.splines:
        if spline.type == "BEZIER":
            from mathutils.geometry import interpolate_bezier
            points = spline.bezier_points
            count = len(points) if spline.use_cyclic_u else len(points) - 1
            samples = []
            for index in range(count):
                a, b = points[index], points[(index + 1) % len(points)]
                samples += list(interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co,
                                                   max(3, source.data.resolution_u + 1)))[:-1]
            if points:
                samples.append((points[0] if spline.use_cyclic_u else points[-1]).co)
        else:
            samples = [point.co.to_3d() for point in spline.points]
            if spline.use_cyclic_u and samples:
                samples.append(samples[0])
        if len(samples) > 1:
            yield [source.matrix_world @ point for point in samples]


def make_stairs(context, levels, width, alignment, keep_profile):
    points = [obj.matrix_world @ vert.co for obj in edit_meshes(context)
              for vert in bmesh.from_edit_mesh(obj.data).verts if vert.select and not vert.hide]
    if len(points) != 2:
        raise ValueError("请选择两个顶点")
    low, high = sorted(points, key=lambda point: point.z)
    advance = high - low
    run = Vector((advance.x, advance.y, 0))
    if run.length < 1e-5 or advance.z < 1e-5:
        raise ValueError("两点需要有水平距离和高度差")
    step = run / levels
    rise = Vector((0, 0, advance.z / levels))
    side = Vector((run.y, -run.x, 0)).normalized() * width
    start = {"LEFT": 0.0, "CENTER": -0.5, "RIGHT": -1.0}[alignment]
    profile = [low]
    for i in range(levels):
        profile.extend((low + i * step + (i + 1) * rise, low + (i + 1) * (step + rise)))
    profile.append(high - rise)
    if levels > 1:
        profile.append(low + step)
    size = len(profile)
    vertices = [p + side * offset for offset in (start, start + 1) for p in profile]
    faces = [tuple(reversed(range(size))), tuple(range(size, size * 2))]
    faces.extend((i, (i + 1) % size, (i + 1) % size + size, i + size) for i in range(size))
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh = bpy.data.meshes.new("楼梯")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.to_mesh(mesh)
    finally:
        bm.free()
    obj = bpy.data.objects.new("楼梯", mesh)
    context.collection.objects.link(obj)
    if keep_profile:
        create_poly_curve(context, "楼梯侧面轮廓", [profile], cyclic=True)
    select_objects(context, [obj])
    return obj


def scatter(context, count, align, linked):
    selected = list(context.selected_objects)
    path = next((obj for obj in selected if obj.type == "CURVE"), None)
    template = next((obj for obj in selected if obj != path and obj.type != "CURVE"), None)
    if path is None or template is None:
        raise ValueError("请同时选择一条曲线和一个样板物体")
    paths = list(curve_points(path))
    if not paths:
        raise ValueError("曲线需要至少两点")
    segments = [(a, b, (b - a).length) for a, b in zip(paths[0], paths[0][1:]) if (b - a).length > 1e-8]
    length = sum(segment[2] for segment in segments)
    if length <= 0:
        raise ValueError("曲线长度是零")
    result = []
    closed = (paths[0][0] - paths[0][-1]).length_squared < 1e-14
    for index in range(count):
        along = length * index / max(count - (0 if closed else 1), 1)
        untraveled = along
        for a, b, distance in segments:
            if untraveled <= distance + 1e-7:
                break
            untraveled -= distance
        obj = template.copy()
        if not linked and template.data:
            obj.data = template.data.copy()
        context.collection.objects.link(obj)
        obj.parent = None
        obj.matrix_world = template.matrix_world.copy()
        obj.location = a.lerp(b, min(1, untraveled / distance))
        if align:
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = (b - a).to_track_quat("X", "Z")
        result.append(obj)
    select_objects(context, result)
    return count


def geometry_network(context):
    objects = selected_meshes(context)
    if context.mode != "OBJECT" or len(objects) != 1:
        raise ValueError("请在对象模式选择一个网格作为阵列样板")
    obj = objects[0]
    node_tree = bpy.data.node_groups.new("MASH · 线性分布", "GeometryNodeTree")
    sock = node_tree.interface.new_socket
    sock(name="几何", in_out="INPUT", socket_type="NodeSocketGeometry")
    sock(name="几何", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    count = sock(name="数量", in_out="INPUT", socket_type="NodeSocketInt")
    count.default_value, count.min_value = 10, 1
    gap = sock(name="间距", in_out="INPUT", socket_type="NodeSocketVector")
    gap.default_value = (2.0, 0.0, 0.0)
    inp = node_tree.nodes.new("NodeGroupInput")
    line = node_tree.nodes.new("GeometryNodeMeshLine")
    inst = node_tree.nodes.new("GeometryNodeInstanceOnPoints")
    out = node_tree.nodes.new("NodeGroupOutput")
    for node, x, y in [(inp, 0, 20), (line, 220, 20), (inst, 450, 20), (out, 680, 20)]:
        node.location = (x, y)
    link = node_tree.links.new
    link(inp.outputs["数量"], line.inputs["Count"])
    link(inp.outputs["间距"], line.inputs["Offset"])
    link(line.outputs["Mesh"], inst.inputs["Points"])
    link(inp.outputs[0], inst.inputs["Instance"])
    link(inst.outputs["Instances"], out.inputs[0])
    modifier = obj.modifiers.new("MASH · 线性分布", "NODES")
    modifier.node_group = node_tree
    return modifier


def matching_cycle(first, second, tolerance_squared):
    for index, point in enumerate(second):
        if (first[0] - point).length_squared > tolerance_squared:
            continue
        for direction in (1, -1):
            if all((coord - second[(index + offset * direction) % len(second)]).length_squared <= tolerance_squared
                   for offset, coord in enumerate(first)):
                return True
    return False


def overlapping_faces(faces, tolerance):
    cells = defaultdict(list)
    duplicates = []
    limit = tolerance * tolerance
    for face in faces:
        coords = tuple(vert.co.copy() for vert in face.verts)
        cell = tuple(floor(value / tolerance) for value in face.calc_center_median())
        adjacent = product(*(range(index - 1, index + 2) for index in cell))
        if any(matching_cycle(coords, previous, limit) for key in adjacent
               for previous in cells.get((len(coords), *key), ())):
            duplicates.append(face)
        else:
            cells[(len(coords), *cell)].append(coords)
    return duplicates


def clean_duplicate_faces(context, tolerance, selected_only, delete):
    count = 0
    objects = edit_meshes(context)
    context.tool_settings.mesh_select_mode = (False, False, True)
    for obj in objects:
        bm = bmesh.from_edit_mesh(obj.data)
        faces = [face for face in bm.faces if not face.hide and (face.select or not selected_only)]
        duplicates = overlapping_faces(faces, tolerance)
        count += len(duplicates)
        if delete:
            bmesh.ops.delete(bm, geom=duplicates, context="FACES_ONLY")
        else:
            for element in (*bm.faces, *bm.edges, *bm.verts):
                element.select_set(False)
            for face in duplicates:
                face.select_set(True)
            bm.select_flush_mode()
        bmesh.update_edit_mesh(obj.data, destructive=delete)
    return count


def replace_objects(context, remove, linked):
    template = context.active_object
    targets = [obj for obj in context.selected_editable_objects if obj != template]
    if context.mode != "OBJECT" or not targets or not template or not template.data:
        raise ValueError("请选中目标对象，再将带有几何数据的样板设为活动对象")
    results = []
    for target in targets:
        obj = template.copy()
        if not linked:
            obj.data = template.data.copy()
        (target.users_collection[0] if target.users_collection else context.collection).objects.link(obj)
        obj.parent = target.parent
        obj.matrix_world = target.matrix_world.copy()
        obj.name = target.name + "_替换"
        if remove:
            for child in list(target.children):
                matrix = child.matrix_world.copy()
                child.parent = obj
                child.matrix_world = matrix
            bpy.data.objects.remove(target, do_unlink=True)
        results.append(obj)
    return select_objects(context, results)


def material_candidates(context):
    if context.mode == "EDIT_MESH":
        return [obj for obj in context.objects_in_mode if obj.type == "MESH" and obj.visible_get()]
    return selected_meshes(context)


def material_to_selection(context, material):
    count = 0
    edit = context.mode == "EDIT_MESH"
    for data, objects in mesh_groups(material_candidates(context)).items():
        if edit and (data.library or data.override_library
                     or data.users - int(data.use_fake_user) > len(objects)):
            # A shared BMesh cannot be separated in place during Edit Mode.
            continue
        if not edit:
            data = writable_mesh(data, objects)
        if edit:
            bm = bmesh.from_edit_mesh(data)
            faces = [face for face in bm.faces if face.select and not face.hide]
        else:
            faces = data.polygons
        if not faces:
            continue
        index = next((i for i in range(len(data.materials))
                      if all(obj.material_slots[i].material == material for obj in objects)), None)
        if index is None:
            data.materials.append(material)
            index = len(data.materials) - 1
        for face in faces:
            face.material_index = index
        if edit:
            bmesh.update_edit_mesh(data, loop_triangles=False, destructive=False)
        else:
            for obj in objects:
                obj.active_material_index = index
        count += len(objects)
    return count
