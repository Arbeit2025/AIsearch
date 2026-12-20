import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app as m


def test_is_ai_related():
    assert m.is_ai_related("New LLM benchmark released")
    assert m.is_ai_related("生成AIの活用事例")
    assert m.is_ai_related("機械学習モデルの改善")
    assert not m.is_ai_related("おいしいパンケーキの作り方")
    assert not m.is_ai_related("")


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


def test_competition_links_are_links():
    links = m.competition_links("LLM")
    assert len(links) == 4
    assert all(l["url"].startswith("https://") for l in links)
    assert any("kaggle" in l["url"] for l in links)


def test_healthz_and_index():
    c = m.app.test_client()
    assert c.get("/healthz").status_code == 200
    r = c.get("/")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "AIsearch" in body
    # CSS/JS must not be HTML-escaped (regression for |safe)
    assert "&#39;" not in body.split("<script>")[1].split("</script>")[0]


def test_search_graceful_on_source_failure(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("network down")
    monkeypatch.setattr(m, "fetch_hn", boom)
    monkeypatch.setattr(m, "fetch_github", boom)
    monkeypatch.setattr(m, "fetch_rss", boom)
    monkeypatch.setattr(m, "fetch_arxiv", boom)
    c = m.app.test_client()
    r = c.get("/api/search?q=LLM&category=all")
    assert r.status_code == 200
    d = r.get_json()
    assert d["results"] == []
    assert any(s["status"] == "error" for s in d["sources"])
    assert d["external_links"]  # competition links still generated


def test_search_with_mocked_sources(monkeypatch):
    monkeypatch.setattr(m, "fetch_hn", lambda q, comp=False: [
        {"title": "LLM news", "url": "https://example.com/1", "source": "Hacker News",
         "kind": "ニュース", "summary": "", "date": "2026-12-20"}])
    monkeypatch.setattr(m, "fetch_github", lambda q: [])
    monkeypatch.setattr(m, "fetch_rss", lambda q: [])
    monkeypatch.setattr(m, "fetch_arxiv", lambda q: [])
    c = m.app.test_client()
    d = c.get("/api/search?q=LLM&category=all").get_json()
    assert len(d["results"]) == 1
    assert d["results"][0]["title"] == "LLM news"
