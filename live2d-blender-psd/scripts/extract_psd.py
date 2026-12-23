"""
PSD から透過PNG群と layout.json を書き出す抽出スクリプト（v6 実機テスト不具合修正版）

主な修正点:
1. 非表示レイヤーの透過画像抽出修正:
   - 非表示レイヤー（is_visible() == False）では layer.composite() が alpha=0 の透明画像を返すことがあるため、
     layer.topil() を優先使用（不可時は composite(ignore_preview=True, force=True) にフォールバック）
   - 抽出後に RGBA の alpha_max を検査し、eye/mouth/brow 差分で alpha_max == 0 なら警告出力（layout.json にも記録）
2. 表情グループのみ最優先・それ以外はレイヤー名判定優先:
   - `!目` / `目`、`!口` / `口`、`!眉` / `眉` グループのみグループ名を最優先で role 決定
   - `!体部分` などの体・顔・その他グループは最優先にせず、レイヤー名で hair / swing / head / body 等を判定
   - これにより `!体部分` 内の髪・顔・スカートがすべて body になって揺れボーンが作られない問題を解消
3. 白/黒両背景での合成比較（小さい方を採用）と group_path / visible / state / bbox 保持は v5 を維持
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from psd_tools import PSDImage


def sanitize_name(name: str, fallback: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name).strip()
    return cleaned or fallback


def get_group_path(layer) -> list[str]:
    path = []
    cur = layer.parent
    while cur is not None and cur.parent is not None:
        path.append(cur.name)
        cur = cur.parent
    path.reverse()
    return path


def _match_expression_group_role(group_path: list[str]) -> str | None:
    """表情グループ（眉・目・口）だけを最優先で判定する。"""
    for grp in reversed(group_path):
        g = grp.strip().lower()
        g_norm = re.sub(r"^[!！]+", "", g)
        if g_norm.startswith(("眉", "まゆ", "brow", "eyebrow")):
            return "brow"
        if g_norm.startswith(("目", "め", "eye")) or "目グループ" in g_norm:
            return "eye"
        if g_norm.startswith(("口", "くち", "唇", "mouth", "lip")) or "口グループ" in g_norm:
            return "mouth"
    return None


def _match_bg_group(group_path: list[str]) -> bool:
    for grp in reversed(group_path):
        g_norm = re.sub(r"^[!！]+", "", grp.strip().lower())
        if any(k in g_norm for k in ("bg", "background", "背景")):
            return True
    return False


def _infer_state(role: str, layer_name: str, group_path: list[str]) -> str:
    text = (layer_name + " " + " ".join(group_path)).lower()

    if role == "mouth":
        if any(k in text for k in ("open", "開き", "開", "あ", "歯", "口内", "_a", "mouth_a", "叫", "驚")):
            return "open"
        if any(k in text for k in ("close", "閉じ", "綴じ", "閉", "ん", "微笑", "通常", "default", "ほう", "ω", "む")):
            return "close"
        return "close"

    if role == "eye":
        if any(k in text for k in ("close", "blink", "閉じ", "綴じ", "閉", "まばたき", "目閉じ", "笑い目", "じと")):
            return "close"
        return "open"

    if role == "brow":
        if any(k in text for k in ("close", "閉じ", "綴じ", "閉")):
            return "close"
        return "open"

    return "default"


def infer_role_and_state(layer_name: str, group_path: list[str]) -> tuple[str, str]:
    name_l = layer_name.lower()

    # 1. 表情グループ（!目 / !口 / !眉）のみ最優先
    expr_role = _match_expression_group_role(group_path)
    if expr_role is not None:
        if expr_role == "mouth" and "口元" in layer_name and not any(
            k in name_l for k in ("open", "close", "開", "閉", "綴", "ω", "ほう")
        ):
            return "other", "default"
        return expr_role, _infer_state(expr_role, layer_name, group_path)

    # 2. 背景グループ
    if _match_bg_group(group_path) or any(k in name_l for k in ("bg", "background", "背景")):
        return "bg", "default"

    # 3. 表情グループ外はレイヤー名判定を優先（!体部分内の髪・顔・スカート等を誤ってbodyにしない）
    effect_keywords = (
        "青ざめ", "赤め", "汗", "照れ", "ほっぺ", "頬", "涙", "影", "effect", "fx", "sweat", "blush", "pale"
    )
    if any(k in name_l for k in effect_keywords) and not any(k in name_l for k in ("目", "瞳", "eye", "眉", "brow", "口", "mouth")):
        return "effect", "default"

    if any(k in name_l for k in ("brow", "eyebrow", "眉", "まゆ")):
        return "brow", _infer_state("brow", layer_name, group_path)

    if "口元" not in layer_name and (
        any(k in name_l for k in ("mouth", "lip", "唇", "くち"))
        or re.search(r"(^|[_\s\-・])口([_\s\-・]|$)", layer_name)
    ):
        return "mouth", _infer_state("mouth", layer_name, group_path)

    if any(k in name_l for k in ("eye", "瞳", "まぶた", "まつげ")) or re.search(r"(^|[_\s\-・])(目|め)([_\s\-・]|$)", layer_name):
        return "eye", _infer_state("eye", layer_name, group_path)

    if any(k in name_l for k in ("hair_front", "bangs", "前髪", "まえがみ")):
        return "hair_front", "default"
    if any(k in name_l for k in ("hair_back", "後髪", "うしろがみ")):
        return "hair_back", "default"
    if any(k in name_l for k in ("hair", "髪", "かみ", "サイド髪", "横髪", "ツインテ", "ポニテ", "もみあげ", "おさげ")):
        return "hair", "default"
    if any(k in name_l for k in ("ribbon", "cape", "skirt", "swing", "リボン", "マント", "スカート", "揺れ", "アホ毛", "ネクタイ", "フリル")):
        return "swing", "default"
    if any(k in name_l for k in ("face", "head", "顔", "かお", "頭", "あたま", "輪郭", "素体_顔", "耳")):
        return "head", "default"
    if any(k in name_l for k in ("body", "torso", "chest", "neck", "体", "からだ", "胴", "服", "制服", "首", "肩", "腕", "足", "脚", "手")):
        return "body", "default"

    return "other", "default"


def is_non_normal_blend(blend_mode) -> bool:
    if blend_mode is None:
        return False
    s = str(blend_mode).strip().upper()
    if not s or s == "NONE":
        return False
    return ("NORMAL" not in s) and ("PASS_THROUGH" not in s)


def collect_warnings(psd: PSDImage) -> list[str]:
    warnings: list[str] = []
    for layer in psd.descendants():
        if layer.is_group():
            if getattr(layer, "opacity", 255) < 255:
                warnings.append(f"[WARN] グループ不透明度 < 100%: '{layer.name}' (opacity={layer.opacity}/255)")
            bm = getattr(layer, "blend_mode", None)
            if is_non_normal_blend(bm):
                warnings.append(f"[WARN] グループ合成モード非対応: '{layer.name}' ({bm})")
        else:
            bm = getattr(layer, "blend_mode", None)
            if is_non_normal_blend(bm):
                warnings.append(f"[WARN] レイヤー合成モード非対応: '{layer.name}' ({bm})")
            if getattr(layer, "clipping", False):
                warnings.append(f"[WARN] クリッピングマスクあり: '{layer.name}'")
            if getattr(layer, "has_mask", lambda: False)():
                warnings.append(f"[WARN] レイヤーマスクあり: '{layer.name}'")
            if getattr(layer, "has_effects", lambda: False)():
                warnings.append(f"[WARN] レイヤー効果あり: '{layer.name}'")
    return warnings


def extract_layer_rgba(layer, is_vis: bool) -> Image.Image | None:
    """
    表示レイヤーは composite()、非表示レイヤーは topil() を優先して取得する。
    alpha_max == 0 の場合は force=True 合成も試みる。
    """
    img = None
    if is_vis:
        img = layer.composite()
    else:
        # 非表示レイヤーでは layer.composite() が透明を返すため topil() を優先
        if hasattr(layer, "topil"):
            try:
                img = layer.topil()
            except Exception:
                img = None
        if img is None:
            try:
                img = layer.composite(force=True)
            except TypeError:
                img = layer.composite()
            except Exception:
                img = None

    if img is None or img.width == 0 or img.height == 0:
        return None

    rgba = img.convert("RGBA")
    alpha_max = int(np.asarray(rgba)[:, :, 3].max())
    if alpha_max == 0 and not is_vis:
        try:
            forced = layer.composite(force=True)
            if forced is not None and forced.width > 0 and forced.height > 0:
                forced_rgba = forced.convert("RGBA")
                if int(np.asarray(forced_rgba)[:, :, 3].max()) > 0:
                    return forced_rgba
        except Exception:
            pass
    return rgba


def composite_over_bg(rgba_img: Image.Image, bg_rgb=(255, 255, 255)) -> Image.Image:
    bg = Image.new("RGBA", rgba_img.size, (bg_rgb[0], bg_rgb[1], bg_rgb[2], 255))
    return Image.alpha_composite(bg, rgba_img.convert("RGBA")).convert("RGB")


def verify_composite(psd: PSDImage, extracted_items: list[dict], out_dir: Path) -> dict:
    """PSD全体合成と抽出レイヤー合成を白背景・黒背景の両方で比較し、小さい方を採用する。"""
    canvas_w, canvas_h = psd.width, psd.height
    psd_comp = psd.composite()
    if psd_comp is None:
        return {"checked": False, "reason": "psd.composite() returned None"}
    psd_rgba = psd_comp.convert("RGBA")

    simple = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    for item in extracted_items:
        if not item["visible"]:
            continue
        img = Image.open(out_dir / item["file"]).convert("RGBA")
        left, top, _, _ = item["bbox"]
        simple.alpha_composite(img, dest=(left, top))

    candidates = []
    for label, rgb in (("white", (255, 255, 255)), ("black", (0, 0, 0))):
        psd_bg = composite_over_bg(psd_rgba, rgb)
        ext_bg = composite_over_bg(simple, rgb)
        arr_a = np.asarray(psd_bg, dtype=np.float32)
        arr_b = np.asarray(ext_bg, dtype=np.float32)
        diff = np.abs(arr_a - arr_b)
        candidates.append({
            "bg": label,
            "mean_abs_diff": float(diff.mean()),
            "max_diff": float(diff.max()),
            "psd_img": psd_bg,
            "ext_img": ext_bg,
        })

    best = min(candidates, key=lambda c: c["mean_abs_diff"])
    best["psd_img"].save(out_dir / f"_verify_psd_composite_{best['bg']}.png")
    best["ext_img"].save(out_dir / f"_verify_extracted_composite_{best['bg']}.png")

    result = {
        "checked": True,
        "bg": best["bg"],
        "mean_abs_diff": round(best["mean_abs_diff"], 3),
        "max_diff": round(best["max_diff"], 3),
        "ok": best["mean_abs_diff"] < 5.0,
    }
    if not result["ok"]:
        print(
            f"[WARN] PSD合成と抽出レイヤー合成の差が大きいです (bg={result['bg']}) "
            f"(mean_abs_diff={result['mean_abs_diff']}, max_diff={result['max_diff']})",
            file=sys.stderr,
        )
    return result


def make_stable_id(z_index: int, group_path: list[str], layer_name: str, used_ids: set[str]) -> str:
    raw = "/".join(group_path + [layer_name]) + f"#{z_index}"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    base_id = f"L{z_index:03d}_{digest}"
    uid = base_id
    suffix = 1
    while uid in used_ids:
        uid = f"{base_id}_{suffix}"
        suffix += 1
    used_ids.add(uid)
    return uid


def main() -> None:
    parser = argparse.ArgumentParser(description="PSDから透過PNG群とlayout.jsonを書き出す (v6)")
    parser.add_argument("--input", "-i", type=Path, required=True, help="入力PSDファイルパス")
    parser.add_argument("--output", "-o", type=Path, required=True, help="出力ディレクトリ")
    parser.add_argument("--include-hidden", action="store_true", help="非表示レイヤーも書き出す")
    parser.add_argument("--skip-verify", action="store_true", help="合成比較をスキップする")
    args = parser.parse_args()

    out_dir: Path = args.output
    out_dir.mkdir(parents=True, exist_ok=True)

    psd = PSDImage.open(args.input)
    canvas_w, canvas_h = psd.width, psd.height

    warnings = collect_warnings(psd)
    for w in warnings:
        print(w, file=sys.stderr)

    leaf_layers = [layer for layer in psd.descendants() if not layer.is_group()]

    layers_meta: list[dict] = []
    used_ids: set[str] = set()

    for z_index, layer in enumerate(leaf_layers):
        is_vis = bool(layer.is_visible())
        if not is_vis and not args.include_hidden:
            continue

        rgba = extract_layer_rgba(layer, is_vis)
        if rgba is None:
            continue

        alpha_max = int(np.asarray(rgba)[:, :, 3].max())
        group_path = get_group_path(layer)
        role, state = infer_role_and_state(layer.name, group_path)

        if alpha_max == 0 and role in ("eye", "mouth", "brow"):
            msg = f"[WARN] 差分レイヤーが完全透明です (alpha_max=0): '{layer.name}' (role={role}, visible={is_vis})"
            warnings.append(msg)
            print(msg, file=sys.stderr)

        stable_id = make_stable_id(z_index, group_path, layer.name, used_ids)
        safe_name = sanitize_name(layer.name, f"layer_{z_index:03d}")
        filename = f"{stable_id}_{safe_name}.png"
        rgba.save(out_dir / filename)

        left, top, right, bottom = layer.bbox
        layers_meta.append({
            "id": stable_id,
            "name": layer.name,
            "safe_name": safe_name,
            "role": role,
            "state": state,
            "visible": is_vis,
            "alpha_max": alpha_max,
            "group_path": group_path,
            "file": filename,
            "z_index": z_index,
            "bbox": [int(left), int(top), int(right), int(bottom)],
            "width": int(right - left),
            "height": int(bottom - top),
            "opacity": float(getattr(layer, "opacity", 255) / 255.0),
        })

    verify_info = {"checked": False}
    if not args.skip_verify:
        verify_info = verify_composite(psd, layers_meta, out_dir)

    manifest = {
        "source_psd": str(args.input),
        "canvas": {"width": canvas_w, "height": canvas_h},
        "layer_order": "back_to_front",
        "warnings": warnings,
        "verify": verify_info,
        "layers": layers_meta,
    }
    manifest_path = out_dir / "layout.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Exported {len(layers_meta)} layers -> {manifest_path}")


if __name__ == "__main__":
    main()
