"""Fit selected mesh boundaries and paths without moving unselected topology."""

import math

import bmesh
import numpy as np
from mathutils import Vector


def selected_paths(bm, mode):
    bm.verts.index_update()
    edges = [edge for edge in bm.edges if edge.select and not edge.hide]
    if mode[2]:
        edges = [edge for edge in edges
                 if sum(face.select and not face.hide for face in edge.link_faces) == 1]
    neighbors = {}
    for edge in edges:
        first, second = edge.verts
        neighbors.setdefault(first, []).append(second)
        neighbors.setdefault(second, []).append(first)

    remaining = set(neighbors)
    for seed in neighbors:
        if seed not in remaining:
            continue
        component = {seed}
        pending = [seed]
        while pending:
            for other in neighbors[pending.pop()]:
                if other not in component:
                    component.add(other)
                    pending.append(other)
        remaining.difference_update(component)
        if len(component) < 3 or any(len(neighbors[vert]) > 2 for vert in component):
            continue
        ends = [vert for vert in component if len(neighbors[vert]) == 1]
        start = min(ends or component, key=lambda vert: vert.index)
        ordered = [start]
        visited = {start}
        while True:
            candidates = [vert for vert in neighbors[ordered[-1]] if vert not in visited]
            if not candidates:
                break
            successor = min(candidates, key=lambda vert: vert.index)
            ordered.append(successor)
            visited.add(successor)
        yield ordered, not ends


def fit_loop(points, settings):
    mean = points.mean(axis=0)
    relative = points - mean
    _, spread, axes = np.linalg.svd(relative, full_matrices=False)
    if spread[1] <= spread[0] * 1e-7 or spread[1] == 0:
        return None
    plane = axes[:2]
    uv = relative @ plane.T
    center = (uv.min(axis=0) + uv.max(axis=0)) / 2
    radial = uv - center
    lengths = np.linalg.norm(radial, axis=1)
    radius = (settings.diameter / 2 if settings.custom_diameter else
              lengths.min() if settings.fit == "inside" else lengths.mean())
    if radius <= 0:
        return None
    angles = np.arctan2(radial[:, 1], radial[:, 0])
    if settings.regular:
        successor = np.roll(radial, -1, axis=0)
        area = np.sum(radial[:, 0] * successor[:, 1] - radial[:, 1] * successor[:, 0])
        step = math.copysign(math.tau / len(points), area)
        offsets = step * np.arange(len(points))
        phase = np.sum(np.exp(1j * (angles - offsets)) * lengths)
        angles = offsets + np.angle(phase)
    angles += settings.angle
    target = mean + (center + radius * np.column_stack((np.cos(angles), np.sin(angles)))) @ plane
    if not settings.flatten:
        target += np.outer(relative @ axes[2], axes[2])
    return target


def fit_arc(points, settings):
    chord = points[-1] - points[0]
    length = np.linalg.norm(chord)
    if length <= 1e-12:
        return None
    x = chord / length
    midpoint = (points[0] + points[-1]) / 2
    relative = points - midpoint
    along = relative @ x
    off_axis = relative - np.outer(along, x)
    bulge = off_axis[np.argmax(np.linalg.norm(off_axis, axis=1))]
    height = np.linalg.norm(bulge)
    if height > length * 1e-7:
        y = bulge / height
    elif settings.custom_arc:
        axis = np.eye(3)[np.argmin(np.abs(x))]
        y = axis - (axis @ x) * x
        y /= np.linalg.norm(y)
    else:
        return None

    if settings.custom_arc:
        sweep = settings.arc_angle
    else:
        first = points[1:-1] - points[0]
        last = points[1:-1] - points[-1]
        lengths = np.linalg.norm(first, axis=1) * np.linalg.norm(last, axis=1)
        valid = lengths > 1e-12
        if not np.any(valid):
            return None
        cosine = np.einsum("ij,ij->i", first[valid], last[valid]) / lengths[valid]
        sweep = math.tau - 2 * np.arccos(np.clip(cosine, -1, 1)).mean()
    half = np.clip(sweep / 2, math.radians(0.5), math.radians(179.5))
    radius = length / (2 * np.sin(half))
    offset = radius * np.cos(half)
    if settings.regular:
        angles = np.linspace(-half, half, len(points))
    else:
        angles = np.clip(np.arctan2(along, relative @ y + offset), -half, half)
    target = midpoint + np.outer(radius * np.sin(angles), x) + np.outer(radius * np.cos(angles) - offset, y)
    if not settings.flatten:
        normal = np.cross(x, y)
        target += np.outer(relative @ normal, normal)
    target[0], target[-1] = points[0], points[-1]
    return target


def align_selection(context, settings):
    fitted = moved = 0
    for obj in context.objects_in_mode_unique_data:
        if obj.type != "MESH":
            continue
        matrix = obj.matrix_world
        try:
            inverse = matrix.inverted()
        except ValueError:
            continue
        bm = bmesh.from_edit_mesh(obj.data)
        changed = False
        for path, closed in selected_paths(bm, context.tool_settings.mesh_select_mode):
            points = np.array([tuple(matrix @ vert.co) for vert in path])
            target = fit_loop(points, settings) if closed else fit_arc(points, settings)
            if target is None or not np.isfinite(target).all():
                continue
            fitted += 1
            result = points + (target - points) * (settings.influence / 100)
            for axis, locked in enumerate((settings.lock_x, settings.lock_y, settings.lock_z)):
                if locked:
                    result[:, axis] = points[:, axis]
            for vert, original, destination in zip(path, points, result, strict=True):
                if np.array_equal(original, destination):
                    continue
                local = inverse @ Vector(destination)
                if (vert.co - local).length_squared > 0:
                    vert.co = local
                    moved += 1
                    changed = True
        if changed:
            bm.normal_update()
            bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=False)
    return fitted, moved
