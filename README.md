# AIsearch

AI関連のコンテンツ・ニュース・コンペだけを、**日本語の結果のみ**で検索できるツールです。英語の情報や、それ以外の話題は扱いません。

## 何ができるか

- キーワードでAI関連の日本語情報だけを横断検索（カテゴリ：すべて／ニュース／コンテンツ／コンペ・ハッカソン）
- 情報源ごとに取得件数／取得失敗を正直に表示（失敗した情報源を落とさず「取得できなかった」と表示し、全体は表示を続けます）
- コンペ・ハッカソンは、Google Newsでの検索に加えて、国内プラットフォームへの外部検索リンクを表示します（リンクの生成であり、各サイトのスクレイピング結果ではありません）

## 情報源（すべてAPIキー不要・日本語のみ）

- Google News RSS（日本語版）：ニュース／コンペ検索
- Qiita API v2（認証不要）：技術記事
- Zenn 検索API（**非公式**）：技術記事。非公式APIのため仕様変更で取得できなくなることがあり、その場合は取得失敗として表示します

以前使っていた英語の情報源（Hacker News / arXiv / GitHub Search / OpenAI News・Google AI Blog・Hugging Face Blog のRSS）は、日本語のみの方針に合わせて外しました。コンペの外部リンクも国内プラットフォーム（SIGNATE / ProbSpace / Nishika / connpass）のみにし、Kaggle / Devpost は外しています。

## 日本語・AI関連の絞り込み

- 日本語判定（`is_japanese_text`）：タイトル＋要約にひらがな・カタカナ・漢字を含む結果だけを通します
- AI関連判定（`is_ai_related`）：AI／人工知能／生成AI／LLM／機械学習などのキーワードで判定します
- この2つを両方満たす結果だけを返し、URL正規化による重複排除をしています

入力したキーワードはサーバー側に保存しません。

## 使い方

画面の入力欄にキーワード（例：生成AI、エージェント、機械学習）を入れて検索します。空欄で検索すると最新のAI関連の日本語情報を表示します。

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

- Python / Flask 単一ファイル（`app.py`）、取得には requests を使用
- デプロイ：Render（`render.yaml`、Freeプラン想定）
