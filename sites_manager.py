import json
import os
import uuid
import urllib.request
import urllib.parse
import re
from typing import List, Dict, Optional, Any

SITES_FILE = os.path.join(os.path.dirname(__file__), "sites.json")
DEFAULT_GDOC_FILE_ID = "1QQ5nj6pgv90nfKKa93L4hpK10lato-7b"

KNOWN_SHOPIFY_DOMAINS = {
    "acollectedman.com",
    "adm-horloger.com",
    "affordableswisswatchesinc.com",
    "aiswatches.com",
    "analogshift.com",
    "aslanwatches.com",
    "aviandco.com",
    "belortimelegacy.com",
    "burdeens.com",
    "chpremier.com",
    "collectorswatches.com",
    "dannysvintagewatches.com",
    "demesy.com",
    "elementintime.com",
    "empiretimeny.com",
    "eurowatchoc.com",
    "exquisitetimepieces.com",
    "falkwatches.com",
    "gandgtimepieces.com",
    "grailzee.com",
    "grandcaliber.com",
    "hairspring.com",
    "hammatimecollection.com",
    "horologyxchange.com",
    "huntingtoncompany.com",
    "jjtimepiececo.com",
    "lepetitsuissewatches.com",
    "lvmwtimepieces.com",
    "manfredijewels.com",
    "materialgood.com",
    "mttimepieces.net",
    "mywatchllc.com",
    "pduggan.com",
    "perpetual.phillips.com",
    "perpetualtt.com",
    "phigora.com",
    "solanawatches.com",
    "ssongwatches.com",
    "sylvans.com",
    "teddybaldassarre.com",
    "thekeystone.com",
    "theluxurywatchcompany.com",
    "thestellariscollection.com",
    "topperjewelers.com",
    "vanrijkestatejewellers.com",
    "vookum.com",
    "watchesinl.com",
    "watchesofswitzerland.com",
    "watchguys.com",
    "watchthethronetimepieces.com",
    "wristaficionado.com",
    "wywatl.com"
}

KNOWN_WOOCOMMERCE_DOMAINS = {
    "classicwatchny.com",
    "collectability.com",
    "luxurybazaar.com",
    "massluxurytimepieces.com",
    "mentawatches.com",
    "nashvillewatch.com",
    "nywatchmarket.com",
    "thecrowntimepiece.com",
    "thewatchbuyersgroup.com",
    "wolvyn.com",
}

def _infer_known_platform(url: str, fallback: str = "auto") -> str:
    low = (url or "").lower()
    if "reddit.com" in low:
        return "reddit"
    if any(dom in low for dom in KNOWN_SHOPIFY_DOMAINS):
        return "shopify"
    if any(dom in low for dom in KNOWN_WOOCOMMERCE_DOMAINS):
        return "woocommerce"
    return fallback or "auto"

_SITES_CACHE_KEY: Optional[tuple] = None
_SITES_CACHE_DATA: Optional[List[Dict]] = None

def load_sites() -> List[Dict]:
    global _SITES_CACHE_KEY, _SITES_CACHE_DATA
    if not os.path.exists(SITES_FILE):
        return []
    try:
        st = os.stat(SITES_FILE)
        key = (st.st_mtime_ns, st.st_size)
        if _SITES_CACHE_KEY == key and _SITES_CACHE_DATA is not None:
            return [dict(s) for s in _SITES_CACHE_DATA]
        with open(SITES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                _SITES_CACHE_KEY = key
                _SITES_CACHE_DATA = data
                return [dict(s) for s in data]
            return []
    except Exception:
        return []

def save_sites(sites: List[Dict]) -> bool:
    global _SITES_CACHE_KEY, _SITES_CACHE_DATA
    tmp_file = f"{SITES_FILE}.tmp"
    try:
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(sites, f, indent=2, ensure_ascii=False)
        os.replace(tmp_file, SITES_FILE)
        st = os.stat(SITES_FILE)
        _SITES_CACHE_KEY = (st.st_mtime_ns, st.st_size)
        _SITES_CACHE_DATA = [dict(s) for s in sites]
        return True
    except Exception as e:
        if os.path.exists(tmp_file):
            try:
                os.remove(tmp_file)
            except Exception:
                pass
        print(f"Error saving sites atomically: {e}")
        return False

def extract_name_from_url(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(url)
        domain = parsed.netloc or parsed.path
        domain = domain.replace("www.", "")
        if "reddit.com" in domain:
            return "Reddit (Watchexchange)"
        parts = domain.split(".")
        name = parts[0] if parts else "Website"
        return name.replace("-", " ").title()
    except Exception:
        return "Website"

def clean_url(url: str) -> str:
    url = url.strip()
    if not url:
        return ""
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url
    return url.rstrip("/")

def add_site(url: str, name: Optional[str] = None, category: str = "Dealer", custom_search_url: str = "", platform: str = "auto") -> Dict:
    sites = load_sites()
    cleaned_url = clean_url(url)
    if not cleaned_url:
        raise ValueError("Invalid URL provided")
    
    for s in sites:
        if clean_url(s.get("url", "")) == cleaned_url:
            return s
            
    site_name = name.strip() if name and name.strip() else extract_name_from_url(cleaned_url)
    
    # Auto-detect Shopify / WooCommerce
    detected_platform = _infer_known_platform(cleaned_url, fallback=platform or "auto")
    
    new_site = {
        "id": f"site-{str(uuid.uuid4())[:6]}",
        "name": site_name,
        "url": cleaned_url,
        "enabled": True,
        "category": category.strip() or "Dealer",
        "custom_search_url": custom_search_url.strip(),
        "platform": detected_platform
    }
    sites.append(new_site)
    save_sites(sites)
    return new_site

def update_site(site_id: str, updates: Dict) -> Optional[Dict]:
    sites = load_sites()
    for s in sites:
        if s["id"] == site_id:
            if "name" in updates and updates["name"]:
                s["name"] = updates["name"].strip()
            if "url" in updates and updates["url"]:
                s["url"] = clean_url(updates["url"])
            if "category" in updates:
                s["category"] = updates["category"].strip() or "Dealer"
            if "enabled" in updates:
                s["enabled"] = bool(updates["enabled"])
            if "custom_search_url" in updates:
                s["custom_search_url"] = updates["custom_search_url"].strip()
            if "platform" in updates:
                s["platform"] = updates["platform"]
            save_sites(sites)
            return s
    return None

def delete_site(site_id: str) -> bool:
    sites = load_sites()
    new_sites = [s for s in sites if s["id"] != site_id]
    if len(new_sites) != len(sites):
        save_sites(new_sites)
        return True
    return False

def toggle_site(site_id: str, enabled: Optional[bool] = None) -> Optional[Dict]:
    sites = load_sites()
    for s in sites:
        if s["id"] == site_id:
            s["enabled"] = not s["enabled"] if enabled is None else enabled
            save_sites(sites)
            return s
    return None

def set_all_sites_enabled(enabled: bool) -> List[Dict]:
    sites = load_sites()
    for s in sites:
        s["enabled"] = enabled
    save_sites(sites)
    return sites

def _parse_site_line(line: str) -> tuple[Optional[str], str]:
    cleaned = line.strip()
    if not cleaned or cleaned.startswith("#"):
        return None, ""
    name = None
    url = cleaned
    if " - " in cleaned:
        parts = cleaned.split(" - ", 1)
        name, url = parts[0].strip(), parts[1].strip()
    elif " | " in cleaned:
        parts = cleaned.split(" | ", 1)
        name, url = parts[0].strip(), parts[1].strip()
    elif "\t" in cleaned:
        parts = cleaned.split("\t")
        name, url = parts[0].strip(), parts[1].strip()
    elif " : " in cleaned or (": http" in cleaned):
        parts = cleaned.split(":", 1)
        name = parts[0].strip()
        url = ("http:" + parts[1].strip()) if not parts[1].strip().startswith("http") else parts[1].strip()
    return name, url

def get_raw_sites_text() -> str:
    sites = load_sites()
    return "\n".join(s.get("url", "") for s in sites if s.get("url"))

def set_raw_sites_text(raw_text: str, category: str = "Dealer") -> List[Dict]:
    existing_sites = load_sites()
    existing_by_url = {clean_url(s.get("url", "")).lower(): s for s in existing_sites if s.get("url")}

    lines = raw_text.replace("\r\n", "\n").replace(",", "\n").split("\n")
    new_sites: List[Dict] = []
    seen = set()

    for line in lines:
        name, raw_url = _parse_site_line(line)
        if not raw_url or "." not in raw_url:
            continue
        cleaned_url = clean_url(raw_url)
        key = cleaned_url.lower()
        if not cleaned_url or key in seen:
            continue
        seen.add(key)

        if key in existing_by_url:
            site = dict(existing_by_url[key])
            if name and name.strip():
                site["name"] = name.strip()
            new_sites.append(site)
        else:
            site_name = name.strip() if name and name.strip() else extract_name_from_url(cleaned_url)
            new_sites.append({
                "id": f"site-{str(uuid.uuid4())[:6]}",
                "name": site_name,
                "url": cleaned_url,
                "enabled": True,
                "category": "Forum" if any(f in key for f in ["forum", "reddit", "timezone", "recon", "patrol"]) else (category.strip() or "Dealer"),
                "custom_search_url": "",
                "platform": _infer_known_platform(key)
            })

    save_sites(new_sites)
    return new_sites

def bulk_import_sites(raw_text: str, category: str = "Dealer") -> List[Dict]:
    lines = raw_text.replace("\r\n", "\n").replace(",", "\n").split("\n")
    existing_urls = {clean_url(s.get("url", "")).lower() for s in load_sites()}
    added = []
    for line in lines:
        try:
            name, url = _parse_site_line(line)
            if url and "." in url:
                cleaned_url = clean_url(url)
                if cleaned_url.lower() not in existing_urls:
                    site = add_site(url=cleaned_url, name=name, category=category)
                    existing_urls.add(cleaned_url.lower())
                    added.append(site)
        except Exception as e:
            print(f"Failed to import line '{line}': {e}")
            continue
    return added

def extract_file_id(url_or_id: Optional[str], default: str) -> str:
    if not url_or_id:
        return default
    m = re.search(r'[\/=]([a-zA-Z0-9_-]{25,})', url_or_id)
    if m:
        return m.group(1)
    if len(url_or_id.strip()) >= 25 and "/" not in url_or_id:
        return url_or_id.strip()
    return default

def _site_match_key(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(clean_url(url))
        host = (parsed.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = (parsed.path or "").rstrip("/").lower()
        return f"{host}{path}"
    except Exception:
        return clean_url(url).lower()

def sync_from_google_drive(doc_url_or_id: Optional[str] = None) -> Dict[str, Any]:
    file_id = extract_file_id(doc_url_or_id, DEFAULT_GDOC_FILE_ID)
    url = f"https://drive.google.com/uc?export=download&id={file_id}"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36'
    }
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            text = resp.read().decode('utf-8', errors='ignore')
            urls = re.findall(r'https?://[^\s<>"\',]+', text)
            valid_urls = [u.rstrip('/') for u in urls if 'google.com' not in u and 'gstatic.com' not in u]
            if valid_urls:
                if not any("lvmwtimepieces" in u for u in valid_urls):
                    valid_urls.insert(0, "https://lvmwtimepieces.com")

                # Preserve tuned metadata (name, custom_search_url, platform, category, enabled, currency)
                existing_sites = load_sites()
                existing_by_key: Dict[str, Dict] = {}
                existing_by_host: Dict[str, Dict] = {}
                for es in existing_sites:
                    es_url = es.get("url", "")
                    if not es_url:
                        continue
                    existing_by_key[_site_match_key(es_url)] = es
                    es_host = urllib.parse.urlparse(clean_url(es_url)).netloc.lower().removeprefix("www.")
                    if es_host and es_host not in existing_by_host:
                        existing_by_host[es_host] = es

                seen = set()
                new_sites = []
                used_ids = set()
                for idx, clean in enumerate(valid_urls):
                    if not clean or "." not in clean:
                        continue
                    match_key = _site_match_key(clean)
                    if match_key in seen:
                        continue
                    seen.add(match_key)

                    host_only = urllib.parse.urlparse(clean_url(clean)).netloc.lower().removeprefix("www.")
                    prev = existing_by_key.get(match_key) or existing_by_host.get(host_only)
                    if prev:
                        merged = dict(prev)
                        merged["url"] = clean
                        if not merged.get("id") or merged["id"] in used_ids:
                            merged["id"] = f"site-{idx+1:03d}"
                        used_ids.add(merged["id"])
                        new_sites.append(merged)
                    else:
                        name = extract_name_from_url(clean)
                        new_id = f"site-{idx+1:03d}"
                        while new_id in used_ids:
                            new_id = f"site-{str(uuid.uuid4())[:6]}"
                        used_ids.add(new_id)
                        new_sites.append({
                            "id": new_id,
                            "name": name,
                            "url": clean,
                            "enabled": True,
                            "category": "Forum" if any(f in clean.lower() for f in ["forum", "reddit", "timezone", "recon", "patrol"]) else "Dealer",
                            "platform": _infer_known_platform(clean),
                            "custom_search_url": ""
                        })
                
                # Natural alphabetical sort
                new_sites = sorted(new_sites, key=lambda s: re.sub(r'^(the\s+|www\.)', '', s['name'].lower()))
                save_sites(new_sites)
                return {"success": True, "count": len(new_sites), "sites": new_sites}
            return {"success": False, "error": "No valid website URLs found in Google Drive document"}
    except Exception as e:
        return {"success": False, "error": str(e)}

# Alias for compatibility
sync_from_google_doc = sync_from_google_drive
