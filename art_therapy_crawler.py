import calendar
import email.utils
import html
import json
import os
import socket
import sys
import time
import urllib.parse
from datetime import datetime, timezone, timedelta
import feedparser

# 避免單一 RSS 無回應造成卡死
socket.setdefaulttimeout(20)

# 避免 Windows 終端機 (CP950) 印出簡體／日文／符號時編碼錯誤
if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(BASE_DIR, "scraped_data.json")
REPORT_FILE = os.path.join(BASE_DIR, "index.html")
LOCAL_STATE_FILE = os.path.join(BASE_DIR, "local_crawler_state.json")
TW_TZ = timezone(timedelta(hours=8))

# 符合需求的分數門檻（如需改成與參考圖一致的 60 分，改為 60 即可）
QUALIFIED_THRESHOLD = 55


def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def parse_published_timestamp(published_str, entry=None):
    """將 RSS 發布時間轉為 UTC Unix 時間戳，確保跨語系／跨時區排序準確。"""
    if entry is not None:
        for field in ("published_parsed", "updated_parsed"):
            parsed = entry.get(field)
            if parsed:
                try:
                    return int(calendar.timegm(parsed))
                except (TypeError, ValueError, OverflowError):
                    pass

    if not published_str or published_str == "未知日期":
        return 0

    try:
        dt = email.utils.parsedate_to_datetime(published_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except (TypeError, ValueError, IndexError, OverflowError):
        pass

    try:
        dt = datetime.fromisoformat(published_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except (TypeError, ValueError, OverflowError):
        return 0


def format_tw_time(ts, fallback="未知日期"):
    if ts and ts > 0:
        try:
            return datetime.fromtimestamp(ts, tz=TW_TZ).strftime("%Y-%m-%d %H:%M")
        except (TypeError, ValueError, OSError, OverflowError):
            pass
    return fallback or "未知日期"


# ==========================================
# 1. 八大類資料來源設定（美／中簡／臺／日／瑞士／歐盟／AATA與刊物）
# ==========================================
def build_gnews_rss(query, hl="zh-TW", gl="TW", ceid="TW:zh-Hant"):
    encoded_q = urllib.parse.quote(query)
    return f"https://news.google.com/rss/search?q={encoded_q}&hl={hl}&gl={gl}&ceid={ceid}"


SOURCES = {
    "1_電視媒體": [
        build_gnews_rss("藝術治療 OR 療癒展覽 (公視 OR TVBS OR 民視 OR 華視 OR NHK)"),
        build_gnews_rss('"art therapy" (CNN OR BBC OR CBS OR NHK OR Euronews)', hl="en-US", gl="US", ceid="US:en"),
        build_gnews_rss("艺术治疗 OR 艺术疗愈 (央视 OR CCTV OR 凤凰卫视 OR 东方卫视)", hl="zh-CN", gl="CN", ceid="CN:zh-Hans"),
    ],
    "2_外國財經資料": [
        build_gnews_rss('"art therapy" OR "healing economy" OR "wellness market" (Bloomberg OR Forbes OR CNBC OR WSJ OR FT)', hl="en-US", gl="US", ceid="US:en"),
        build_gnews_rss("療癒經濟 OR 藝術治療市場 (天下雜誌 OR 商業周刊)"),
    ],
    "3_報章雜誌資料": [
        build_gnews_rss('"art therapy" OR "museum prescription" (site:nytimes.com OR site:psychologytoday.com OR site:theguardian.com)', hl="en-US", gl="US", ceid="US:en"),
        build_gnews_rss("藝術治療 OR 藝術欣賞 (藝術家雜誌 OR 典藏 OR 聯合報)"),
        build_gnews_rss("アートセラピー OR 臨床美術 (朝日新聞 OR 美術手帖)", hl="ja", gl="JP", ceid="JP:ja"),
    ],
    "4_專業市場資料": [
        build_gnews_rss("藝術治療 研討會 OR 年會 OR 策展 OR 失智照護 (學會 OR 美術館 OR 博覽會)"),
        build_gnews_rss('"art therapy" exhibition OR conference OR workshop (AATA OR Artnet OR Hyperallergic)', hl="en-US", gl="US", ceid="US:en"),
    ],
    "5_大陸簡體資料": [
        build_gnews_rss("艺术治疗 OR 艺术疗愈 (人民日报 OR 解放日报 OR 文汇报 OR 新华社)", hl="zh-CN", gl="CN", ceid="CN:zh-Hans"),
        build_gnews_rss("疗愈经济 OR 艺术疗愈 蓝皮书 OR 博览会 (第一财经 OR 36氪 OR 界面新闻)", hl="zh-CN", gl="CN", ceid="CN:zh-Hans"),
        build_gnews_rss("艺术治疗 OR 艺术疗愈 (中央美术学院 OR 美术馆 OR 心理健康 OR 研讨会)", hl="zh-CN", gl="CN", ceid="CN:zh-Hans"),
    ],
    "6_瑞士官方與專業資料": [
        build_gnews_rss('("art therapy" OR "arts on prescription" OR "art and wellbeing") (Switzerland OR Zurich OR Lugano OR Kunsthaus OR FOPH)', hl="en-US", gl="CH", ceid="CH:en"),
        build_gnews_rss('Kunsttherapie OR "Kultur auf Rezept" OR (Kunsthaus Gesundheit) (Schweiz OR Zürich OR BAG)', hl="de", gl="CH", ceid="CH:de"),
        build_gnews_rss('"art-thérapie" OR "art thérapie" (Suisse OR Genève OR Lausanne OR hôpital OR musée)', hl="fr", gl="CH", ceid="CH:fr"),
    ],
    "7_歐盟官方與專業資料": [
        build_gnews_rss('("art therapy" OR "arts on prescription" OR "CultureForHealth" OR "arts and health") ("European Union" OR Europe OR EFAT OR "WHO Europe" OR Brussels)', hl="en-US", gl="BE", ceid="BE:en"),
        build_gnews_rss('Kunsttherapie OR "Kultur auf Rezept" (Deutschland OR EU OR Museum OR Gesundheit)', hl="de", gl="DE", ceid="DE:de"),
        build_gnews_rss('"art-thérapie" OR "ordonnance muséale" OR "culture et santé" (France OR Belgique OR UE OR musée)', hl="fr", gl="FR", ceid="FR:fr"),
    ],
    "8_美國藝術治療協會與刊物": [
        build_gnews_rss('site:arttherapy.org OR "Art Therapy Today"', hl="en-US", gl="US", ceid="US:en"),
        build_gnews_rss('"American Art Therapy Association" OR ("AATA" "art therapy")', hl="en-US", gl="US", ceid="US:en"),
        build_gnews_rss('"Journal of the American Art Therapy Association" OR (site:tandfonline.com "American Art Therapy Association")', hl="en-US", gl="US", ceid="US:en"),
        build_gnews_rss('("American Art Therapy Association" (conference OR "annual conference" OR "fact sheet" OR licensure OR guideline OR advocacy)) OR "Art Therapy Credentials Board" OR "ATR-BC"', hl="en-US", gl="US", ceid="US:en"),
        build_gnews_rss('"The Arts in Psychotherapy" OR "International Journal of Art Therapy" OR ("art therapy" ("systematic review" OR "meta-analysis" OR "clinical trial"))', hl="en-US", gl="US", ceid="US:en"),
    ],
}


# ==========================================
# 2. 需求比對與多語審查評分
# ==========================================
def evaluate_relevance(title, summary, source_name=""):
    text = f"{title} {summary} {source_name}".lower()
    score = 0
    matched_tags = []

    rules = {
        "藝術治療核心": ([
            "藝術治療", "艺术治疗", "艺术疗愈", "art therapy", "アートセラピー", "臨床美術",
            "kunsttherapie", "art-thérapie", "art thérapie", "療癒", "疗愈", "healing",
            "心理", "wellbeing", "gesundheit", "santé", "cultureforhealth", "efat"
        ], 35),
        "協會與學術刊物": ([
            "american art therapy association", "aata", "arttherapy.org",
            "art therapy today", "journal of the american art therapy association",
            "tandfonline", "art therapy credentials board", "atcb", "atr-bc",
            "the arts in psychotherapy", "international journal of art therapy",
            "peer-reviewed", "systematic review", "meta-analysis", "clinical trial",
            "position statement", "fact sheet", "annual conference", "licensure", "advocacy"
        ], 25),
        "媒材與活動": ([
            "工作坊", "展覽", "展览", "創作", "创作", "媒材", "流動畫", "自畫像",
            "workshop", "exhibition", "體驗", "体验", "研修班", "ausstellung", "exposition",
            "prescription", "rezept", "ordonnance"
        ], 25),
        "藝術史與策展": ([
            "美術館", "美术馆", "藝術家", "艺术家", "策展", "視覺文化", "视觉文化",
            "museum", "gallery", "artist", "雙年展", "kunsthaus", "musée", "中央美术学院"
        ], 20),
        "在地與應用場域": ([
            "高齡", "老龄", "老年", "失智", "社區", "社区", "共融", "減壓", "减压", "情緒", "情绪", "創傷", "蓝皮书",
            "inclusion", "dementia", "prescribing", "hospital", "hôpitaux",
            "schweiz", "lugano", "zurich", "foph", "bag", "europe", "eu", "brussels", "who"
        ], 20),
    }

    for tag, (keywords, weight) in rules.items():
        if any(kw in text for kw in keywords):
            score += weight
            matched_tags.append(tag)

    score = min(score, 100)
    return score >= QUALIFIED_THRESHOLD, score, matched_tags


# ==========================================
# 3. 互動式 HTML 驗證報告模板（含篩選／搜尋／排序／匯出 CSV）
# ==========================================
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-Hant">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>藝術欣賞與藝術治療：自動搜爬驗證清單（含 AATA 與刊物）</title>
    <style>
        * { box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC", "Microsoft JhengHei", Roboto, sans-serif;
            margin: 0;
            padding: 24px 28px;
            background-color: #ffffff;
            color: #1e293b;
            line-height: 1.5;
        }
        h1 {
            margin: 0 0 10px 0;
            font-size: 24px;
            font-weight: 700;
            color: #0f172a;
            letter-spacing: 0.2px;
        }
        .meta {
            font-size: 14px;
            color: #475569;
            margin: 0 0 10px 0;
        }
        .category-bar {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 6px 8px;
            font-size: 14px;
            color: #475569;
            margin: 0 0 16px 0;
        }
        .cat-sep {
            color: #cbd5e1;
            user-select: none;
        }
        .cat-btn {
            border: none;
            background: transparent;
            color: #1d4ed8;
            font-size: 14px;
            font-weight: 500;
            padding: 4px 8px;
            border-radius: 6px;
            cursor: pointer;
            transition: background-color 0.15s ease, color 0.15s ease;
        }
        .cat-btn:hover {
            background-color: #eff6ff;
        }
        .cat-btn.active {
            background-color: #0f172a;
            color: #ffffff;
            font-weight: 600;
            padding: 4px 12px;
        }
        .toolbar {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 10px;
            margin: 0 0 14px 0;
        }
        .search-input {
            flex: 1 1 280px;
            min-width: 220px;
            height: 40px;
            padding: 0 14px;
            font-size: 14px;
            color: #0f172a;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            outline: none;
            background-color: #ffffff;
        }
        .search-input:focus {
            border-color: #2563eb;
            box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
        }
        .sort-select {
            height: 40px;
            padding: 0 12px;
            font-size: 14px;
            color: #0f172a;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            background-color: #ffffff;
            cursor: pointer;
        }
        .filter-btn {
            height: 40px;
            padding: 0 14px;
            font-size: 14px;
            font-weight: 600;
            color: #1e293b;
            background-color: #ffffff;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            cursor: pointer;
            white-space: nowrap;
        }
        .filter-btn:hover {
            background-color: #f8fafc;
        }
        .filter-btn.active {
            background-color: #0f172a;
            border-color: #0f172a;
            color: #ffffff;
        }
        .export-btn {
            height: 40px;
            padding: 0 16px;
            font-size: 14px;
            font-weight: 600;
            color: #ffffff;
            background-color: #15803d;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            white-space: nowrap;
        }
        .export-btn:hover {
            background-color: #166534;
        }
        .status-line {
            font-size: 14px;
            color: #475569;
            margin: 0 0 12px 0;
        }
        .status-line strong {
            color: #0f172a;
        }
        .table-wrap {
            width: 100%;
            overflow-x: auto;
            border-radius: 8px;
            border: 1px solid #cbd5e1;
        }
        table {
            width: 100%;
            min-width: 860px;
            border-collapse: collapse;
            font-size: 14px;
        }
        thead th {
            background-color: #1e293b;
            color: #ffffff;
            font-weight: 600;
            text-align: left;
            padding: 12px 12px;
            border-bottom: 1px solid #0f172a;
            white-space: nowrap;
        }
        tbody td {
            padding: 11px 12px;
            border-bottom: 1px solid #e2e8f0;
            border-right: 1px solid #e2e8f0;
            vertical-align: top;
        }
        tbody td:last-child {
            border-right: none;
        }
        tbody tr.qualified {
            background-color: #f0fdf4;
        }
        tbody tr.normal {
            background-color: #ffffff;
        }
        tbody tr:hover {
            background-color: #f1f5f9;
        }
        .verify-link {
            color: #0066cc;
            font-weight: 700;
            text-decoration: none;
            white-space: nowrap;
        }
        .verify-link:hover {
            text-decoration: underline;
        }
        .empty-row {
            text-align: center;
            color: #64748b;
            padding: 28px 12px;
        }
        @media (max-width: 640px) {
            body { padding: 14px; }
            h1 { font-size: 20px; }
            .search-input, .sort-select, .filter-btn, .export-btn { width: 100%; }
        }
    </style>
</head>
<body>
    <h1>藝術欣賞與藝術治療：自動搜爬驗證清單（含 AATA 與刊物）</h1>
    <p class="meta" id="summary-line">最後更新：__UPDATED_AT__</p>
    <div class="category-bar" id="category-bar"></div>

    <div class="toolbar">
        <input
            type="search"
            id="search-input"
            class="search-input"
            placeholder="搜尋標題、來源或命中維度（例如：AATA、Artnet、藝術處方箋、Kunsttherapie）..."
            autocomplete="off"
        >
        <select id="sort-select" class="sort-select" aria-label="排序方式">
            <option value="time_desc">🕒 按時間排序（最新優先）</option>
            <option value="score_desc">⭐ 按相關分數排序（高分優先）</option>
            <option value="category_asc">🗂️ 按資料類別排序</option>
        </select>
        <button type="button" id="btn-all" class="filter-btn active">顯示全部</button>
        <button type="button" id="btn-qualified" class="filter-btn">只看符合需求（≥__THRESHOLD__分）</button>
        <button type="button" id="btn-export" class="export-btn">📥 一鍵匯出 CSV（Excel）</button>
    </div>

    <p class="status-line" id="status-line"></p>

    <div class="table-wrap">
        <table>
            <thead>
                <tr>
                    <th>資料類別</th>
                    <th>需求審查</th>
                    <th>標題</th>
                    <th>來源</th>
                    <th>命中維度</th>
                    <th>發布時間</th>
                    <th>人工驗證</th>
                </tr>
            </thead>
            <tbody id="report-tbody"></tbody>
        </table>
    </div>

    <script id="crawler-data" type="application/json">__PAYLOAD_JSON__</script>
    <script>
        (function () {
            const PAYLOAD = JSON.parse(document.getElementById("crawler-data").textContent);
            const ITEMS = Array.isArray(PAYLOAD.items) ? PAYLOAD.items : [];
            const THRESHOLD = PAYLOAD.threshold || 55;
            const UPDATED_AT = PAYLOAD.updated_at || "";

            const SORT_LABELS = {
                time_desc: "按時間排序",
                score_desc: "按相關分數排序",
                category_asc: "按資料類別排序"
            };

            const state = {
                category: "ALL",
                search: "",
                sort: "time_desc",
                onlyQualified: false
            };

            const summaryLine = document.getElementById("summary-line");
            const categoryBar = document.getElementById("category-bar");
            const searchInput = document.getElementById("search-input");
            const sortSelect = document.getElementById("sort-select");
            const btnAll = document.getElementById("btn-all");
            const btnQualified = document.getElementById("btn-qualified");
            const btnExport = document.getElementById("btn-export");
            const statusLine = document.getElementById("status-line");
            const tbody = document.getElementById("report-tbody");

            function renderSummary() {
                const qualifiedTotal = ITEMS.filter(function (item) {
                    return Boolean(item.qualified);
                }).length;
                summaryLine.textContent =
                    "最後更新：" + UPDATED_AT +
                    " ｜ 累計資料：" + ITEMS.length + " 筆" +
                    " ｜ 符合需求：" + qualifiedTotal + " 筆";
            }

            function renderCategoryBar() {
                const counts = {};
                ITEMS.forEach(function (item) {
                    const cat = item.category || "未分類";
                    counts[cat] = (counts[cat] || 0) + 1;
                });

                const sortedCats = Object.keys(counts).sort(function (a, b) {
                    return a.localeCompare(b, "zh-Hant");
                });

                categoryBar.textContent = "";
                const label = document.createElement("span");
                label.textContent = "各類分布（點擊分類只看該區塊）：";
                categoryBar.appendChild(label);

                const allBtn = document.createElement("button");
                allBtn.type = "button";
                allBtn.className = "cat-btn" + (state.category === "ALL" ? " active" : "");
                allBtn.textContent = "全部 (" + ITEMS.length + ")";
                allBtn.addEventListener("click", function () {
                    state.category = "ALL";
                    renderCategoryBar();
                    renderTable();
                });
                categoryBar.appendChild(allBtn);

                sortedCats.forEach(function (cat) {
                    const sep = document.createElement("span");
                    sep.className = "cat-sep";
                    sep.textContent = "|";
                    categoryBar.appendChild(sep);

                    const btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "cat-btn" + (state.category === cat ? " active" : "");
                    btn.textContent = cat + " : " + counts[cat];
                    btn.addEventListener("click", function () {
                        state.category = cat;
                        renderCategoryBar();
                        renderTable();
                    });
                    categoryBar.appendChild(btn);
                });
            }

            function getFilteredSortedItems() {
                const query = state.search.trim().toLowerCase();

                const filtered = ITEMS.filter(function (item) {
                    if (state.category !== "ALL" && (item.category || "未分類") !== state.category) {
                        return false;
                    }
                    if (state.onlyQualified && !item.qualified) {
                        return false;
                    }
                    if (query) {
                        const tagsStr = Array.isArray(item.tags) ? item.tags.join(" ") : "";
                        const haystack = [
                            item.category || "",
                            item.title || "",
                            item.source || "",
                            tagsStr,
                            item.published_display || "",
                            item.published || ""
                        ].join(" ").toLowerCase();
                        if (!haystack.includes(query)) {
                            return false;
                        }
                    }
                    return true;
                });

                filtered.sort(function (a, b) {
                    if (state.sort === "score_desc") {
                        return ((b.score || 0) - (a.score || 0)) ||
                               ((b.published_ts || 0) - (a.published_ts || 0));
                    }
                    if (state.sort === "category_asc") {
                        return (a.category || "").localeCompare(b.category || "", "zh-Hant") ||
                               ((b.published_ts || 0) - (a.published_ts || 0));
                    }
                    return ((b.published_ts || 0) - (a.published_ts || 0)) ||
                           ((b.score || 0) - (a.score || 0));
                });

                return filtered;
            }

            function renderStatusLine(count) {
                statusLine.textContent = "";
                const prefix = document.createTextNode("目前檢視：");
                const catStrong = document.createElement("strong");
                catStrong.textContent = state.category === "ALL" ? "全部" : state.category;

                let tailText = " ｜ 排序：" + (SORT_LABELS[state.sort] || SORT_LABELS.time_desc);
                if (state.onlyQualified) {
                    tailText += " ｜ 只看符合需求（≥" + THRESHOLD + "分）";
                }
                if (state.search.trim()) {
                    tailText += " ｜ 搜尋：「" + state.search.trim() + "」";
                }
                tailText += "（顯示 " + count + " 筆）";

                statusLine.appendChild(prefix);
                statusLine.appendChild(catStrong);
                statusLine.appendChild(document.createTextNode(tailText));
            }

            function renderTable() {
                const rows = getFilteredSortedItems();
                renderStatusLine(rows.length);
                tbody.textContent = "";

                if (rows.length === 0) {
                    const tr = document.createElement("tr");
                    const td = document.createElement("td");
                    td.colSpan = 7;
                    td.className = "empty-row";
                    td.textContent = "找不到符合目前篩選條件的資料。";
                    tr.appendChild(td);
                    tbody.appendChild(tr);
                    return;
                }

                rows.forEach(function (item) {
                    const tr = document.createElement("tr");
                    tr.className = item.qualified ? "qualified" : "normal";

                    const tdCat = document.createElement("td");
                    const catStrong = document.createElement("strong");
                    catStrong.textContent = item.category || "未分類";
                    tdCat.appendChild(catStrong);

                    const tdScore = document.createElement("td");
                    tdScore.textContent = (item.qualified ? "✅ 符合需求" : "⚠️ 參考觀察") + " (" + (item.score || 0) + "分)";

                    const tdTitle = document.createElement("td");
                    tdTitle.textContent = item.title || "無標題";

                    const tdSource = document.createElement("td");
                    tdSource.textContent = item.source || "—";

                    const tdTags = document.createElement("td");
                    tdTags.textContent = (Array.isArray(item.tags) && item.tags.length > 0) ? item.tags.join(" / ") : "無";

                    const tdTime = document.createElement("td");
                    tdTime.textContent = item.published_display || item.published || "未知日期";

                    const tdLink = document.createElement("td");
                    const rawLink = item.link || "";
                    if (/^https?:\/\//i.test(rawLink)) {
                        const a = document.createElement("a");
                        a.className = "verify-link";
                        a.href = rawLink;
                        a.target = "_blank";
                        a.rel = "noopener noreferrer";
                        a.textContent = "點此驗證 🔗";
                        tdLink.appendChild(a);
                    } else {
                        tdLink.textContent = "—";
                    }

                    tr.appendChild(tdCat);
                    tr.appendChild(tdScore);
                    tr.appendChild(tdTitle);
                    tr.appendChild(tdSource);
                    tr.appendChild(tdTags);
                    tr.appendChild(tdTime);
                    tr.appendChild(tdLink);
                    tbody.appendChild(tr);
                });
            }

            function csvCell(value) {
                let s = String(value == null ? "" : value);
                if (/^[=+\-@\t\r]/.test(s)) {
                    s = "'" + s;
                }
                return '"' + s.replace(/"/g, '""') + '"';
            }

            function exportCsv() {
                const rows = getFilteredSortedItems();
                const headers = [
                    "資料類別", "需求審查", "分數", "標題",
                    "來源", "命中維度", "發布時間(台灣時間)", "原始發布時間", "連結"
                ];
                const lines = [headers.map(csvCell).join(",")];

                rows.forEach(function (item) {
                    const tagsStr = Array.isArray(item.tags) ? item.tags.join(" / ") : "";
                    lines.push([
                        item.category || "未分類",
                        item.qualified ? "符合需求" : "參考觀察",
                        item.score || 0,
                        item.title || "",
                        item.source || "",
                        tagsStr,
                        item.published_display || "",
                        item.published || "",
                        item.link || ""
                    ].map(csvCell).join(","));
                });

                const csvContent = "\uFEFF" + lines.join("\r\n");
                const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
                const url = URL.createObjectURL(blob);
                const now = new Date();
                const datePart = now.getFullYear() + "-" +
                    String(now.getMonth() + 1).padStart(2, "0") + "-" +
                    String(now.getDate()).padStart(2, "0");
                const safeCat = (state.category === "ALL" ? "ALL" : state.category)
                    .replace(/[\\/:*?"<>|]/g, "_");

                const a = document.createElement("a");
                a.href = url;
                a.download = "art_therapy_" + safeCat + "_" + datePart + ".csv";
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
            }

            searchInput.addEventListener("input", function () {
                state.search = searchInput.value;
                renderTable();
            });

            sortSelect.addEventListener("change", function () {
                state.sort = sortSelect.value;
                renderTable();
            });

            btnAll.addEventListener("click", function () {
                state.onlyQualified = false;
                btnAll.classList.add("active");
                btnQualified.classList.remove("active");
                renderTable();
            });

            btnQualified.addEventListener("click", function () {
                state.onlyQualified = true;
                btnQualified.classList.add("active");
                btnAll.classList.remove("active");
                renderTable();
            });

            btnExport.addEventListener("click", exportCsv);

            renderSummary();
            renderCategoryBar();
            renderTable();
        })();
    </script>
</body>
</html>
"""


def generate_html_report(data_store, filename=REPORT_FILE):
    now_str = datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M:%S (台灣時間)")
    records = []

    for item in data_store.values():
        raw_link = item.get("link", "")
        safe_link = raw_link if raw_link.startswith(("http://", "https://")) else "#"
        published_raw = item.get("published", "未知日期")
        ts = item.get("published_ts")
        if not ts:
            ts = parse_published_timestamp(published_raw)

        score = int(item.get("score", 0))
        qualified = bool(item.get("qualified", score >= QUALIFIED_THRESHOLD))
        tags = item.get("tags", [])
        if not isinstance(tags, list):
            tags = []

        records.append({
            "category": item.get("category", "未分類"),
            "title": item.get("title", "無標題"),
            "source": item.get("source", "") or "",
            "link": safe_link,
            "published": published_raw,
            "published_ts": ts,
            "published_display": format_tw_time(ts, published_raw),
            "qualified": qualified,
            "score": score,
            "tags": tags,
        })

    payload = {
        "updated_at": now_str,
        "threshold": QUALIFIED_THRESHOLD,
        "items": records,
    }
    payload_json = (
        json.dumps(payload, ensure_ascii=False)
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )

    html_content = (
        HTML_TEMPLATE
        .replace("__UPDATED_AT__", html.escape(now_str))
        .replace("__THRESHOLD__", str(QUALIFIED_THRESHOLD))
        .replace("__PAYLOAD_JSON__", payload_json)
    )
    with open(filename, "w", encoding="utf-8") as f:
        f.write(html_content)


# ==========================================
# 4. 單輪執行與本地 48 小時排程
# ==========================================
def run_once():
    data_store = load_json(DB_FILE, {})
    new_count = 0

    for category, urls in SOURCES.items():
        for url in urls:
            try:
                feed = feedparser.parse(url)
                for entry in feed.entries[:15]:
                    link = entry.get("link", "")
                    if not link or link in data_store:
                        continue

                    title = entry.get("title", "無標題")
                    summary = entry.get("summary", "")
                    published = entry.get("published", "未知日期")
                    published_ts = parse_published_timestamp(published, entry)
                    source_obj = entry.get("source")
                    source_name = source_obj.get("title", "") if hasattr(source_obj, "get") else ""

                    is_qualified, score, tags = evaluate_relevance(title, summary, source_name)
                    data_store[link] = {
                        "category": category,
                        "title": title,
                        "source": source_name,
                        "link": link,
                        "published": published,
                        "published_ts": published_ts,
                        "qualified": is_qualified,
                        "score": score,
                        "tags": tags,
                    }
                    new_count += 1
            except Exception as e:
                print(f"[錯誤] {category}: {e}", flush=True)

    save_json(DB_FILE, data_store)
    generate_html_report(data_store)
    print(f"[完成] 本次新增 {new_count} 筆，總計 {len(data_store)} 筆，已更新 {os.path.basename(REPORT_FILE)}。", flush=True)


def run_local_loop(interval_hours=4, max_runs=12, max_hours=48):
    state = load_json(LOCAL_STATE_FILE, {})
    now_ts = time.time()
    start_ts = state.get("start_timestamp", now_ts)
    run_count = state.get("run_count", 0)

    while run_count < max_runs and (time.time() - start_ts) < max_hours * 3600:
        run_count += 1
        print(f"\n--- 本地第 {run_count}/{max_runs} 輪搜爬 ---", flush=True)
        run_once()
        elapsed_hours = (time.time() - start_ts) / 3600.0
        completed = (run_count >= max_runs) or (elapsed_hours >= max_hours)
        save_json(LOCAL_STATE_FILE, {
            "start_timestamp": start_ts,
            "run_count": run_count,
            "elapsed_hours": round(elapsed_hours, 2),
            "completed": completed,
        })
        if completed:
            break
        print(f"[休眠] 等待 {interval_hours} 小時後進行下一輪...", flush=True)
        time.sleep(interval_hours * 3600)

    print("[結束] 本地 48 小時搜爬任務已完成。", flush=True)


if __name__ == "__main__":
    if "--loop" in sys.argv:
        run_local_loop()
    else:
        run_once()
