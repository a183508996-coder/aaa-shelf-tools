"""Keep the Maya Workflow Kit's Shelf rows and isolate hotkey available."""

import bpy


ROW_NAMES = (".AllsetStrip", ".AllsetShelf")
_screen_rows = {}
_sculpt_binding = None


def row_name(area):
    mask = getattr(area.spaces.active, "mask", None)
    return mask.name if area.type == "IMAGE_EDITOR" and mask and mask.name in ROW_NAMES else None


def restore_rows(context):
    screens = {screen.as_pointer(): screen for screen in bpy.data.screens}
    for pointer in _screen_rows.keys() - screens.keys():
        del _screen_rows[pointer]

    for name in ROW_NAMES:
        mask = bpy.data.masks.get(name)
        if mask and not mask.use_fake_user:
            mask.use_fake_user = True

    for window in context.window_manager.windows:
        screen = window.screen
        areas = {area.as_pointer(): area for area in screen.areas if area.type == "IMAGE_EDITOR"}
        known = _screen_rows.setdefault(screen.as_pointer(), {})
        for role, pointer in list(known.items()):
            if pointer not in areas:
                del known[role]
        for pointer, area in areas.items():
            role = row_name(area)
            if role:
                known[role] = pointer

        # An older file may have been saved after the two masks were removed.
        # Only recognize the paired, full-width rows above a template's 3D views.
        if window.workspace.get("allset_template") and len(known) < 2:
            views = [area for area in screen.areas if area.type == "VIEW_3D"]
            top = max((area.y + area.height for area in views), default=0)
            width = max((area.x + area.width for area in screen.areas), default=0)
            scale = context.preferences.system.ui_scale
            rows = sorted((area for area in areas.values() if top and area.y >= top
                           and area.width >= width * 0.9 and area.height <= 80 * scale
                           and not area.spaces.active.image), key=lambda area: -area.y)
            if len(rows) == 2 and all(row_name(area) in (None, role) for role, area in zip(ROW_NAMES, rows)):
                for role, area in zip(ROW_NAMES, rows):
                    known.setdefault(role, area.as_pointer())

        for role, pointer in known.items():
            area = areas[pointer]
            space = area.spaces.active
            if space.image or (row_name(area) and row_name(area) != role):
                continue
            mask = bpy.data.masks.get(role)
            if mask is None:
                mask = bpy.data.masks.new(role)
                mask.use_fake_user = True
            if space.mask != mask or space.mode != "VIEW":
                space.mask = mask
                space.mode = "VIEW"
                area.tag_redraw()


def ctrl_one(item):
    return (item.type == "ONE" and item.value == "PRESS" and item.ctrl == 1
            and not (item.alt or item.shift or item.oskey))


def update_isolate_key(context, maya_keys):
    global _sculpt_binding
    configs = context.window_manager.keyconfigs
    addon = configs.addon
    if addon is None:
        return
    sculpt = addon.keymaps.get("Sculpt")
    view = addon.keymaps.get("3D View")
    isolate = view and any(item.active and item.idname == "allset.isolate" and ctrl_one(item)
                           for item in view.keymap_items)
    candidates = ([item for item in sculpt.keymap_items if item.idname == "brush.asset_activate" and ctrl_one(item)]
                  if sculpt else [])
    if not (maya_keys and isolate):
        for item in candidates:
            if item.as_pointer() == _sculpt_binding:
                item.active = True
                configs.update()
                break
        _sculpt_binding = None
        return
    if not candidates or not candidates[0].active:
        return
    # Sculpt's brush preset takes priority over the 3D View keymap.
    item = candidates[0]
    _sculpt_binding = item.as_pointer()
    item.active = False
    configs.update()


def reset(context):
    _screen_rows.clear()
    if context.window_manager:
        update_isolate_key(context, False)
