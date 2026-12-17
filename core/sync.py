"""Gleicht den OneDrive-Ordner mit dem Suchindex ab (neu / geändert / gelöscht)."""
from __future__ import annotations

from typing import Callable

from . import graph
from .ai import AI
from .config import Config
from .db import DB
from .indexer import delete_document, index_pdf
from .topics import name_stem


def run_sync(cfg: Config, db: DB, ai: AI, log: Callable[[str], None] = print) -> dict:
    if not cfg.ms_client_id:
        raise RuntimeError("MS_CLIENT_ID fehlt.")
    token = graph.get_access_token(cfg.ms_client_id, db)
    remote = graph.list_pdfs(token, cfg.onedrive_root)
    log(f"📂 {len(remote)} PDFs in OneDrive/{cfg.onedrive_root}")

    known = {
        d["onedrive_item_id"]: d
        for d in db.select("documents", {"source": "eq.onedrive",
                                         "select": "id,onedrive_item_id,content_tag,indexed_at,path,fach,name"})
    }
    remote_ids = {f["id"] for f in remote}

    stats = {"neu": 0, "aktualisiert": 0, "verschoben": 0, "gelöscht": 0, "seiten": 0, "fehler": 0}

    # Gleicher Dateiname in mehreren Ordnern: meist eine versehentliche Kopie im falschen Fach.
    for warnung in doppelte_namen(remote):
        log(warnung)

    for item_id, d in known.items():
        if item_id not in remote_ids:
            log(f"🗑  entfernt: {d['path']}")
            delete_document(db, d["id"])
            stats["gelöscht"] += 1

    # In OneDrive verschoben oder umbenannt, Inhalt unverändert: nur Ordner/Fach/Name nachziehen.
    # Ohne das blieb ein verschobenes PDF im Index beim alten Fach stehen.
    for f in remote:
        d = known.get(f["id"])
        if d and d["content_tag"] == f["tag"] and d["indexed_at"] and (
                d.get("path") != f["path"] or d.get("fach") != f["fach"] or d.get("name") != f["name"]):
            db.update("documents", {"id": f"eq.{d['id']}"},
                      {"path": f["path"], "fach": f["fach"], "name": f["name"], "web_url": f["web_url"]})
            log(f"↪  verschoben: {d.get('path')} → {f['path']}")
            stats["verschoben"] += 1

    todo = [f for f in remote
            if f["id"] not in known
            or known[f["id"]]["content_tag"] != f["tag"]
            or not known[f["id"]]["indexed_at"]]
    log(f"🔄 {len(todo)} Dateien einzulesen")

    # Manuell hochgeladene Kopien derselben Datei werden durch die OneDrive-Version ersetzt
    uploads: dict[str, list[dict]] = {}
    for d in db.select("documents", {"source": "eq.upload", "select": "id,name,fach"}):
        uploads.setdefault(name_stem(d["name"]), []).append(d)

    for f in todo:
        is_new = f["id"] not in known
        log(f"→ {f['path']}")
        try:
            pdf = graph.download(token, f["id"])
            n = index_pdf(db, ai, pdf, {
                "onedrive_item_id": f["id"], "name": f["name"], "path": f["path"], "fach": f["fach"],
                "content_tag": f["tag"], "last_modified": f["modified"], "web_url": f["web_url"],
                "source": "onedrive",
            }, log=log)
            stats["seiten"] += n
            for dup in uploads.pop(name_stem(f["name"]), []):
                delete_document(db, dup["id"])
                log(f"   ↻ ersetzt manuellen Upload ({dup['fach']} / {dup['name']})")
            stats["neu" if is_new else "aktualisiert"] += 1
            log(f"   ✓ {n} Seiten")
        except Exception as e:
            stats["fehler"] += 1
            log(f"   ✗ Fehler: {e}")
    return stats


def doppelte_namen(remote: list[dict]) -> list[str]:
    """Warnt, wenn derselbe Dateiname in Ordnern verschiedener Fächer liegt."""
    by_name: dict[str, list[str]] = {}
    for f in remote:
        by_name.setdefault(f["name"].lower(), []).append(f["fach"])
    out = []
    for name, faecher in sorted(by_name.items()):
        haupt = {fa.split("/")[0] for fa in faecher}
        if len(haupt) > 1:
            out.append(f"⚠  gleiche Datei in mehreren Fächern: {name} ({', '.join(sorted(faecher))})")
    return out
