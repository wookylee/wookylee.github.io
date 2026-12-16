#!/usr/bin/env python3
"""Google Drive folder -> site content.

Needs two values (GitHub Actions provides them):
  GOOGLE_CREDENTIALS  the service account key JSON (GitHub secret)
  DRIVE_FOLDER_ID     the wookylee-site folder ID
If either is missing nothing changes, and the site builds from the repo's default content.

Drive layout (Korean names from the first version are still recognised):
  Macro/       Google Docs, one per macro view
  Companies/   Google Docs, one per company write-up (link it with "Tickers:")
  Notes/       Google Docs, everything else
  Drafts/      never read
  Pages/       the documents "Process" and "About"
  Coverage     Google Sheet: the coverage list
  Positions    Google Sheet: the model portfolio log (only rows ticked Public)
  Settings     Google Sheet: site wording and settings

Lines at the top of a document become its details (all optional):
  Stage: Seed | Sprout | Evergreen
  Summary: one line for lists
  Tags: Semiconductors, AI infrastructure
  Tickers: NVDA, AVGO
  Date: 2026-12-16        (defaults to the day the document was created)
  Slug: nvda-q3           (the address; defaults to one made from the document ID)
  Kind: Macro | Company | Note   (defaults to the folder it sits in)
"""
from __future__ import annotations

import base64
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES_DIR = ROOT / "src" / "content" / "notes"
PAGES_DIR = ROOT / "src" / "content" / "pages"
DATA = ROOT / "src" / "data"
MEDIA = ROOT / "public" / "media"
KST = dt.timezone(dt.timedelta(hours=9))

DOC = "application/vnd.google-apps.document"
SHEET = "application/vnd.google-apps.spreadsheet"
FOLDER = "application/vnd.google-apps.folder"

FOLDER_KINDS = {"macro": ("Macro", "매크로"), "company": ("Companies", "기업"), "note": ("Notes", "노트", "notes")}
PAGES_FOLDER = ("Pages", "페이지", "pages")
SHEETS = {"coverage": ("Coverage", "커버리지"), "positions": ("Positions", "포지션", "positions"),
          "settings": ("Settings", "설정", "settings")}

STAGES = {"seed": "seed", "씨앗": "seed", "sprout": "sprout", "새싹": "sprout", "evergreen": "evergreen", "상록": "evergreen"}
KINDS = {"macro": "macro", "company": "company", "companies": "company", "note": "note", "notes": "note",
         "매크로": "macro", "기업": "company", "노트": "note"}
META_KEYS = {"kind": "kind", "type": "kind", "stage": "stage", "summary": "summary", "tags": "tags",
             "tickers": "tickers", "ticker": "tickers", "date": "planted", "planted": "planted", "slug": "slug",
             "종류": "kind", "단계": "stage", "요약": "summary", "태그": "tags", "티커": "tickers", "날짜": "planted", "주소": "slug"}
PAGE_FILES = {"process": "process", "about": "about", "운용 원칙": "process", "원칙": "process", "소개": "about"}
PAGE_TITLES = {"process": "Process", "about": "About"}

POSITION_COLS = {"public": ("Public", "공개"), "ticker": ("Ticker", "티커"), "name": ("Name", "Company", "종목명"),
                 "entry": ("Entry date", "Entry", "진입일"), "weight": ("Weight", "비중"),
                 "exit_rule": ("Exit rule", "청산 조건"), "exit": ("Exit date", "Exit", "청산일"),
                 "review": ("Review", "회고"), "note": ("Note", "관련 노트"), "benchmark": ("Benchmark", "비교 지수")}
EVIDENCE = [("Quarterly results", ("Quarterly results", "분기 실적")), ("Versus peers", ("Versus peers", "경쟁사 대비")),
            ("Market position", ("Market position", "시장 포지션"))]
COVERAGE_COLS = {"ticker": ("Ticker",), "name": ("Name", "Company"), "theme": ("Theme",), "status": ("Status",),
                 "bench": ("Benchmark",), "why": ("Why", "Why it is here", "Thesis")}
STATUSES = ("Watchlist", "Researching", "Watching", "Passed")
YES = {"TRUE", "Y", "YES", "O", "✓", "✔", "1", "공개"}


def log(msg: str) -> None:
    print(f"[sync] {msg}", file=sys.stderr)


# --------------------------------------------------------------------------- drive

def connect():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    info = json.loads(os.environ["GOOGLE_CREDENTIALS"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def children(drive, folder_id: str) -> list[dict]:
    items, token = [], None
    while True:
        res = drive.files().list(
            q=f"'{folder_id}' in parents and trashed = false",
            fields="nextPageToken, files(id, name, mimeType, createdTime, modifiedTime)",
            pageSize=200, pageToken=token, supportsAllDrives=True, includeItemsFromAllDrives=True,
        ).execute()
        items += res.get("files", [])
        token = res.get("nextPageToken")
        if not token:
            return items


def export(drive, file_id: str, mime: str) -> str:
    data = drive.files().export(fileId=file_id, mimeType=mime).execute()
    return data.decode("utf-8") if isinstance(data, bytes) else str(data)


def kst_date(ts: str) -> dt.date:
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(KST).date()


# --------------------------------------------------------------------------- parsing

def parse_date(text: str):
    """Accepts 2026-03-02, 2026. 3. 2, 2026/3/2 and 2026.03.02."""
    m = re.search(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})", text or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_weight(text: str):
    t = (text or "").replace(",", "").strip()
    if not t:
        return None
    try:
        v = float(t.rstrip("%"))
    except ValueError:
        return None
    return v / 100 if t.endswith("%") or v > 1 else v


def split_list(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,，、/]", text or "") if x.strip()]


def strip_md(line: str) -> str:
    return re.sub(r"[*_`\\]", "", line).strip()


def split_meta(md: str, title: str) -> tuple[dict, str]:
    lines = md.replace("\r\n", "\n").split("\n")
    meta, i = {}, 0
    # drop a title line at the very top: the site uses the document name as the title
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines) and (re.match(r"^#\s", lines[i])
                           or (re.match(r"^##\s", lines[i]) and strip_md(lines[i].lstrip("#")) == title.strip())):
        i += 1
    while i < len(lines):
        raw = strip_md(lines[i])
        if not raw:
            i += 1
            continue
        m = re.match(r"^([^:：]{1,10})\s*[:：]\s*(.*)$", raw)
        key = m.group(1).strip().lower() if m else ""
        if not m or key not in META_KEYS:
            break
        if m.group(2).strip():  # an empty field such as "Summary:" is skipped
            meta[META_KEYS[key]] = m.group(2).strip()
        i += 1
    return meta, "\n".join(lines[i:]).strip() + "\n"


LIST_ITEM = re.compile(r"^\s*([-*+]|\d+[.)])\s+")


def normalize_body(md: str) -> str:
    """One Docs paragraph = one Markdown block.

    If the export has no blank line between paragraphs, Markdown would join them, so blank lines are added.
    List items, table rows and code blocks are left together. Bold wrapped around headings is removed.
    """
    out, fence, prev = [], False, ""
    for line in md.split("\n"):
        s = line.strip()
        is_fence = s.startswith("```") or s.startswith("~~~")
        if fence:
            out.append(line)
            fence = not is_fence
            prev = line
            continue
        if is_fence:
            fence = True
        elif s and prev.strip():
            keep_list = LIST_ITEM.match(prev) and (LIST_ITEM.match(line) or line[:1] in (" ", "\t"))
            keep_table = prev.lstrip().startswith("|") and s.startswith("|")
            keep_quote = prev.lstrip().startswith(">") and s.startswith(">")
            if not (keep_list or keep_table or keep_quote):
                out.append("")
        m = re.match(r"^(#{1,6})\s+\*\*(.+?)\*\*\s*$", line)
        if m:
            line = f"{m.group(1)} {m.group(2)}"
        out.append(line)
        prev = line
    return "\n".join(out)


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:60]


def extract_images(body: str, slug: str, out_dir: Path) -> str:
    """Docs embeds images in the Markdown as base64; write them out as files."""
    n = 0

    def save(mime: str, b64: str) -> str:
        nonlocal n
        n += 1
        ext = {"image/jpeg": "jpg", "image/jpg": "jpg", "image/gif": "gif", "image/webp": "webp"}.get(mime, "png")
        out_dir.mkdir(parents=True, exist_ok=True)
        name = f"{slug}-{n}.{ext}"
        (out_dir / name).write_bytes(base64.b64decode(b64))
        return f"/media/notes/{name}"

    body = re.sub(r"^\[([^\]]+)\]:\s*<?data:(image/[\w.+-]+);base64,([A-Za-z0-9+/=\s]+?)>?\s*$",
                  lambda m: f"[{m.group(1)}]: {save(m.group(2), m.group(3))}", body, flags=re.M)
    body = re.sub(r"\((data:(image/[\w.+-]+);base64,([A-Za-z0-9+/=]+))\)",
                  lambda m: f"({save(m.group(2), m.group(3))})", body)
    return body


def frontmatter(fields: dict) -> str:
    lines = ["---"]
    for k, v in fields.items():
        if v is None or v == "" or (v == [] and k != "tickers"):
            continue
        lines.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


def column(cell: dict, names: tuple) -> str:
    for n in names:
        for k, v in cell.items():
            if k.lower() == n.lower():
                return v
    return ""


# --------------------------------------------------------------------------- sync parts

def sync_writing(drive, folders: dict[str, dict]) -> int:
    shutil.rmtree(NOTES_DIR, ignore_errors=True)
    shutil.rmtree(MEDIA / "notes", ignore_errors=True)
    NOTES_DIR.mkdir(parents=True)
    used, count = set(), 0
    for default_kind, folder in folders.items():
        for f in children(drive, folder["id"]):
            if f["mimeType"] != DOC:
                continue
            md = export(drive, f["id"], "text/markdown")
            meta, body = split_meta(md, f["name"])
            slug = slugify(meta.get("slug", "")) or "n-" + hashlib.sha1(f["id"].encode()).hexdigest()[:7]
            while slug in used:
                slug += "-2"
            used.add(slug)
            body = extract_images(normalize_body(body), slug, MEDIA / "notes")
            planted = parse_date(meta.get("planted", "")) or kst_date(f["createdTime"])
            tended = max(kst_date(f["modifiedTime"]), planted)
            fields = {
                "title": f["name"].strip(),
                "kind": KINDS.get(meta.get("kind", "").strip().lower(), default_kind),
                "stage": STAGES.get(meta.get("stage", "").strip().lower(), "sprout"),
                "summary": meta.get("summary"),
                "tags": split_list(meta.get("tags", "")),
                "tickers": [t.upper() for t in split_list(meta.get("tickers", ""))],
                "planted": planted.isoformat(),
                "tended": tended.isoformat(),
            }
            (NOTES_DIR / f"{slug}.md").write_text(frontmatter(fields) + body, encoding="utf-8")
            log(f"{fields['kind']}: {f['name']} -> /notes/{slug}/")
            count += 1
    return count


def sync_pages(drive, folder: dict) -> None:
    for f in children(drive, folder["id"]):
        key = PAGE_FILES.get(f["name"].strip().lower()) or PAGE_FILES.get(f["name"].strip())
        if f["mimeType"] != DOC or not key:
            continue
        meta, body = split_meta(export(drive, f["id"], "text/markdown"), f["name"])
        body = extract_images(normalize_body(body), key, MEDIA / "notes")
        (PAGES_DIR / f"{key}.md").write_text(frontmatter({"title": PAGE_TITLES[key], "summary": meta.get("summary")}) + body,
                                             encoding="utf-8")
        log(f"page: {f['name']} -> /{key}/")


def read_sheet(drive, file: dict) -> list[dict]:
    rows = list(csv.reader(io.StringIO(export(drive, file["id"], "text/csv"))))
    if not rows:
        return []
    header = [h.strip() for h in rows[0]]
    return [{h: (r[i].strip() if i < len(r) else "") for i, h in enumerate(header)} for r in rows[1:]]


def sync_coverage(drive, file: dict) -> None:
    out = []
    for cell in read_sheet(drive, file):
        c = {k: column(cell, names) for k, names in COVERAGE_COLS.items()}
        if not c["ticker"] or not c["name"]:
            continue
        status = next((s for s in STATUSES if s.lower() == c["status"].lower()), "Watchlist")
        out.append({"ticker": c["ticker"].upper(), "name": c["name"], "theme": c["theme"] or "Other",
                    "status": status, "bench": c["bench"].upper() or "SOXX", "why": c["why"]})
    if not out:
        log("coverage sheet is empty; keeping the repo list")
        return
    (DATA / "coverage.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log(f"coverage: {len(out)} companies")


def sync_positions(drive, file: dict) -> None:
    out = []
    for cell in read_sheet(drive, file):
        p = {k: column(cell, names) for k, names in POSITION_COLS.items()}
        if p["public"].upper() not in YES:
            continue
        entry, weight = parse_date(p["entry"]), parse_weight(p["weight"])
        if not p["ticker"] or not entry or not weight:
            log(f"position skipped (check ticker, entry date, weight): {p['ticker']}")
            continue
        exit_ = parse_date(p["exit"])
        out.append({
            "ticker": p["ticker"].upper(), "name": p["name"],
            "entry": entry.isoformat(), "exit": exit_.isoformat() if exit_ else None, "weight": round(weight, 6),
            "evidence": [{"label": label, "text": column(cell, names)} for label, names in EVIDENCE if column(cell, names)],
            "exit_rule": p["exit_rule"], "review": p["review"], "note": p["note"],
            "benchmark": p["benchmark"].upper() or None,
        })
    (DATA / "positions.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"positions: {len(out)} public rows")


def sync_settings(drive, file: dict) -> None:
    current = json.loads((DATA / "settings.json").read_text(encoding="utf-8"))
    kv = {}
    for cell in read_sheet(drive, file):
        vals = list(cell.values())
        if len(vals) >= 2 and vals[0]:
            kv[vals[0].strip().lower()] = vals[1].strip()

    def get(*names):
        return next((kv[n.lower()] for n in names if kv.get(n.lower())), "")

    if v := get("Name", "이름"):
        current["name"] = v
    if v := get("Headline", "헤드라인"):
        current["headline"] = [x.strip() for x in re.split(r"\s*/\s*|\n", v) if x.strip()]
    if v := get("Lead", "소개 문구"):
        current["lead"] = v
    if v := get("Description", "사이트 설명"):
        current["description"] = v
    if v := get("GitHub"):
        current["github"] = v
    facts = []
    for k, v in kv.items():
        m = re.match(r"^(at a glance|한눈에)\s*[:：]?\s*(.+)$", k)
        if m and v:
            label = m.group(2).strip()
            facts.append({"label": label[:1].upper() + label[1:], "value": v})
    if facts:
        current["facts"] = facts
    principles = []
    for n in range(1, 9):
        t = get(f"Principle {n} title", f"원칙{n} 제목")
        if t:
            principles.append({"title": t, "body": get(f"Principle {n} body", f"원칙{n} 내용")})
    if principles:
        current["principles"] = principles
    if v := get("Benchmarks", "비교 지수"):
        current["benchmarks"] = [{"ticker": t.upper(), "label": t.upper()} for t in split_list(v)]
    (DATA / "settings.json").write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log("settings applied")


def pick(items: dict, names: tuple, mime: str):
    lower = {k.lower(): v for k, v in items.items()}
    for name in names:
        f = lower.get(name.lower())
        if f and f["mimeType"] == mime:
            return f
    return None


def main() -> int:
    if not os.environ.get("GOOGLE_CREDENTIALS") or not os.environ.get("DRIVE_FOLDER_ID"):
        log("GOOGLE_CREDENTIALS or DRIVE_FOLDER_ID missing; skipping Drive sync (repo content is used)")
        return 0
    drive = connect()
    items = {f["name"].strip(): f for f in children(drive, os.environ["DRIVE_FOLDER_ID"])}
    folders = {kind: f for kind, names in FOLDER_KINDS.items() if (f := pick(items, names, FOLDER))}
    if not folders:
        # wrong folder ID, or the folder is not shared with the service account: stop, keep the live site
        raise SystemExit("No Macro, Companies or Notes folder found. Check the folder ID and that it is shared "
                         "with the service account.")
    n = sync_writing(drive, folders)
    if pages := pick(items, PAGES_FOLDER, FOLDER):
        sync_pages(drive, pages)
    if coverage := pick(items, SHEETS["coverage"], SHEET):
        sync_coverage(drive, coverage)
    if positions := pick(items, SHEETS["positions"], SHEET):
        sync_positions(drive, positions)
    if settings := pick(items, SHEETS["settings"], SHEET):
        sync_settings(drive, settings)
    log(f"done: {n} documents")
    return 0


if __name__ == "__main__":
    sys.exit(main())
