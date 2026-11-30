import os
import datetime
import urllib.request
import urllib.parse
import json
import html as html_lib
import re
import time
import asyncio
import functools
import logging
from typing import List, Dict, Any, Optional, Tuple
import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

try:
    import orjson
    def json_loads(data: Any) -> Any:
        return orjson.loads(data)
    def json_dumps(obj: Any) -> str:
        return orjson.dumps(obj).decode("utf-8")
except ImportError:
    def json_loads(data: Any) -> Any:
        return json.loads(data)
    def json_dumps(obj: Any) -> str:
        return json.dumps(obj)

# Structured Logging Setup
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("watch_finder.engine")
# Silence verbose per-request httpx/httpcore INFO logs to reduce stdout/Cloud Logging I/O
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

# Parser Engine Detection (direct lxml.html C-level XPath is 4x-8x faster than BeautifulSoup)
try:
    from lxml import html as lxml_html, etree as lxml_etree
    _LXML_DIRECT = True
    PARSER_ENGINE = "lxml"
except ImportError:
    lxml_html = None
    lxml_etree = None
    _LXML_DIRECT = False
    PARSER_ENGINE = "html.parser"

logger.info(f"Initialized search engine with HTML Parser: '{'lxml.html (direct)' if _LXML_DIRECT else PARSER_ENGINE}'")

if _LXML_DIRECT:
    def _cls_xp(tag: str, cls: str) -> Any:
        return lxml_etree.XPath(f"//{tag}[contains(concat(' ', normalize-space(@class), ' '), ' {cls} ')]")

    _XP_ALL_ANCHORS = lxml_etree.XPath("//a[@href]")
    _XP_WATCHRECON_CARDS = _cls_xp("div", "galleryItemContainer")
    _XP_WATCHRECON_LINK = lxml_etree.XPath("(.//*[contains(concat(' ', normalize-space(@class), ' '), ' subjectInfo ')]//a[@href])[1]")
    _XP_WATCHRECON_PRICE = lxml_etree.XPath("(.//*[contains(concat(' ', normalize-space(@class), ' '), ' priceInfo ')])[1]")
    _XP_SPECIFIC_CARDS = [
        _cls_xp("li", "product"),
        _cls_xp("*", "product-card"),
        _cls_xp("*", "product-item"),
        _cls_xp("*", "grid-product"),
        _cls_xp("*", "item-box"),
        _cls_xp("*", "goods_item"),
        _cls_xp("*", "c-productCard"),
        lxml_etree.XPath("//*[@data-product-id]"),
        _cls_xp("article", "product"),
    ]
    _XP_GENERIC_CARDS = [
        _cls_xp("*", "c-card"),
        _cls_xp("*", "p-item"),
        _cls_xp("*", "item"),
        _cls_xp("*", "card"),
        lxml_etree.XPath("//article"),
        _cls_xp("*", "product"),
    ]
    _XP_FALLBACK_CONTAINERS = lxml_etree.XPath("//*[self::div or self::li or self::article][@class]")
    _XP_FIRST_ANCHOR = lxml_etree.XPath("(.//a[@href])[1]")
    _XP_HEADINGS = lxml_etree.XPath(".//*[self::h2 or self::h3 or self::h4 or self::h5 or self::a]")
    _XP_FIRST_IMG = lxml_etree.XPath("(.//img)[1]")
    _XP_FIRST_H1 = lxml_etree.XPath("(//h1)[1]")
    _XP_META_PRICE = lxml_etree.XPath("(//meta[@property='product:price:amount']/@content)[1]")
    _XP_META_CURR = lxml_etree.XPath("(//meta[@property='product:price:currency']/@content)[1]")
    _XP_OG_IMAGE = lxml_etree.XPath("(//meta[@property='og:image']/@content)[1]")
    _XP_SINGLE_PRICE = lxml_etree.XPath(
        "//*[contains(concat(' ', normalize-space(@class), ' '), ' summary ')]//*[contains(concat(' ', normalize-space(@class), ' '), ' price ')]"
        " | //*[contains(concat(' ', normalize-space(@class), ' '), ' product ')]//*[contains(concat(' ', normalize-space(@class), ' '), ' price ')]"
        " | //*[@itemprop='price']"
        " | //*[contains(concat(' ', normalize-space(@class), ' '), ' woocommerce-Price-amount ')]"
        " | //*[contains(concat(' ', normalize-space(@class), ' '), ' price ')]"
    )
    _RE_FALLBACK_CARD_CLASS = re.compile(r'product|item|goods|listing|card', re.I)

    def _lxml_text(el: Any, sep: str = " ") -> str:
        return sep.join(t.strip() for t in el.itertext() if t and t.strip())

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Sec-Ch-Ua": '"Chromium";v="128", "Not;A=Brand";v="24", "Google Chrome";v="128"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Ch-Ua-Platform": '"Windows"',
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
}

# --- TYPED PYDANTIC MODELS ---
class WatchListing(BaseModel):
    title: str
    price: str = "Inquire"
    url: str
    image: Optional[str] = ""
    site_id: Optional[str] = None
    site_name: Optional[str] = "Dealer"
    site_url: Optional[str] = ""
    vendor: Optional[str] = ""
    score: float = 0.8
    matched_reference: Optional[str] = None
    source: Optional[str] = "Web"

class SiteSearchResult(BaseModel):
    site_id: str
    site_name: str
    site_url: str
    category: str = "Dealer"
    query: str
    status: str = "success"
    matches_count: int = 0
    products: List[Dict[str, Any]] = Field(default_factory=list)
    error: Optional[str] = None

# --- ASYNC CONNECTION POOL SINGLETON ---
_ASYNC_CLIENT: Optional[httpx.AsyncClient] = None
try:
    import h2  # noqa: F401
    _HTTP2_AVAILABLE = True
except ImportError:
    _HTTP2_AVAILABLE = False

def get_async_client() -> httpx.AsyncClient:
    global _ASYNC_CLIENT
    if _ASYNC_CLIENT is None or _ASYNC_CLIENT.is_closed:
        limits = httpx.Limits(max_keepalive_connections=150, max_connections=250, keepalive_expiry=30.0)
        timeout = httpx.Timeout(connect=4.0, read=6.5, write=5.0, pool=8.0)
        _ASYNC_CLIENT = httpx.AsyncClient(
            limits=limits,
            timeout=timeout,
            headers=dict(DEFAULT_HEADERS),
            follow_redirects=True,
            verify=True,
            http2=_HTTP2_AVAILABLE,
        )
    return _ASYNC_CLIENT

async def close_async_client():
    global _ASYNC_CLIENT
    if _ASYNC_CLIENT and not _ASYNC_CLIENT.is_closed:
        await _ASYNC_CLIENT.aclose()
        _ASYNC_CLIENT = None


async def prewarm_dealer_dns(sites: List[Dict], max_concurrency: int = 30) -> int:
    """Resolve enabled dealer hostnames in the background so cold searches skip DNS lookup latency."""
    import socket
    hosts = []
    seen = set()
    for s in sites:
        if not s.get("enabled", True):
            continue
        host = urllib.parse.urlparse(s.get("url", "")).hostname
        if host and host not in seen:
            seen.add(host)
            hosts.append(host)
    if not hosts:
        return 0
    loop = asyncio.get_running_loop()
    sem = asyncio.Semaphore(max_concurrency)
    resolved = 0

    async def _resolve(h: str) -> None:
        nonlocal resolved
        async with sem:
            try:
                await asyncio.wait_for(loop.getaddrinfo(h, 443, type=socket.SOCK_STREAM), timeout=2.5)
                resolved += 1
            except Exception:
                pass

    await asyncio.gather(*(_resolve(h) for h in hosts))
    return resolved

# --- KNOWN BRANDS & SYNONYMS ---
KNOWN_BRANDS: Dict[str, List[str]] = {
    "cartier": ["cartier"],
    "rolex": ["rolex"],
    "patek": ["patek", "philippe"],
    "vacheron": ["vacheron", "constantin", "historiques", "overseas"],
    "lange": ["lange", "sohne", "soehne", "datograph", "saxonia", "odysseus", "zeitwerk", "cabaret"],
    "audemars": ["audemars", "piguet", "royal oak", "offshore"],
    "omega": ["omega", "speedmaster", "seamaster", "constellation"],
    "breitling": ["breitling", "navitimer", "superocean", "chronomat"],
    "iwc": ["iwc", "schaffhausen", "portugieser", "portofino"],
    "tudor": ["tudor", "black bay", "pelagos"],
    "richard": ["richard mille"],
    "panerai": ["panerai", "luminor", "radiomir"],
    "zenith": ["zenith", "el primero", "chronomaster"],
    "tag": ["tag heuer", "heuer"],
    "grand": ["grand seiko"],
    "chopard": ["chopard", "mille miglia", "alpine eagle"],
    "bvlgari": ["bvlgari", "bulgari", "octo finissimo"],
    "fp": ["fp journe", "f.p. journe", "journe"],
    "girard": ["girard perregaux", "laureato"],
    "blancpain": ["blancpain", "fifty fathoms"],
    "breguet": ["breguet", "marine", "tradition"],
    "glashutte": ["glashutte original", "glashütte original"]
}

KNOWN_REF_BRANDS = {
    "5231": "patek",
    "5231g": "patek",
    "5711": "patek",
    "5712": "patek",
    "5270": "patek",
    "5167": "patek",
    "126518": "rolex",
    "126518ln": "rolex",
    "116500": "rolex",
    "116520": "rolex",
    "126610": "rolex",
    "4200h": "vacheron",
    "222": "vacheron",
    "4020t": "vacheron",
    "4500v": "vacheron",
    "78086": "cartier",
    "405.035": "lange",
    "405": "lange",
}

_SEARCH_CACHE: Dict[str, Any] = {}
_CACHE_EXPIRY: Dict[str, float] = {}
_SEARCH_CACHE_MAX_SIZE = 500
_LEARNED_PLATFORM: Dict[str, str] = {}  # origin -> "shopify" | "woocommerce" | "html_only"
_LEARNED_PLATFORM_MAX_SIZE = 500
_LEARNED_HTML_PATH: Dict[str, str] = {}  # origin -> winning fallback path template
_LEARNED_HTML_PATH_MAX_SIZE = 500
_RAW_HTTP_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}  # url -> (expiry_ts, response_dict)
_RAW_HTTP_CACHE_MAX_SIZE = 400
_RAW_HTTP_CACHE_TTL = 60.0
_RAW_HTTP_MAX_BODY_BYTES = 2_500_000
_INFLIGHT_FETCHES: Dict[str, asyncio.Future] = {}
DEALER_LATENCY_STATS: Dict[str, float] = {}

def _learn_platform(origin: str, platform: str) -> None:
    if len(_LEARNED_PLATFORM) >= _LEARNED_PLATFORM_MAX_SIZE and origin not in _LEARNED_PLATFORM:
        _LEARNED_PLATFORM.pop(next(iter(_LEARNED_PLATFORM)))
    _LEARNED_PLATFORM[origin] = platform

def _learn_html_path(origin: str, path_tpl: str) -> None:
    if len(_LEARNED_HTML_PATH) >= _LEARNED_HTML_PATH_MAX_SIZE and origin not in _LEARNED_HTML_PATH:
        _LEARNED_HTML_PATH.pop(next(iter(_LEARNED_HTML_PATH)))
    _LEARNED_HTML_PATH[origin] = path_tpl

def _raw_http_cache_get(url: str) -> Optional[Dict[str, Any]]:
    entry = _RAW_HTTP_CACHE.get(url)
    if entry is None:
        return None
    exp, payload = entry
    if exp > time.time():
        return dict(payload)
    _RAW_HTTP_CACHE.pop(url, None)
    return None

def _raw_http_cache_set(url: str, payload: Dict[str, Any], ttl: float = _RAW_HTTP_CACHE_TTL) -> None:
    # Only cache clean 200/404/410 responses with reasonable body sizes — never blocks, timeouts, or 5xx
    status = payload.get("status", 0)
    if payload.get("blocked") or status not in (200, 404, 410):
        return
    if len(payload.get("text") or "") > _RAW_HTTP_MAX_BODY_BYTES:
        return
    now = time.time()
    if len(_RAW_HTTP_CACHE) >= _RAW_HTTP_CACHE_MAX_SIZE:
        expired = [k for k, (e, _) in _RAW_HTTP_CACHE.items() if e <= now]
        for k in expired:
            _RAW_HTTP_CACHE.pop(k, None)
    while len(_RAW_HTTP_CACHE) >= _RAW_HTTP_CACHE_MAX_SIZE:
        _RAW_HTTP_CACHE.pop(next(iter(_RAW_HTTP_CACHE)))
    _RAW_HTTP_CACHE[url] = (now + ttl, dict(payload))

def order_sites_for_speed(sites: List[Dict]) -> List[Dict]:
    """Order sites so fast API dealers and historically fast hosts enter the semaphore first."""
    def _sort_key(s: Dict) -> Tuple[int, float]:
        sid = s.get("id")
        plat = s.get("platform", "auto")
        origin = get_site_origin(s.get("url", ""))
        eff = plat if plat != "auto" else _LEARNED_PLATFORM.get(origin, "auto")
        if eff == "shopify":
            tier = 0
        elif eff in ("woocommerce", "reddit"):
            tier = 1
        elif s.get("custom_search_url"):
            tier = 2
        elif eff in ("html", "html_only"):
            tier = 3
        else:
            tier = 4
        # If we have measured latency, prioritize faster dealers within & across tiers
        lat = DEALER_LATENCY_STATS.get(sid)
        if lat is not None:
            return (0 if lat < 1.5 else (1 if lat < 3.5 else 3), lat)
        return (tier, 5.0)
    return sorted(sites, key=_sort_key)

def _cache_get(key: str) -> Optional[Dict[str, Any]]:
    now = time.time()
    if key in _SEARCH_CACHE:
        if _CACHE_EXPIRY.get(key, 0) > now:
            return dict(_SEARCH_CACHE[key])
        _SEARCH_CACHE.pop(key, None)
        _CACHE_EXPIRY.pop(key, None)
    return None

def _cache_set(key: str, value: Dict[str, Any], ttl: float = 180.0) -> None:
    now = time.time()
    # Prune expired entries whenever cache grows large
    if len(_SEARCH_CACHE) >= _SEARCH_CACHE_MAX_SIZE:
        expired = [k for k, exp in _CACHE_EXPIRY.items() if exp <= now]
        for k in expired:
            _SEARCH_CACHE.pop(k, None)
            _CACHE_EXPIRY.pop(k, None)
    while len(_SEARCH_CACHE) >= _SEARCH_CACHE_MAX_SIZE:
        oldest_key = min(_CACHE_EXPIRY, key=_CACHE_EXPIRY.get)
        _SEARCH_CACHE.pop(oldest_key, None)
        _CACHE_EXPIRY.pop(oldest_key, None)
    _SEARCH_CACHE[key] = value
    _CACHE_EXPIRY[key] = now + ttl

# --- PRE-COMPILED STATIC REGEXES ---
RE_TAGS = re.compile(r"<[^>]+>")
RE_WHITESPACE = re.compile(r"\s+")
RE_SLASH_HYPHEN = re.compile(r'[a-zA-Z0-9]+[/-][a-zA-Z0-9/-]+')
RE_DOTTED = re.compile(r"\b\d{3,4}\.\d{3,4}\b")
RE_MODEL_CODE = re.compile(r"\b(?:\d{4,6}[A-Za-z]{1,4}|[A-Za-z]{1,3}\d{4,6}[A-Za-z]{0,3}|\d{4,6})\b")
RE_PUNCTUATION = re.compile(r'[/\\_\-\.]+')
RE_ALL_PUNCT_SPACE = re.compile(r'[/\\_\-\.\s]+')
RE_PRICE_PATTERNS = re.compile(r'(\$|€|£|¥|￥)\s?[\d,]+(?:\.\d{2})?|([\d,]+)\s?円')
RE_PRICE_WATCHRECON = re.compile(r'\$[\d,]+')

# Translation pre-compiled rules
RAW_TRANSLATIONS = [
    (r'ロレックス', 'Rolex'),
    (r'パテック\s*フィリップ', 'Patek Philippe'),
    (r'オーデマ\s*ピゲ', 'Audemars Piguet'),
    (r'オメガ', 'Omega'),
    (r'カルティエ', 'Cartier'),
    (r'ヴァシュロン\s*コンスタンタン', 'Vacheron Constantin'),
    (r'ランゲ\s*＆\s*ゾーネ|ランゲ\s*アンド\s*ゾーネ', 'A. Lange & Söhne'),
    (r'チューダー', 'Tudor'),
    (r'グランドセイコー', 'Grand Seiko'),
    (r'デイトナ', 'Daytona'),
    (r'サブマリーナー|サブマリーナ', 'Submariner'),
    (r'GMTマスター', 'GMT-Master'),
    (r'エクスプローラー', 'Explorer'),
    (r'デイデイト', 'Day-Date'),
    (r'デイトジャスト', 'Datejust'),
    (r'ヨットマスター', 'Yacht-Master'),
    (r'ミルガウス', 'Milgauss'),
    (r'シードゥエラー', 'Sea-Dweller'),
    (r'エアキング', 'Air-King'),
    (r'スカイドゥエラー', 'Sky-Dweller'),
    (r'ノーチラス', 'Nautilus'),
    (r'アクアノート', 'Aquanaut'),
    (r'カラトラバ', 'Calatrava'),
    (r'ワールドタイム', 'World Time'),
    (r'ロイヤルオーク', 'Royal Oak'),
    (r'スピードマスター', 'Speedmaster'),
    (r'シーマスター', 'Seamaster'),
    (r'タンク', 'Tank'),
    (r'サントス', 'Santos'),
    (r'レベルソ', 'Reverso'),
    (r'チェリーニ', 'Cellini'),
    (r'オイスター\s*パーペチュアル\s*デイト', 'Oyster Perpetual Date'),
    (r'オイスター\s*パーペチュアル', 'Oyster Perpetual'),
    (r'オイスター\s*デイト', 'Oysterdate'),
    (r'スピードキング', 'Speedking'),
    (r'サンダーバード', 'Thunderbird (Turn-O-Graph)'),
    (r'コンビ', 'Two-Tone (Steel & Gold)'),
    (r'ブレス(?:レット)?', 'Bracelet'),
    (r'ダイヤル', 'Dial'),
    (r'ベゼル', 'Bezel'),
    (r'タペストリー', 'Tapestry'),
    (r'シェル', 'Mother of Pearl'),
    (r'リベットブレス', 'Rivet Bracelet'),
    (r'ジュビリーブレス', 'Jubilee Bracelet'),
    (r'オイスターブレス', 'Oyster Bracelet'),
    (r'尾錠', 'Buckle / Clasp'),
    (r'ギャラ(?:ンティ)?(?:カード)?|ギャラ付', 'with Guarantee Card / Papers'),
    (r'冊子', 'Booklet'),
    (r'タグ', 'Hang Tag'),
    (r'ボーイズサイズ|ボーイズ', "Midsize / Boy's"),
    (r'ノンデイト', 'No-Date'),
    (r'オールトリチウム', 'All Tritium'),
    (r'サービスダイヤル', 'Service Dial'),
    (r'国際サービス', 'International Service'),
    (r'修理', 'Service / Repair'),
    (r'明細', 'Receipt / Invoice'),
    (r'ケース', 'Case'),
    (r'未使用品|新品', 'Unworn / Brand New'),
    (r'中古(?:品)?', 'Pre-Owned'),
    (r'極美品|美品', 'Excellent Condition'),
    (r'良品', 'Good Condition'),
    (r'箱\s*保(?:証書)?|箱\s*保証書付|箱・保証書付き', 'Box & Papers'),
    (r'保証書付|保証書あり|保付', 'with Papers / Warranty'),
    (r'箱付|箱あり', 'with Box'),
    (r'自動巻き|自動巻', 'Automatic'),
    (r'手巻き|手巻', 'Manual Wind'),
    (r'クォーツ', 'Quartz'),
    (r'メンズ', "Men's"),
    (r'レディース', "Women's"),
    (r'ユニセックス', 'Unisex'),
    (r'黒文字盤|ブラック文字盤', 'Black Dial'),
    (r'白文字盤|ホワイト文字盤', 'White Dial'),
    (r'青文字盤|ブルー文字盤', 'Blue Dial'),
    (r'銀文字盤|シルバー文字盤', 'Silver Dial'),
    (r'緑文字盤|グリーン文字盤', 'Green Dial'),
    (r'文字盤', 'Dial'),
    (r'ステンレススチール|ステンレス|(?-i:\bSS\b)', 'Stainless Steel'),
    (r'イエローゴールド|(?-i:\bYG\b)', 'Yellow Gold'),
    (r'ホワイトゴールド|(?-i:\bWG\b)', 'White Gold'),
    (r'ピンクゴールド|ローズゴールド|(?-i:\b(?:PG|RG)\b)', 'Rose Gold'),
    (r'プラチナ|(?-i:\bPT\b)', 'Platinum'),
    (r'無垢', 'Solid Gold'),
    (r'年式|年製|年', ' Year '),
    (r'\bungetragen\b', 'Unworn'),
    (r'\bsehr gut\b', 'Very Good'),
    (r'\bgut\b', 'Good'),
    (r'\bmit box und papieren\b', 'Box & Papers'),
    (r'\bmit box\b', 'with Box'),
    (r'\bmit papieren\b', 'with Papers'),
    (r'\bweißgold\b', 'White Gold'),
    (r'\bgelbgold\b', 'Yellow Gold'),
    (r'\broségold\b', 'Rose Gold'),
    (r'\bedelstahl\b', 'Stainless Steel'),
    (r'\bautomatik\b', 'Automatic'),
    (r'\bhandaufzug\b', 'Manual Wind'),
]

COMPILED_TRANSLATIONS = [(re.compile(p, re.IGNORECASE), repl) for p, repl in RAW_TRANSLATIONS]

# --- LRU CACHED DYNAMIC REGEX COMPILERS ---
@functools.lru_cache(maxsize=2048)
def get_digit_boundary_regex(token: str) -> re.Pattern:
    return re.compile(r'(?<!\d)' + re.escape(token) + r'(?!\d)', re.IGNORECASE)

@functools.lru_cache(maxsize=2048)
def get_word_boundary_regex(token: str) -> re.Pattern:
    return re.compile(r'\b' + re.escape(token) + r'\b', re.IGNORECASE)

def clean_text(text: str) -> str:
    if not text:
        return ""
    text = RE_TAGS.sub(" ", text)
    return RE_WHITESPACE.sub(" ", text).strip()

# --- CURRENCY CONVERSION & LIVE FX ENGINE ---
EXCHANGE_RATES: Dict[str, float] = {
    "JPY": 0.0063,  # Fallback: 1 JPY in USD
    "EUR": 1.09,    # Fallback: 1 EUR in USD
    "GBP": 1.31,    # Fallback: 1 GBP in USD
    "CHF": 1.19,    # Fallback: 1 CHF in USD
    "CAD": 0.70,    # Fallback: 1 CAD in USD
    "AUD": 0.66,    # Fallback: 1 AUD in USD
}
_FX_LAST_REFRESH: float = 0.0
_FX_TTL_SECONDS: float = 43200.0  # 12 hours

KNOWN_SITE_CURRENCIES: Dict[str, str] = {
    "acollectedman.com": "GBP",
    "theluxurywatchcompany.com": "GBP",
    "watchclub.com": "GBP",
    "kame-kichi.com": "JPY",
    "watchnian.com": "JPY",
}

def infer_site_currency(url: str, explicit_currency: Optional[str] = None) -> str:
    if explicit_currency and explicit_currency.strip():
        return explicit_currency.strip().upper()
    netloc = urllib.parse.urlparse(url).netloc.lower()
    for dom, cur in KNOWN_SITE_CURRENCIES.items():
        if dom in netloc:
            return cur
    if netloc.endswith(".co.uk") or netloc.endswith(".uk"):
        return "GBP"
    if netloc.endswith(".jp"):
        return "JPY"
    if netloc.endswith((".de", ".fr", ".it", ".nl", ".es", ".eu")):
        return "EUR"
    if netloc.endswith(".ch"):
        return "CHF"
    if netloc.endswith(".ca"):
        return "CAD"
    if netloc.endswith(".com.au") or netloc.endswith(".au"):
        return "AUD"
    return "USD"

async def refresh_exchange_rates(force: bool = False) -> Dict[str, float]:
    global _FX_LAST_REFRESH
    now = time.time()
    if not force and _FX_LAST_REFRESH and (now - _FX_LAST_REFRESH) < _FX_TTL_SECONDS:
        return dict(EXCHANGE_RATES)
    try:
        client = get_async_client()
        resp = await client.get("https://open.er-api.com/v6/latest/USD", timeout=5.0)
        if resp.status_code == 200:
            rates = resp.json().get("rates", {})
            updated = {}
            for code in list(EXCHANGE_RATES.keys()):
                usd_to_code = rates.get(code)
                if usd_to_code and float(usd_to_code) > 0:
                    EXCHANGE_RATES[code] = round(1.0 / float(usd_to_code), 6)
                    updated[code] = EXCHANGE_RATES[code]
            if updated:
                _FX_LAST_REFRESH = now
                logger.info(f"Refreshed live FX rates (to USD): {updated}")
    except Exception as e:
        logger.warning(f"Using fallback FX rates (live fetch failed: {e})")
    return dict(EXCHANGE_RATES)

def format_shopify_price(price_val: Any, currency: str = "USD") -> str:
    if not price_val:
        return "Inquire"
    try:
        amount = float(price_val)
    except (TypeError, ValueError):
        return "Inquire"
    if amount <= 0:
        return "Inquire"
    cur = (currency or "USD").upper()
    if cur == "GBP":
        return convert_currency_to_usd(f"£{amount:,.0f}")
    if cur == "EUR":
        return convert_currency_to_usd(f"€{amount:,.0f}")
    if cur == "JPY":
        return convert_currency_to_usd(f"¥{amount:,.0f}")
    if cur in ("CHF", "CAD", "AUD"):
        return convert_currency_to_usd(f"{cur} {amount:,.0f}")
    return f"${amount:,.2f}"

def convert_currency_to_usd(price_str: str) -> str:
    if not price_str or price_str == "Inquire" or "inquire" in price_str.lower():
        return "Inquire"
    
    clean_p = price_str.strip()
    if "USD (" in clean_p:
        return clean_p
    
    if any(sym in clean_p for sym in ["¥", "￥", "円"]):
        digits = re.sub(r'[^\d]', '', clean_p)
        if digits:
            usd = int(round(int(digits) * EXCHANGE_RATES["JPY"]))
            return f"${usd:,} USD ({clean_p})"
            
    if "€" in clean_p or "eur" in clean_p.lower():
        num_str = re.sub(r'[^\d,\.]', '', clean_p)
        num_str = num_str.replace('.', '').replace(',', '.') if (',' in num_str and '.' in num_str) or (',' in num_str and len(num_str.split(',')[-1]) == 2) else num_str.replace(',', '')
        try:
            usd = int(round(float(num_str) * EXCHANGE_RATES["EUR"]))
            return f"${usd:,} USD ({clean_p})"
        except ValueError:
            pass

    if "£" in clean_p or "gbp" in clean_p.lower():
        num_str = re.sub(r'[^\d\.]', '', clean_p.replace(',', ''))
        try:
            usd = int(round(float(num_str) * EXCHANGE_RATES["GBP"]))
            return f"${usd:,} USD ({clean_p})"
        except ValueError:
            pass

    if "chf" in clean_p.lower():
        num_str = re.sub(r'[^\d\.]', '', clean_p.replace(',', '').replace("'", ""))
        try:
            usd = int(round(float(num_str) * EXCHANGE_RATES["CHF"]))
            return f"${usd:,} USD ({clean_p})"
        except ValueError:
            pass

    if "cad" in clean_p.lower() or "c$" in clean_p.lower():
        num_str = re.sub(r'[^\d\.]', '', clean_p.replace(',', ''))
        try:
            usd = int(round(float(num_str) * EXCHANGE_RATES["CAD"]))
            return f"${usd:,} USD ({clean_p})"
        except ValueError:
            pass

    if "aud" in clean_p.lower() or "a$" in clean_p.lower():
        num_str = re.sub(r'[^\d\.]', '', clean_p.replace(',', ''))
        try:
            usd = int(round(float(num_str) * EXCHANGE_RATES["AUD"]))
            return f"${usd:,} USD ({clean_p})"
        except ValueError:
            pass

    return clean_p

@functools.lru_cache(maxsize=4096)
def translate_to_english(text: str) -> str:
    if not text:
        return ""
    translated = text
    for pattern_re, replacement in COMPILED_TRANSLATIONS:
        translated = pattern_re.sub(replacement, translated)
    return RE_WHITESPACE.sub(" ", translated).strip()

SEARCH_STOP_WORDS = {"the", "and", "for", "with", "watch", "watches", "timepiece", "luxury", "mens", "womens"}

@functools.lru_cache(maxsize=1024)
def get_site_origin(url: str) -> str:
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return url.rstrip("/")

@functools.lru_cache(maxsize=1024)
def _extract_reference_tokens_cached(q_clean: str) -> Tuple[str, ...]:
    tokens = []
    
    # 1. Compound references (e.g. 126518LN-0004, 4200H/222A-B934, 5711/1A-010)
    # Keep the full reference and ONLY the primary root prefix (parts[0]);
    # exclude trailing dial/bracelet suffixes like '0004' or '001' so they cannot match unrelated watches.
    slash_hyphen_match = RE_SLASH_HYPHEN.findall(q_clean)
    masked_q = q_clean
    for m in slash_hyphen_match:
        m_low = m.lower()
        tokens.append(m_low)
        parts = [p for p in re.split(r'[/-]', m_low) if p]
        if parts and len(parts[0]) >= 3:
            root = parts[0]
            tokens.append(root)
            spaced = re.sub(r'^(\d+)([a-z]+)$', r'\1 \2', root)
            if spaced != root:
                tokens.append(spaced)
            pure_digits = re.sub(r'[^0-9]', '', root)
            if len(pure_digits) >= 5 and pure_digits != root:
                tokens.append(pure_digits)
        masked_q = masked_q.replace(m, " ")

    # 2. Dotted references (e.g. 405.035)
    dotted_matches = RE_DOTTED.findall(masked_q)
    for dm in dotted_matches:
        tokens.append(dm)
        tokens.append(dm.replace('.', ' '))
        tokens.append(dm.replace('.', '-'))
        tokens.append(dm.replace('.', ''))

    # 3. Standalone alphanumeric or numeric model codes (from non-compound portions)
    ref_matches = RE_MODEL_CODE.findall(masked_q)
    for rm in ref_matches:
        if len(rm) >= 3:
            rm_low = rm.lower()
            tokens.append(rm_low)
            spaced = re.sub(r'^(\d+)([a-z]+)$', r'\1 \2', rm_low)
            if spaced != rm_low:
                tokens.append(spaced)
            pure_digits = re.sub(r'[^0-9]', '', rm_low)
            if len(pure_digits) >= 5 and pure_digits != rm_low:
                tokens.append(pure_digits)

    seen = set()
    result = []
    for t in tokens:
        if t not in seen and len(t) >= 3:
            seen.add(t)
            result.append(t)
    return tuple(result)

def extract_reference_tokens(query: str) -> List[str]:
    return list(_extract_reference_tokens_cached(query.strip()))

def get_best_dealer_query(query: str) -> str:
    q_clean = query.strip()
    tokens = extract_reference_tokens(q_clean)
    if not tokens:
        return q_clean
    
    # Priority 1: Alphanumeric model code without delimiters (e.g. 126518ln, 5231g, 4200h)
    for t in tokens:
        if "/" not in t and "-" not in t and "." not in t and " " not in t and not t.isdigit() and len(t) >= 4:
            return t.upper()
            
    # Priority 2: Dotted reference (e.g. 405.035)
    for t in tokens:
        if "." in t:
            return t.upper()
            
    # Priority 3: Pure digit reference >= 4 chars (e.g. 78086, 5711)
    for t in tokens:
        if "/" not in t and "-" not in t and "." not in t and " " not in t and len(t) >= 4:
            return t.upper()
            
    return tokens[0].upper()

@functools.lru_cache(maxsize=1024)
def _extract_query_brands_cached(q_low: str) -> Tuple[str, ...]:
    found_brands = []
    
    for brand, synonyms in KNOWN_BRANDS.items():
        if any(get_word_boundary_regex(syn).search(q_low) for syn in synonyms):
            found_brands.append(brand)
            
    if not found_brands:
        for ref_prefix, brand in KNOWN_REF_BRANDS.items():
            if ref_prefix in q_low:
                found_brands.append(brand)
                break
                
    return tuple(found_brands)

def extract_query_brands(query: str) -> List[str]:
    return list(_extract_query_brands_cached(query.lower()))

def normalize_watch_query(query: str) -> List[str]:
    q_clean = clean_text(query)
    variations = [q_clean]
    
    tokens = extract_reference_tokens(q_clean)
    for tok in tokens:
        if tok not in variations and tok.lower() != q_clean.lower():
            variations.append(tok)
            
    no_punct = RE_PUNCTUATION.sub(' ', q_clean).strip()
    if no_punct not in variations:
        variations.append(no_punct)
        
    no_space = RE_ALL_PUNCT_SPACE.sub('', q_clean).strip()
    if no_space not in variations:
        variations.append(no_space)
        
    seen = set()
    ordered = []
    for v in variations:
        v_low = v.lower()
        if v_low not in seen and len(v) > 1:
            seen.add(v_low)
            ordered.append(v)
            
    return ordered

def calculate_match_score(query: str, title: str, description: str = "", url: str = "") -> float:
    q = query.lower().strip()
    title_clean = title.lower().strip()
    clean_url_path = url.split("?")[0].lower() if url else ""
    
    if not title_clean or len(title_clean) < 4:
        return 0.0
    if any(nav in title_clean for nav in ["back to", "search results", "brand selection", "all watches", "open internal link", "current window"]):
        return 0.0
        
    primary_text = f"{title_clean} {clean_url_path}"
    
    # 1. Brand Consistency Validation
    query_brands = extract_query_brands(query)
    if query_brands:
        for opposing_brand, syns in KNOWN_BRANDS.items():
            if opposing_brand not in query_brands:
                if any(get_word_boundary_regex(syn).search(primary_text) for syn in syns):
                    has_target_brand = any(any(get_word_boundary_regex(ts).search(primary_text) for ts in KNOWN_BRANDS.get(qb, [])) for qb in query_brands)
                    if not has_target_brand:
                        return 0.0

    # 2. Strict Reference Boundary Verification
    ref_tokens = extract_reference_tokens(query)
    if ref_tokens:
        has_ref_match = False
        for rt in ref_tokens:
            rt_low = rt.lower()
            if rt_low.isdigit():
                if get_digit_boundary_regex(rt_low).search(primary_text):
                    has_ref_match = True
                    break
            else:
                if get_word_boundary_regex(rt_low).search(primary_text) or rt_low in clean_url_path:
                    has_ref_match = True
                    break
                if "." in rt_low and (
                    get_word_boundary_regex(rt_low.replace(".", "-")).search(primary_text)
                    or get_word_boundary_regex(rt_low.replace(".", " ")).search(primary_text)
                    or get_word_boundary_regex(rt_low.replace(".", "")).search(primary_text)
                ):
                    has_ref_match = True
                    break
        if not has_ref_match:
            return 0.0

    if q in primary_text:
        return 1.0

    cleaned_q = RE_PUNCTUATION.sub(' ', q).strip()
    if cleaned_q and cleaned_q in primary_text:
        return 0.98

    if ref_tokens:
        for rt in ref_tokens:
            rt_low = rt.lower()
            if rt_low.isdigit():
                if get_digit_boundary_regex(rt_low).search(primary_text):
                    return 0.95
            else:
                if get_word_boundary_regex(rt_low).search(primary_text) or rt_low in clean_url_path:
                    return 0.95
        return 0.0

    # 3. Keyword-Only Query Scoring (e.g. "Rolex Submariner", "Patek Nautilus")
    query_words = [w for w in re.findall(r'[a-z0-9]+', cleaned_q) if len(w) >= 2 and w not in SEARCH_STOP_WORDS]
    if query_words:
        matched_words = sum(1 for w in query_words if get_word_boundary_regex(w).search(primary_text))
        ratio = matched_words / len(query_words)
        if matched_words == len(query_words):
            return 0.92
        if len(query_words) >= 2 and ratio >= 0.75:
            return 0.78

    return 0.0


# --- HIGH-PERFORMANCE ASYNC NETWORKING LAYER ---

def _detect_bot_block(status_code: int, headers: Any, body_preview: str) -> Optional[str]:
    cf_mitigated = (headers.get("cf-mitigated") or "").lower()
    amzn_waf = (headers.get("x-amzn-waf-action") or "").lower()
    set_cookie = (headers.get("set-cookie") or "").lower()
    body_low = (body_preview or "")[:1200].lower()
    if cf_mitigated == "challenge" or any(
        sig in body_low
        for sig in ("verifying your connection", "just a moment...", "cf-browser-verification", "attention required! | cloudflare")
    ):
        return "Cloudflare bot challenge"
    if amzn_waf == "challenge" or (status_code == 202 and (not body_low.strip() or "pow_challenge" in body_low or "pow_trace=" in set_cookie or "xf_is_suspected_bot" in set_cookie)):
        return "Bot verification challenge (HTTP 202)"
    if status_code == 403:
        return "Access blocked (HTTP 403)"
    if status_code == 429:
        return "Rate limited (HTTP 429)"
    return None

async def _fetch_url_uncached(url: str, timeout: float = 6.5, retries: int = 2) -> Dict[str, Any]:
    client = get_async_client()
    last_err: Optional[Exception] = None
    last_error_type = "error"
    
    parsed = urllib.parse.urlparse(url)
    custom_headers = {
        "Referer": f"{parsed.scheme}://{parsed.netloc}/"
    }
    if "suggest.json" in url or "json" in url:
        custom_headers["Accept"] = "application/json, text/javascript, */*; q=0.01"
        custom_headers["X-Requested-With"] = "XMLHttpRequest"
        
    for attempt in range(retries):
        try:
            resp = await client.get(url, headers=custom_headers, timeout=timeout)
            c_type = resp.headers.get("Content-Type", "").lower()
            block_reason = _detect_bot_block(resp.status_code, resp.headers, resp.text)

            # Retry plain rate-limit 429 once; short-circuit Cloudflare challenges and 403 immediately
            if resp.status_code == 429 and block_reason == "Rate limited (HTTP 429)" and attempt < retries - 1:
                await asyncio.sleep(0.4 * (attempt + 1))
                continue

            result = {
                "status": resp.status_code,
                "text": resp.text,
                "url": str(resp.url),
                "content_type": c_type,
                "blocked": bool(block_reason),
                "block_reason": block_reason,
                "error_type": "blocked" if block_reason else None,
            }
            _raw_http_cache_set(url, result)
            return result
        except httpx.TimeoutException as e:
            last_err = e
            last_error_type = "timeout"
            # Don't double-wait on a full read timeout; a single timeout already waited the full budget
            break
        except Exception as e:
            last_err = e
            last_error_type = "error"
            if attempt < retries - 1:
                await asyncio.sleep(0.15)
            
    return {
        "status": 0,
        "text": "",
        "blocked": False,
        "block_reason": None,
        "error_type": last_error_type,
        "error": "Request timed out" if last_error_type == "timeout" else str(last_err),
    }


async def fetch_url_async(url: str, timeout: float = 6.5, retries: int = 2) -> Dict[str, Any]:
    # 1. Short-TTL raw URL cache (so e.g. 5230G-001 and 5230G-014 share one dealer fetch)
    cached = _raw_http_cache_get(url)
    if cached is not None:
        return cached

    # 2. In-flight request coalescing (prevents duplicate concurrent fetches when batch searches overlap)
    inflight = _INFLIGHT_FETCHES.get(url)
    if inflight is not None and not inflight.done():
        try:
            res = await asyncio.shield(inflight)
            return dict(res)
        except asyncio.CancelledError:
            # If the primary caller was cancelled (not us), fall through and fetch directly
            if asyncio.current_task() and asyncio.current_task().cancelling():
                raise
        except Exception:
            pass

    loop = asyncio.get_running_loop()
    fut: asyncio.Future = loop.create_future()
    _INFLIGHT_FETCHES[url] = fut
    try:
        res = await _fetch_url_uncached(url, timeout=timeout, retries=retries)
        if not fut.done():
            fut.set_result(res)
        return res
    except BaseException as exc:
        if not fut.done():
            if isinstance(exc, asyncio.CancelledError):
                fut.cancel()
            else:
                fut.set_exception(exc)
        raise
    finally:
        if _INFLIGHT_FETCHES.get(url) is fut:
            _INFLIGHT_FETCHES.pop(url, None)


def _record_fetch_meta(resp: Dict[str, Any], meta: Optional[Dict[str, Any]]) -> None:
    if meta is None:
        return
    meta["http_status"] = resp.get("status", 0)
    if resp.get("blocked"):
        meta["blocked"] = True
        meta["block_reason"] = resp.get("block_reason") or "Blocked by firewall"
    elif resp.get("error_type") == "timeout":
        meta.setdefault("error_type", "timeout")
        meta.setdefault("error", resp.get("error") or "Request timed out")
    elif resp.get("error_type") == "error":
        meta.setdefault("error_type", "error")
        meta.setdefault("error", resp.get("error") or "Connection error")


async def search_shopify_async(
    base_url: str,
    query: str,
    original_query: str = "",
    timeout: float = 4.5,
    currency: Optional[str] = None,
    meta: Optional[Dict[str, Any]] = None,
    try_html_fallback: bool = True,
) -> List[Dict]:
    target_q = original_query or query
    origin = get_site_origin(base_url)
    site_currency = infer_site_currency(origin, currency)
    clean_param = re.sub(r'[/\_]+', ' ', query).strip()
    encoded_q = urllib.parse.quote(clean_param)

    # Method 1: Async Suggest API
    suggest_url = f"{origin}/search/suggest.json?q={encoded_q}&resources[type]=product"
    resp = await fetch_url_async(suggest_url, timeout=timeout)
    _record_fetch_meta(resp, meta)
    if resp.get("blocked"):
        return []

    if resp.get("status") == 200 and "json" in resp.get("content_type", ""):
        try:
            data = json_loads(resp["text"])
            raw_prods = data.get("resources", {}).get("results", {}).get("products", [])
            if meta is not None:
                meta["shopify_api_ok"] = True
            products = []
            seen_handles = set()
            for p in raw_prods:
                title = p.get("title", "")
                handle = p.get("handle", "")
                if handle in seen_handles:
                    continue
                url_suffix = p.get("url", "")
                product_url = urllib.parse.urljoin(origin, url_suffix) if url_suffix else origin
                price_str = format_shopify_price(p.get("price"), site_currency)
                img = p.get("image", "") or (p.get("featured_image") or {}).get("url", "")
                if img and img.startswith("//"):
                    img = "https:" + img
                trans_title = translate_to_english(title)
                vendor = (p.get("vendor") or "").strip()
                scoring_title = f"{vendor} {trans_title}" if vendor and vendor.lower() not in trans_title.lower() else trans_title
                score = calculate_match_score(target_q, scoring_title, p.get("body", ""), product_url)
                if score >= 0.70:
                    seen_handles.add(handle)
                    products.append({
                        "title": trans_title,
                        "price": price_str,
                        "url": product_url,
                        "image": img,
                        "vendor": vendor,
                        "score": round(score, 2),
                        "source": "Shopify API"
                    })
            return products
        except Exception:
            pass

    # Method 2: HTML Search fallback (only when explicitly Shopify; 'auto' sites fall through to WooCommerce/general)
    if try_html_fallback and (resp.get("status") in (404, 0) or "json" not in resp.get("content_type", "")):
        if resp.get("error_type") == "timeout":
            return []
        html_url = f"{origin}/search?q={encoded_q}&type=product"
        return await scrape_html_search_async(origin, html_url, target_q, timeout=timeout, meta=meta)
        
    return []


async def search_woocommerce_async(
    base_url: str,
    query: str,
    original_query: str = "",
    timeout: float = 4.5,
    currency: Optional[str] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> List[Dict]:
    """Query the public WooCommerce Store API (/wp-json/wc/store/v1/products) for exact prices, currencies, and photos."""
    target_q = original_query or query
    origin = get_site_origin(base_url)
    fallback_currency = infer_site_currency(origin, currency)
    clean_param = re.sub(r'[/\_]+', ' ', query).strip()
    encoded_q = urllib.parse.quote(clean_param)

    wc_url = f"{origin}/wp-json/wc/store/v1/products?search={encoded_q}&per_page=15"
    resp = await fetch_url_async(wc_url, timeout=timeout)
    _record_fetch_meta(resp, meta)
    if resp.get("blocked"):
        return []

    if resp.get("status") == 200 and "json" in resp.get("content_type", ""):
        try:
            raw_prods = json_loads(resp["text"])
            if not isinstance(raw_prods, list):
                return []
            if meta is not None:
                meta["woocommerce_api_ok"] = True

            products = []
            seen_urls = set()
            for p in raw_prods:
                if not isinstance(p, dict):
                    continue
                raw_name = p.get("name") or ""
                title = clean_text(html_lib.unescape(raw_name))
                if not title:
                    continue
                product_url = p.get("permalink") or origin
                if product_url in seen_urls:
                    continue

                # Extract exact price + currency from WooCommerce Store API 'prices' object
                price_str = "Inquire"
                prices = p.get("prices") or {}
                raw_minor_price = prices.get("price") or prices.get("regular_price") or ""
                wc_currency = (prices.get("currency_code") or fallback_currency or "USD").upper()
                try:
                    minor_unit = int(prices.get("currency_minor_unit", 2))
                except (TypeError, ValueError):
                    minor_unit = 2

                if raw_minor_price and str(raw_minor_price).isdigit() and int(raw_minor_price) > 0:
                    amount = int(raw_minor_price) / (10 ** minor_unit)
                    price_str = format_shopify_price(amount, wc_currency)
                elif p.get("price_html"):
                    pm = RE_PRICE_PATTERNS.search(clean_text(html_lib.unescape(p["price_html"])))
                    if pm:
                        price_str = convert_currency_to_usd(pm.group(0).strip())

                # High-resolution primary product image
                images = p.get("images") or []
                img = ""
                if isinstance(images, list) and images and isinstance(images[0], dict):
                    img = images[0].get("src") or images[0].get("thumbnail") or ""
                    if img and img.startswith("//"):
                        img = "https:" + img

                trans_title = translate_to_english(title)
                brands = p.get("brands") or []
                vendor = ""
                if isinstance(brands, list) and brands and isinstance(brands[0], dict):
                    vendor = (brands[0].get("name") or "").strip()

                scoring_title = f"{vendor} {trans_title}" if vendor and vendor.lower() not in trans_title.lower() else trans_title
                desc = clean_text(html_lib.unescape(p.get("short_description") or ""))
                score = calculate_match_score(target_q, scoring_title, desc, product_url)
                if score >= 0.70:
                    seen_urls.add(product_url)
                    products.append({
                        "title": trans_title[:140],
                        "price": price_str,
                        "url": product_url,
                        "image": img,
                        "vendor": vendor,
                        "score": round(score, 2),
                        "source": "WooCommerce API"
                    })
            return products
        except Exception:
            pass

    return []


def _html_might_match(html: str, query: str) -> bool:
    """Fast O(n) raw-HTML substring pre-filter that skips BeautifulSoup on non-matching pages."""
    if not html:
        return False
    html_low = html.lower()
    ref_tokens = extract_reference_tokens(query)
    if ref_tokens:
        # Reference codes (e.g. 126518ln, 5231g, 78086, 405.035) appear in ASCII even on Japanese/German sites
        for tok in ref_tokens:
            if tok.lower() in html_low:
                return True
            if "." in tok and (tok.replace(".", "-") in html_low or tok.replace(".", "") in html_low):
                return True
        return False

    # Keyword-only query: bypass pre-filter on Japanese/German pages so translations still run
    if any(ord(ch) > 127 for ch in html[:8000]):
        return True
    cleaned_q = RE_PUNCTUATION.sub(" ", query.lower()).strip()
    words = [w for w in re.findall(r"[a-z0-9]+", cleaned_q) if len(w) >= 3 and w not in SEARCH_STOP_WORDS]
    if not words:
        return True
    return any(w in html_low for w in words)


_NO_RESULT_HEADING_MARKERS = (
    "no results",
    "didn't find",
    "did not find",
    "0 results",
    "nothing found",
    "no products",
    "no items found",
    "search results for",
    "showing results for",
    "you searched for",
    "sorry, no",
)


def _extract_1stdibs_products(html: str, final_url: str, query: str) -> List[Dict]:
    """Fast regex/JSON extractor for 1stDibs search pages with exact USD prices, photos, and sold filtering."""
    url_map: Dict[str, str] = {}
    for m in re.finditer(r'href="(/jewelry/watches/[^"]*/id-(j_\d+)/?)"', html):
        url_map.setdefault(m.group(2), "https://www.1stdibs.com" + m.group(1))
    for m in re.finditer(r'href="(/[^"]*/id-(j_\d+)/?)"', html):
        url_map.setdefault(m.group(2), "https://www.1stdibs.com" + m.group(1))

    products: List[Dict] = []
    seen_ids = set()
    for m in re.finditer(
        r'"isSold":(true|false)[^\{]{0,160}"ecommerceTrackingParams":\{(.*?)"convertedAmounts":\{([^}]*)\}',
        html,
    ):
        is_sold = (m.group(1) == "true")
        if is_sold:
            continue
        block = m.group(2)
        conv = m.group(3)
        id_m = re.search(r'"id":"([^"]+)"', block)
        name_m = re.search(r'"name":"((?:[^"\\]|\\.)*)"', block)
        if not (id_m and name_m):
            continue
        item_id = id_m.group(1)
        if item_id in seen_ids:
            continue
        try:
            title = json.loads(f'"{name_m.group(1)}"')
        except Exception:
            title = name_m.group(1)
        title = RE_WHITESPACE.sub(" ", title).strip()
        p_url = url_map.get(item_id) or final_url
        score = calculate_match_score(query, title, "", p_url)
        if score < 0.70:
            continue

        usd_m = re.search(r'"USD":([0-9.]+)', conv)
        price_m = re.search(r'"price":([0-9.]+)', block)
        usd_val = 0.0
        try:
            if usd_m:
                usd_val = float(usd_m.group(1))
            elif price_m:
                usd_val = float(price_m.group(1))
        except ValueError:
            usd_val = 0.0
        price_str = format_shopify_price(usd_val, "USD") if usd_val > 0 else "Inquire"

        num_id = item_id.split("_")[-1]
        img_m = re.search(
            rf'https://a\.1stdibscdn\.com/[^"\'\s<>\\]*{re.escape(num_id)}[^"\'\s<>\\]*?\.(?:jpe?g|png|webp)',
            html,
        )
        img_url = img_m.group(0) if img_m else ""

        seen_ids.add(item_id)
        products.append({
            "title": title[:140],
            "url": p_url,
            "price": price_str,
            "image": img_url,
            "score": round(score, 2),
            "source": "1stDibs",
        })
        if len(products) >= 15:
            break

    return products


def _parse_html_products_lxml(base_url: str, final_url: str, html: str, query: str) -> List[Dict]:
    """Direct C-level lxml.html parser (4x-8x faster and far lower memory than BeautifulSoup)."""
    try:
        doc = lxml_html.fromstring(html)
    except Exception:
        return []

    products: List[Dict] = []
    seen_urls = set()

    # 1. Specialized Parser for WatchRecon (extracts exact .priceInfo + img.thumb from .galleryItemContainer)
    if "watchrecon.com" in base_url:
        for card in _XP_WATCHRECON_CARDS(doc):
            links = _XP_WATCHRECON_LINK(card) or _XP_FIRST_ANCHOR(card)
            if not links:
                continue
            a = links[0]
            href = a.get("href") or ""
            title_text = (a.get("title") or _lxml_text(a, " ")).strip()
            if len(title_text) <= 8 or title_text.lower().startswith("query:"):
                continue
            p_url = urllib.parse.urljoin(base_url, href)
            if p_url in seen_urls or p_url.rstrip("/") == "https://www.watchrecon.com":
                continue
            trans_title = translate_to_english(title_text)
            score = calculate_match_score(query, trans_title, "", p_url)
            if score < 0.70:
                continue
            price = "Inquire"
            p_els = _XP_WATCHRECON_PRICE(card)
            if p_els:
                p_txt = _lxml_text(p_els[0], " ").strip()
                pm = RE_PRICE_PATTERNS.search(p_txt) or RE_PRICE_WATCHRECON.search(p_txt)
                if pm:
                    price = convert_currency_to_usd(pm.group(0).strip())
            if price == "Inquire":
                pm = RE_PRICE_PATTERNS.search(title_text) or RE_PRICE_WATCHRECON.search(title_text)
                if pm:
                    price = convert_currency_to_usd(pm.group(0).strip())
            img_url = ""
            imgs = _XP_FIRST_IMG(card)
            if imgs:
                src = imgs[0].get("src") or ""
                if src and not src.startswith("data:"):
                    img_url = urllib.parse.urljoin(base_url, src)
            seen_urls.add(p_url)
            products.append({
                "title": trans_title[:140],
                "url": p_url,
                "price": price,
                "image": img_url,
                "score": round(score, 2),
            })
            if len(products) >= 15:
                break
        return products

    # 2. General / Japanese / Custom Dealer Extraction
    items = []
    for xp in _XP_SPECIFIC_CARDS:
        found = xp(doc)
        if len(found) >= 1:
            items = found
            break

    if not items:
        for xp in _XP_GENERIC_CARDS:
            found = xp(doc)
            if len(found) >= 2:
                items = found
                break

    if not items:
        items = [
            el for el in _XP_FALLBACK_CONTAINERS(doc)
            if _RE_FALLBACK_CARD_CLASS.search(el.get("class") or "")
        ]

    for item in items[:40]:
        a_list = _XP_FIRST_ANCHOR(item)
        if not a_list:
            continue
        a_tag = a_list[0]
        href = a_tag.get("href") or ""
        if not href or href.startswith("javascript:") or href == "#":
            continue
        p_url = urllib.parse.urljoin(base_url, href)
        if p_url in seen_urls:
            continue

        title = ""
        for heading in _XP_HEADINGS(item):
            h_text = _lxml_text(heading, "")
            if len(h_text) > 8:
                title = h_text
                break
        if not title:
            title = a_tag.get("title") or _lxml_text(a_tag, "")

        if not title or len(title) < 5 or "add to cart" in title.lower():
            continue

        title = RE_WHITESPACE.sub(" ", title).strip()
        trans_title = translate_to_english(title)
        text = _lxml_text(item, " ")

        score = calculate_match_score(query, trans_title, text, p_url)
        if score < 0.70:
            continue

        price = "Inquire"
        price_match = RE_PRICE_PATTERNS.search(text + " " + title)
        if price_match:
            price = convert_currency_to_usd(price_match.group(0).strip())

        img_url = ""
        imgs = _XP_FIRST_IMG(item)
        if imgs:
            img = imgs[0]
            src = img.get("src") or img.get("data-src") or img.get("data-lazy") or (img.get("srcset") or "").split(",")[0].split(" ")[0]
            if src and not src.startswith("data:"):
                img_url = urllib.parse.urljoin(base_url, src)

        seen_urls.add(p_url)
        products.append({
            "title": trans_title[:140],
            "url": p_url,
            "price": price,
            "image": img_url,
            "score": round(score, 2),
        })
        if len(products) >= 15:
            return products

    # 3. Single Product Page Extraction (e.g. WooCommerce ?s=...&post_type=product redirecting to single watch)
    if not products:
        h1s = _XP_FIRST_H1(doc)
        if h1s:
            h1_title = RE_WHITESPACE.sub(" ", _lxml_text(h1s[0], " ")).strip()
            h1_low = h1_title.lower()
            is_no_result_heading = any(marker in h1_low for marker in _NO_RESULT_HEADING_MARKERS)
            if h1_title and len(h1_title) >= 5 and not is_no_result_heading:
                trans_h1 = translate_to_english(h1_title)
                h1_score = calculate_match_score(query, trans_h1, "", final_url)
                if h1_score >= 0.70:
                    price = "Inquire"
                    mp = _XP_META_PRICE(doc)
                    mc = _XP_META_CURR(doc)
                    if mp and mp[0]:
                        price = format_shopify_price(
                            mp[0],
                            mc[0] if mc and mc[0] else infer_site_currency(base_url),
                        )
                    else:
                        price_els = _XP_SINGLE_PRICE(doc)
                        if price_els:
                            pm = RE_PRICE_PATTERNS.search(_lxml_text(price_els[0], " "))
                            if pm:
                                price = convert_currency_to_usd(pm.group(0).strip())
                    img_url = ""
                    og = _XP_OG_IMAGE(doc)
                    if og and og[0]:
                        img_url = urllib.parse.urljoin(base_url, og[0])
                    products.append({
                        "title": trans_h1[:140],
                        "url": final_url,
                        "price": price,
                        "image": img_url,
                        "score": round(h1_score, 2),
                    })

    # 4. Fallback to direct anchor links
    if not products:
        for a in _XP_ALL_ANCHORS(doc):
            txt = _lxml_text(a, " ")
            if len(txt) <= 10:
                continue
            p_url = urllib.parse.urljoin(base_url, a.get("href") or "")
            if p_url in seen_urls:
                continue
            p_low = p_url.lower()
            if any(ext in p_low for ext in (".html", "/item", "/goods", "/product", "/shop", "/watch", "/watches")):
                trans_txt = translate_to_english(txt)
                score = calculate_match_score(query, trans_txt, "", p_url)
                if score >= 0.70:
                    price_match = RE_PRICE_PATTERNS.search(txt)
                    price = convert_currency_to_usd(price_match.group(0).strip()) if price_match else "Inquire"
                    seen_urls.add(p_url)
                    products.append({
                        "title": trans_txt[:140],
                        "url": p_url,
                        "price": price,
                        "image": "",
                        "score": round(score, 2),
                    })
                    if len(products) >= 15:
                        break

    return products[:15]


def _parse_html_products_sync(base_url: str, final_url: str, html: str, query: str) -> List[Dict]:
    if not _html_might_match(html, query):
        return []

    # 0. Fast Specialized Extractor for 1stDibs (skips 1.5MB DOM parse & captures exact USD prices)
    if "1stdibs.com" in base_url:
        dibs_prods = _extract_1stdibs_products(html, final_url, query)
        if dibs_prods or '"ecommerceTrackingParams"' in html or "we didn't find any results" in html.lower():
            return dibs_prods

    if _LXML_DIRECT:
        return _parse_html_products_lxml(base_url, final_url, html, query)

    soup = BeautifulSoup(html, PARSER_ENGINE)
    products = []
    
    # 1. Specialized Parser for WatchRecon
    if "watchrecon.com" in base_url:
        for a in soup.find_all("a", href=True):
            href = a["href"]
            title_text = a.get_text(" ", strip=True)
            p_url = urllib.parse.urljoin(base_url, href)
            trans_title = translate_to_english(title_text)
            score = calculate_match_score(query, trans_title, "", p_url)
            if score >= 0.70 and len(title_text) > 10:
                price_match = RE_PRICE_WATCHRECON.search(title_text)
                price = convert_currency_to_usd(price_match.group(0)) if price_match else "Inquire"
                if not any(p["url"] == p_url for p in products):
                    products.append({
                        "title": trans_title[:120],
                        "url": p_url,
                        "price": price,
                        "image": "",
                        "score": round(score, 2)
                    })
        return products[:15]

    # 2. General / Japanese / Custom Dealer Extraction
    # Specific product card selectors accept >= 1 match so single-result search pages retain price & photo
    specific_card_selectors = [
        "li.product", ".product-card", ".product-item", ".grid-product", ".item-box",
        ".goods_item", ".c-productCard", "[data-product-id]", "article.product"
    ]
    generic_card_selectors = [
        ".c-card", ".p-item", ".item", ".card", "article", ".product"
    ]
    
    items = []
    for sel in specific_card_selectors:
        found = soup.select(sel)
        if len(found) >= 1:
            items = found
            break

    if not items:
        for sel in generic_card_selectors:
            found = soup.select(sel)
            if len(found) >= 2:
                items = found
                break
            
    if not items:
        items = soup.find_all(["div", "li", "article"], class_=re.compile(r'product|item|goods|listing|card', re.I))

    for item in items[:40]:
        text = item.get_text(" ", strip=True)
        
        a_tag = item.find("a", href=True)
        if not a_tag:
            continue
            
        href = a_tag["href"]
        if not href or href.startswith("javascript:") or href == "#":
            continue
        p_url = urllib.parse.urljoin(base_url, href)
        
        title = ""
        for heading in item.find_all(["h2", "h3", "h4", "h5", "a"]):
            h_text = heading.get_text(strip=True)
            if len(h_text) > 8:
                title = h_text
                break
        if not title:
            title = a_tag.get("title") or a_tag.get_text(strip=True)
            
        if not title or len(title) < 5 or "add to cart" in title.lower():
            continue
            
        title = RE_WHITESPACE.sub(' ', title).strip()
        trans_title = translate_to_english(title)
        
        score = calculate_match_score(query, trans_title, text, p_url)
        if score < 0.70:
            continue
        
        # Price extraction (USD, EUR, GBP, JPY ¥ / 円)
        price = "Inquire"
        price_match = RE_PRICE_PATTERNS.search(text + ' ' + title)
        if price_match:
            price = convert_currency_to_usd(price_match.group(0).strip())
            
        # Image extraction
        img_url = ""
        img = item.find("img")
        if img:
            src = img.get("src") or img.get("data-src") or img.get("data-lazy") or img.get("srcset", "").split(",")[0].split(" ")[0]
            if src and not src.startswith("data:"):
                img_url = urllib.parse.urljoin(base_url, src)
                
        if not any(p["url"] == p_url for p in products):
            products.append({
                "title": trans_title[:140],
                "url": p_url,
                "price": price,
                "image": img_url,
                "score": round(score, 2)
            })
            
    # 3. Single Product Page Extraction (e.g. WooCommerce ?s=...&post_type=product redirecting to single watch)
    if not products:
        h1 = soup.find("h1")
        if h1:
            h1_title = RE_WHITESPACE.sub(" ", h1.get_text(" ", strip=True)).strip()
            h1_low = h1_title.lower()
            is_no_result_heading = any(marker in h1_low for marker in _NO_RESULT_HEADING_MARKERS)
            if h1_title and len(h1_title) >= 5 and not is_no_result_heading:
                trans_h1 = translate_to_english(h1_title)
                h1_score = calculate_match_score(query, trans_h1, "", final_url)
                if h1_score >= 0.70:
                    price = "Inquire"
                    meta_price = soup.find("meta", attrs={"property": "product:price:amount"})
                    meta_curr = soup.find("meta", attrs={"property": "product:price:currency"})
                    if meta_price and meta_price.get("content"):
                        price = format_shopify_price(
                            meta_price["content"],
                            meta_curr.get("content") if meta_curr else infer_site_currency(base_url),
                        )
                    else:
                        price_el = soup.select_one(".summary .price, .product .price, [itemprop='price'], .woocommerce-Price-amount, .price")
                        if price_el:
                            pm = RE_PRICE_PATTERNS.search(price_el.get_text(" ", strip=True))
                            if pm:
                                price = convert_currency_to_usd(pm.group(0).strip())
                    img_url = ""
                    og_img = soup.find("meta", attrs={"property": "og:image"})
                    if og_img and og_img.get("content"):
                        img_url = urllib.parse.urljoin(base_url, og_img["content"])
                    products.append({
                        "title": trans_h1[:140],
                        "url": final_url,
                        "price": price,
                        "image": img_url,
                        "score": round(h1_score, 2)
                    })

    # Fallback to direct anchor links
    if not products:
        for a in soup.find_all("a", href=True):
            txt = a.get_text(" ", strip=True)
            if len(txt) > 10:
                p_url = urllib.parse.urljoin(base_url, a["href"])
                if any(ext in p_url.lower() for ext in [".html", "/item", "/goods", "/product", "/shop", "/watch", "/watches"]):
                    trans_txt = translate_to_english(txt)
                    score = calculate_match_score(query, trans_txt, "", p_url)
                    if score >= 0.70:
                        price_match = RE_PRICE_PATTERNS.search(txt)
                        price = convert_currency_to_usd(price_match.group(0).strip()) if price_match else "Inquire"
                        if not any(p["url"] == p_url for p in products):
                            products.append({
                                "title": trans_txt[:140],
                                "url": p_url,
                                "price": price,
                                "image": "",
                                "score": round(score, 2)
                            })
                        
    return products[:15]


async def scrape_html_search_async(
    base_url: str,
    search_url: str,
    query: str,
    timeout: float = 4.5,
    meta: Optional[Dict[str, Any]] = None,
) -> List[Dict]:
    resp = await fetch_url_async(search_url, timeout=timeout)
    _record_fetch_meta(resp, meta)
    if resp.get("blocked") or resp.get("status") != 200 or not resp.get("text"):
        return []

    html = resp["text"]
    final_url = resp.get("url") or search_url
    final_low = final_url.rstrip("/").lower()
    is_soft_404 = final_low.endswith("/404") or "/404?" in final_low
    if meta is not None:
        meta["final_url"] = final_url
        if not is_soft_404:
            meta["html_200_ok"] = True
        if "woocommerce" in html[:25000].lower() or "type-product" in html[:25000].lower():
            meta["is_woocommerce_html"] = True

    if is_soft_404:
        return []
    return await asyncio.to_thread(_parse_html_products_sync, base_url, final_url, html, query)


_REDDIT_TOKEN: Optional[str] = None
_REDDIT_TOKEN_EXPIRY: float = 0.0
_REDDIT_TOKEN_LOCK: Optional[asyncio.Lock] = None
_REDDIT_TOKEN_LOCK_LOOP: Optional[asyncio.AbstractEventLoop] = None
_ARCTIC_LOCK: Optional[asyncio.Lock] = None
_ARCTIC_LOCK_LOOP: Optional[asyncio.AbstractEventLoop] = None
_ARCTIC_LAST_CALL: float = 0.0


def _get_reddit_user_agent() -> str:
    explicit = (os.environ.get("REDDIT_USER_AGENT") or "").strip()
    if explicit:
        return explicit
    username = (os.environ.get("REDDIT_USERNAME") or "").strip().lstrip("u/").lstrip("/")
    if username:
        return f"web:vicho-watch-finder:v3.5 (by /u/{username})"
    return "web:vicho-watch-finder:v3.5 (personal watch search)"


async def _get_reddit_access_token(timeout: float = 5.0, force_refresh: bool = False) -> Optional[str]:
    global _REDDIT_TOKEN, _REDDIT_TOKEN_EXPIRY, _REDDIT_TOKEN_LOCK, _REDDIT_TOKEN_LOCK_LOOP
    client_id = (os.environ.get("REDDIT_CLIENT_ID") or "").strip()
    client_secret = (os.environ.get("REDDIT_CLIENT_SECRET") or "").strip()
    if not client_id or not client_secret:
        return None

    now = time.time()
    if not force_refresh and _REDDIT_TOKEN and now < _REDDIT_TOKEN_EXPIRY - 60.0:
        return _REDDIT_TOKEN

    loop = asyncio.get_running_loop()
    if _REDDIT_TOKEN_LOCK is None or _REDDIT_TOKEN_LOCK_LOOP is not loop:
        _REDDIT_TOKEN_LOCK = asyncio.Lock()
        _REDDIT_TOKEN_LOCK_LOOP = loop

    async with _REDDIT_TOKEN_LOCK:
        now = time.time()
        if not force_refresh and _REDDIT_TOKEN and now < _REDDIT_TOKEN_EXPIRY - 60.0:
            return _REDDIT_TOKEN

        client = get_async_client()
        try:
            resp = await client.post(
                "https://www.reddit.com/api/v1/access_token",
                auth=(client_id, client_secret),
                data={"grant_type": "client_credentials"},
                headers={"User-Agent": _get_reddit_user_agent()},
                timeout=timeout,
            )
            if resp.status_code == 200:
                payload = json_loads(resp.text)
                token = payload.get("access_token")
                expires_in = float(payload.get("expires_in", 3600))
                if token:
                    _REDDIT_TOKEN = token
                    _REDDIT_TOKEN_EXPIRY = time.time() + expires_in
                    return token
            logger.warning(f"Reddit OAuth token request returned HTTP {resp.status_code}")
        except Exception as e:
            logger.warning(f"Reddit OAuth token fetch failed: {e}")
    return None


def _extract_reddit_image(post: Dict[str, Any]) -> str:
    # 1. Standard high-res preview image
    preview = post.get("preview")
    if isinstance(preview, dict):
        images = preview.get("images") or []
        if images and isinstance(images[0], dict):
            src = (images[0].get("source") or {}).get("url") or ""
            if src:
                return html_lib.unescape(src)

    # 2. Multi-photo Reddit gallery posts (very common on r/Watchexchange)
    media_meta = post.get("media_metadata")
    if isinstance(media_meta, dict):
        for item in media_meta.values():
            if not isinstance(item, dict):
                continue
            s = item.get("s") or {}
            img_u = s.get("u") or s.get("gif") or ""
            if img_u:
                return html_lib.unescape(img_u)

    # 3. Direct thumbnail fallback
    thumb = (post.get("thumbnail") or "").strip()
    if thumb.startswith("http://") or thumb.startswith("https://"):
        return thumb
    return ""


def _parse_reddit_posts(data: Dict[str, Any], target_q: str) -> List[Dict]:
    children = (data.get("data") or {}).get("children") or []
    products: List[Dict] = []
    seen_urls = set()

    for child in children:
        post = child.get("data") if isinstance(child, dict) else None
        if not isinstance(post, dict):
            continue

        raw_title = clean_text(html_lib.unescape(post.get("title") or ""))
        if not raw_title:
            continue

        flair = (post.get("link_flair_text") or "").strip().lower()
        title_low = raw_title.lower()

        # Skip sold listings, want-to-buy, trade-only, and non-sale meta posts
        if "sold" in flair or "[sold]" in title_low:
            continue
        if flair in ("wtb", "wtt", "meta", "discussion") or "[wtb]" in title_low:
            continue
        if "[wtt]" in title_low and "wts" not in title_low:
            continue

        permalink = post.get("permalink") or ""
        product_url = f"https://www.reddit.com{permalink}" if permalink.startswith("/") else (post.get("url") or "https://www.reddit.com/r/Watchexchange")
        if product_url in seen_urls:
            continue

        selftext = clean_text(html_lib.unescape(post.get("selftext") or ""))
        trans_title = translate_to_english(raw_title)
        score = calculate_match_score(target_q, trans_title, selftext[:800], product_url)
        if score < 0.70:
            continue

        # Extract asking price (prefer title price, fallback to post body, then r/Watchexchange flair bracket)
        price_str = "Inquire"
        pm = RE_PRICE_PATTERNS.search(raw_title) or RE_PRICE_WATCHRECON.search(raw_title)
        if not pm and selftext:
            pm = RE_PRICE_PATTERNS.search(selftext[:1200])
        if pm:
            price_str = convert_currency_to_usd(pm.group(0).strip())
        elif flair and flair.startswith("$"):
            price_str = (post.get("link_flair_text") or "").strip()

        img_url = _extract_reddit_image(post)
        author = (post.get("author") or "").strip()

        seen_urls.add(product_url)
        products.append({
            "title": trans_title[:140],
            "price": price_str,
            "url": product_url,
            "image": img_url,
            "vendor": f"u/{author}" if author and author != "[deleted]" else "r/Watchexchange",
            "score": round(score, 2),
            "source": "Reddit API",
        })
        if len(products) >= 15:
            break

    return products


async def _search_reddit_arctic_shift_async(
    subreddit: str,
    clean_param: str,
    target_q: str,
    timeout: float = 6.5,
    meta: Optional[Dict[str, Any]] = None,
) -> List[Dict]:
    """Zero-credential fallback using the public Arctic Shift Reddit archive API (last 180 days)."""
    global _ARCTIC_LOCK, _ARCTIC_LOCK_LOOP, _ARCTIC_LAST_CALL
    after_date = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=180)).strftime("%Y-%m-%d")
    encoded_q = urllib.parse.quote(clean_param)
    arctic_url = f"https://arctic-shift.photon-reddit.com/api/posts/search?subreddit={subreddit}&title={encoded_q}&after={after_date}&limit=25"

    cached = _raw_http_cache_get(arctic_url)
    if cached is not None and cached.get("status") == 200 and cached.get("text"):
        try:
            posts = json_loads(cached["text"]).get("data") or []
            return _parse_reddit_posts({"data": {"children": [{"data": p} for p in posts]}}, target_q)
        except Exception:
            pass

    loop = asyncio.get_running_loop()
    if _ARCTIC_LOCK is None or _ARCTIC_LOCK_LOOP is not loop:
        _ARCTIC_LOCK = asyncio.Lock()
        _ARCTIC_LOCK_LOOP = loop

    client = get_async_client()
    user_agent = _get_reddit_user_agent()
    async with _ARCTIC_LOCK:
        # Re-check cache after acquiring lock (in case a pipelined batch ref just fetched it)
        cached = _raw_http_cache_get(arctic_url)
        if cached is not None and cached.get("status") == 200 and cached.get("text"):
            try:
                posts = json_loads(cached["text"]).get("data") or []
                return _parse_reddit_posts({"data": {"children": [{"data": p} for p in posts]}}, target_q)
            except Exception:
                pass

        for attempt, lookback_days in enumerate((180, 90)):
            elapsed = time.time() - _ARCTIC_LAST_CALL
            if elapsed < 1.1:
                await asyncio.sleep(1.1 - elapsed)
            _ARCTIC_LAST_CALL = time.time()
            attempt_after = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=lookback_days)).strftime("%Y-%m-%d")
            attempt_url = f"https://arctic-shift.photon-reddit.com/api/posts/search?subreddit={subreddit}&title={encoded_q}&after={attempt_after}&limit=25"
            try:
                resp = await client.get(
                    attempt_url,
                    headers={"User-Agent": user_agent, "Accept": "application/json"},
                    timeout=timeout,
                )
                if resp.status_code == 200:
                    _raw_http_cache_set(
                        arctic_url,
                        {"status": 200, "text": resp.text, "url": str(resp.url), "content_type": "application/json", "blocked": False},
                    )
                    posts = json_loads(resp.text).get("data") or []
                    return _parse_reddit_posts({"data": {"children": [{"data": p} for p in posts]}}, target_q)
                if resp.status_code in (422, 429) and attempt == 0:
                    await asyncio.sleep(1.2)
                    continue
                if resp.status_code in (403, 429, 422):
                    if meta is not None:
                        meta["blocked"] = True
                        meta["block_reason"] = f"Reddit archive busy (HTTP {resp.status_code})"
                    return []
                return []
            except httpx.TimeoutException:
                if meta is not None:
                    meta["error_type"] = "timeout"
                    meta["error"] = "Reddit archive timed out"
                return []
            except Exception as e:
                if meta is not None:
                    meta["error_type"] = "error"
                    meta["error"] = str(e)
                return []
    return []


async def _search_reddit_via_watchrecon_async(
    clean_param: str,
    target_q: str,
    timeout: float = 6.5,
    meta: Optional[Dict[str, Any]] = None,
) -> List[Dict]:
    """Zero-credential r/Watchexchange & r/watch_swap live index via WatchRecon's RWX+RWS filter."""
    encoded_q = urllib.parse.quote(clean_param)
    wr_url = f"https://www.watchrecon.com/?query={encoded_q}&source[]=RWX&source[]=RWS"
    prods = await scrape_html_search_async("https://www.watchrecon.com", wr_url, target_q, timeout=timeout, meta=meta)
    reddit_prods = []
    for p in prods:
        if "reddit.com" in (p.get("url") or "").lower():
            p["source"] = "Reddit via WatchRecon"
            reddit_prods.append(p)
    return reddit_prods


async def search_reddit_async(
    base_url: str,
    query: str,
    original_query: str = "",
    timeout: float = 6.5,
    meta: Optional[Dict[str, Any]] = None,
) -> List[Dict]:
    """Search r/Watchexchange via official Reddit OAuth2 API, falling back to WatchRecon's live RWX+RWS Reddit index."""
    target_q = original_query or query
    sub_m = re.search(r"/r/([A-Za-z0-9_]+)", base_url or "")
    subreddit = sub_m.group(1) if sub_m else "Watchexchange"
    clean_param = re.sub(r"[/\_]+", " ", query).strip()

    token = await _get_reddit_access_token(timeout=min(timeout, 5.0))
    if not token:
        return await _search_reddit_via_watchrecon_async(clean_param, target_q, timeout=timeout, meta=meta)

    encoded_q = urllib.parse.quote(clean_param)
    oauth_url = f"https://oauth.reddit.com/r/{subreddit}/search?q={encoded_q}&restrict_sr=1&sort=new&limit=25&raw_json=1"

    # Reuse short-TTL raw cache when shared root refs (e.g. 5230G-001 & 5230G-014) hit the same OAuth query
    cached = _raw_http_cache_get(oauth_url)
    if cached is not None and cached.get("status") == 200 and cached.get("text"):
        try:
            return _parse_reddit_posts(json_loads(cached["text"]), target_q)
        except Exception:
            pass

    client = get_async_client()
    user_agent = _get_reddit_user_agent()
    for attempt in range(2):
        try:
            resp = await client.get(
                oauth_url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "User-Agent": user_agent,
                    "Accept": "application/json",
                },
                timeout=timeout,
            )
            if resp.status_code == 401 and attempt == 0:
                token = await _get_reddit_access_token(timeout=min(timeout, 5.0), force_refresh=True)
                if not token:
                    break
                continue
            if resp.status_code == 200:
                _raw_http_cache_set(
                    oauth_url,
                    {"status": 200, "text": resp.text, "url": str(resp.url), "content_type": "application/json", "blocked": False},
                )
                return _parse_reddit_posts(json_loads(resp.text), target_q)
            if resp.status_code in (403, 429):
                if meta is not None:
                    meta["blocked"] = True
                    meta["block_reason"] = f"Reddit API HTTP {resp.status_code}"
                return []
            if meta is not None:
                meta["http_status"] = resp.status_code
            return []
        except httpx.TimeoutException:
            if meta is not None:
                meta["error_type"] = "timeout"
                meta["error"] = "Reddit API timed out"
            return []
        except Exception as e:
            if meta is not None:
                meta["error_type"] = "error"
                meta["error"] = str(e)
            return []
    return []


async def async_search_site(site: Dict, query: str, timeout: float = 6.5) -> Dict[str, Any]:
    base_url = site["url"].rstrip("/")
    site_id = site.get("id")
    site_name = site.get("name", "Store")
    custom_search_url = site.get("custom_search_url", "")
    platform = site.get("platform", "auto")
    site_currency = site.get("currency")
    
    cache_key = f"{base_url}::{query.strip().lower()}"
    cached_res = _cache_get(cache_key)
    if cached_res is not None:
        cached_res["query"] = query
        return cached_res

    result_payload = {
        "site_id": site_id,
        "site_name": site_name,
        "site_url": base_url,
        "category": site.get("category", "Dealer"),
        "query": query,
        "status": "success",
        "matches_count": 0,
        "products": [],
        "error": None
    }

    t0 = time.time()
    site_meta: Dict[str, Any] = {}
    origin = get_site_origin(base_url)
    learned_platform = _LEARNED_PLATFORM.get(origin)
    effective_platform = platform if platform != "auto" else (learned_platform or "auto")
    
    # Best single dealer query term: root reference number without sub-variant suffixes (e.g. '126518LN' from '126518LN-0004')
    dealer_q = get_best_dealer_query(query)

    def _finalize_matches(prods: List[Dict]) -> Dict[str, Any]:
        for p in prods:
            p["site_id"] = site_id
            p["site_name"] = site_name
            p["site_url"] = base_url
        result_payload["products"] = prods
        result_payload["matches_count"] = len(prods)
        _cache_set(cache_key, result_payload, ttl=180.0)
        DEALER_LATENCY_STATS[site_id] = time.time() - t0
        return result_payload

    # 0. Official Reddit OAuth2 API (oauth.reddit.com) — avoids anonymous 403 blocks & filters out [SOLD]/[WTB]
    if platform == "reddit" or "reddit.com" in origin.lower():
        prods = await search_reddit_async(base_url, dealer_q, original_query=query, timeout=timeout, meta=site_meta)
        if prods:
            return _finalize_matches(prods)
        if site_meta.get("blocked"):
            result_payload["status"] = "blocked"
            result_payload["error"] = site_meta.get("block_reason") or "Reddit API unavailable"
        elif site_meta.get("error_type") == "timeout":
            result_payload["status"] = "timeout"
            result_payload["error"] = "Reddit API timed out"
        elif site_meta.get("error_type") == "error":
            result_payload["status"] = "error"
            result_payload["error"] = site_meta.get("error") or "Reddit API error"
        else:
            _cache_set(cache_key, result_payload, ttl=180.0)
        DEALER_LATENCY_STATS[site_id] = time.time() - t0
        return result_payload

    # 1. Custom Search URL Override (authoritative for custom/non-API sites; confirmed Shopify/Woo try fast JSON API first)
    custom_answered_ok = False
    if custom_search_url and platform not in ("shopify", "woocommerce"):
        formatted_url = custom_search_url.replace("{q}", urllib.parse.quote(dealer_q)).replace("{query}", urllib.parse.quote(dealer_q))
        prods = await scrape_html_search_async(base_url, formatted_url, query, timeout=timeout, meta=site_meta)
        if prods:
            return _finalize_matches(prods)
        if site_meta.get("html_200_ok"):
            # Custom search URL returned 200 OK cleanly with 0 matches — skip redundant fallback probes
            custom_answered_ok = True

    # 2. Structured Store API Probing (Shopify Suggest API & WooCommerce Store API)
    if not custom_answered_ok and not site_meta.get("blocked"):
        if effective_platform == "auto":
            # Probe Shopify and WooCommerce concurrently on cold 'auto' sites to cut waterfall latency in half
            probe_timeout = min(timeout, 4.5)
            shopify_meta: Dict[str, Any] = {}
            woo_meta: Dict[str, Any] = {}
            shopify_prods, woo_prods = await asyncio.gather(
                search_shopify_async(
                    base_url,
                    dealer_q,
                    original_query=query,
                    timeout=probe_timeout,
                    currency=site_currency,
                    meta=shopify_meta,
                    try_html_fallback=False,
                ),
                search_woocommerce_async(
                    base_url,
                    dealer_q,
                    original_query=query,
                    timeout=probe_timeout,
                    currency=site_currency,
                    meta=woo_meta,
                ),
            )
            if shopify_meta.get("shopify_api_ok"):
                site_meta["shopify_api_ok"] = True
                _learn_platform(origin, "shopify")
            if woo_meta.get("woocommerce_api_ok"):
                site_meta["woocommerce_api_ok"] = True
                _learn_platform(origin, "woocommerce")

            if shopify_prods:
                return _finalize_matches(shopify_prods)
            if woo_prods:
                return _finalize_matches(woo_prods)

            # Merge metadata cleanly: only mark timeout/blocked if probes didn't return a clean non-blocked HTTP response
            if shopify_meta.get("blocked") and (woo_meta.get("blocked") or not woo_meta.get("http_status")):
                site_meta["blocked"] = True
                site_meta["block_reason"] = shopify_meta.get("block_reason") or woo_meta.get("block_reason")
            elif woo_meta.get("blocked") and not shopify_meta.get("http_status"):
                site_meta["blocked"] = True
                site_meta["block_reason"] = woo_meta.get("block_reason")
            elif shopify_meta.get("error_type") == "timeout" and woo_meta.get("error_type") == "timeout":
                site_meta["error_type"] = "timeout"
                site_meta["error"] = "Request timed out"
            else:
                site_meta["http_status"] = shopify_meta.get("http_status") or woo_meta.get("http_status") or 0
                if (
                    not site_meta.get("shopify_api_ok")
                    and not site_meta.get("woocommerce_api_ok")
                    and shopify_meta.get("error_type") != "timeout"
                    and woo_meta.get("error_type") != "timeout"
                    and not shopify_meta.get("blocked")
                    and not woo_meta.get("blocked")
                ):
                    _learn_platform(origin, "html_only")

        elif effective_platform == "shopify":
            prods = await search_shopify_async(
                base_url,
                dealer_q,
                original_query=query,
                timeout=timeout,
                currency=site_currency,
                meta=site_meta,
                try_html_fallback=(platform == "shopify" and not custom_search_url),
            )
            if site_meta.get("shopify_api_ok"):
                _learn_platform(origin, "shopify")
            if prods:
                return _finalize_matches(prods)
            if custom_search_url and not site_meta.get("blocked") and not site_meta.get("shopify_api_ok"):
                formatted_url = custom_search_url.replace("{q}", urllib.parse.quote(dealer_q)).replace("{query}", urllib.parse.quote(dealer_q))
                prods = await scrape_html_search_async(base_url, formatted_url, query, timeout=timeout, meta=site_meta)
                if prods:
                    return _finalize_matches(prods)

        elif effective_platform == "woocommerce":
            prods = await search_woocommerce_async(
                base_url,
                dealer_q,
                original_query=query,
                timeout=timeout,
                currency=site_currency,
                meta=site_meta,
            )
            if site_meta.get("woocommerce_api_ok"):
                _learn_platform(origin, "woocommerce")
            if prods:
                return _finalize_matches(prods)

    # 3. General HTML Search Fallback — skip if blocked, timed out, answered by custom URL, or confirmed API store
    if (
        not custom_answered_ok
        and not site_meta.get("blocked")
        and site_meta.get("error_type") != "timeout"
        and not site_meta.get("shopify_api_ok")
        and not site_meta.get("woocommerce_api_ok")
        and effective_platform not in ("shopify", "woocommerce")
    ):
        encoded_q = urllib.parse.quote(dealer_q)
        tpl_q = "{origin}/search?q={q}"
        tpl_wc = "{origin}/?s={q}&post_type=product"
        tpl_s = "{origin}/?s={q}"
        learned_tpl = _LEARNED_HTML_PATH.get(origin)

        if learned_tpl:
            # Fast single-request path when this domain's working search URL is already known
            path = learned_tpl.format(origin=origin, q=encoded_q)
            site_meta["html_200_ok"] = False
            prods = await scrape_html_search_async(origin, path, query, timeout=timeout, meta=site_meta)
            if prods:
                return _finalize_matches(prods)
            # If a learned WP product path returned 0 and wasn't confirmed WooCommerce HTML, check generic ?s= once
            if learned_tpl == tpl_wc and not site_meta.get("blocked") and site_meta.get("error_type") != "timeout" and not site_meta.get("is_woocommerce_html"):
                prods_s = await scrape_html_search_async(origin, tpl_s.format(origin=origin, q=encoded_q), query, timeout=timeout, meta=site_meta)
                if prods_s:
                    return _finalize_matches(prods_s)
        else:
            # Probe /search?q= and /?s=&post_type=product concurrently to cut cold HTML fallback latency in half
            meta_q: Dict[str, Any] = {}
            meta_wc: Dict[str, Any] = {}
            prods_q, prods_wc = await asyncio.gather(
                scrape_html_search_async(origin, tpl_q.format(origin=origin, q=encoded_q), query, timeout=timeout, meta=meta_q),
                scrape_html_search_async(origin, tpl_wc.format(origin=origin, q=encoded_q), query, timeout=timeout, meta=meta_wc),
            )
            if prods_q:
                _learn_html_path(origin, tpl_q)
                return _finalize_matches(prods_q)
            if prods_wc:
                _learn_html_path(origin, tpl_wc)
                return _finalize_matches(prods_wc)

            # Merge outcome cleanly without letting a 404/timeout on one path mask a 200 OK on the other
            q_ok = bool(meta_q.get("html_200_ok"))
            wc_ok = bool(meta_wc.get("html_200_ok"))
            if q_ok:
                _learn_html_path(origin, tpl_q)
                site_meta["http_status"] = 200
            elif wc_ok:
                _learn_html_path(origin, tpl_wc)
                site_meta["http_status"] = 200
                if meta_wc.get("is_woocommerce_html"):
                    site_meta["is_woocommerce_html"] = True
            elif meta_q.get("blocked") or meta_wc.get("blocked"):
                site_meta["blocked"] = True
                site_meta["block_reason"] = meta_q.get("block_reason") or meta_wc.get("block_reason")
            elif meta_q.get("error_type") == "timeout" and meta_wc.get("error_type") == "timeout":
                site_meta["error_type"] = "timeout"
                site_meta["error"] = "Request timed out"

            # Only try generic /?s= if neither /search?q= nor WooCommerce product search answered cleanly
            if (
                not q_ok
                and not site_meta.get("is_woocommerce_html")
                and not site_meta.get("blocked")
                and site_meta.get("error_type") != "timeout"
            ):
                meta_s: Dict[str, Any] = {}
                prods_s = await scrape_html_search_async(origin, tpl_s.format(origin=origin, q=encoded_q), query, timeout=timeout, meta=meta_s)
                if meta_s.get("html_200_ok") and not wc_ok:
                    _learn_html_path(origin, tpl_s)
                    site_meta["http_status"] = 200
                if prods_s:
                    return _finalize_matches(prods_s)
                if not wc_ok and meta_s.get("blocked"):
                    site_meta["blocked"] = True
                    site_meta["block_reason"] = meta_s.get("block_reason")
                elif not wc_ok and meta_s.get("error_type") == "timeout":
                    site_meta["error_type"] = "timeout"
                    site_meta["error"] = "Request timed out"

    if site_meta.get("blocked"):
        result_payload["status"] = "blocked"
        result_payload["error"] = site_meta.get("block_reason") or "Blocked by firewall"
    elif site_meta.get("error_type") == "timeout":
        result_payload["status"] = "timeout"
        result_payload["error"] = "Dealer timed out"
    elif site_meta.get("error_type") == "error" and site_meta.get("http_status", 0) == 0:
        result_payload["status"] = "error"
        result_payload["error"] = site_meta.get("error") or "Connection error"
    else:
        # Only cache clean 0-result responses, never transient blocks/timeouts/errors
        _cache_set(cache_key, result_payload, ttl=180.0)

    DEALER_LATENCY_STATS[site_id] = time.time() - t0
    return result_payload


class MultiSiteSearcher:
    def __init__(self, timeout: float = 6.5, max_site_budget: float = 14.0, max_concurrency: int = 65):
        self.timeout = timeout
        self.max_site_budget = max_site_budget
        self.max_concurrency = max_concurrency
        self._sem: Optional[asyncio.Semaphore] = None
        self._sem_loop: Optional[asyncio.AbstractEventLoop] = None

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._sem is None or self._sem_loop is not loop:
            self._sem = asyncio.Semaphore(self.max_concurrency)
            self._sem_loop = loop
        return self._sem

    async def search_site(self, site: Dict, query: str) -> Dict[str, Any]:
        sem = self._get_semaphore()
        try:
            async with sem:
                return await asyncio.wait_for(
                    async_search_site(site, query, self.timeout),
                    timeout=self.max_site_budget,
                )
        except asyncio.TimeoutError:
            return {
                "site_id": site.get("id"),
                "site_name": site.get("name"),
                "site_url": site.get("url"),
                "status": "timeout",
                "matches_count": 0,
                "products": [],
                "error": "Dealer exceeded search time budget",
            }
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"Error searching {site.get('name')}: {e}")
            return {
                "site_id": site.get("id"),
                "site_name": site.get("name"),
                "site_url": site.get("url"),
                "status": "error",
                "matches_count": 0,
                "products": [],
                "error": str(e)
            }

    async def search_all(self, sites: List[Dict], query: str, max_total_wait: float = 15.0) -> List[Dict[str, Any]]:
        enabled_sites = order_sites_for_speed([s for s in sites if s.get("enabled", True)])
        if not enabled_sites:
            return []
            
        tasks = [asyncio.create_task(self.search_site(site, query)) for site in enabled_sites]
        done, pending = await asyncio.wait(tasks, timeout=max_total_wait)
        
        for task in pending:
            task.cancel()
            
        results = []
        for task in done:
            try:
                res = task.result()
                results.append(res)
            except Exception:
                pass
                
        return results
