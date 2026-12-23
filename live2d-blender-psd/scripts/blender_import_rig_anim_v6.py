"""
Blender 4.0.2+ 対応: layout.json から平面メッシュ・動的リグ・表情差分ペア切替・ループアニメを構築し、
.blend 保存とプレビュー動画書き出しまで行うスクリプト（v6 実機テスト不具合修正版）

主な修正点:
1. 縦長画面での ORTHO カメラの ortho_scale 計算修正:
   - Blender の sensor_fit="AUTO" では長辺が ortho_scale に対応する。
   - 縦長 (res_y > res_x) の場合は ortho_scale = max(span_z, span_x / aspect) にすることで
     頭と足が切れないよう修正。
   - 横長 (res_x >= res_y) の場合は ortho_scale = max(span_x, span_z * aspect)。
2. 表情差分のペア選択＆12f/20f切替保証（v5 継承）:
   - alpha_max == 0 の差分はペア選択から除外し、確実に絵のある差分を選択。
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

COLLECTION_NAME = "PSD_Parts"
ARMATURE_NAME = "Rig_Base"

CANVAS_HEIGHT_METERS = 1.0
Y_STEP = 0.002

GRID_RES_BY_ROLE = {
    "bg": (1, 1),
    "body": (8, 14),
    "head": (10, 10),
    "brow": (6, 4),
    "eye": (10, 8),
    "mouth": (10, 8),
    "effect": (6, 6),
    "hair_front": (16, 16),
    "hair_back": (14, 18),
    "hair": (10, 16),
    "swing": (8, 14),
    "other": (8, 8),
}

FPS = 30
LOOP_FRAMES = 120
LOOP_SAMPLES = 24
DEFAULT_LONG_EDGE = 1080
PREVIEW_SAMPLES = 2
CAMERA_MARGIN = 1.12


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="layout.json から Blender リグ・アニメを自動構築 (v6)")
    parser.add_argument("--input-dir", "-i", type=Path, required=True, help="layout.json と PNG があるフォルダ")
    parser.add_argument("--save-blend", type=Path, default=None, help="保存する .blend ファイルパス")
    parser.add_argument(
        "--render-mode",
        choices=("NONE", "PNG_SEQ", "MP4"),
        default="NONE",
        help="プレビュー書き出しモード",
    )
    parser.add_argument("--render-out", type=Path, default=None, help="レンダリング出力先フォルダ/ファイル")
    parser.add_argument("--fps", type=int, default=FPS)
    parser.add_argument("--loop-frames", type=int, default=LOOP_FRAMES)
    parser.add_argument("--res-x", type=int, default=0, help="0の場合はキャンバス比率に合わせて自動算出")
    parser.add_argument("--res-y", type=int, default=0, help="0の場合はキャンバス比率に合わせて自動算出")
    parser.add_argument("--long-edge", type=int, default=DEFAULT_LONG_EDGE, help="自動解像度時の長辺px")
    parser.add_argument("--samples", type=int, default=PREVIEW_SAMPLES, help="プレビュー用サンプル数 (1〜4)")
    parser.add_argument("--no-anim", action="store_true", help="自動ループアニメを打たない")
    return parser.parse_args(argv)


def compute_render_resolution(canvas_w: int, canvas_h: int, res_x: int, res_y: int, long_edge: int) -> tuple[int, int]:
    if res_x > 0 and res_y > 0:
        return res_x, res_y
    aspect = max(0.2, canvas_w / max(1, canvas_h))
    if aspect >= 1.0:
        w = long_edge
        h = max(2, int(round(long_edge / aspect)))
    else:
        h = long_edge
        w = max(2, int(round(long_edge * aspect)))
    w += w % 2
    h += h % 2
    return w, h


def clear_default_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def get_grid_res(role: str) -> tuple[int, int]:
    return GRID_RES_BY_ROLE.get(role, GRID_RES_BY_ROLE["other"])


def build_grid_mesh(mesh: bpy.types.Mesh, width: float, height: float, nx: int, ny: int) -> None:
    nx = max(1, int(nx))
    ny = max(1, int(ny))

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    grid_verts = []
    for iy in range(ny + 1):
        v_ratio = iy / ny
        z = (v_ratio - 0.5) * height
        row = []
        for ix in range(nx + 1):
            u_ratio = ix / nx
            x = (u_ratio - 0.5) * width
            row.append(bm.verts.new((x, 0.0, z)))
        grid_verts.append(row)

    for iy in range(ny):
        for ix in range(nx):
            v00 = grid_verts[iy][ix]
            v10 = grid_verts[iy][ix + 1]
            v11 = grid_verts[iy + 1][ix + 1]
            v01 = grid_verts[iy + 1][ix]
            face = bm.faces.new((v00, v10, v11, v01))

            uvs = [
                (ix / nx, iy / ny),
                ((ix + 1) / nx, iy / ny),
                ((ix + 1) / nx, (iy + 1) / ny),
                (ix / nx, (iy + 1) / ny),
            ]
            for loop, uv in zip(face.loops, uvs):
                loop[uv_layer].uv = uv

    bm.to_mesh(mesh)
    bm.free()


def build_transparent_material(name: str, image_path: Path) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True

    if hasattr(mat, "blend_method"):
        mat.blend_method = "HASHED"
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "NONE"
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = False

    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    tex = nodes.new("ShaderNodeTexImage")
    transp = nodes.new("ShaderNodeBsdfTransparent")
    mix = nodes.new("ShaderNodeMixShader")

    img = bpy.data.images.load(str(image_path), check_existing=True)
    if hasattr(img, "colorspace_settings"):
        img.colorspace_settings.name = "sRGB"
    img.alpha_mode = "STRAIGHT"
    tex.image = img

    links.new(tex.outputs["Color"], emit.inputs["Color"])
    links.new(tex.outputs["Alpha"], mix.inputs["Fac"])
    links.new(transp.outputs["BSDF"], mix.inputs[1])
    links.new(emit.outputs["Emission"], mix.inputs[2])
    links.new(mix.outputs["Shader"], out.inputs["Surface"])

    return mat


def compute_bounds(records: list[dict], roles: tuple[str, ...] | None = None) -> tuple[float, float, float, float]:
    subset = [r for r in records if r["visible"] and (roles is None or r["role"] in roles)]
    if not subset:
        subset = [r for r in records if roles is None or r["role"] in roles]
    if not subset:
        subset = records
    min_x = min(r["center"][0] - r["width"] * 0.5 for r in subset)
    max_x = max(r["center"][0] + r["width"] * 0.5 for r in subset)
    min_z = min(r["center"][2] - r["height"] * 0.5 for r in subset)
    max_z = max(r["center"][2] + r["height"] * 0.5 for r in subset)
    return min_x, max_x, min_z, max_z


def create_dynamic_armature(
    collection: bpy.types.Collection,
    part_records: list[dict],
) -> tuple[bpy.types.Object, dict[str, str]]:
    arm_data = bpy.data.armatures.new(ARMATURE_NAME)
    arm_obj = bpy.data.objects.new(ARMATURE_NAME, arm_data)
    collection.objects.link(arm_obj)

    all_min_x, all_max_x, all_min_z, all_max_z = compute_bounds(part_records, roles=None)
    char_cx = (all_min_x + all_max_x) * 0.5
    char_h = max(0.2, all_max_z - all_min_z)

    head_records = [r for r in part_records if r["role"] in ("head", "brow", "eye", "mouth")]
    if head_records:
        h_min_x, h_max_x, h_min_z, h_max_z = compute_bounds(head_records, roles=None)
        head_cx = (h_min_x + h_max_x) * 0.5
        neck_z = h_min_z
        head_top_z = h_max_z
    else:
        head_cx = char_cx
        neck_z = all_min_z + char_h * 0.72
        head_top_z = all_max_z

    root_z = all_min_z
    spine_z = root_z + (neck_z - root_z) * 0.25
    chest_z = root_z + (neck_z - root_z) * 0.65
    neck_top_z = min(head_top_z - 0.05, neck_z + max(0.03, char_h * 0.06))

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    edit_bones = arm_data.edit_bones

    def add_bone(name: str, head: tuple, tail: tuple, parent=None, use_connect: bool = False):
        b = edit_bones.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        b.roll = 0.0
        if parent is not None:
            b.parent = parent
            b.use_connect = use_connect
        return b

    root = add_bone("Root", (char_cx, 0.0, root_z), (char_cx, 0.0, spine_z))
    spine = add_bone("Spine", (char_cx, 0.0, spine_z), (char_cx, 0.0, chest_z), parent=root, use_connect=True)
    chest = add_bone("Chest", (char_cx, 0.0, chest_z), (char_cx, 0.0, neck_z), parent=spine, use_connect=True)
    neck = add_bone("Neck", (head_cx, 0.0, neck_z), (head_cx, 0.0, neck_top_z), parent=chest, use_connect=True)
    head = add_bone("Head", (head_cx, 0.0, neck_top_z), (head_cx, 0.0, head_top_z), parent=neck, use_connect=True)

    swing_map: dict[str, str] = {}
    swing_counter = 0
    for rec in part_records:
        if rec["role"] in ("hair_front", "hair_back", "hair", "swing"):
            swing_counter += 1
            cx, cy, cz = rec["center"]
            top_z = cz + rec["height"] * 0.45
            bot_z = cz - rec["height"] * 0.45
            parent_bone = head if rec["role"] in ("hair_front", "hair_back", "hair") else chest
            bone_name = f"Swing_{swing_counter:02d}_{rec['id']}"
            add_bone(
                bone_name,
                (cx, cy, top_z),
                (cx, cy, bot_z),
                parent=parent_bone,
                use_connect=False,
            )
            swing_map[rec["id"]] = bone_name

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj, swing_map


def assign_explicit_weights(
    obj: bpy.types.Object,
    rec: dict,
    arm_obj: bpy.types.Object,
    swing_map: dict[str, str],
) -> None:
    role = rec["role"]
    verts = obj.data.vertices
    if not verts:
        return

    mod = obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = arm_obj
    obj.parent = arm_obj

    if role == "bg":
        return

    def get_or_create_vg(name: str):
        vg = obj.vertex_groups.get(name)
        if vg is None:
            vg = obj.vertex_groups.new(name=name)
        return vg

    min_z = min(v.co.z for v in verts)
    max_z = max(v.co.z for v in verts)
    span_z = max(1e-5, max_z - min_z)

    if role in ("head", "brow", "eye", "mouth"):
        vg_head = get_or_create_vg("Head")
        vg_head.add([v.index for v in verts], 1.0, "REPLACE")
    elif role == "body":
        vg_spine = get_or_create_vg("Spine")
        vg_chest = get_or_create_vg("Chest")
        for v in verts:
            ratio = (v.co.z - min_z) / span_z
            w_chest = max(0.0, min(1.0, (ratio - 0.2) / 0.6))
            w_spine = 1.0 - w_chest
            if w_spine > 0.0:
                vg_spine.add([v.index], w_spine, "REPLACE")
            if w_chest > 0.0:
                vg_chest.add([v.index], w_chest, "REPLACE")
    elif role in ("hair_front", "hair_back", "hair", "swing") and rec["id"] in swing_map:
        parent_name = "Head" if role in ("hair_front", "hair_back", "hair") else "Chest"
        vg_parent = get_or_create_vg(parent_name)
        vg_swing = get_or_create_vg(swing_map[rec["id"]])
        for v in verts:
            ratio_from_top = (max_z - v.co.z) / span_z
            w_swing = max(0.0, min(1.0, ratio_from_top))
            w_parent = 1.0 - w_swing
            if w_parent > 0.0:
                vg_parent.add([v.index], w_parent, "REPLACE")
            if w_swing > 0.0:
                vg_swing.add([v.index], w_swing, "REPLACE")
    else:
        vg_chest = get_or_create_vg("Chest")
        vg_chest.add([v.index for v in verts], 1.0, "REPLACE")


def bbox_dist(a: dict, b: dict) -> float:
    ax, _, az = a["center"]
    bx, _, bz = b["center"]
    return math.hypot(ax - bx, az - bz)


def _pick_pair_for_role(records: list[dict], role: str, primary_state: str, alt_state: str) -> tuple[str | None, str | None]:
    items = [r for r in records if r["role"] == role and r.get("alpha_max", 255) > 0]
    if not items:
        items = [r for r in records if r["role"] == role]
    if not items:
        return None, None

    prim = [r for r in items if r["visible"] and r["state"] == primary_state] or [r for r in items if r["visible"]]
    if not prim:
        prim = [r for r in items if r["state"] == primary_state] or items
    anchor = prim[0]

    same_grp_alt = [
        r for r in items
        if r["id"] != anchor["id"] and r["state"] == alt_state and r["group_path"] == anchor["group_path"]
    ]
    if same_grp_alt:
        nearest = min(same_grp_alt, key=lambda c: bbox_dist(anchor, c))
        return anchor["id"], nearest["id"]

    any_alt = [r for r in items if r["id"] != anchor["id"] and r["state"] == alt_state]
    if any_alt:
        nearest = min(any_alt, key=lambda c: bbox_dist(anchor, c))
        return anchor["id"], nearest["id"]

    return anchor["id"], None


def select_expression_pairs(records: list[dict]) -> dict[str, tuple[str | None, str | None]]:
    eye_open_id, eye_close_id = _pick_pair_for_role(records, "eye", "open", "close")
    mouth_close_id, mouth_open_id = _pick_pair_for_role(records, "mouth", "close", "open")
    return {
        "eye": (eye_open_id, eye_close_id),
        "mouth": (mouth_close_id, mouth_open_id),
    }


def set_fcurve_interpolation(action: bpy.types.Action, interp: str) -> None:
    if action is None:
        return
    for fc in action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = interp


def apply_loop_animation(
    arm_obj: bpy.types.Object,
    part_entries: list[tuple[bpy.types.Object, dict]],
    fps: int,
    loop_frames: int,
) -> None:
    scene = bpy.context.scene
    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = loop_frames

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")
    for pbone in arm_obj.pose.bones:
        pbone.rotation_mode = "XYZ"

    sample_frames = sorted(set(
        [1 + round(loop_frames * i / LOOP_SAMPLES) for i in range(LOOP_SAMPLES + 1)]
    ))

    for idx, pbone in enumerate(arm_obj.pose.bones):
        name = pbone.name
        for frame in sample_frames:
            t = ((frame - 1) / loop_frames) * (2.0 * math.pi)
            pbone.rotation_euler = (0.0, 0.0, 0.0)

            if name == "Chest":
                pbone.rotation_euler.x = math.radians(1.5) * math.sin(t)
            elif name == "Neck":
                pbone.rotation_euler.z = math.radians(2.0) * math.sin(t - 0.3)
            elif name == "Head":
                pbone.rotation_euler.x = math.radians(2.0) * math.sin(t - 0.4)
                pbone.rotation_euler.z = math.radians(3.5) * math.sin(t)
            elif name.startswith("Swing_"):
                phase = idx * 0.45
                pbone.rotation_euler.z = math.radians(5.0) * math.sin(t - phase)

            if name in ("Chest", "Neck", "Head") or name.startswith("Swing_"):
                pbone.keyframe_insert(data_path="rotation_euler", frame=frame)

    if arm_obj.animation_data and arm_obj.animation_data.action:
        set_fcurve_interpolation(arm_obj.animation_data.action, "LINEAR")
    bpy.ops.object.mode_set(mode="OBJECT")

    records = [rec for _, rec in part_entries]
    pairs = select_expression_pairs(records)
    eye_open_id, eye_close_id = pairs["eye"]
    mouth_close_id, mouth_open_id = pairs["mouth"]

    blink_ranges = [(11, 14), (71, 74)]
    mouth_open_ranges = [(18, 26), (36, 46), (80, 92)]

    def in_ranges(frame_eval: int, ranges: list[tuple[int, int]]) -> bool:
        return any(s <= frame_eval <= e for s, e in ranges)

    for obj, rec in part_entries:
        role = rec["role"]
        rid = rec["id"]

        if role not in ("eye", "mouth"):
            continue

        if role == "eye" and eye_open_id and eye_close_id and rid in (eye_open_id, eye_close_id):
            for f in range(1, loop_frames + 2):
                f_eval = 1 if f == loop_frames + 1 else f
                closed = in_ranges(f_eval, blink_ranges)
                hide = (rid == eye_close_id and not closed) or (rid == eye_open_id and closed)
                obj.hide_render = hide
                obj.hide_viewport = hide
                obj.keyframe_insert(data_path="hide_render", frame=f)
                obj.keyframe_insert(data_path="hide_viewport", frame=f)
            if obj.animation_data and obj.animation_data.action:
                set_fcurve_interpolation(obj.animation_data.action, "CONSTANT")

        elif role == "mouth" and mouth_close_id and mouth_open_id and rid in (mouth_close_id, mouth_open_id):
            for f in range(1, loop_frames + 2):
                f_eval = 1 if f == loop_frames + 1 else f
                opened = in_ranges(f_eval, mouth_open_ranges)
                hide = (rid == mouth_open_id and not opened) or (rid == mouth_close_id and opened)
                obj.hide_render = hide
                obj.hide_viewport = hide
                obj.keyframe_insert(data_path="hide_render", frame=f)
                obj.keyframe_insert(data_path="hide_viewport", frame=f)
            if obj.animation_data and obj.animation_data.action:
                set_fcurve_interpolation(obj.animation_data.action, "CONSTANT")


def setup_camera_and_render(
    collection: bpy.types.Collection,
    part_records: list[dict],
    args: argparse.Namespace,
    res_x: int,
    res_y: int,
) -> None:
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.fps = args.fps
    scene.frame_start = 1
    scene.frame_end = args.loop_frames

    samples = max(1, min(4, int(args.samples)))
    if hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = samples
    if hasattr(scene.eevee, "use_taa_reprojection"):
        scene.eevee.use_taa_reprojection = True

    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.render.film_transparent = True

    min_x, max_x, min_z, max_z = compute_bounds(part_records, roles=None)
    cx = (min_x + max_x) * 0.5
    cz = (min_z + max_z) * 0.5
    span_x = max(0.2, (max_x - min_x) * CAMERA_MARGIN)
    span_z = max(0.2, (max_z - min_z) * CAMERA_MARGIN)
    aspect = res_x / max(1, res_y)

    cam_data = bpy.data.cameras.new("OrthoCam")
    cam_data.type = "ORTHO"
    # sensor_fit="AUTO" では長辺が ortho_scale に対応するため、縦長・横長で分岐する
    if aspect >= 1.0:
        cam_data.ortho_scale = max(span_x, span_z * aspect)
    else:
        cam_data.ortho_scale = max(span_z, span_x / max(1e-5, aspect))

    cam_obj = bpy.data.objects.new("OrthoCam", cam_data)
    collection.objects.link(cam_obj)
    cam_obj.location = (cx, -3.0, cz)
    cam_obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    scene.camera = cam_obj

    if args.render_mode == "PNG_SEQ":
        out_dir = args.render_out or (args.input_dir / "render_png")
        out_dir.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(out_dir / "frame_")
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGBA"
    elif args.render_mode == "MP4":
        out_path = args.render_out or (args.input_dir / "preview.mp4")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(out_path)
        scene.render.image_settings.file_format = "FFMPEG"
        scene.render.ffmpeg.format = "MPEG4"
        scene.render.ffmpeg.codec = "H264"
        scene.render.film_transparent = False


def main() -> None:
    args = parse_args()
    clear_default_scene()

    manifest_path = args.input_dir / "layout.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    canvas_w = int(manifest["canvas"]["width"])
    canvas_h = int(manifest["canvas"]["height"])
    scale = CANVAS_HEIGHT_METERS / canvas_h
    res_x, res_y = compute_render_resolution(canvas_w, canvas_h, args.res_x, args.res_y, args.long_edge)

    collection = bpy.data.collections.new(COLLECTION_NAME)
    bpy.context.scene.collection.children.link(collection)

    layers = manifest["layers"]
    records_pre = []
    for item in layers:
        left, top, right, bottom = item["bbox"]
        w_px = max(1, right - left)
        h_px = max(1, bottom - top)
        cx = ((left + right) * 0.5 - canvas_w * 0.5) * scale
        cz = (canvas_h * 0.5 - (top + bottom) * 0.5) * scale
        cy = -item["z_index"] * Y_STEP
        records_pre.append({
            "id": item["id"],
            "role": item.get("role", "other"),
            "state": item.get("state", "default"),
            "visible": bool(item.get("visible", True)),
            "alpha_max": int(item.get("alpha_max", 255)),
            "group_path": item.get("group_path", []),
            "center": (cx, cy, cz),
            "width": w_px * scale,
            "height": h_px * scale,
        })

    pairs = select_expression_pairs(records_pre)
    selected_ids = {x for tpl in pairs.values() for x in tpl if x is not None}

    part_entries: list[tuple[bpy.types.Object, dict]] = []
    part_records: list[dict] = []

    for item in layers:
        role = item.get("role", "other")
        state = item.get("state", "default")
        visible = bool(item.get("visible", True))
        alpha_max = int(item.get("alpha_max", 255))
        group_path = item.get("group_path", [])
        left, top, right, bottom = item["bbox"]
        w_px = max(1, right - left)
        h_px = max(1, bottom - top)

        cx = ((left + right) * 0.5 - canvas_w * 0.5) * scale
        cz = (canvas_h * 0.5 - (top + bottom) * 0.5) * scale
        cy = -item["z_index"] * Y_STEP

        mesh_w = w_px * scale
        mesh_h = h_px * scale
        nx, ny = get_grid_res(role)

        obj_name = f"{item['id']}_{item.get('safe_name', item['name'])}"
        mesh = bpy.data.meshes.new(obj_name)
        obj = bpy.data.objects.new(obj_name, mesh)
        collection.objects.link(obj)

        build_grid_mesh(mesh, mesh_w, mesh_h, nx, ny)
        obj.location = (cx, cy, cz)

        if role in ("eye", "mouth"):
            init_hide = (item["id"] not in selected_ids) or (not visible)
        else:
            init_hide = not visible

        obj.hide_render = init_hide
        obj.hide_viewport = init_hide

        mat = build_transparent_material(f"Mat_{item['id']}", args.input_dir / item["file"])
        obj.data.materials.append(mat)

        rec = {
            "id": item["id"],
            "name": obj_name,
            "role": role,
            "state": state,
            "visible": visible,
            "alpha_max": alpha_max,
            "group_path": group_path,
            "center": (cx, cy, cz),
            "width": mesh_w,
            "height": mesh_h,
        }
        part_entries.append((obj, rec))
        part_records.append(rec)

    arm_obj, swing_map = create_dynamic_armature(collection, part_records)

    for obj, rec in part_entries:
        assign_explicit_weights(obj, rec, arm_obj, swing_map)

    if not args.no_anim:
        apply_loop_animation(arm_obj, part_entries, fps=args.fps, loop_frames=args.loop_frames)

    setup_camera_and_render(collection, part_records, args, res_x, res_y)

    if args.save_blend is not None:
        args.save_blend.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(args.save_blend))

    if args.render_mode in ("PNG_SEQ", "MP4"):
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
