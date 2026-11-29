"""Phase 2: download tender documents for the selected tenders and extract their text."""
import json
import random
import re
import time
from pathlib import Path

import fitz  # pymupdf
import requests

SELECTED = [
    ("CONMIX-0310/2026", "Ajuntament de Reus"),
    ("8004330008-2026-0011604", "Diputació de Tarragona"),
    ("2026-065", "Gerencia Calviá 2000"),
    ("006_26001719", "Institut de Cultura de Barcelona"),
    ("300/2026/00590", "Área de Gobierno de Cultura, Turismo y Deporte"),
]
CANDIDATES_FILE = Path("candidatas.json")
OUT_DIR = Path("pliegos")
MANUAL_FILE = Path("manual.txt")
SUMMARY_FILE = Path("descargas.json")
MIN_CHARS_PER_PAGE = 100
SCANNED_MARK = "[POSIBLE ESCANEADO]"

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/pdf,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9",
})


def sanitize(name, max_len=120):
    """Filesystem-safe name: no path separators, no '..', no leading dots."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name or "")
    safe = re.sub(r"\.{2,}", ".", safe).strip("._")
    return safe[:max_len] or "sin_nombre"


def log_manual(expediente, tipo, url, reason):
    with MANUAL_FILE.open("a", encoding="utf-8") as fh:
        fh.write(f"[fase2] {expediente}\t{tipo}\t{reason}\t{url}\n")


def download(url):
    """Return (pdf_bytes, None) or (None, reason). Never retries."""
    time.sleep(random.uniform(1, 2))
    try:
        r = session.get(url, timeout=60)
    except requests.RequestException as exc:
        return None, f"error {type(exc).__name__}"
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}"
    if not r.content.startswith(b"%PDF"):
        ctype = r.headers.get("Content-Type", "?").split(";")[0]
        return None, f"no es PDF (Content-Type {ctype})"
    return r.content, None


def extract_text(pdf_path, txt_path):
    with fitz.open(pdf_path) as doc:
        pages = [page.get_text() for page in doc]
    chars = sum(len(p.strip()) for p in pages)
    scanned = not pages or chars / len(pages) < MIN_CHARS_PER_PAGE
    body = "\n".join(f"\n===== Página {i} =====\n{p}" for i, p in enumerate(pages, 1))
    txt_path.write_text((SCANNED_MARK + "\n" if scanned else "") + body, encoding="utf-8")
    return len(pages), chars, scanned


def main():
    candidates = {(c["expediente"], c["organo"]): c for c in json.loads(CANDIDATES_FILE.read_text(encoding="utf-8"))}
    summary = []
    for key in SELECTED:
        tender = candidates.get(key)
        if tender is None:
            print(f"! {key} no está en {CANDIDATES_FILE}")
            continue
        exp = tender["expediente"]
        folder = OUT_DIR / sanitize(exp)
        folder.mkdir(parents=True, exist_ok=True)
        print(f"== {exp} -> {folder}")
        docs = [("PCAP", d) for d in tender["pcap"]] + [("PPT", d) for d in tender["ppt"]] \
            + [("ANEXO", d) for d in tender["otros_docs"]]
        if not tender["pcap"]:
            log_manual(exp, "PCAP", tender["url_ficha"], "sin enlace PCAP en el XML")
        if not tender["ppt"]:
            log_manual(exp, "PPT", tender["url_ficha"], "sin enlace PPT en el XML")
        for n, (tipo, doc) in enumerate(docs, 1):
            base = f"{n:02d}_{tipo}_{sanitize(Path(doc['nombre'] or '').stem, 80)}"
            pdf_path = folder / f"{base}.pdf"
            record = {"expediente": exp, "tipo": tipo, "nombre": doc["nombre"], "url": doc["url"]}
            if pdf_path.exists() and pdf_path.read_bytes()[:4] == b"%PDF":
                data, reason = pdf_path.read_bytes(), None
            else:
                data, reason = download(doc["url"])
            if data is None:
                log_manual(exp, tipo, doc["url"], reason)
                record.update(estado="manual", motivo=reason)
                print(f"  x {tipo} {doc['nombre']}: {reason}")
            else:
                pdf_path.write_bytes(data)
                txt_path = pdf_path.with_suffix(".txt")
                pages, chars, scanned = extract_text(pdf_path, txt_path)
                record.update(estado="ok", pdf=str(pdf_path), txt=str(txt_path),
                              paginas=pages, caracteres=chars, posible_escaneado=scanned)
                flag = f" {SCANNED_MARK}" if scanned else ""
                print(f"  ok {tipo} {pdf_path.name}: {pages} págs, {chars} chars{flag}")
            summary.append(record)
    SUMMARY_FILE.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
