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
        # AATA 官方網站與官方電子報 Art Therapy Today
        build_gnews_rss('site:arttherapy.org OR "Art Therapy Today"', hl="en-US", gl="US", ceid="US:en"),
        # AATA 官方新聞、研究、政策與媒體報導
        build_gnews_rss('"American Art Therapy Association" OR ("AATA" "art therapy")', hl="en-US", gl
