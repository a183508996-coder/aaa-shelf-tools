"""Draw AAA captions at the Shelf's actual pixel size."""

from pathlib import Path
import sys

import blf
import bpy


_font = None
_font_path = str(Path(__file__).with_name("fonts") / "AAA-Shelf-CJK.ttf")
_handler = None
_base_handlers = ()
_shelf = None


def caption_font():
    global _font
    if _font is not None:
        blf.size(_font, 13)
        if blf.dimensions(_font, "边线")[0] > 0:
            return _font
    # Startup can reset fonts loaded during add-on registration.
    candidate = blf.load(_font_path)
    _font = candidate if candidate >= 0 else None
    return _font


def is_kit_row(area):
    mask = getattr(area.spaces.active, "mask", None)
    return area.type == "IMAGE_EDITOR" and mask is not None and mask.name in {".AllsetShelf", ".AllsetStrip"}


def restore_shelf_rows(context):
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.ui_type == "UV" and is_kit_row(area):
                area.spaces.active.mode = "VIEW"
                area.tag_redraw()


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
    font = caption_font()
    if font is None:
        return
    scale = context.preferences.system.ui_scale or 1.0
    plan = _shelf._plan(region, scale, active)
    buttons, separators = plan[3:5]
    records = entry["buttons"]
    pitch = _shelf.PITCH_PX * scale
    blf.color(font, 1.0, 1.0, 1.0, 1.0)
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
        blf.size(font, font_size)
        width, _ = blf.dimensions(font, caption)
        if width > max_width:
            font_size = max(8, int(font_size * max_width / width))
            blf.size(font, font_size)
            width, _ = blf.dimensions(font, caption)
        blf.position(font, round(x + (size - width) / 2), max(2, round(y - scale)), 0)
        blf.draw(font, caption)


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
            restore_shelf_rows(bpy.context)
            _handler = bpy.types.SpaceImageEditor.draw_handler_add(draw_captions, (), "WINDOW", "POST_PIXEL")
            for window in bpy.context.window_manager.windows:
                for area in window.screen.areas:
                    if area.type == "IMAGE_EDITOR":
                        area.tag_redraw()
    return 0.7


def register():
    if not bpy.app.background:
        bpy.app.timers.register(follow_maya_shelf, persistent=True)


def unregister():
    global _base_handlers, _font, _shelf
    if bpy.app.timers.is_registered(follow_maya_shelf):
        bpy.app.timers.unregister(follow_maya_shelf)
    reset_handler()
    _base_handlers, _shelf = (), None
    if _font is not None:
        blf.unload(_font_path)
        _font = None
