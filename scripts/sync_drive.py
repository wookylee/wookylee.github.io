#!/usr/bin/env python3
"""구글 드라이브 폴더 → 사이트 콘텐츠 동기화.

필요한 값 (GitHub Actions에서 넣어 줌)
  GOOGLE_CREDENTIALS  서비스 계정 키 JSON 전체 (GitHub Secret)
  DRIVE_FOLDER_ID     wookylee-site 폴더 ID
둘 중 하나라도 없으면 아무것도 바꾸지 않는다 → 레포에 있는 기본 콘텐츠로 빌드된다.

드라이브 폴더 구조 (한글·영문 이름 모두 인식)
  노트/ (notes)      Google Docs 한 개 = 노트 한 편 (사이트에 공개)
  초안/ (drafts)     초안 (읽지 않음)
  페이지/ (pages)    '운용 원칙', '소개' 문서
  포지션 (positions) Google Sheets: 포지션 기록 ('공개'에 체크한 행만)
  설정 (settings)    Google Sheets: 사이트 문구와 설정

노트 문서 맨 위에 아래처럼 적으면 메타데이터로 읽는다 (모두 선택).
  단계: 씨앗 | 새싹 | 상록
  요약: 목록에 보일 한 줄
  태그: 반도체, AI 인프라
  티커: NVDA, AVGO
  날짜: 2026-12-10        (없으면 문서를 만든 날)
  주소: nvda-q3           (영문 주소. 없으면 문서 ID로 자동 생성)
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

STAGES = {"씨앗": "seed", "아이디어": "seed", "seed": "seed",
          "새싹": "sprout", "검증": "sprout", "검증 중": "sprout", "sprout": "sprout",
          "상록": "evergreen", "확정": "evergreen", "evergreen": "evergreen"}
META_KEYS = {"단계": "stage", "요약": "summary", "태그": "tags", "티커": "tickers", "날짜": "planted", "주소": "slug"}
PAGE_FILES = {"운용 원칙": "principles", "원칙": "principles", "소개": "about"}
ITEM_NAMES = {"notes": ("노트", "notes"), "pages": ("페이지", "pages"),
              "positions": ("포지션", "positions"), "settings": ("설정", "settings")}
POSITION_COLS = {"공개": "public", "티커": "ticker", "종목명": "name", "진입일": "entry", "비중": "weight",
                 "청산 조건": "exit_rule", "청산일": "exit", "회고": "review", "관련 노트": "note", "비교 지수": "benchmark"}
EVIDENCE_COLS = ["분기 실적", "경쟁사 대비", "시장 포지션"]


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
    """2026-03-02 / 2026. 3. 2 / 2026/3/2 / 2026.03.02 를 모두 받는다."""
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
    # 문서 맨 위의 제목 줄은 버린다 (사이트가 문서 이름을 제목으로 쓴다)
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
        m = re.match(r"^([^:：]{1,8})\s*[:：]\s*(.*)$", raw)
        if not m or m.group(1).strip() not in META_KEYS:
            break
        if m.group(2).strip():  # 비워 둔 칸(예: '요약:')은 건너뛴다
            meta[META_KEYS[m.group(1).strip()]] = m.group(2).strip()
        i += 1
    return meta, "\n".join(lines[i:]).strip() + "\n"


LIST_ITEM = re.compile(r"^\s*([-*+]|\d+[.)])\s+")


def normalize_body(md: str) -> str:
    """Docs 문단 하나 = Markdown 블록 하나가 되도록 정리한다.

    내보내기 결과에 문단 사이 빈 줄이 없으면 Markdown이 문단을 한 줄로 이어 붙이므로 빈 줄을 넣는다.
    목록 항목끼리, 표의 행끼리, 코드 블록 안은 그대로 둔다. 제목에 붙은 굵게(**)도 떼어 낸다.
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
    """Docs가 Markdown 안에 base64로 넣은 이미지를 파일로 빼낸다."""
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
        if v is None or v == [] or v == "":
            continue
        lines.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


# --------------------------------------------------------------------------- sync parts

def sync_notes(drive, folder: dict) -> int:
    docs = [f for f in children(drive, folder["id"]) if f["mimeType"] == DOC]
    shutil.rmtree(NOTES_DIR, ignore_errors=True)
    shutil.rmtree(MEDIA / "notes", ignore_errors=True)
    NOTES_DIR.mkdir(parents=True)
    used = set()
    for f in docs:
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
            "stage": STAGES.get(meta.get("stage", "").strip(), "sprout"),
            "summary": meta.get("summary"),
            "tags": split_list(meta.get("tags", "")),
            "tickers": [t.upper() for t in split_list(meta.get("tickers", ""))],
            "planted": planted.isoformat(),
            "tended": tended.isoformat(),
        }
        (NOTES_DIR / f"{slug}.md").write_text(frontmatter(fields) + body, encoding="utf-8")
        log(f"노트: {f['name']} → /notes/{slug}/")
    return len(docs)


def sync_pages(drive, folder: dict) -> None:
    for f in children(drive, folder["id"]):
        key = PAGE_FILES.get(f["name"].strip())
        if f["mimeType"] != DOC or not key:
            continue
        meta, body = split_meta(export(drive, f["id"], "text/markdown"), f["name"])
        body = extract_images(normalize_body(body), key, MEDIA / "notes")
        title = "운용 원칙" if key == "principles" else "소개"
        (PAGES_DIR / f"{key}.md").write_text(frontmatter({"title": title, "summary": meta.get("summary")}) + body,
                                             encoding="utf-8")
        log(f"페이지: {f['name']} → /{key}/")


def read_sheet(drive, file: dict) -> list[list[str]]:
    return list(csv.reader(io.StringIO(export(drive, file["id"], "text/csv"))))


def sync_positions(drive, file: dict) -> None:
    rows = read_sheet(drive, file)
    if not rows:
        return
    header = [h.strip() for h in rows[0]]
    out = []
    for r in rows[1:]:
        cell = {h: (r[i].strip() if i < len(r) else "") for i, h in enumerate(header)}
        if cell.get("공개", "").upper() not in ("TRUE", "Y", "YES", "O", "공개", "✓", "✔", "1"):
            continue
        entry, weight = parse_date(cell.get("진입일", "")), parse_weight(cell.get("비중", ""))
        if not cell.get("티커") or not entry or not weight:
            log(f"포지션 행 건너뜀 (티커·진입일·비중 확인): {cell.get('티커')}")
            continue
        exit_ = parse_date(cell.get("청산일", ""))
        out.append({
            "ticker": cell["티커"].upper(), "name": cell.get("종목명", ""),
            "entry": entry.isoformat(), "exit": exit_.isoformat() if exit_ else None, "weight": round(weight, 6),
            "evidence": [{"label": c, "text": cell[c]} for c in EVIDENCE_COLS if cell.get(c)],
            "exit_rule": cell.get("청산 조건", ""), "review": cell.get("회고", ""),
            "note": cell.get("관련 노트", ""), "benchmark": cell.get("비교 지수", "").upper() or None,
        })
    (DATA / "positions.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"포지션 {len(out)}개 (공개 체크한 행)")


def sync_settings(drive, file: dict) -> None:
    current = json.loads((DATA / "settings.json").read_text(encoding="utf-8"))
    kv = {}
    for r in read_sheet(drive, file)[1:]:
        if len(r) >= 2 and r[0].strip():
            kv[r[0].strip()] = r[1].strip()
    if kv.get("이름"):
        current["name"] = kv["이름"]
    if kv.get("헤드라인"):
        current["headline"] = [x.strip() for x in re.split(r"\s*/\s*|\n", kv["헤드라인"]) if x.strip()]
    if kv.get("소개 문구"):
        current["lead"] = kv["소개 문구"]
    if kv.get("사이트 설명"):
        current["description"] = kv["사이트 설명"]
    if kv.get("GitHub"):
        current["github"] = kv["GitHub"]
    facts = [{"label": k.replace("한눈에 ", "").strip(), "value": v} for k, v in kv.items() if k.startswith("한눈에") and v]
    if facts:
        current["facts"] = facts
    principles = []
    for n in range(1, 9):
        t, b = kv.get(f"원칙{n} 제목"), kv.get(f"원칙{n} 내용")
        if t:
            principles.append({"title": t, "body": b or ""})
    if principles:
        current["principles"] = principles
    if kv.get("비교 지수"):
        current["benchmarks"] = [{"ticker": t.upper(), "label": t.upper()} for t in split_list(kv["비교 지수"])]
    (DATA / "settings.json").write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    log("설정 반영")


def pick(items: dict, key: str, mime: str):
    for name in ITEM_NAMES[key]:
        f = items.get(name)
        if f and f["mimeType"] == mime:
            return f
    return None


def main() -> int:
    if not os.environ.get("GOOGLE_CREDENTIALS") or not os.environ.get("DRIVE_FOLDER_ID"):
        log("GOOGLE_CREDENTIALS 또는 DRIVE_FOLDER_ID가 없어 드라이브 동기화를 건너뜁니다 (레포 기본 콘텐츠 사용)")
        return 0
    drive = connect()
    items = {f["name"].strip(): f for f in children(drive, os.environ["DRIVE_FOLDER_ID"])}
    notes = pick(items, "notes", FOLDER)
    if not notes:
        # 폴더 ID가 틀렸거나 서비스 계정에 공유되지 않은 경우: 배포하지 않고 멈춘다 (지금 사이트가 그대로 유지됨)
        raise SystemExit("드라이브에서 '노트' 폴더를 찾지 못했습니다. 폴더 ID와 서비스 계정 공유를 확인하세요.")
    n = sync_notes(drive, notes)
    if pages := pick(items, "pages", FOLDER):
        sync_pages(drive, pages)
    if positions := pick(items, "positions", SHEET):
        sync_positions(drive, positions)
    if settings := pick(items, "settings", SHEET):
        sync_settings(drive, settings)
    log(f"완료: 노트 {n}편")
    return 0


if __name__ == "__main__":
    sys.exit(main())
