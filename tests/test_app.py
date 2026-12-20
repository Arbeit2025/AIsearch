import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app as m


def test_is_ai_related():
    assert m.is_ai_related("New LLM benchmark released")
    assert m.is_ai_related("生成AIの活用事例")
    assert m.is_ai_related("機械学習モデルの改善")
    assert not m.is_ai_related("おいしいパンケーキの作り方")
    assert not m.is_ai_related("")


def test_is_japanese_text():
    assert m.is_japanese_text("生成AIの活用事例")          # 漢字
    assert m.is_japanese_text("これはテストです")          # ひらがな
    assert m.is_japanese_text("カタカナのタイトル")        # カタカナ
    assert m.is_japanese_text("LLMエージェント入門")       # 混在でも可
    assert not m.is_japanese_text("New LLM benchmark released")
    assert not m.is_japanese_text("GPT-5 released today")
    assert not m.is_japanese_text("")
    assert not m.is_japanese_text(None)


def test_normalize_and_matches():
    assert m.normalize_text("  Hello   World ") == "hello world"
    assert m.matches_query("Large Language Model news", "language model")
    assert not m.matches_query("cooking recipe", "LLM")
    assert m.matches_query("anything", "")


def test_dedupe():
    rows = [
        {"title": "A", "url": "https://example.com/a/"},
        {"title": "A copy", "url": "http://www.example.com/a"},
        {"title": "B", "url": "https://example.com/b"},
    ]
    out = m.dedupe_results(rows)
    assert len(out) == 2 and out[0]["title"] == "A"


def test_competition_links_are_japanese_platforms_only():
    links = m.competition_links("生成AI")
    assert len(links) == 4
    assert all(l["url"].startswith("https://") for l in links)
    urls = " ".join(l["url"] for l in links)
    assert "signate.jp" in urls
    assert "prob.space" in urls
    assert "nishika.com" in urls
    assert "connpass.com" in urls
    # 英語プラットフォームは含めない
    assert "kaggle" not in urls
    assert "devpost" not in urls


def test_no_english_sources_left():
    # 英語情報源のフェッチャやフィード定義が残っていないこと
    for name in ("fetch_hn", "fetch_github", "fetch_arxiv", "fetch_rss"):
        assert not hasattr(m, name), name
    assert not hasattr(m, "RSS_FEEDS")


def test_healthz_and_index():
    c = m.app.test_client()
    assert c.get("/healthz").status_code == 200
    r = c.get("/")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "AIsearch" in body
    assert "Qiita" in body and "Google News" in body
    assert "Hacker News" not in body and "arXiv" not in body
    # CSS/JS must not be HTML-escaped (regression for |safe)
    assert "&#39;" not in body.split("<script>")[1].split("</script>")[0]


def test_search_graceful_on_source_failure(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("network down")
    monkeypatch.setattr(m, "fetch_google_news", boom)
    monkeypatch.setattr(m, "fetch_qiita", boom)
    monkeypatch.setattr(m, "fetch_zenn", boom)
    c = m.app.test_client()
    r = c.get("/api/search?q=生成AI&category=all")
    assert r.status_code == 200
    d = r.get_json()
    assert d["results"] == []
    assert any(s["status"] == "error" for s in d["sources"])
    assert d["external_links"]  # competition links still generated


def test_search_with_mocked_sources(monkeypatch):
    monkeypatch.setattr(m, "fetch_google_news", lambda q, comp=False: [
        {"title": "生成AIニュース速報", "url": "https://example.com/1", "source": "Google News",
         "kind": "ニュース", "summary": "生成AIの新サービスが発表された", "date": "2026-12-20"}])
    monkeypatch.setattr(m, "fetch_qiita", lambda q: [
        {"title": "生成AIで作るチャットボット入門", "url": "https://example.com/2", "source": "Qiita",
         "kind": "コンテンツ（記事）", "summary": "LLMを使った実装メモ", "date": "2026-12-19"}])
    monkeypatch.setattr(m, "fetch_zenn", lambda q: [])
    c = m.app.test_client()
    d = c.get("/api/search?q=生成AI&category=all").get_json()
    titles = [r["title"] for r in d["results"]]
    assert "生成AIニュース速報" in titles
    assert "生成AIで作るチャットボット入門" in titles
    sources = [s["name"] for s in d["sources"]]
    assert any("Google News" in s for s in sources)
    assert "Qiita" in sources


def test_search_filters_out_english_results(monkeypatch):
    # 日本語情報源から英語タイトルが混ざって返っても、日本語フィルタで落とす
    monkeypatch.setattr(m, "fetch_google_news", lambda q, comp=False: [
        {"title": "New generative AI model released", "url": "https://example.com/en", "source": "Google News",
         "kind": "ニュース", "summary": "A new LLM was announced", "date": "2026-12-20"},
        {"title": "生成AIモデルが公開された", "url": "https://example.com/ja", "source": "Google News",
         "kind": "ニュース", "summary": "新しい大規模言語モデル", "date": "2026-12-20"}])
    monkeypatch.setattr(m, "fetch_qiita", lambda q: [])
    monkeypatch.setattr(m, "fetch_zenn", lambda q: [])
    c = m.app.test_client()
    d = c.get("/api/search?q=生成AI&category=all").get_json()
    assert [r["title"] for r in d["results"]] == ["生成AIモデルが公開された"]
    assert all(m.is_japanese_text(r["title"]) for r in d["results"])


def test_search_filters_out_non_ai_japanese(monkeypatch):
    monkeypatch.setattr(m, "fetch_google_news", lambda q, comp=False: [
        {"title": "おいしいパンケーキの作り方", "url": "https://example.com/food", "source": "Google News",
         "kind": "ニュース", "summary": "ふわふわレシピ", "date": "2026-12-20"}])
    monkeypatch.setattr(m, "fetch_qiita", lambda q: [])
    monkeypatch.setattr(m, "fetch_zenn", lambda q: [])
    c = m.app.test_client()
    d = c.get("/api/search?q=パンケーキ&category=news").get_json()
    assert d["results"] == []
