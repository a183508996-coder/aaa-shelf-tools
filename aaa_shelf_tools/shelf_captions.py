"""Draw AAA captions at the Shelf's actual pixel size."""

from pathlib import Path
import sys

import blf
import bpy


_font = None
_font_path = None
_handler = None
_base_handlers = ()
_shelf = None


def draw_captions():
    context = bpy.context
    region = context.region
    if _shelf is None or not _shelf.is_shelf_row(context.space_data):
        return
    active = _shelf.current(context)
    if not active.startswith("USER:"):
        return
    entry = _shelf.user_shelf(active[5:])
    if entry is None:
        return
    scale = context.preferences.system.ui_scale or 1.0
    plan = _shelf._plan(region, scale, active)
    buttons, separators = plan[3:5]
    records = entry["buttons"]
    pitch = _shelf.PITCH_PX * scale
    blf.color(_font, 1.0, 1.0, 1.0, 1.0)
    for slot, (index, _, _, _) in enumerate(buttons[:_shelf.SLOTS]):
        if slot in separators:
            continue
        caption = records[index].get("aaa_caption")
        if not caption:
            continue
        x, y, size = _shelf._plan_rect(plan, region, slot, scale)
        if x >= region.width or size < 18:
            continue
        font_size = max(9, round(13 * scale))
        max_width = min(pitch - 4, region.width - x)
        blf.size(_font, font_size)
        width, _ = blf.dimensions(_font, caption)
        if width > max_width:
            font_size = max(8, int(font_size * max_width / width))
            blf.size(_font, font_size)
            width, _ = blf.dimensions(_font, caption)
        blf.position(_font, round(x + (size - width) / 2), max(2, round(y - scale)), 0)
        blf.draw(_font, caption)


def reset_handler():
    global _handler
    if _handler is not None:
        bpy.types.SpaceImageEditor.draw_handler_remove(_handler, "WINDOW")
        _handler = None


def follow_maya_shelf():
    global _base_handlers, _handler, _shelf
    shelf = None
    if bpy.context.preferences:
        maya = next((add.module for add in bpy.context.preferences.addons
                     if add.module.split(".")[-1] == "allset"), "")
        if maya:
            shelf = sys.modules.get(maya + ".ui.shelf")
    current = tuple(getattr(shelf, "_handle", ()))
    if current != _base_handlers:
        reset_handler()
        _shelf, _base_handlers = shelf, current
        if current:
            _handler = bpy.types.SpaceImageEditor.draw_handler_add(draw_captions, (), "WINDOW", "POST_PIXEL")
            for window in bpy.context.window_manager.windows:
                for area in window.screen.areas:
                    if area.type == "IMAGE_EDITOR":
                        area.tag_redraw()
    return 0.7


def register():
    global _font, _font_path
    if bpy.app.background:
        return
    path = Path(__file__).with_name("fonts") / "AAA-Shelf-CJK.ttf"
    if path.is_file():
        candidate = blf.load(str(path))
        if candidate >= 0:
            _font = candidate
            _font_path = str(path)
    if _font is not None:
        follow_maya_shelf()
        bpy.app.timers.register(follow_maya_shelf, persistent=True)


def unregister():
    global _base_handlers, _font, _font_path, _shelf
    if bpy.app.timers.is_registered(follow_maya_shelf):
        bpy.app.timers.unregister(follow_maya_shelf)
    reset_handler()
    _base_handlers, _shelf = (), None
    if _font is not None:
        blf.unload(_font_path)
        _font = _font_path = None
