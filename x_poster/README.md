# x_poster — X (Twitter) 企画から自動投稿までの CLI

Claude API でツイート/スレッド本文を企画し、人間がドラフトをレビューしたうえで X に即時投稿または予約投稿するスタンドアロン CLI ツールです。Auto-GPT 本体には依存しません。

## 主な機能

- **テキスト/メディア/スレッド/予約**投稿 (X API v2 + media v1.1)
- **OAuth 1.0a User Context** で認証
- **Claude API でドラフトを生成** (テーマ/URL要約/長文→スレッド/ペルソナから定期生成)
- 生成は **draft 状態** で SQLite に保存。`approve` するまで投稿されない
- **cron + `run-due`** で予約投稿を実行

## セットアップ

```bash
cd x_poster
pip install -r requirements.txt
cp .env.example .env
# .env を編集して X / Anthropic の鍵を入れる
```

X API の鍵は <https://developer.x.com/> でアプリを作り、OAuth 1.0a User Context のキーセット (API Key/Secret + Access Token/Secret) を発行してください。Claude API は <https://console.anthropic.com/>。

## 使い方 (典型ワークフロー)

```bash
# 1) ドラフトを生成
python -m x_poster generate theme "Claude 4.7 のリリース要点"
python -m x_poster generate url https://example.com/article
python -m x_poster generate longform notes.md          # スレッド
python -m x_poster generate persona tech_writer        # ペルソナから

# 2) ドラフトをレビュー
python -m x_poster drafts                              # 一覧
python -m x_poster show 12                             # 詳細
python -m x_poster edit 12 --text "差し替えた本文"     # 修正
python -m x_poster reject 12                           # 却下

# 3) 承認 → 投稿/予約
python -m x_poster approve 12                          # 承認して即投稿
python -m x_poster approve 12 --at "2026-04-26T08:00+09:00"   # 承認して予約

# 4) 直接投稿 (生成・ドラフトをスキップ)
python -m x_poster post "test from CLI" --media ./img.png
python -m x_poster thread thread.txt

# 5) 予約一覧と取消
python -m x_poster list
python -m x_poster cancel 17
```

## cron 設定例

毎分 `run-due` を起動して、期限到来済みの予約を投稿します。

```cron
* * * * * cd /path/to/Auto-GPT && /usr/bin/python -m x_poster run-due >> /var/log/x_poster.log 2>&1
0 9 * * * cd /path/to/Auto-GPT && /usr/bin/python -m x_poster generate persona tech_writer >> /var/log/x_poster_gen.log 2>&1
```

実 API を叩く前に挙動を確かめるなら `python -m x_poster run-due --dry-run` を使ってください。

## スレッドファイルの書式

```
1ツイート目の本文。
複数行に分けても OK。

2ツイート目の本文。
[media: ./img1.png, ./img2.png]

3ツイート目の本文。
```

- **空行でツイート区切り**
- 任意行の `[media: path1, path2]` で 1 ツイートあたり最大 4 つまでのメディア添付

## ペルソナ設定

`x_poster/personas/<name>.yaml` に書きます。`generate persona <name>` で読み込まれ、過去 7 日間に投稿済みのトピックは自動で「重複させない」ヒントとして Claude に渡されます。

サンプルは `x_poster/personas/example.yaml` を参照してください。

## ファイル構成

```
x_poster/
├── cli.py             # click サブコマンド
├── client.py          # X API クライアント
├── config.py          # .env 読み込み / Credentials
├── queue.py           # SQLite キュー
├── generator.py       # Claude API (prompt caching あり)
├── sources/           # theme / url / longform / persona
├── thread_parser.py   # スレッドファイルのパース
├── personas/          # ペルソナ YAML
└── tests/             # pytest
```

## テスト

```bash
cd x_poster
pip install -r requirements.txt pytest
PYTHONPATH=.. pytest tests/
```

## 制約

- 動画やサイズ 5MB 超の画像 (chunked upload) は未対応 — エラーで明示的に弾きます。
- 投稿の文字数は Unicode コードポイント単位で 280 字までを判定します。X 公式の重み付けカウント (URL 短縮など) とはずれる場合があります。
