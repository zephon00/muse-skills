#!/usr/bin/env bash
set -euo pipefail
DIR="$HOME/workspace/custom-skills/task_management_home"
mkdir -p "$DIR"
for f in SKILL.md skill.yaml; do
  if [ -f "$DIR/$f" ]; then cp "$DIR/$f" "$DIR/$f.bak"; echo "backed up $f -> $f.bak"; fi
done
cat > "$DIR/SKILL.md" <<'SKILL_EOF'
# タスク管理ホーム

Museに、会話と画面の両方から使える個人用タスク管理スペースを作らせ、運用するための手順。

## 作るもの

- 高さ細めのリストでタスクを表示するスペース「タスク管理」
- 上部タブは「タスク／買い物メモ」
- タスクは会話からも画面上部からも追加できる
- 行タップで完了、もう一度タップで未完了に戻る
- 鉛筆とゴミ箱のボタンで編集・削除でき、削除は取り消し可能
- 期限は任意。付けると近い順に並び、期限切れと今日の分が色で分かる
- 時刻指定は省略可能。時刻を指定したタスクだけ10分前に通知する
- 完了したタスクは7日後に自動削除する
- 買い物メモは日時指定とリマインドなし。タップで購入済み、編集・削除取り消し可能、購入済みから7日後に自動削除する
- 関連するものは枠と見出しでまとめ、入力欄・選択ボタン・保存ボタンの境界を残す。境界を消して操作範囲が分からなくなるデザインにしない

## スペースのアクション

会話から操作できるよう、次のアクションを公開する。名前は小文字でそろえる。

- `listtasks`：タスク一覧を返す。未完了が先（期限の近い順、同日なら時刻の早い順、期限なしは追加順）、完了済みが後
- `addtask`：タスクを1件追加する。`title` 必須、`dueDate`（YYYY-MM-DD）任意、`dueTime`（HH:MM）任意で指定時は `dueDate` 必須、`dueTimezone` はIANA名で省略時はユーザーのタイムゾーン
- `updatetask`：名前と期限・時刻を書き換える。期限を外す場合は `dueDate` に null、時刻だけ外す場合は `dueTime` に null
- `settaskcompleted`：完了（true）または未完了（false）にする
- `deletetask`：タスクを1件削除する。設定済みリマインドは送られなくなる
- `markreminder`：10分前リマインドの設定結果を書き戻す。`status` は set または failed、`note` にリマインド時刻
- `retryreminder`：時刻指定タスクのリマインド設定をもう一度依頼する
- `listshoppingitems`、`addshoppingitem`、`updateshoppingitem`、`setshoppingitemcompleted`、`deleteshoppingitem`：買い物メモ用。日時やリマインドはない
- `cleanuptasks`：完了から7日過ぎたタスクと購入から7日過ぎた買い物メモを削除する。1日1回の自動実行用

## リマインドの運用

- 時刻指定タスクを追加・変更したら、10分前に1回だけ声をかける定期タスクを設定する
- 声かけの直前に `listtasks` で該当タスクを確認し、未完了で期限日時が同じ場合だけ知らせる。完了済み・削除済み・日時変更済みなら何も送らない
- 設定できたら `markreminder` で status=set とリマインド時刻を書き戻す。失敗したら status=failed と理由を書き戻し、ユーザーへ伝える
- 時刻なしのタスクにはリマインドを作らない

## 毎朝の報告（任意）

ユーザーが希望した場合だけ、毎朝決まった時刻に、その日期限の未完了タスクだけを報告する。期限切れ、明日以降、期限なし、完了済みは含めない。

天気を添える場合は、見る場所をユーザーに確認してから設定する。雨が降る見込みなら降り始めの時刻を、朝から1日雨なら弱まる時刻または止む時刻を、予報の根拠がある範囲で「○時ごろ」と伝える。根拠のない時刻は作らない。天気を確認できなくてもタスク報告は必ず行う。

## 会話での扱い

- 「○○をタスクに入れて」「来週木曜の16時 ○○」のような短い指示を受けたら、日付と時刻を解釈して `addtask` で追加し、結果を短く報告する
- 「来週木曜」のように日付が曖昧で、候補が2つあり得る場合は、追加前にどちらか確認する
- 期限の食い違いを見つけたら、勝手に直さず、記録同士の差を示してユーザーに確認する
- 削除など取り消せない操作は、対象を確認してから行う

## 安全の線引き

- タスク内容は個人情報として扱い、外部サービスへ送らない
- 家族共有や公開リンク共有は、このスペースではできないものとして説明する。共有したい場合は別の共有リストを案内し、自動同期しないことを伝える
- 外部への送信・投稿は行わない
SKILL_EOF
cat > "$DIR/skill.yaml" <<'YAML_EOF'
name: "task_management_home"
title: "タスク管理ホーム"
description: "Build and operate a personal task-management space with a compact list, optional due dates and times, 10-minute reminders, a shopping memo tab, and an optional morning report."
category: "Productivity"
include_in_prompt: true
YAML_EOF
echo "installed: $DIR"
ls -l "$DIR"
