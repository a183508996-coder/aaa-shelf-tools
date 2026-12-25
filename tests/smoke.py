"""Behavior and package regressions, executed by Blender in a test profile."""

import json
from math import pi
import os
from pathlib import Path
from types import SimpleNamespace

import blf
import bmesh
import bpy
from mathutils import Vector

from bl_ext.user_default.allset import switch
from bl_ext.user_default.allset.ui import menu_map, shelf_store
from bl_ext.user_default.aaa_shelf_tools import edge_lines, geometry, portable_import, rizom_bridge

profile = Path(os.environ["AAA_TEST_PROFILE"]).resolve()
assert Path(shelf_store.store_path()).resolve().is_relative_to(profile)
ctx = bpy.context
tool = bpy.ops.aaa_shelf
assert bpy.app.version[:2] in {(5, 2), (5, 3)}
assert {"bl_ext.user_default.allset", "bl_ext.user_default.looptools",
        "bl_ext.user_default.aaa_shelf_tools"} <= set(ctx.preferences.addons.keys())
assert shelf_store.user_shelf("AAA") is None

assert tool.import_portable() == {"FINISHED"}
assert tool.import_portable() == {"FINISHED"}
assert len(shelf_store.user_data()["shelves"]) == 2
entry = shelf_store.user_shelf("AAA")
assert sum(b.get("type") != "separator" for b in entry["buttons"]) == 55
assert [b.get("menu") for b in entry["buttons"][1:3]] == ["File/Import...", "File/Export Selection..."]
assert shelf_store.current(ctx) == "USER:AAA"
preview_action = next(item for item in entry["buttons"]
                      if item.get("action", {}).get("id") == "aaa_shelf.batch_rename")
preview_action.update(label="批量改名 · 界面预览", tooltip="预览按组改名、分段改名和查找替换")
preview_action["action"]["id"] = "aaa_shelf.rename_preview"
next(item for item in entry["buttons"] if item.get("aaa_caption") == "法线选")["tooltip"] = "按 X/Y/Z、正负朝向和阈值选择面"
shelf_store.save_user()
assert tool.import_portable() == {"FINISHED"}
assert len(shelf_store.user_data()["shelves"]) == 2
entry = shelf_store.user_shelf("AAA")
switch.set_mode(True, layout=False)
for item in entry["buttons"]:
    if item.get("type") == "separator":
        assert item["label"] == "Separator" and item["icon"] == "NONE"
        continue
    if item["icon"] != "SCRIPT":
        assert Path(item["icon"]).is_file() and Path(item["icon"]).is_relative_to(profile)
    assert item.get("aaa_caption") or item.get("menu")
    if item.get("menu"):
        assert item["menu"] in menu_map.MAP, item["menu"]
    else:
        action = item["action"]
        module, name = action["id"].split(".")
        assert getattr(getattr(bpy.ops, module), name).get_rna_type(), action
from bl_ext.user_default.allset.ui import shelf
_, planned = shelf.icon_buttons(ctx, "USER:AAA")
assert len(planned) == len(entry["buttons"])
for item in entry["buttons"]:
    if item.get("type") == "separator":
        for key in ("label", "icon", "action"):
            item.pop(key)
fixture = profile / "legacy-shelf.json"
fixture.write_text(json.dumps(shelf_store.export_data()), encoding="utf-8")
assert bpy.ops.allset.shelf_load(filepath=str(fixture)) == {"FINISHED"}
try:
    shelf.icon_buttons(ctx, "USER:AAA")
except KeyError as error:
    assert error.args == ("label",)
else:
    raise AssertionError("The legacy file should reproduce the missing-label error")

custom = shelf_store.user_shelf("Custom")
custom["buttons"] = [{"action": {"type": "separator"}}]
shelf_store.factory_extras("Polygons", create=True).append({"type": "separator"})
shelf_store.save_user()
assert tool.import_portable() == {"FINISHED"}
assert len(shelf_store.user_data()["shelves"]) == 2
entry = shelf_store.user_shelf("AAA")
assert all(item["label"] == "Separator" for item in entry["buttons"] if item.get("type") == "separator")
assert shelf_store.user_shelf("Custom")["buttons"][0]["label"] == "Separator"
assert shelf_store.factory_extras("Polygons")[0]["label"] == "Separator"
shelf._plan(SimpleNamespace(width=650, height=96), 1.0, "USER:AAA")
fixture.write_text(json.dumps(shelf_store.export_data()), encoding="utf-8")
assert bpy.ops.allset.shelf_load(filepath=str(fixture)) == {"FINISHED"}
shelf._plan(SimpleNamespace(width=650, height=96), 1.0, "USER:AAA")
print("PASS reproduced legacy JSON crash, repaired tabs, and reloaded the repaired JSON", flush=True)

font = Path(portable_import.__file__).parent / "fonts" / "AAA-Shelf-CJK.ttf"
assert font.is_file() and blf.load(str(font)) >= 0
entry = shelf_store.user_shelf("AAA")
entry["buttons"] = [{"label": "Existing button", "icon": "SCRIPT", "script": ""}]
entry.pop("aaa_portable_id", None)
shelf_store.save_user()
assert tool.import_portable() == {"FINISHED"}
assert tool.import_portable() == {"FINISHED"}
assert shelf_store.user_shelf("AAA")["buttons"][0]["label"] == "Existing button"
assert sum(b.get("type") != "separator" for b in shelf_store.user_shelf("AAA（导入1）")["buttons"]) == 55
assert bpy.ops.wm.save_userpref() == {"FINISHED"}
print("PASS clean import, idempotence, same-name shelf preservation, 55 workflow bindings and font", flush=True)


def mesh(name, points, edges=(), faces=()):
    data = bpy.data.meshes.new(name)
    data.from_pydata(points, edges, faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    ctx.collection.objects.link(obj)
    return obj


def empty_object(name, parent=None):
    obj = bpy.data.objects.new(name, None)
    ctx.collection.objects.link(obj)
    obj.parent = parent
    return obj


group1 = empty_object("AAA_TestGroup")
group2 = empty_object("AAA_TestOther")
first = empty_object("AAA_ChildA", group1)
second = empty_object("AAA_ChildB", group1)
third = empty_object("AAA_ChildC", group2)
nested = empty_object("AAA_Grandchild", first)
conflicting = empty_object("AAA_TestGroup_07")
assert geometry.select_objects(ctx, [group1, group2]) == 2
assert tool.batch_rename(mode="GROUP", start=7, digits=2) == {"FINISHED"}
assert (first.name, second.name, third.name) == ("AAA_TestGroup_07_1", "AAA_TestGroup_08", "AAA_TestOther_07")
assert nested.name == "AAA_Grandchild" and conflicting.name == "AAA_TestGroup_07"
assert (first.parent, second.parent, third.parent) == (group1, group1, group2)

assert geometry.select_objects(ctx, [first, second]) == 2
assert tool.batch_rename(mode="SEGMENTS", prefix="SM", stem="Crate", suffix="LOD0", start=3) == {"FINISHED"}
assert (first.name, second.name) == ("SM_Crate_03_LOD0", "SM_Crate_04_LOD0")
assert tool.batch_rename(mode="REPLACE", find="crate", replacement="Box", match_case=True) == {"CANCELLED"}
assert tool.batch_rename(mode="REPLACE", find="crate", replacement="Box", match_case=False) == {"FINISHED"}
assert (first.name, second.name) == ("SM_Box_03_LOD0", "SM_Box_04_LOD0")
assert geometry.select_objects(ctx, [first]) == 1
assert tool.batch_rename(mode="REPLACE", find=first.name, replacement="") == {"CANCELLED"}
assert first.name == "SM_Box_03_LOD0"

chain1 = empty_object("AAA_Chain")
chain2 = empty_object("AAA_Chain_next")
assert geometry.select_objects(ctx, [chain1, chain2]) == 2
assert tool.batch_rename(mode="SEGMENTS", suffix="next", numbering=False) == {"FINISHED"}
assert (chain1.name, chain2.name) == ("AAA_Chain_next", "AAA_Chain_next_next")
assert tool.batch_rename(mode="SEGMENTS", stem="树" * 255, numbering=False) == {"FINISHED"}
assert chain1.name == "树" * 85 and chain2.name == "树" * 84 + "_1"
assert not any(obj.name.startswith(".AAA_Rename_") for obj in bpy.data.objects)
assert tool.batch_rename(mode="REPLACE", find="树", replacement=r"\1") == {"FINISHED"}
assert chain1.name == r"\1" * 85
print("PASS group, segmented and literal search-and-replace renames, numbering, collisions and long names", flush=True)


scene_root = ctx.scene.collection
outer = bpy.data.collections.new("AAA Empty Parent")
inner = bpy.data.collections.new("AAA Empty Child")
scene_root.children.link(outer)
outer.children.link(inner)
empty = bpy.data.objects.new("group8675", None)
inner.objects.link(empty)
locator = bpy.data.objects.new("Reference Locator", None)
scene_root.objects.link(locator)
target = bpy.data.objects.new("group8676", None)
scene_root.objects.link(target)
target_ref = locator.constraints.new("COPY_LOCATION")
target_ref.target = target
other_scene = bpy.data.scenes.new("Cleanup Secondary Scene")
shared = bpy.data.collections.new("Shared Empty Group")
scene_root.children.link(shared)
other_scene.collection.children.link(shared)
instanced = bpy.data.collections.new("Instanced Empty Group")
scene_root.children.link(instanced)
instance = bpy.data.objects.new("Collection Instance", None)
scene_root.objects.link(instance)
instance.instance_type = "COLLECTION"
instance.instance_collection = instanced
unused = bpy.data.materials.new("Unused Cleanup Material")
protected = bpy.data.materials.new("Protected Cleanup Material")
protected.use_fake_user = True
used = bpy.data.materials.new("Used Cleanup Material")
sample = mesh("Cleanup Sample", [(0, 0, 0)])
sample.data.materials.append(used)
assert tool.optimize_scene(remove_groups=True, remove_materials=False) == {"FINISHED"}
assert bpy.data.objects.get("group8675") is None
assert bpy.data.collections.get("AAA Empty Parent") is None
assert bpy.data.collections.get("AAA Empty Child") is None
assert {locator, target, instance} <= set(ctx.scene.objects)
assert {shared, instanced} <= set(scene_root.children)
assert bpy.data.materials.get(unused.name) == unused
assert tool.optimize_scene(remove_groups=False, remove_materials=True) == {"FINISHED"}
assert bpy.data.materials.get("Unused Cleanup Material") is None
assert {protected, used} <= set(bpy.data.materials)
print("PASS cleanup removes empty groups and unused materials while preserving shared and referenced data", flush=True)


def linked_copy(obj, name):
    copy = obj.copy()
    copy.name = name
    ctx.collection.objects.link(copy)
    return copy


def select(*objects):
    geometry.select_objects(ctx, objects)


coords = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
# Rizom may reorder face corners. Only the sending object's active UV set changes.
receiver = mesh("UV bridge quad", coords, faces=[(0, 1, 2, 3)])
receiver.data.uv_layers.new(name="Receive")
other_uv = receiver.data.uv_layers.new(name="Untouched")
other_uv.uv[0].vector = (.12, .34)
receiver.data.uv_layers.active_index = 0
shared = linked_copy(receiver, "UV bridge untouched instance")
exchange = profile / "rizom"
exchange.mkdir()
ctx.view_layer.update()
script = rizom_bridge.write_exchange(exchange, [receiver], ctx.scene)
assert "ZomLoad" in script.read_text() and "ZomSave" in script.read_text()
source = (exchange / "source.obj").read_text().splitlines()
result = [line for line in source if line.startswith("v ")]
result += ["vt 0.2 0.4", "vt 0.4 0.4", "vt 0.4 0.8", "vt 0.2 0.8", "f 3/3 2/2 1/1 4/4"]
output = exchange / "result.obj"
output.write_text("\n".join(result), encoding="utf-8")
ctx.window_manager.aaa_rizom_exchange = str(exchange)
assert tool.rizom_receive() == {"FINISHED"}
mesh_data = receiver.data
assert shared.data != mesh_data
assert (Vector(mesh_data.uv_layers["Receive"].uv[0].vector) - Vector((.2, .4))).length < 1e-5
assert (Vector(mesh_data.uv_layers["Untouched"].uv[0].vector) - Vector((.12, .34))).length < 1e-5
result[-1] = "f 1/1 3/3 2/2 4/4"
output.write_text("\n".join(result), encoding="utf-8")
before = [tuple(uv.vector) for uv in mesh_data.uv_layers["Receive"].uv]
assert tool.rizom_receive() == {"CANCELLED"}
assert before == [tuple(uv.vector) for uv in mesh_data.uv_layers["Receive"].uv]
print("PASS Rizom UV-only return, reversed faces, shared mesh isolation and topology rejection", flush=True)

a = mesh("Selected quad", coords, faces=[(0, 1, 2, 3)])
b = linked_copy(a, "Unselected linked")
uv = a.data.uv_layers.new(name="original")
uv.data[0].uv = (.15, .25)
a.data.uv_layers.new(name="map1").data[0].uv = (.9, .6)
select(a)
assert tool.uv_group(target_name="map1") == {"FINISHED"}
assert a.data != b.data and len(b.data.uv_layers) == 2
assert a.data.uv_layers.active.name == "map1"
assert abs(a.data.uv_layers.active.data[0].uv.x - .15) < 1e-5

blue = bpy.data.materials.new("Blue sample")
red = bpy.data.materials.new("Red sample")
a.data.materials.append(blue)
c = linked_copy(a, "Second unselected linked")
select(a)
state = ctx.window_manager.aaa_shelf_material_state
assert tool.material_action(action="REFRESH") == {"FINISHED"}
state.active = next(i for i, entry in enumerate(state.items) if entry.material == red)
assert tool.material_action(action="ASSIGN") == {"FINISHED"}
assert a.active_material == red and c.active_material == blue and a.data != c.data
assert tool.material_action(action="SELECT") == {"FINISHED"}
assert ctx.selected_objects == [a]
print("PASS shared UV and material data stay unchanged on unselected instances", flush=True)

ring = mesh("Distorted ring", [(0,-2,0),(2,-1,0),(2,1,0),(0,2,0),(-1,1,0),(-1,-1,0)],
            edges=[(i, (i+1)%6) for i in range(6)])
select(ring)
bpy.ops.object.mode_set(mode="EDIT")
ctx.tool_settings.mesh_select_mode = (True, False, False)
bpy.ops.mesh.select_all(action="SELECT")
state = ctx.window_manager.aaa_shelf_circle_state
state.custom_diameter, state.diameter = True, 4
assert tool.circle_panel_action(action="ALIGN") == {"FINISHED"}
points = [vert.co.copy() for vert in bmesh.from_edit_mesh(ring.data).verts]
centre = sum(points, Vector()) / len(points)
assert max(abs((coord-centre).length-2) for coord in points) < .0001
bpy.ops.object.mode_set(mode="OBJECT")
arc_coordinates = [(-2, 0, 0), (-1, 1.3, 0.4), (.2, .7, 0), (1.4, 1.0, -.1), (2, 0, 0)]
arc = mesh("Open arc", arc_coordinates, edges=[(i, i+1) for i in range(4)])
arc.scale = (2, 1, 1)
select(arc)
bpy.ops.object.mode_set(mode="EDIT")
ctx.tool_settings.mesh_select_mode = (False, True, False)
bpy.ops.mesh.select_all(action="SELECT")
assert tool.circle(custom_arc=True, arc_angle=3.141592653589793) == {"FINISHED"}
vertices = bmesh.from_edit_mesh(arc.data).verts
vertices.ensure_lookup_table()
arc_points = [arc.matrix_world @ vert.co for vert in vertices]
assert (vertices[0].co - Vector(arc_coordinates[0])).length < .0001
assert (vertices[4].co - Vector(arc_coordinates[4])).length < .0001
assert max(abs(p.length - 4) for p in arc_points) < .0001
segments = [(second-first).length for first, second in zip(arc_points, arc_points[1:])]
assert max(segments) - min(segments) < .0001
bpy.ops.object.mode_set(mode="OBJECT")

patch = mesh("Face patch", [(-2,-2,0),(1,-2,0),(2,2,0),(-1,2,0),(.2,0,0)],
             faces=[(0,1,4),(1,2,4),(2,3,4),(3,0,4)])
select(patch)
bpy.ops.object.mode_set(mode="EDIT")
ctx.tool_settings.mesh_select_mode = (False, False, True)
bpy.ops.mesh.select_all(action="SELECT")
assert tool.circle(custom_diameter=True, diameter=6) == {"FINISHED"}
vertices = bmesh.from_edit_mesh(patch.data).verts
vertices.ensure_lookup_table()
assert abs(vertices[4].co.x - .2) < .0001
assert max(abs(vertices[i].co.length - 3) for i in range(4)) < .0001
bpy.ops.object.mode_set(mode="OBJECT")
print("PASS circle fits closed loops, world-space open arcs and selected face perimeters", flush=True)
wire_a = mesh("Wire A", coords, edges=[(0, 1), (1, 2)])
wire_b = mesh("Wire B", coords, edges=[(0, 1), (2, 3)])
assert geometry.duplicate_groups([wire_a, wire_b], "geometry") == []
wire_c = linked_copy(wire_a, "Wire C")
assert geometry.duplicate_groups([wire_a, wire_c], "geometry") == [[wire_a, wire_c]]
shift = .049
first = [(x + shift, y, z) for x, y, z in coords[:3]]
second = [(x + shift + .004, y, z) for x, y, z in coords[:3]]
surface = mesh("Overlapping faces", first + second, faces=[(0,1,2), (3,4,5)])
select(surface)
assert tool.tool(tool="CLEANER", mode="DELETE", tolerance=.01) == {"FINISHED"}
assert len(bmesh.from_edit_mesh(surface.data).faces) == 1
bpy.ops.object.mode_set(mode="OBJECT")
print("PASS LoopTools round trip, wire-topology check and face tolerance near a grid boundary", flush=True)


def panel(name, x, y, angle=0):
    obj = mesh(name, [])
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2)
    for vertex in bm.verts:
        vertex.co.x *= 0.08
    bm.to_mesh(obj.data)
    bm.free()
    obj.location = (x, y, 0)
    obj.rotation_euler.z = angle
    return obj


def selected_panels(panels):
    return [set(face.normal.x for face in bmesh.from_edit_mesh(obj.data).faces if face.select)
            for obj in panels]


def reference_faces(panels, anchors):
    bpy.ops.mesh.select_all(action="DESELECT")
    for index, sign in anchors:
        obj = panels[index]
        bm = bmesh.from_edit_mesh(obj.data)
        next(face for face in bm.faces if face.normal.x == sign).select_set(True)
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)


axis_panel = panel("Rotated normal axis", 0, 0, pi / 2)
select(axis_panel)
bpy.ops.object.mode_set(mode="EDIT")
ctx.tool_settings.mesh_select_mode = (False, False, True)
bpy.ops.mesh.select_all(action="SELECT")
assert tool.tool(tool="NORMAL", axis="Y", direction="POS") == {"FINISHED"}
assert selected_panels([axis_panel]) == [{1}]
assert tool.tool(tool="NORMAL", axis="X", normal_space="LOCAL", direction="NEG") == {"FINISHED"}
assert selected_panels([axis_panel]) == [{-1}]
assert tool.tool(tool="NORMAL", axis="X", normal_space="LOCAL", direction="POS", extend=True) == {"FINISHED"}
assert selected_panels([axis_panel]) == [{-1, 1}]
bpy.ops.object.mode_set(mode="OBJECT")

for description, layout, inner in (
    ("parallel", [(-2, 0, 0), (2, 0, 0)], [1, -1]),
    ("offset perpendicular", [(-2, 2, 0), (2, -2, pi / 2)], [1, 1]),
    ("four-sided", [(-2, 0, 0), (2, 0, 0), (0, -2, pi / 2), (0, 2, pi / 2)], [1, -1, 1, -1]),
):
    panels = [panel(f"Normal {description} {i}", *position) for i, position in enumerate(layout)]
    select(*panels)
    bpy.ops.object.mode_set(mode="EDIT")
    reference_faces(panels, [(0, inner[0])])
    assert tool.tool(tool="NORMAL", normal_mode="RELATIVE") == {"CANCELLED"}
    assert selected_panels(panels)[0] == {inner[0]}
    for side, orientation in (("INNER", 1), ("OUTER", -1)):
        reference_faces(panels, [(0, inner[0]), (1, inner[1])])
        assert tool.tool(tool="NORMAL", normal_mode="RELATIVE", relative_side=side) == {"FINISHED"}
        assert selected_panels(panels) == [{sign * orientation} for sign in inner], description
    bpy.ops.object.mode_set(mode="OBJECT")
print("PASS normal selection by world and local axes and inward/outward on parallel, offset and four-sided panels")

out = profile / "files"
out.mkdir()
a.name = "CON"
c.name = "Second"
c.parent = a
other = mesh("Existing", coords, faces=[(0,1,2,3)])
(out / "Existing.mtl").write_text("existing material file", encoding="utf-8")
select(a, c, other)
assert tool.export_files(directory=str(out), format="OBJ", output_mode="SINGLE") == {"FINISHED"}
assert "Second" in (out / "_CON.obj").read_text(encoding="utf-8")
assert (out / "Existing_2.obj").is_file() and not (out / "Second.obj").exists()
assert (out / "Existing.mtl").read_text(encoding="utf-8") == "existing material file"
assert tool.export_files(directory=str(out), format="FBX", output_mode="GROUP", filename="Merged") == {"FINISHED"}
assert (out / "Merged.fbx").stat().st_size > 1000
assert set(ctx.selected_objects) == {a, c, other}
print("PASS OBJ group hierarchy, MTL overwrite protection, reserved filename, FBX and selection restoration", flush=True)

opts = ctx.window_manager.aaa_edge_lines
assert not opts.enabled and opts.show_all
assert bpy.ops.aaa_edge_lines.toggle() == {"FINISHED"} and opts.enabled
assert bpy.ops.mesh.primitive_cylinder_add(vertices=20, end_fill_type="TRIFAN") == {"FINISHED"}
cyl = ctx.object
bm = bmesh.new()
bm.from_mesh(cyl.data)
for face in bm.faces:
    face.smooth = True
for edge in bm.edges:
    edge.smooth = edge.calc_face_angle(0.0) < .6
bm.to_mesh(cyl.data)
bm.free()
flags = edge_lines.edge_flags(cyl.data)
assert len(flags) == 100 and int(flags.sum()) == 40
ctx.window.scene = bpy.data.scenes.new("Second scene")
assert ctx.window_manager.aaa_edge_lines.enabled and ctx.window_manager.aaa_edge_lines.show_all
assert bpy.ops.aaa_edge_lines.toggle() == {"FINISHED"} and not opts.enabled
print("PASS edge-line defaults, toggle, switch of scene, 40 hard and 60 soft cylinder edges", flush=True)
