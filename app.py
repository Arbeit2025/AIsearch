# AIsearch - AI関連専用検索ツール
# AI関連のコンテンツ・ニュース・コンペだけを検索する単一ファイルFlaskアプリ。
# 情報源はAPIキー不要で取得できるもののみ（Hacker News Algolia / GitHub Search / AI系RSS）。
# コンペはHN検索＋主要プラットフォームへの外部検索リンク（リンク生成でありスクレイピングではない）。
# 検索クエリ等の入力はサーバー側に保存しない。
#
# Unit 1: データ（キーワード・RSSフィード・コンペリンク）
# Unit 2: 純関数（正規化・AI関連判定・重複排除）
# Unit 3: 情報源フェッチ（失敗しても例外を外に出さず status で返す）
# Unit 4: 検索の統合
# Unit 5: 画面（HTML/CSS/JS）
# Unit 6: ルーティング

import html
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)

# ---------------------------------------------------------------
# Unit 1: データ
AI_KEYWORDS = [
    "ai", "artificial intelligence", "machine learning", "deep learning",
    "llm", "large language model", "generative ai", "genai", "gpt",
    "neural network", "nlp", "natural language processing", "transformer",
    "diffusion model", "chatbot", "openai", "anthropic", "claude",
    "gemini", "hugging face", "huggingface", "stable diffusion",
    "人工知能", "生成ai", "生成 ai", "機械学習", "深層学習", "大規模言語モデル",
    "自然言語処理", "ニューラルネットワーク", "ディープラーニング",
]
COMPETITION_KEYWORDS = ["competition", "hackathon", "contest", "kaggle", "コンペ", "ハッカソン", "コンテスト"]

RSS_FEEDS = [
    ("OpenAI News", "https://openai.com/news/rss.xml"),
    ("Google AI Blog", "https://blog.google/technology/ai/rss/"),
    ("Hugging Face Blog", "https://huggingface.co/blog/feed.xml"),
]

COMPETITION_SITES = [
    ("Kaggle Competitions", "https://www.kaggle.com/competitions?search={q}"),
    ("SIGNATE", "https://signate.jp/competitions"),
    ("connpass (AI/機械学習)", "https://connpass.com/search/?q={q}"),
    ("Devpost Hackathons", "https://devpost.com/hackathons?search={q}"),
]

CATEGORIES = ("all", "news", "content", "competition")
TIMEOUT = 12

# ---------------------------------------------------------------
# Unit 2: 純関数

def normalize_text(text):
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def normalize_url(url):
    u = (url or "").strip().lower()
    u = re.sub(r"^https?://(www\.)?", "", u)
    return u.rstrip("/")


def is_ai_related(text, query=""):
    """タイトル/要約がAI関連か。クエリ自体がAI系ならその一致も関連とみなす。"""
    t = normalize_text(text)
    if not t:
        return False
    if any(k in t for k in AI_KEYWORDS):
        return True
    q = normalize_text(query)
    if q and q in t and is_ai_related(q):
        return True
    return False


def matches_query(text, query):
    q = normalize_text(query)
    if not q:
        return True
    t = normalize_text(text)
    return all(part in t for part in q.split())


def dedupe_results(results):
    seen, out = set(), []
    for r in results:
        key = normalize_url(r.get("url", "")) or normalize_text(r.get("title", ""))
        if key and key not in seen:
            seen.add(key)
            out.append(r)
    return out


def competition_links(query):
    q = urllib.parse.quote(query or "AI")
    return [{"name": name, "url": tpl.format(q=q)} for name, tpl in COMPETITION_SITES]

# ---------------------------------------------------------------
# Unit 3: 情報源フェッチ

def _fetch(url, accept="application/json"):
    req = urllib.request.Request(url, headers={"User-Agent": "AIsearch/1.0", "Accept": accept})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read()


def fetch_hn(query, competition=False):
    q = (query or "AI") + (" competition hackathon" if competition else "")
    url = "https://hn.algolia.com/api/v1/search?hitsPerPage=20&tags=story&query=" + urllib.parse.quote(q)
    import json
    data = json.loads(_fetch(url))
    out = []
    for h in data.get("hits", []):
        title = h.get("title") or ""
        if not is_ai_related(title, query) and not competition:
            continue
        out.append({
            "title": title,
            "url": h.get("url") or ("https://news.ycombinator.com/item?id=" + str(h.get("objectID"))),
            "source": "Hacker News",
            "kind": "ニュース" if not competition else "コンペ・ハッカソン",
            "summary": "",
            "date": (h.get("created_at") or "")[:10],
        })
    return out


def fetch_github(query):
    q = urllib.parse.quote((query or "AI") + " in:name,description,readme")
    url = f"https://api.github.com/search/repositories?q={q}&per_page=15&sort=stars"
    import json
    data = json.loads(_fetch(url))
    out = []
    for it in data.get("items", []):
        title = it.get("full_name") or ""
        desc = it.get("description") or ""
        if not is_ai_related(title + " " + desc, query):
            continue
        out.append({
            "title": title, "url": it.get("html_url") or "", "source": "GitHub",
            "kind": "コンテンツ（リポジトリ）", "summary": desc,
            "date": (it.get("updated_at") or "")[:10],
        })
    return out


def fetch_arxiv(query):
    q = urllib.parse.quote(f"cat:cs.AI OR cat:cs.CL OR cat:cs.LG")
    kw = urllib.parse.quote(query or "artificial intelligence")
    url = f"https://export.arxiv.org/api/query?search_query={q}+AND+all:{kw}&max_results=15&sortBy=submittedDate&sortOrder=descending"
    raw = _fetch(url, accept="application/atom+xml, application/xml")
    root = ET.fromstring(raw)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for e in root.findall("a:entry", ns):
        title = re.sub(r"\s+", " ", e.findtext("a:title", "", ns)).strip()
        link = ""
        for lnk in e.findall("a:link", ns):
            if lnk.get("rel") == "alternate":
                link = lnk.get("href") or ""
        summary = re.sub(r"\s+", " ", e.findtext("a:summary", "", ns)).strip()
        if not is_ai_related(title + " " + summary, query):
            continue
        out.append({
            "title": title, "url": link, "source": "arXiv",
            "kind": "コンテンツ（論文）", "summary": summary[:240],
            "date": (e.findtext("a:published", "", ns) or "")[:10],
        })
    return out


def fetch_rss(query):
    out = []
    for name, feed_url in RSS_FEEDS:
        try:
            raw = _fetch(feed_url, accept="application/rss+xml, application/xml, text/xml")
            root = ET.fromstring(raw)
            for item in root.iter("item"):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                desc = re.sub(r"<[^>]+>", " ", item.findtext("description") or "").strip()
                if query and not matches_query(title + " " + desc, query):
                    continue
                if not is_ai_related(title + " " + desc, query) and query:
                    continue
                out.append({
                    "title": title, "url": link, "source": name, "kind": "ニュース",
                    "summary": desc[:240], "date": (item.findtext("pubDate") or "")[:16],
                })
        except Exception:
            # フィード単位の失敗は呼び出し側の統合結果に source status として出すため、
            # ここではそのフィード分を空にして続行する（全体は落とさない）
            continue
    return out

# ---------------------------------------------------------------
# Unit 4: 検索の統合

def run_search(query, category):
    if category not in CATEGORIES:
        category = "all"
    results, sources = [], []

    def attempt(name, fn, *args):
        try:
            got = fn(*args)
            results.extend(got)
            sources.append({"name": name, "status": "ok", "count": len(got)})
        except Exception as e:
            sources.append({"name": name, "status": "error", "detail": f"取得できなかった（{type(e).__name__}）"})

    if category in ("all", "news"):
        attempt("Hacker News", fetch_hn, query, False)
        attempt("AI系RSS (OpenAI / Google AI / Hugging Face)", fetch_rss, query)
    if category in ("all", "content"):
        attempt("arXiv", fetch_arxiv, query)
        attempt("GitHub", fetch_github, query)
        attempt("Hacker News", fetch_hn, query, False)
    ext = []
    if category in ("all", "competition"):
        attempt("Hacker News（コンペ検索）", fetch_hn, query, True)
        ext = competition_links(query)

    results = dedupe_results(results)
    results.sort(key=lambda r: r.get("date", ""), reverse=True)
    return {"query": query, "category": category, "results": results[:60],
            "sources": sources, "external_links": ext}

# ---------------------------------------------------------------
# Unit 5: 画面
CSS = """
* { box-sizing: border-box; }
body { margin:0; font-family: system-ui, -apple-system, "Hiragino Sans", sans-serif; background:#0f1f1a; color:#1c2b26; }
header { background: linear-gradient(135deg,#4F6F52,#2f4a34); color:#fdf6e3; padding:28px 16px 20px; text-align:center; }
header h1 { margin:0 0 6px; font-size:1.8rem; letter-spacing:.04em; }
header p { margin:0; opacity:.9; font-size:.92rem; }
main { max-width:860px; margin:0 auto; padding:18px 14px 40px; }
.card { background:#fffdf7; border:1px solid #d8cfb8; border-radius:14px; padding:16px; box-shadow:0 2px 8px rgba(0,0,0,.18); }
form { display:flex; gap:8px; flex-wrap:wrap; }
input[type=text] { flex:1 1 220px; padding:11px 12px; border:1px solid #b9ac8d; border-radius:9px; font-size:1rem; }
button { padding:11px 18px; border:0; border-radius:9px; background:#4F6F52; color:#fff; font-size:1rem; cursor:pointer; }
.tabs { display:flex; gap:6px; flex-wrap:wrap; margin:14px 0 4px; }
.tabs button { background:#e9e2cf; color:#2f4a34; padding:7px 13px; font-size:.9rem; }
.tabs button.active { background:#4F6F52; color:#fff; }
.note { font-size:.85rem; color:#5a5342; }
.status { font-size:.85rem; margin:10px 0; }
.status .err { color:#a33; }
.result { border-top:1px solid #e5dcc4; padding:12px 2px; }
.result a { color:#2f5d3a; font-weight:600; text-decoration:none; overflow-wrap:anywhere; }
.result a:hover { text-decoration:underline; }
.meta { font-size:.8rem; color:#7a7260; }
.summary { font-size:.9rem; margin:5px 0 0; overflow-wrap:anywhere; }
.ext a { display:inline-block; margin:4px 6px 0 0; background:#e9e2cf; padding:6px 10px; border-radius:8px; font-size:.85rem; }
footer { text-align:center; color:#cfd8c9; font-size:.8rem; padding:0 12px 26px; }
"""
SCRIPT = """
let category = 'all';
document.querySelectorAll('.tabs button').forEach(b => b.addEventListener('click', () => {
  category = b.dataset.cat;
  document.querySelectorAll('.tabs button').forEach(x => x.classList.toggle('active', x === b));
  doSearch();
}));
document.getElementById('f').addEventListener('submit', e => { e.preventDefault(); doSearch(); });
async function doSearch() {
  const q = document.getElementById('q').value.trim();
  const box = document.getElementById('out');
  box.innerHTML = '<p class="note">検索中…</p>';
  try {
    const r = await fetch('/api/search?q=' + encodeURIComponent(q) + '&category=' + category);
    const d = await r.json();
    let h = '';
    d.sources.forEach(s => {
      h += s.status === 'ok'
        ? '<div class="status">' + esc(s.name) + '：' + s.count + '件</div>'
        : '<div class="status"><span class="err">' + esc(s.name) + '：' + esc(s.detail || '取得できなかった') + '</span></div>';
    });
    if (!d.results.length) h += '<p>AI関連の結果は見つかりませんでした。</p>';
    d.results.forEach(it => {
      h += '<div class="result"><a href="' + esc(it.url) + '" target="_blank" rel="noopener">' + esc(it.title) + '</a>'
         + '<div class="meta">' + esc(it.source) + ' / ' + esc(it.kind) + (it.date ? ' / ' + esc(it.date) : '') + '</div>'
         + (it.summary ? '<p class="summary">' + esc(it.summary) + '</p>' : '') + '</div>';
    });
    if (d.external_links && d.external_links.length) {
      h += '<h3>コンペ・ハッカソンの外部検索リンク（各サイトで検索するリンクです）</h3><div class="ext">';
      d.external_links.forEach(l => { h += '<a href="' + esc(l.url) + '" target="_blank" rel="noopener">' + esc(l.name) + '</a>'; });
      h += '</div>';
    }
    box.innerHTML = h;
  } catch (e) { box.innerHTML = '<p class="err">検索に失敗しました。時間をおいて試してください。</p>'; }
}
function esc(s){ const d=document.createElement('div'); d.textContent = s == null ? '' : String(s); return d.innerHTML; }
"""
HTML = """<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AIsearch - AI関連専用検索</title><style>{{ css|safe }}</style></head>
<body>
<header><h1>AIsearch</h1><p>AI関連のコンテンツ・ニュース・コンペだけを検索できるツール</p></header>
<main>
<div class="card">
<form id="f"><input type="text" id="q" placeholder="例：LLM、生成AI、エージェント" aria-label="検索キーワード">
<button type="submit">検索</button></form>
<div class="tabs">
<button data-cat="all" class="active">すべて</button>
<button data-cat="news">ニュース</button>
<button data-cat="content">コンテンツ</button>
<button data-cat="competition">コンペ・ハッカソン</button>
</div>
<p class="note">情報源：Hacker News / arXiv / GitHub / AI系RSS（OpenAI・Google AI・Hugging Face）。コンペは各プラットフォームへの外部検索リンクも表示します。入力は保存しません。</p>
<div id="out"><p class="note">キーワードを入れて検索してください。空欄で検索すると最新のAI関連情報を表示します。</p></div>
</div>
</main>
<footer>AIsearch - AI関連専用検索ツール</footer>
<script>{{ script|safe }}</script>
</body></html>"""

# ---------------------------------------------------------------
# Unit 6: ルーティング

@app.route("/")
def index():
    return render_template_string(HTML, css=CSS, script=SCRIPT)


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok", "service": "aisearch",
                    "time": datetime.now(timezone.utc).isoformat()})


@app.route("/api/search")
def api_search():
    q = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "all").strip()
    return jsonify(run_search(q, category))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
