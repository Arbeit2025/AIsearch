# AIsearch - AI関連専用検索ツール（日本語のみ）
# AI関連のコンテンツ・ニュース・コンペだけを、日本語の結果に限って検索する
# 単一ファイルFlaskアプリ。
# 情報源はAPIキー不要で取得できる日本語のもののみ
# （Google News RSS 日本語版 / Qiita API / Zenn 検索API※非公式）。
# 英語の情報源（Hacker News / arXiv / GitHub / 英語RSS）は使わない。
# コンペはGoogle News検索＋国内プラットフォームへの外部検索リンク
# （リンク生成でありスクレイピングではない）。
# 検索クエリ等の入力はサーバー側に保存しない。
#
# Unit 1: データ（キーワード・コンペリンク）
# Unit 2: 純関数（正規化・AI関連判定・日本語判定・重複排除）
# Unit 3: 情報源フェッチ（失敗しても例外を外に出さず status で返す）
# Unit 4: 検索の統合（AI関連かつ日本語の結果だけを通す）
# Unit 5: 画面（HTML/CSS/JS）
# Unit 6: ルーティング

import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests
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

# 日本語プラットフォームのみ（Kaggle / Devpost は英語のため含めない）
COMPETITION_SITES = [
    ("SIGNATE", "https://signate.jp/competitions"),
    ("ProbSpace", "https://prob.space/competitions"),
    ("Nishika", "https://www.nishika.com/competitions"),
    ("connpass (AI/機械学習)", "https://connpass.com/search/?q={q}"),
]

CATEGORIES = ("all", "news", "content", "competition")
TIMEOUT = 12
DEFAULT_QUERY = "生成AI"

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


_JAPANESE_RE = re.compile(r"[぀-ゟ゠-ヿ一-鿿]")


def is_japanese_text(text):
    """ひらがな・カタカナ・漢字のいずれかを含むテキストか。"""
    return bool(text) and bool(_JAPANESE_RE.search(text))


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


def _strip_markup(text):
    t = re.sub(r"<[^>]+>", " ", text or "")
    t = re.sub(r"[#>*`_]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()

# ---------------------------------------------------------------
# Unit 3: 情報源フェッチ

def _fetch(url, accept="application/json"):
    # Zenn（Cloudflare配下）は urllib だと IncompleteRead になりやすいため
    # requests で取得する（実取得で確認済み）。
    resp = requests.get(url, headers={
        "User-Agent": "AIsearch/1.0",
        "Accept": accept,
    }, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.content


def fetch_google_news(query, competition=False):
    """Google News RSS（日本語版）でニュースを検索する。"""
    base = (query or DEFAULT_QUERY).strip()
    q = base + " コンペ ハッカソン コンテスト" if competition else base
    url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q)
           + "&hl=ja&gl=JP&ceid=JP:ja")
    raw = _fetch(url, accept="application/rss+xml, application/xml, text/xml")
    root = ET.fromstring(raw)
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = _strip_markup(item.findtext("description") or "")
        date = ""
        pub = item.findtext("pubDate") or ""
        try:
            date = parsedate_to_datetime(pub).strftime("%Y-%m-%d")
        except Exception:
            date = pub[:16]
        out.append({
            "title": title, "url": link, "source": "Google News",
            "kind": "コンペ・ハッカソン" if competition else "ニュース",
            "summary": desc[:240], "date": date,
        })
    return out


def fetch_qiita(query):
    """Qiita API v2（認証不要）で日本語記事を検索する。"""
    q = urllib.parse.quote(query or DEFAULT_QUERY)
    url = f"https://qiita.com/api/v2/items?query={q}&per_page=20"
    data = json.loads(_fetch(url))
    out = []
    for it in data if isinstance(data, list) else []:
        title = it.get("title") or ""
        body = _strip_markup(it.get("body") or "")
        out.append({
            "title": title, "url": it.get("url") or "", "source": "Qiita",
            "kind": "コンテンツ（記事）", "summary": body[:240],
            "date": (it.get("created_at") or "")[:10],
        })
    return out


def fetch_zenn(query):
    """Zenn 検索API（非公式）で日本語記事を検索する。

    非公式APIのため、仕様変更時は例外となり、呼び出し側で取得失敗として
    表示される（全体は落とさない）。
    """
    q = urllib.parse.quote(query or DEFAULT_QUERY)
    url = f"https://zenn.dev/api/search?q={q}&source=articles"
    data = json.loads(_fetch(url))
    out = []
    for it in data.get("articles", []) if isinstance(data, dict) else []:
        title = it.get("title") or ""
        path = it.get("path") or ""
        out.append({
            "title": title,
            "url": ("https://zenn.dev" + path) if path else "",
            "source": "Zenn",
            "kind": "コンテンツ（記事）", "summary": "",
            "date": (it.get("published_at") or "")[:10],
        })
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
        attempt("Google News（日本語）", fetch_google_news, query, False)
    if category in ("all", "content"):
        attempt("Qiita", fetch_qiita, query)
        attempt("Zenn（非公式API）", fetch_zenn, query)
    ext = []
    if category in ("all", "competition"):
        attempt("Google News（コンペ検索）", fetch_google_news, query, True)
        ext = competition_links(query)

    # 日本語のみ：AI関連かつ日本語文字を含む結果だけを通す
    results = [r for r in results
               if is_japanese_text((r.get("title") or "") + " " + (r.get("summary") or ""))
               and is_ai_related((r.get("title") or "") + " " + (r.get("summary") or ""), query)]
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
    if (!d.results.length) h += '<p>AI関連の日本語の結果は見つかりませんでした。</p>';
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
<title>AIsearch - AI関連専用検索（日本語のみ）</title><style>{{ css|safe }}</style></head>
<body>
<header><h1>AIsearch</h1><p>AI関連のコンテンツ・ニュース・コンペだけを、日本語で検索できるツール</p></header>
<main>
<div class="card">
<form id="f"><input type="text" id="q" placeholder="例：生成AI、エージェント、機械学習" aria-label="検索キーワード">
<button type="submit">検索</button></form>
<div class="tabs">
<button data-cat="all" class="active">すべて</button>
<button data-cat="news">ニュース</button>
<button data-cat="content">コンテンツ</button>
<button data-cat="competition">コンペ・ハッカソン</button>
</div>
<p class="note">日本語の結果だけを表示します。情報源：Google News（日本語）／Qiita／Zenn（非公式APIのため、仕様変更時は取得失敗として表示します）。コンペは国内プラットフォーム（SIGNATE／ProbSpace／Nishika／connpass）への外部検索リンクも表示します。入力は保存しません。</p>
<div id="out"><p class="note">キーワードを入れて検索してください。空欄で検索すると最新のAI関連の日本語情報を表示します。</p></div>
</div>
</main>
<footer>AIsearch - AI関連専用検索ツール（日本語のみ）</footer>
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
