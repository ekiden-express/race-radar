"""最酷 (zuicool.com) – mainland China's biggest race calendar, plus Hong Kong and Macau.

The listing is read by month (`when=1..12`) and type (road `run`, `trail-run`). Each month page lists that
month across all years, newest first, so one page of 100 normally covers the coming edition. The parser
does not rely on CSS class names: it finds links to /event/<id> and reads the date line
("2027.03.28 · 广东 清远市 连南瑶族自治县 …") and the registration line around each one.
"""
from __future__ import annotations

import datetime as dt
import re

from bs4 import BeautifulSoup

from common import TODAY, blank_race, fmt_money, infer_year, plausible

BASE = "https://zuicool.com"
LIST_URL = BASE + "/events?type={type}&when={month}&page={page}&per-page=100"
EVENT_HREF = re.compile(r"^(?:https?://(?:www\.)?zuicool\.com)?/event/(\d+)/?$")
DATE_LINE = re.compile(r"(20\d\d)\.(\d{1,2})\.(\d{1,2})\s*[·•・]\s*(.+?)(?=\s*(?:报名|关注|已截止|点此|即将|一键|$))")
PARSER_VERSION = 2

# Leave out walks, rides, kids' runs, camps and multisport – the dashboard is for running races.
EXCLUDE = re.compile(r"徒步|健行|健步|骑行|自行车|单车|铁人|三项|游泳|训练营|少儿|儿童|小勇士|亲子|KidsTrail|"
                     r"泡泡跑|彩色跑|酷萌跑|萌宠|宠物|线上|云跑|虚拟", re.I)

SPECIAL = {"香港": ("Hong Kong", "Hong Kong"), "澳门": ("Macau", "Macau"), "澳門": ("Macau", "Macau")}
PROVINCE_EN = {
    "广东": "Guangdong", "广西": "Guangxi", "福建": "Fujian", "海南": "Hainan", "湖南": "Hunan", "江西": "Jiangxi",
    "云南": "Yunnan", "贵州": "Guizhou", "四川": "Sichuan", "重庆": "Chongqing", "上海": "Shanghai", "北京": "Beijing",
    "天津": "Tianjin", "江苏": "Jiangsu", "浙江": "Zhejiang", "安徽": "Anhui", "山东": "Shandong", "河南": "Henan",
    "河北": "Hebei", "湖北": "Hubei", "山西": "Shanxi", "陕西": "Shaanxi", "甘肃": "Gansu", "青海": "Qinghai",
    "宁夏": "Ningxia", "新疆": "Xinjiang", "西藏": "Tibet", "内蒙古": "Inner Mongolia", "辽宁": "Liaoning",
    "吉林": "Jilin", "黑龙江": "Heilongjiang",
}
CITY_EN = {
    "广州市": "Guangzhou", "深圳市": "Shenzhen", "珠海市": "Zhuhai", "佛山市": "Foshan", "东莞市": "Dongguan",
    "中山市": "Zhongshan", "江门市": "Jiangmen", "惠州市": "Huizhou", "肇庆市": "Zhaoqing", "清远市": "Qingyuan",
    "韶关市": "Shaoguan", "汕头市": "Shantou", "潮州市": "Chaozhou", "揭阳市": "Jieyang", "汕尾市": "Shanwei",
    "阳江市": "Yangjiang", "茂名市": "Maoming", "湛江市": "Zhanjiang", "云浮市": "Yunfu", "梅州市": "Meizhou",
    "河源市": "Heyuan", "桂林市": "Guilin", "南宁市": "Nanning", "柳州市": "Liuzhou", "北海市": "Beihai",
    "梧州市": "Wuzhou", "贺州市": "Hezhou", "河池市": "Hechi", "百色市": "Baise", "钦州市": "Qinzhou",
    "防城港市": "Fangchenggang", "玉林市": "Yulin", "贵港市": "Guigang", "来宾市": "Laibin", "崇左市": "Chongzuo",
}


def chinese_distances(text: str) -> list[str]:
    """Distances from Chinese race names and entry categories (simplified or traditional)."""
    t = text or ""
    out: set[str] = set()
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:公里|km|KM|K)(?![a-zA-Z])", t):
        km = float(m.group(1))
        if 4.5 <= km <= 5.5:
            out.add("5K")
        elif 9.5 <= km <= 11:
            out.add("10K")
        elif 20.5 <= km <= 22.5:
            out.add("Half Marathon")
        elif 41.9 <= km <= 43.2:
            out.add("Marathon")
        elif km > 43.2:
            out.add("Ultra")
        else:
            out.add("Other")
    if re.search(r"半程马拉松|半程馬拉松|半马|半馬|半程", t):
        out.add("Half Marathon")
    if re.search(r"(?<!半程)(?<!迷你)(?<!微型)(?<!Mini)(?<!mini)马拉松|(?<!半程)(?<!迷你)馬拉松|全马|全程", t):
        # "XX马拉松" usually offers the full distance (and often a half too – the race page fills that in)
        out.add("Marathon")
    if re.search(r"迷你马拉松|微型马拉松|欢乐跑|健康跑", t):
        out.add("Other")
    if re.search(r"超级越野|超马|百公里|100\s*(?:公里|km|K)", t, re.I):
        out.add("Ultra")
    order = ["5K", "10K", "Half Marathon", "Marathon", "Ultra", "Other"]
    return [d for d in order if d in out]


def _place(loc: str) -> tuple[str | None, str | None, str | None]:
    """'广东 广州市 增城区 …' -> (country, province, city in English when known)."""
    toks = loc.split()
    if not toks:
        return None, None, None
    head = toks[0]
    for k, (country, city) in SPECIAL.items():
        if head.startswith(k):
            return country, k, city
    prov = next((p for p in PROVINCE_EN if head.startswith(p)), None)
    if not prov:
        return None, head, None  # overseas or unknown: other sources cover it
    city = toks[1] if len(toks) > 1 else None
    city_en = CITY_EN.get(city or "", (city or "").removesuffix("市") or None)
    return "China", prov, city_en


def _block_for(a) -> str:
    """Text of the largest ancestor of `a` that still belongs to this one event."""
    best = None
    for anc in a.parents:
        if anc.name in ("body", "html", "[document]"):
            break
        ids = {m.group(1) for x in anc.find_all("a", href=True) if (m := EVENT_HREF.match(x["href"].strip()))}
        if len(ids) > 1:
            break
        best = anc
    return (best or a).get_text(" ", strip=True)


def parse_list(html: str, trail: bool = False) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    found: dict[str, dict] = {}
    for a in soup.find_all("a", href=True):
        m = EVENT_HREF.match(a["href"].strip())
        if not m:
            continue
        eid = m.group(1)
        title = a.get_text(" ", strip=True)
        if not title and a.find("img"):
            title = a.find("img").get("alt", "") or ""
        text = _block_for(a)
        cur = found.setdefault(eid, {"title": "", "text": ""})
        if title and len(title) > len(cur["title"]) and not re.fullmatch(r"一键报名.*|点此报名|关注|报名", title):
            cur["title"] = title
        if len(text) > len(cur["text"]):
            cur["text"] = text
    out = []
    for eid, d in found.items():
        r = build(eid, d["title"], d["text"], trail)
        if r:
            out.append(r)
    return out


def build(eid: str, title: str, text: str, trail: bool = False) -> dict | None:
    title = re.sub(r"\s+", " ", title or "").strip()
    dm = DATE_LINE.search(text or "")
    if not title or not dm:
        return None
    if EXCLUDE.search(title):
        return None
    try:
        race_date = dt.date(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)))
    except ValueError:
        return None
    loc = re.sub(r"\s+", " ", dm.group(4)).strip()
    country, province, city = _place(loc)
    if not country:
        return None
    reg_open = reg_close = None
    rc = re.search(r"报名截止[:：]\s*(\d{1,2})-(\d{1,2})", text)
    if rc:
        reg_close = infer_year(int(rc.group(1)), int(rc.group(2)), ref=race_date - dt.timedelta(days=300), not_after=race_date).isoformat()
    ro = re.search(r"报名开始[:：]\s*(\d{1,2})-(\d{1,2})", text)
    if ro:
        reg_open = infer_year(int(ro.group(1)), int(ro.group(2)), ref=race_date - dt.timedelta(days=300), not_after=race_date).isoformat()
    state = next((s for s in ("已截止", "即将报名", "点此报名", "报名中", "已满", "额满") if s in text), None)
    tags = re.findall(r"(?<![a-z])([abc])类", text, re.I)
    url = f"{BASE}/event/{eid}"
    r = blank_race(
        name=title, region="East Asia", country=country, city=city, race_date=race_date.isoformat(),
        distances=chinese_distances(title), distances_raw=None,
        surface="Trail" if trail or re.search(r"越野|山径|跑山|trail", title, re.I) else "Road",
        cost_currency={"Hong Kong": "HKD", "Macau": "MOP"}.get(country, "CNY"),
        reg_open_date=reg_open, reg_close_date=reg_close, reg_state_raw=state,
        reg_closed=state in ("已截止", "已满", "额满"), sold_out=state in ("已满", "额满"),
        registration_url=url, detail_url=url, source_urls=[url], sources=["最酷"],
        venue=" ".join(loc.split()[1:]) or None,
    )
    r["_province"] = province
    r["_cn_class"] = tags[0].upper() if tags else None
    return r


def keep(r: dict, provinces: list[str], nationwide_classes: list[str]) -> bool:
    """Wanted provinces always; elsewhere in China only certified races of the listed classes."""
    if r["race_date"] < TODAY.isoformat():
        return False
    if r.get("_province") in provinces:
        return True
    return bool(r.get("_cn_class")) and r["_cn_class"] in nationwide_classes


def parse_detail(html: str) -> dict:
    """Entry categories, fees in CNY, lottery and nationality limits from a race page."""
    # bump PARSER_VERSION when this changes so cached pages are read again
    soup = BeautifulSoup(html, "lxml")
    for s in soup(["script", "style"]):
        s.decompose()
    text = soup.get_text("\n", strip=True)
    upd: dict = {}
    # Entry categories carry the distance in brackets, e.g. "女子半程马拉松个人组（21.0975公里）".
    # Only those count: the rest of the page names other races and would add false distances.
    cats = re.findall(r"[^\n（(]{0,30}[（(]\s*\d+(?:\.\d+)?\s*(?:公里|km|KM|Km|K)\s*[)）]", text)
    kms = [float(x) for x in re.findall(r"[（(]\s*(\d+(?:\.\d+)?)\s*(?:公里|km|KM|Km|K)\s*[)）]", " ".join(cats))]
    dists = chinese_distances(" ".join(f"{k}公里" for k in kms))
    if dists:
        upd["distances"] = dists
        upd["distances_raw"] = "; ".join(dict.fromkeys(c.strip() for c in cats[:8]))
    amounts = [float(x) for x in re.findall(r"(?<![\d.])(\d{2,4}\.\d\d)(?![\d.])", text)]
    amounts = [v for v in amounts if plausible("CNY", v)]
    if amounts and ("人民币" in text or "CNY" in text or "¥" in text or "元" in text):
        lo, hi = min(amounts), max(amounts)
        upd.update(cost_currency="CNY", cost_low=lo, cost_high=hi, cost_original=fmt_money("CNY", lo, hi))
    if re.search(r"抽签|抽籤", text):
        upd["entry_type"] = "Lottery"
    if re.search(r"仅限中国籍|僅限中國籍|限中国籍|中国籍选手|中国大陆居民", text):
        upd["note"] = "Chinese nationals only (incl. HK/Macau/Taiwan) – check before planning"
    elif re.search(r"境外|外籍|国际选手|护照", text):
        upd["note"] = "Mentions overseas/foreign runners – check the entry rules"
    if re.search(r"\bAIMS\b", text):
        upd["aims_certified"] = True
    return upd
