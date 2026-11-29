"""Phase 1: filter PLACSP ATOM feeds for web/software/AI tenders published on TARGET_DATE."""
import json
import random
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

FEEDS = [
    "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom",
    "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_1044/PlataformasAgregadasSinMenores.atom",
]
TARGET_DATE = "2026-11-24"
STOP_BEFORE = "2026-11-23"  # stop paginating once a whole page is older than this day
MAX_AMOUNT = 70000.0
KEEP_STATUS = {"PUB", "EV"}
CACHE_DIR = Path("data/feeds")
OUT_FILE = Path("candidatas.json")
MANUAL_FILE = Path("manual.txt")

NS = {
    "a": "http://www.w3.org/2005/Atom",
    "cbc": "urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2",
    "cpe": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2",
    "cbe": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2",
}

# Keywords are matched on the accent-stripped, lowercased title with word boundaries.
KEYWORDS = [
    r"web", r"webs", r"software", r"inteligencia artificial", r"aplicacion", r"aplicaciones",
    r"app", r"apps", r"desarrollo", r"plataforma", r"plataformas", r"portal", r"portales",
    r"automatizacion",
]
KEYWORD_RE = re.compile(r"\b(" + "|".join(KEYWORDS) + r")\b")
IA_RE = re.compile(r"\bIA\b")  # case-sensitive: avoids matching 'ia' inside words

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/atom+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9",
})


def log_manual(url, reason):
    with MANUAL_FILE.open("a", encoding="utf-8") as fh:
        fh.write(f"[fase1] {reason}\t{url}\n")
    print(f"  ! {reason}: {url} -> manual.txt")


def fetch(url):
    """Return feed bytes, or None (logged to manual.txt) on block/timeout/non-XML."""
    cache = CACHE_DIR / re.sub(r"[^A-Za-z0-9_.-]", "_", url.rsplit("/", 1)[-1])
    is_head = not re.search(r"_\d{8}_\d{6}\.atom$", url)  # the head page changes; never cache it
    if not is_head and cache.exists():
        return cache.read_bytes()
    time.sleep(random.uniform(1, 2))
    try:
        r = session.get(url, timeout=60)
    except requests.RequestException as exc:
        log_manual(url, f"error {type(exc).__name__}")
        return None
    if r.status_code != 200:
        log_manual(url, f"HTTP {r.status_code}")
        return None
    if not r.content.lstrip().startswith(b"<?xml"):
        log_manual(url, "respuesta no XML (posible bloqueo)")
        return None
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(r.content)
    return r.content


def text(node, path):
    el = node.find(path, NS)
    return el.text.strip() if el is not None and el.text else None


def amount(node, path):
    value = text(node, path)
    return float(value) if value else None


def doc_refs(cfs, tag):
    refs = []
    for ref in cfs.findall(tag, NS):
        uri = text(ref, "cac:Attachment/cac:ExternalReference/cbc:URI")
        if uri:
            name = text(ref, "cbc:ID") or text(ref, "cac:Attachment/cac:ExternalReference/cbc:FileName")
            refs.append({"nombre": name, "url": uri})
    return refs


def publication_date(cfs):
    """Earliest IssueDate of the contract notice (DOC_CN); falls back to DOC_CD."""
    dates = {}
    for info in cfs.findall("cpe:ValidNoticeInfo", NS):
        code = text(info, "cbe:NoticeTypeCode")
        for d in info.findall("cpe:AdditionalPublicationStatus/cpe:AdditionalPublicationDocumentReference/cbc:IssueDate", NS):
            if d.text:
                dates.setdefault(code, []).append(d.text.strip()[:10])
    for code in ("DOC_CN", "DOC_CD"):
        if dates.get(code):
            return min(dates[code]), code
    return None, None


def parse_entry(entry, feed_url):
    cfs = entry.find("cpe:ContractFolderStatus", NS)
    if cfs is None:
        return None
    proj = cfs.find("cac:ProcurementProject", NS)
    link = entry.find("a:link", NS)
    pub_date, pub_source = publication_date(cfs)
    cpvs = []
    if proj is not None:
        cpvs = [c.text.strip() for c in proj.findall("cac:RequiredCommodityClassification/cbc:ItemClassificationCode", NS) if c.text]
    return {
        "id": text(entry, "a:id"),
        "expediente": text(cfs, "cbc:ContractFolderID"),
        "organo": text(cfs, "cpe:LocatedContractingParty/cac:Party/cac:PartyName/cbc:Name"),
        "titulo": text(entry, "a:title"),
        "estado": text(cfs, "cbe:ContractFolderStatusCode"),
        "updated": text(entry, "a:updated"),
        "fecha_publicacion": pub_date,
        "fecha_publicacion_fuente": pub_source,
        "importe_sin_iva": amount(proj, "cac:BudgetAmount/cbc:TaxExclusiveAmount") if proj is not None else None,
        "importe_con_iva": amount(proj, "cac:BudgetAmount/cbc:TotalAmount") if proj is not None else None,
        "valor_estimado": amount(proj, "cac:BudgetAmount/cbc:EstimatedOverallContractAmount") if proj is not None else None,
        "cpv": cpvs,
        "url_ficha": link.get("href") if link is not None else None,
        "pcap": doc_refs(cfs, "cac:LegalDocumentReference"),
        "ppt": doc_refs(cfs, "cac:TechnicalDocumentReference"),
        "otros_docs": doc_refs(cfs, "cac:AdditionalDocumentReference")
        + doc_refs(cfs, "cpe:GeneralDocument/cpe:GeneralDocumentDocumentReference"),
        "feed": feed_url,
    }


def crawl(feed_url):
    """Walk rel=next pages backwards until a page is entirely older than STOP_BEFORE."""
    entries, url, pages = [], feed_url, 0
    while url:
        raw = fetch(url)
        if raw is None:
            break
        pages += 1
        root = ET.fromstring(raw)
        page_dates = []
        for entry in root.findall("a:entry", NS):
            parsed = parse_entry(entry, feed_url)
            if parsed:
                entries.append(parsed)
                page_dates.append(parsed["updated"][:10])
        print(f"  page {pages}: {len(page_dates)} entries, {min(page_dates, default='-')} .. {max(page_dates, default='-')}")
        if page_dates and max(page_dates) < STOP_BEFORE:
            break
        nxt = root.find("a:link[@rel='next']", NS)
        url = nxt.get("href") if nxt is not None else None
    return entries, pages


def normalize(s):
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def topic_match(item):
    reasons = [f"CPV {c}" for c in item["cpv"] if c.startswith(("72", "48"))]
    reasons += [f"kw '{m}'" for m in sorted(set(KEYWORD_RE.findall(normalize(item["titulo"]))))]
    if IA_RE.search(item["titulo"] or ""):
        reasons.append("kw 'IA'")
    return reasons


def main():
    MANUAL_FILE.touch()
    latest = {}  # entry id -> newest version (pages go newest -> oldest)
    for feed in FEEDS:
        print(f"Feed: {feed}")
        entries, pages = crawl(feed)
        print(f"  {pages} pages, {len(entries)} entries")
        for e in entries:
            prev = latest.get(e["id"])
            if prev is None or e["updated"] > prev["updated"]:
                latest[e["id"]] = e

    stats = {"versiones_unicas": len(latest)}
    items = [e for e in latest.values() if e["estado"] in KEEP_STATUS]
    stats["estado_PUB_EV"] = len(items)
    items = [e for e in items if e["fecha_publicacion"] == TARGET_DATE]
    stats[f"publicadas_{TARGET_DATE}"] = len(items)
    items = [e for e in items if e["importe_sin_iva"] is not None and e["importe_sin_iva"] < MAX_AMOUNT]
    stats["importe_sin_iva_lt_70000"] = len(items)
    for e in items:
        e["motivo_tematica"] = topic_match(e)
    items = [e for e in items if e["motivo_tematica"]]
    stats["tematica"] = len(items)

    unique = {}
    for e in sorted(items, key=lambda x: x["updated"], reverse=True):
        unique.setdefault((e["expediente"], e["organo"]), e)
    result = sorted(unique.values(), key=lambda x: (x["organo"] or "", x["expediente"] or ""))
    stats["sin_duplicados"] = len(result)

    OUT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Embudo:", json.dumps(stats, ensure_ascii=False))
    print(f"Guardadas {len(result)} candidatas en {OUT_FILE}")


if __name__ == "__main__":
    main()
