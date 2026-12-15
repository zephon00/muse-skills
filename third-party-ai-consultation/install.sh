#!/usr/bin/env bash
set -euo pipefail
DIR="$HOME/workspace/custom-skills/third_party_ai_consultation"
mkdir -p "$DIR"
for f in SKILL.md skill.yaml; do
  if [ -f "$DIR/$f" ]; then cp "$DIR/$f" "$DIR/$f.bak"; echo "backed up $f -> $f.bak"; fi
done
cat > "$DIR/SKILL.md" <<'SKILL_EOF'
# 第三者AI相談

ChatGPTやGeminiなど、外部のAIに第三者の意見を聞く時の手順。クラウド側ブラウザにログイン済みの相手を使う。

## 許可の取り方

- 質問の送信は発信の操作。送る前に、送る内容を見せてユーザーの許可を取る。
- ユーザーが「この内容で送って」と文面を指定した場合や、「今回は通信を事前に許可し、質問内容は任せる」と範囲を区切って任せた場合は、その範囲では改めて聞き直さない。許可を次の送信へ広げない。
- 送る内容に、ユーザーの個人情報や未公開の資料が含まれる場合は、その範囲も含めて確認する。

## 質問の作り方

- 経緯と現在のアイデアを、相手が前提なしで読める資料にまとめる。決定済み、撤回済み、未承認候補を区別して書く。
- 聞きたいことを具体的にする。弱点、改善案、優先順位など、答えが判断に使える形にする。
- 自分の意見がある場合は、意見として明示して添える。相手に迎合させないため、反論も求める。

## 往復の進め方

- 同じ質問を複数の相手に送る場合は、文面を揃える。
- 回答が揃ったら、回答同士を伝え合って反論を聞く。共通結論と、意見が分かれた点を分ける。
- 利用上限などで相手が止まっている場合は、その相手を外して進め、止まっていることを報告する。
- 二重送信にならないよう、送信前に同じチャットへ送っていないか確認する。デバイス側ブラウザが選ばれた場合は止めて、クラウド側でやり直す。

## 報告の仕方

- 回答は要約して報告する。全文の転載はしない。
- 外部の指摘は提案として扱い、採用済みと区別する。採用判断はユーザーに残す。
- 自分の案に固執しない。ユーザーが前提を修正したら、防御せず取り込んで、訂正を相手にも伝える。
- 回答待ちの間は、その旨を短く伝えて待つ。催促の送信は許可なしにしない。

## 規約と安全の線引き

- 相手のサービスの規約に反する使い方をしない。自動化や大量送信はしない。
- ログイン情報やパスコードを預からない。必要な入力はユーザー本人が直接行う。
- 外部AIの回答を、事実の出典として扱わない。事実確認は別に取る。
SKILL_EOF
cat > "$DIR/skill.yaml" <<'YAML_EOF'
name: "third_party_ai_consultation"
title: "第三者AI相談"
description: "Ask external AIs such as ChatGPT or Gemini for a third-party opinion: get permission before sending, prepare a self-contained brief, cross-share answers for rebuttal, and report adopted vs unadopted suggestions separately."
category: "Productivity"
include_in_prompt: true
YAML_EOF
echo "installed: $DIR"
ls -l "$DIR"
