"""Run the add-on smoke tests in an isolated Blender user profile."""

import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def run(blender, env, *args):
    subprocess.run([str(blender), *map(str, args)], env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("blender", "maya-kit", "looptools", "extension-zip"):
        parser.add_argument("--" + name, type=lambda value: Path(value).resolve(strict=True), required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="aaa-shelf-tests-") as temp:
        root = Path(temp).resolve()
        env = {name: value for name, value in os.environ.items() if not name.startswith("BLENDER_USER_")}
        env.update(BLENDER_USER_RESOURCES=str(root), AAA_TEST_PROFILE=str(root))
        for name in ("config", "extensions", "scripts", "datafiles"):
            folder = root / name
            folder.mkdir()
            env["BLENDER_USER_" + name.upper()] = str(folder)
        run(args.blender, env, "--version")
        setup = """import bpy, os
from pathlib import Path
assert Path(bpy.utils.user_resource('CONFIG')).resolve() == Path(os.environ['BLENDER_USER_CONFIG']).resolve()
assert 'blender_mcp' not in bpy.context.preferences.addons
assert bpy.ops.wm.save_userpref() == {'FINISHED'}"""
        run(args.blender, env, "--factory-startup", "--background", "--python-exit-code", 2, "--python-expr", setup)
        for package in (args.maya_kit, args.looptools, args.extension_zip):
            run(args.blender, env, "--command", "extension", "install-file", "-r", "user_default", "--enable", package)
        run(args.blender, env, "--background", "--python-exit-code", 2, "--python",
            Path(__file__).with_name("smoke.py"))
        reload_check = """from bl_ext.user_default.allset.ui import shelf_store
assert shelf_store.current() == 'USER:AAA（导入1）'
assert sum(b.get('type') != 'separator' for b in shelf_store.user_shelf('AAA（导入1）')['buttons']) == 54
assert shelf_store.user_shelf('AAA')['buttons'][0]['label'] == 'Existing button'
print('PASS reload preserves the imported shelf and the pre-existing AAA')"""
        run(args.blender, env, "--background", "--python-exit-code", 2, "--python-expr", reload_check)


if __name__ == "__main__":
    main()
