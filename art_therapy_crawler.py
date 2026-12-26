import html
import json
import os
import socket
import sys
import time
import urllib.parse
from datetime import datetime, timezone, timedelta
import feedparser

socket.setdefaulttimeout(20)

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
    return score >= 55, score, matched_tags


def generate_html_report(data_store, filename=REPORT_FILE):
    now_str = datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M:%S (台灣時間)")
    sorted_items = sorted(
        data_store.values(),
        key=lambda x: (x.get("score", 0), len(x.get("tags", []))),
        reverse=True,
    )
    qualified_count = sum(1 for item in sorted_items if item.get("qualified"))

    category_counts = {}
    for item in sorted_items:
        cat = item.get("category", "未分類")
        category_counts[cat] = category_counts.get(cat, 0) + 1
    stats_str = " ｜ ".join(f"{k}: {v}" for k, v in sorted(category_counts.items()))

    rows_html = ""
    for item in sorted_items:
        status_badge = "✅ 符合需求" if item.get("qualified") else "⚠️ 參考觀察"
        row_color = "#f0fdf4" if item.get("qualified") else "#ffffff"
        tags_str = " / ".join(item.get("tags", [])) if item.get("tags") else "無"
        raw_link = item.get("link", "")
        safe_link = raw_link if raw_link.startswith(("http://", "https://")) else "#"
        source_text = item.get("source", "—") or "—"

        rows_html += f"""
        <tr style="background-color: {row_color};">
            <td><strong>{html.escape(item.get('category', '未分類'))}</strong></td>
            <td>{status_badge} ({item.get('score', 0)}分)</td>
            <td>{html.escape(item.get('title', '無標題'))}</td>
            <td>{html.escape(source_text)}</td>
            <td>{html.escape(tags_str)}</td>
            <td>{html.escape(item.get('published', '未知日期'))}</td>
            <td><a href="{html.escape(safe_link)}" target="_blank" rel="noopener noreferrer" style="color:#0066cc; font-weight:bold;">點此驗證 🔗</a></td>
        </tr>
        """

    html_content = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>藝術治療自動爬蟲驗證清單（含 AATA 與刊物）</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 16px; color: #333; }}
        h2 {{ color: #1e293b; font-size: 20px; margin-bottom: 8px; }}
        .meta {{ font-size: 13px; color: #475569; margin: 4px 0; line-height: 1.5; }}
        .table-wrap {{ overflow-x: auto; }}
        table {{ border-collapse: collapse; width: 100%; margin-top: 12px; font-size: 14px; min-width: 820px; }}
        th, td {{ border: 1px solid #cbd5e1; padding: 10px; text-align: left; vertical-align: top; }}
        th {{ background-color: #1e293b; color: white; }}
    </style>
</head>
<body>
    <h2>藝術欣賞與藝術治療：自動搜爬驗證清單（含 AATA 與刊物）</h2>
    <p class="meta">最後更新：{now_str} ｜ 累計資料：{len(sorted_items)} 筆 ｜ 符合需求：{qualified_count} 筆</p>
    <p class="meta">各類分布：{html.escape(stats_str) if stats_str else '尚無資料'}</p>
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
            <tbody>{rows_html}</tbody>
        </table>
    </div>
</body>
</html>"""
    with open(filename, "w", encoding="utf-8") as f:
        f.write(html_content)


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
                    source_obj = entry.get("source")
                    source_name = source_obj.get("title", "") if hasattr(source_obj, "get") else ""

                    is_qualified, score, tags = evaluate_relevance(title, summary, source_name)
                    data_store[link] = {
                        "category": category,
                        "title": title,
                        "source": source_name,
                        "link": link,
                        "published": published,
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
