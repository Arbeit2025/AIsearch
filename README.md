# AIsearch

AI関連のコンテンツ・ニュース・コンペだけを検索できるツールです。それ以外の話題は扱いません。

## 何ができるか

- キーワードでAI関連情報だけを横断検索（カテゴリ：すべて／ニュース／コンテンツ／コンペ・ハッカソン）
- 情報源ごとに取得件数／取得失敗を正直に表示（失敗した情報源を落とさず「取得できなかった」と表示し、全体は表示を続けます）
- コンペ・ハッカソンは、Hacker Newsでの検索に加えて、主要プラットフォームへの外部検索リンクを表示します（リンクの生成であり、各サイトのスクレイピング結果ではありません）

## 情報源（すべてAPIキー不要）

- Hacker News（Algolia API）
- arXiv API（cs.AI / cs.CL / cs.LG カテゴリ。レート制限で 429 になることがあり、その場合は取得失敗として表示します）
- GitHub Search API（未認証のためレート制限時はエラー表示になります）
- AI系RSS：OpenAI News / Google AI Blog / Hugging Face Blog

AI関連の絞り込みは、AI／人工知能／生成AI／LLM／機械学習などのキーワード判定（`is_ai_related`）で行い、URL正規化による重複排除をしています。入力したキーワードはサーバー側に保存しません。

## 使い方

画面の入力欄にキーワード（例：LLM、生成AI、エージェント）を入れて検索します。空欄で検索すると最新のAI関連情報を表示します。

## API

- `GET /` 検索画面
- `GET /healthz` ヘルスチェック
- `GET /api/search?q=<キーワード>&category=<all|news|content|competition>` 検索結果をJSONで返します（`results` / `sources` / `external_links`）

## ローカル実行

```bash
pip install -r requirements.txt
python app.py
```

## テスト

```bash
python -m pytest
```

## 技術構成

- Python / Flask 単一ファイル（`app.py`）
- デプロイ：Render（`render.yaml`、Freeプラン想定）
