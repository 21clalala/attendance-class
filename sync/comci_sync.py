"""
컴시간알리미 → Supabase 시간표 동기화

GitHub Actions(.github/workflows/comci-sync.yml)가 평일 정해진 시각에 실행합니다.
실제 브라우저(Playwright)로 컴시간 학생 시간표 화면을 열고, 학생이 보는 것처럼 학교 검색 → 주 → 반을
골라 화면에 그려진 시간표 표를 그대로 읽습니다. 컴시간이 내부 자료 이름·암호화를 바꿔도 화면 표는 그대로라
이 방식이 가장 덜 깨집니다. (화면에는 선생님 이름이 두 글자만 보이므로 저장된 선생님 목록과 맞춰 번호를 정함)
- 전체 학년·반의 이번 주와 다음 주 시간표(교체 반영)를 comci_slot 에 저장
- 선생님 번호와 컴시간에 보이는 이름을 comci_teacher 에 저장 (관리자가 입력한 실명은 건드리지 않음)
- 결과를 comci_config 의 last_run_at / last_ok / last_message 에 기록 (관리자 페이지에서 확인)

필요한 GitHub Secret: COMCI_SYNC_TOKEN  (관리자 페이지 [컴시간] 탭의 동기화 토큰)
Supabase 주소와 공개 키는 저장소의 config.js 에서 읽습니다.
이 토큰으로는 컴시간 시간표 자료만 쓸 수 있습니다 (DB 함수 comci_sync_* 가 토큰을 확인).
"""
from __future__ import annotations

import os
import re
import sys
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

KST = timezone(timedelta(hours=9))


# ---------------------------------------------------------------- Supabase
def read_config_js() -> tuple[str, str]:
    cfg = (Path(__file__).resolve().parent.parent / "config.js").read_text(encoding="utf-8")
    url = re.search(r'SUPABASE_URL:\s*"([^"]+)"', cfg)
    key = re.search(r'SUPABASE_KEY:\s*"([^"]+)"', cfg)
    if not url or not key:
        raise RuntimeError("config.js 에서 SUPABASE_URL / SUPABASE_KEY 를 찾지 못했습니다.")
    return url.group(1).rstrip("/"), key.group(1)


class SB:
    """토큰을 확인하는 DB 함수(comci_sync_*)만 호출합니다."""

    def __init__(self, url: str, public_key: str, token: str):
        self.base = url + "/rest/v1/rpc/"
        self.h = {"apikey": public_key, "Content-Type": "application/json"}
        if public_key.startswith("eyJ"):  # 예전 JWT 형식 anon 키
            self.h["Authorization"] = f"Bearer {public_key}"
        self.token = token

    def rpc(self, fn: str, **args):
        r = requests.post(self.base + fn, headers=self.h, json={"p_token": self.token, **args}, timeout=60)
        if r.status_code >= 300:
            msg = r.text[:300]
            if "invalid_sync_token" in msg:
                msg = "동기화 토큰이 맞지 않습니다. [컴시간] 탭의 토큰을 GitHub Secret COMCI_SYNC_TOKEN 에 다시 넣으세요."
            raise RuntimeError(f"Supabase {r.status_code}: {msg}")
        return r.json() if r.text else None


# ---------------------------------------------------------------- 컴시간 화면 읽기
MAX_PERIOD = 9
DAYS = "월화수목금토"

READ_TABLE_JS = r"""() => {
    const t = document.querySelector('#hour table'); if (!t) return null;
    const rows = [...t.rows].map(tr => [...tr.cells].map(td => ({cls: td.className || '', text: td.innerText || '', html: td.innerHTML || ''})));
    return {title: (rows[0] || []).map(c => c.text).join(' '), rows};
}"""


def norm_name(w) -> str:
    return re.sub(r"[\s*＊○●·]", "", str(w or ""))


def parse_week_label(text: str) -> date | None:
    m = re.search(r"(\d{2,4})-(\d{1,2})-(\d{1,2})", text or "")
    if not m:
        return None
    y = int(m.group(1))
    return date(y + 2000 if y < 100 else y, int(m.group(2)), int(m.group(3)))


def parse_table(tbl: dict, start: date) -> list[dict]:
    """화면 표 → [{d, period, subject, short, changed}]"""
    rows = tbl["rows"]
    hdr_i = next((i for i, r in enumerate(rows) if r and r[0]["text"].strip() == "교시"), None)
    if hdr_i is None:
        raise RuntimeError("시간표 표에서 '교시' 머리줄을 찾지 못했습니다.")
    cols = []
    for c in rows[hdr_i][1:]:
        m = re.match(r"\s*([월화수목금토])\s*\((\d+)\)", c["text"])
        if not m:
            cols.append(None)
            continue
        d = start + timedelta(days=DAYS.index(m.group(1)))
        if d.day != int(m.group(2)):     # 머리줄 날짜와 주 목록이 안 맞으면 그 칸은 버림
            cols.append(None)
            continue
        cols.append(d)
    out = []
    for r in rows[hdr_i + 1:]:
        if not r:
            continue
        m = re.match(r"\s*(\d+)", r[0]["text"])
        if not m:
            continue
        period = int(m.group(1))
        if not 1 <= period <= MAX_PERIOD:
            continue
        for j, c in enumerate(r[1:]):
            if j >= len(cols) or cols[j] is None:
                continue
            parts = [x.strip() for x in re.split(r"<br\s*/?>", c["html"], flags=re.I)]
            parts = [re.sub(r"<[^>]+>", "", x).strip() for x in parts]
            parts = [x for x in parts if x]
            if not parts:
                continue
            out.append({"d": cols[j], "period": period, "subject": parts[0][:30],
                        "short": norm_name(parts[1]) if len(parts) > 1 else "",
                        "changed": "변경" in c["cls"]})
    return out


class TeacherMatcher:
    """화면의 두 글자 이름(+과목·반) → 저장된 선생님 번호"""

    def __init__(self, hints: dict):
        self.t = [{"idx": int(x["idx"]), "w": norm_name(x.get("web_name")),
                   "subs": {s.strip() for s in str(x.get("subjects") or "").split(",") if s.strip()}}
                  for x in hints.get("teachers") or []]
        self.recent = {}
        for x in hints.get("recent") or []:
            self.recent[(x["label"], x["subject"], int(x["idx"]))] = int(x["n"])
        self.next_idx = max([x["idx"] for x in self.t] + [0]) + 1
        self.new: dict = {}          # 두 글자 이름 → 새 번호 (처음 보는 선생님)
        self.ambiguous = 0

    def match(self, short: str, subject: str, label: str) -> int | None:
        if not short:
            return None
        c = [x for x in self.t if x["w"] and (x["w"].startswith(short) or short.startswith(x["w"]))]
        if len(c) > 1:
            by_sub = [x for x in c if subject in x["subs"]]
            c = by_sub or c
        if len(c) > 1:
            score = lambda x: (self.recent.get((label, subject, x["idx"]), 0),
                               sum(n for (lb, sj, i), n in self.recent.items() if i == x["idx"] and sj == subject))
            best = sorted(c, key=score, reverse=True)
            if score(best[0]) == score(best[1]):
                self.ambiguous += 1
            c = best[:1]
        if c:
            return c[0]["idx"]
        if short not in self.new:
            self.new[short] = [self.next_idx, set()]
            self.next_idx += 1
        self.new[short][1].add(subject)
        return self.new[short][0]


class ComciScreen:
    URL = "http://comci.net:4082/st"

    def __init__(self, school_name: str, code: int | None):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        self.page = self._browser.new_page(locale="ko-KR")
        self.alerts: list[str] = []

        def on_dialog(d):
            self.alerts.append(d.message)
            d.dismiss()
        self.page.on("dialog", on_dialog)
        p = self.page
        p.goto(self.URL, wait_until="networkidle", timeout=60000)
        p.wait_for_selector("#sc", timeout=30000)
        p.fill("#sc", school_name)
        p.press("#sc", "Enter")
        p.wait_for_selector("#학교명단검색 a", timeout=30000)
        links = p.locator("#학교명단검색 a")
        target = None
        for i in range(links.count()):
            a = links.nth(i)
            oc, tx = a.get_attribute("onclick") or "", a.inner_text().strip()
            if (code and re.search(rf"\b{code}\b", oc)) or (not code and tx == school_name):
                target = a
                break
        if target is None:
            found = [links.nth(i).inner_text().strip() for i in range(min(links.count(), 8))]
            raise RuntimeError(f"컴시간 학교 검색에서 '{school_name}'({code or '번호 없음'})을 찾지 못했습니다. 검색 결과: {', '.join(found) or '없음'}")
        target.click()
        p.wait_for_function("() => { const b = document.getElementById('ba'); return b && b.options.length > 1; }", timeout=45000)

    def weeks(self) -> list[tuple[str, str]]:
        return self.page.evaluate("() => [...document.getElementById('nal').options].map(o => [o.value, o.text])")

    def classes(self) -> list[str]:
        return self.page.evaluate("() => [...document.getElementById('ba').options].map(o => o.value).filter(v => /^\\d+-\\d+$/.test(v))")

    def read_week(self, value: str, start: date, labels: list[str], first: bool) -> dict:
        import time
        p = self.page
        for attempt in range(4):
            if not first or attempt:
                self.alerts.clear()
                p.select_option("#nal", value)
                p.wait_for_load_state("networkidle", timeout=30000)
                time.sleep(2 + 10 * attempt)
            out, bad = {}, 0
            for lb in labels:
                p.select_option("#ba", lb)
                tbl = p.evaluate(READ_TABLE_JS)
                if not tbl:
                    bad += 1
                    continue
                rows = parse_table(tbl, start)
                if not rows and any("(" in c["text"] for c in (tbl["rows"][1] if len(tbl["rows"]) > 1 else [])):
                    bad += 1     # 머리줄 날짜가 이 주와 다름 → 아직 이전 주 자료
                out[lb] = rows
            if bad <= len(labels) // 4 and any(out.values()):
                return out
        raise RuntimeError(f"{start} 주 시간표를 화면에서 읽지 못했습니다. 화면 안내: {' / '.join(self.alerts) or '없음'}")

    def close(self):
        try:
            self._browser.close()
        finally:
            self._pw.stop()


def run(sb: SB, today: date) -> str:
    cfg = sb.rpc("comci_sync_config") or {}
    if cfg.get("enabled") is False:
        return "연동이 꺼져 있어 건너뜀"
    name = (cfg.get("school_name") or os.environ.get("SCHOOL_NAME") or "").strip()
    code = int(cfg["school_code"]) if cfg.get("school_code") else None
    if not name:
        raise RuntimeError("관리자 페이지 [컴시간] 탭에서 학교 이름을 먼저 저장하세요.")
    dry = bool(os.environ.get("COMCI_DRY"))     # 시험 실행: 읽기만 하고 저장하지 않음
    try:
        hints = sb.rpc("comci_sync_teacher_hints") or {}
    except RuntimeError as e:
        if not dry:
            if "comci_sync_teacher_hints" in str(e) or "PGRST202" in str(e):
                raise RuntimeError("Supabase 에 migrate-030.sql 을 먼저 실행하세요 (선생님 맞추기 함수).") from e
            raise
        hints = {}
    tm = TeacherMatcher(hints)

    sc = ComciScreen(name, code)
    try:
        weeks = sc.weeks()
        labels = sc.classes()
        if not labels:
            raise RuntimeError("컴시간 화면에 반 목록이 없습니다.")
        all_rows, week_labels, tsubs, to_save = [], [], {}, []
        for i, (val, text) in enumerate(weeks):
            start = parse_week_label(text)
            if not start:
                continue
            start = start - timedelta(days=start.weekday())
            if start + timedelta(days=6) < today:      # 지난주는 건너뜀
                continue
            per_class = sc.read_week(val, start, labels, first=(i == 0))
            rows = []
            for lb, cells in per_class.items():
                for c in cells:
                    idx = tm.match(c["short"], c["subject"], lb)
                    rows.append({"label": lb, "d": c["d"].isoformat(), "period": c["period"], "subject": c["subject"],
                                 "teacher_idx": idx, "changed": c["changed"]})
                    if idx:
                        tsubs.setdefault(idx, set()).add(c["subject"])
            if not rows:
                continue
            dates = sorted({(start + timedelta(days=k)).isoformat() for k in range(6)})
            to_save.append((dates, rows))
            if dry:
                print("시험 실행", text, len(rows), "칸 · 예:", rows[:3])
            all_rows += rows
            week_labels.append(text.strip())
    finally:
        sc.close()

    if not all_rows:
        raise RuntimeError("받아 온 수업이 없습니다. 컴시간 화면에 시간표가 보이는지 확인하세요.")
    # 안전장치: 저장된 선생님 목록과 거의 안 맞으면(이름 형식이 바뀐 경우 등) 저장하지 않고 멈춤
    if tm.t and len(tm.new) > max(5, len(tsubs) // 5):
        raise RuntimeError(f"화면의 선생님 이름이 저장된 목록과 맞지 않습니다 (처음 보는 이름 {len(tm.new)}명: "
                           f"{', '.join(list(tm.new)[:10])}). 저장하지 않았습니다.")
    if not dry:
        for dates, rows in to_save:     # 그 주 날짜의 기존 자료를 새 자료로 교체
            sb.rpc("comci_sync_week", p_dates=dates, p_rows=rows)
    if tm.new and not dry:   # 처음 보는 선생님만 목록에 추가 (기존 선생님의 이름·실명은 건드리지 않음)
        sb.rpc("comci_sync_teachers", p_rows=[{"idx": i, "web_name": f"{s}*", "subjects": ", ".join(sorted(subs))[:80]}
                                               for s, (i, subs) in tm.new.items()])
    changed = sum(1 for x in all_rows if x["changed"])
    extra = []
    if tm.new:
        extra.append(f"새 선생님 {len(tm.new)}명({', '.join(tm.new)})")
    if tm.ambiguous:
        extra.append(f"이름 겹침 추정 {tm.ambiguous}칸")
    return (f"{name} · {len({x['label'] for x in all_rows})}개 반 · 수업 {len(all_rows)}칸(교체 {changed}) · "
            f"선생님 {len(tsubs)}명 · {' / '.join(week_labels)}" + (" · " + " · ".join(extra) if extra else ""))


def annotate(level: str, msg: str) -> None:
    """GitHub Actions 요약 화면(Annotations)에 바로 보이게 출력"""
    print(msg)
    one_line = msg.replace("%", "%25").replace("\r", "").replace("\n", " ")
    print(f"::{level} title=컴시간 동기화::{one_line}")


def main() -> int:
    token = os.environ.get("COMCI_SYNC_TOKEN", "").strip()
    if not token:
        annotate("error", "COMCI_SYNC_TOKEN 이 없습니다. GitHub 저장소 Settings → Secrets and variables → Actions 에 이름 COMCI_SYNC_TOKEN 으로 추가하세요.")
        return 1
    url, public_key = read_config_js()
    sb = SB(url, public_key, token)
    now = datetime.now(timezone.utc)
    try:
        msg = run(sb, now.astimezone(KST).date())
        if not os.environ.get("COMCI_DRY"):
            sb.rpc("comci_sync_finish", p_ok=True, p_message=msg)
        annotate("notice", "OK: " + msg)
        return 0
    except Exception as e:  # noqa: BLE001
        tb = traceback.extract_tb(e.__traceback__)
        where = " ← ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in tb[-3:][::-1])
        msg = f"{type(e).__name__}: {e} [{where}]"[:400]
        annotate("error", "FAIL: " + msg)
        if not os.environ.get("COMCI_DRY") and "invalid_sync_token" not in msg and "토큰이 맞지 않습니다" not in msg:
            try:
                sb.rpc("comci_sync_finish", p_ok=False, p_message=msg)
            except Exception as e2:  # noqa: BLE001
                print("상태 기록 실패:", e2)
        return 1


if __name__ == "__main__":
    sys.exit(main())
