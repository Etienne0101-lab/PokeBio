"""PAI research ingestion: OpenAlex / Europe PMC / PubMed.

All three are free, no-key public APIs. Results enter the
*proposed-evidence queue only* — never authoritative knowledge.
Claim extraction is deliberately shallow and labelled: title +
abstract snippet + heuristic evidence grade. A publication is not a
fact; Stephen (or a future governed review) promotes evidence.
Network failures return labelled empty results, never fabricated
records.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

TIMEOUT_S = 8
MAX_PER_SOURCE = 5
UA = {"User-Agent": "PokeBio-PAI/1.0 (research ingestion; proposed-evidence queue)"}


def _get_json(url: str) -> Any:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _grade(cited_by: int | None, has_abstract: bool) -> str:
    """Heuristic triage grade, not a quality judgement."""
    if cited_by is not None and cited_by >= 50 and has_abstract:
        return "B_heuristic_well_cited"
    if has_abstract:
        return "C_heuristic_abstract_available"
    return "D_heuristic_metadata_only"


def _item(source: str, ext_id: str, title: str, year: Any,
          abstract: str, url: str, cited_by: int | None = None,
          licence: str = "metadata; check source for full-text rights"
          ) -> dict[str, Any]:
    return {
        "source": source, "external_id": str(ext_id),
        "title": (title or "")[:300], "year": year,
        "claim_snippet": (abstract or "")[:600],
        "claim_label": "unverified extraction — proposed evidence only",
        "url": url, "cited_by": cited_by,
        "evidence_grade": _grade(cited_by, bool(abstract)),
        "licence": licence,
    }


def search_openalex(query: str, limit: int = MAX_PER_SOURCE) -> list[dict]:
    q = urllib.parse.quote(query)
    data = _get_json(
        f"https://api.openalex.org/works?search={q}"
        f"&per-page={min(limit, MAX_PER_SOURCE)}"
        "&select=id,title,publication_year,abstract_inverted_index,"
        "cited_by_count,doi,open_access")
    out = []
    for w in data.get("results", []):
        abstract = ""
        inv = w.get("abstract_inverted_index") or {}
        if inv:
            words = sorted(((pos, word) for word, poss in inv.items()
                            for pos in poss))
            abstract = " ".join(word for _, word in words)
        out.append(_item("openalex", w.get("id", ""), w.get("title", ""),
                         w.get("publication_year"), abstract,
                         w.get("doi") or w.get("id", ""),
                         w.get("cited_by_count")))
    return out


def search_europepmc(query: str, limit: int = MAX_PER_SOURCE) -> list[dict]:
    q = urllib.parse.quote(query)
    data = _get_json(
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
        f"?query={q}&format=json&pageSize={min(limit, MAX_PER_SOURCE)}"
        "&resultType=core")
    out = []
    for r in data.get("resultList", {}).get("result", []):
        ext = r.get("id", "")
        out.append(_item(
            "europepmc", ext, r.get("title", ""), r.get("pubYear"),
            r.get("abstractText", ""),
            f"https://europepmc.org/article/{r.get('source','MED')}/{ext}",
            r.get("citedByCount")))
    return out


def search_pubmed(query: str, limit: int = MAX_PER_SOURCE) -> list[dict]:
    q = urllib.parse.quote(query)
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
    data = _get_json(f"{base}/esearch.fcgi?db=pubmed&term={q}"
                     f"&retmax={min(limit, MAX_PER_SOURCE)}&retmode=json")
    ids = data.get("esearchresult", {}).get("idlist", [])
    if not ids:
        return []
    summ = _get_json(f"{base}/esummary.fcgi?db=pubmed"
                     f"&id={','.join(ids)}&retmode=json")
    out = []
    for pid in ids:
        r = summ.get("result", {}).get(pid, {})
        out.append(_item("pubmed", pid, r.get("title", ""),
                         (r.get("pubdate") or "")[:4] or None, "",
                         f"https://pubmed.ncbi.nlm.nih.gov/{pid}/"))
    return out


SOURCES = {"openalex": search_openalex, "europepmc": search_europepmc,
           "pubmed": search_pubmed}


def ingest(query: str, sources: list[str] | None = None) -> dict[str, Any]:
    """Search bounded sources; per-source failure is labelled, not fatal."""
    query = (query or "").strip()[:200]
    if not query:
        raise ValueError("query required")
    wanted = [s for s in (sources or list(SOURCES)) if s in SOURCES]
    items: list[dict[str, Any]] = []
    report: dict[str, Any] = {}
    for name in wanted:
        try:
            found = SOURCES[name](query)
            report[name] = {"ok": True, "found": len(found)}
            items.extend(found)
        except Exception as exc:  # network/parse: honest empty
            report[name] = {"ok": False, "found": 0,
                            "error": type(exc).__name__}
    # Dedupe by normalised title across sources.
    seen: set[str] = set()
    deduped = []
    for it in items:
        key = "".join(c for c in it["title"].lower() if c.isalnum())[:80]
        if key and key in seen:
            continue
        seen.add(key)
        deduped.append(it)
    return {"query": query, "sources": report, "items": deduped,
            "label": "proposed evidence only — not authoritative"}
