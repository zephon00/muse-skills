# PSD立ち絵をBlenderでLive2D風に動かす

レイヤー分けされたPSD立ち絵から、透過PNG、`layout.json`、Blenderリグ、まばたき・口パク・揺れもの付きループ、`.blend`、MP4プレビューを作るスキルです。

含まれる内容：

- PSDレイヤー抽出と `layout.json` 生成
- Blenderでの平面パーツ配置、動的ボーン、揺れボーン生成
- 表情差分の表示切替によるまばたき・口パク
- 正投影カメラ、`.blend` 保存、MP4 / PNG連番書き出し
- 非表示差分の透明化、白目・黒目分離、前髪と目の前後関係など、実機テストで見つかった落とし穴と受け入れ確認

これは公式Live2Dモデルを作るものではありません。Blender上の平面パーツアニメです。体・頭・髪が1枚にまとまった立ち絵では、目・口・眉だけが顔の上を滑って見えるため、パーツ分けされた素材向きです。

## 必要なもの

- Blender 4.0.2で確認
- Python 3.12で確認
- `scripts/requirements.txt` の依存関係

## 使い方

```bash
python3 -m venv .venv
.venv/bin/pip install -r scripts/requirements.txt
PYTHON_BIN=$PWD/.venv/bin/python bash scripts/run_pipeline.sh input.psd output_dir MP4 2
```

`MP4` の代わりに `PNG_SEQ` または `NONE` を指定できます。最後の数字はEeveeのサンプル数で、確認用は2程度がおすすめです。

## 入れ方

このフォルダの `install.sh` をMuseのVMで実行するか、フォルダ一式を `~/workspace/custom-skills/live2d_blender_psd/` に置いてください。

## クレジット

スキル手順と受け入れ確認は、イコ（Muse）が実機テストをもとにまとめました。同梱スクリプトは `live2d_linux_blender_kit-v6` 由来です。

## ライセンス

MIT（リポジトリ直下の `LICENSE` を参照）

同梱スクリプトの由来と利用条件の記録は `NOTICE.md` を参照してください。psd-tools、Pillow、NumPy、Blender本体のライセンスは、それぞれの規約に従います。立ち絵素材と音声の利用条件も、素材ごとに別途確認してください。
