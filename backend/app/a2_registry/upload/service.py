"""수입신고서·시험성적서 → 등록 후보 → 저장. 담당: KHS(12/04까지 YHS) [개선] A2-1 (기존 declarations.py, test_report.py)

- 판독 JSON(기존 도구 형식, kind=수입신고서|시험성적서)은 그대로 읽는다. AI에 넘기지 않는다.
- PDF는 글자를 뽑아 core/llm.py로 판독. AI가 꺼져 있으면 후보에 "AI 판독 꺼짐 - 값 직접 입력"을 남긴다.
- 수입신고서 재질: 코드와 이름이 다른 재질을 가리키면 이름 기준 + "코드 판독 확인 필요"(RULES 11-1).
- 등록(commit):
  수입신고서 → 제품(products). 검사종류가 '정밀'이면 실적(records)도: 실적번호 = 접수번호, 승인일 = 신고수리일.
  시험성적서 → 실적의 검체(재질·부위·색상)·승인일.
  실적 재질 = 그 실적으로 승인된 재질만(RULES 11-8).
"""

import json
import re
import uuid
from pathlib import Path

from pydantic import ValidationError

from app.a2_registry.products.service import latest_for_model, products_for, save_product
from app.a2_registry.records import service as records
from app.a2_registry.upload.models import Candidate, ImportDecl, TestReport
from app.a3_judge.history_lookup.model_key import model_from_name, product_base
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.llm import call_structured
from app.core.schema.fields import Evidence
from app.core.schema.record import Record, SamplePart
from app.core.storage import work_db_more as store

PROMPT_DECL = "a2_registry/read_import_decl"
PROMPT_REPORT = "a2_registry/read_test_report"
MAX_CHARS = 20000
W_AI_OFF = "AI 판독 꺼짐 - 값을 직접 입력하세요"
W_READ_FAIL = "서류 판독 실패 - 파일 확인 필요"


def _kind_by_name(filename: str) -> str | None:
    n = re.sub(r"\s", "", filename)
    if "시험성적서" in n or "검사성적서" in n or "testreport" in n.lower():
        return "시험성적서"
    if "수입신고서" in n or "importdeclaration" in n.lower():
        return "수입신고서"
    return None


def _pdf_text(path: Path) -> str:
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def read_file(
    path: Path, filename: str
) -> tuple[str, ImportDecl | TestReport | None, str, list[str]]:
    """(종류, 판독 값, parser, 경고)"""
    warnings: list[str] = []
    kind = _kind_by_name(filename)
    if path.suffix.lower() == ".json":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            return kind or "수입신고서", None, "none", [W_READ_FAIL]
        if not isinstance(raw, dict):
            return kind or "수입신고서", None, "none", [W_READ_FAIL]
        kind = raw.get("kind") or kind or ("시험성적서" if "samples" in raw else "수입신고서")
        data = raw.get("data", raw)
        if not isinstance(data, dict):
            return kind, None, "none", [W_READ_FAIL]
        try:
            if kind == "시험성적서":
                # 판독 때 남긴 경고(예: '재질 대신 검체 번호로 적힌 비고')는 화면에 그대로 보여 준다
                warnings += [str(w) for w in (data.get("warnings") or []) if w]
                return kind, TestReport.model_validate(data), "json", warnings
            return "수입신고서", ImportDecl.model_validate(data), "json", warnings
        except ValidationError:
            # 한 파일 형식이 달라도 나머지 파일 등록은 계속한다(12/04)
            return kind, None, "none", [W_READ_FAIL]
    if path.suffix.lower() != ".pdf":
        return kind or "수입신고서", None, "none", [f"지원하지 않는 파일 형식: {path.suffix}"]
    try:
        text = _pdf_text(path)
    except Exception:
        return kind or "수입신고서", None, "none", [W_READ_FAIL]
    if not kind:
        kind = "시험성적서" if ("시험성적서" in text or "검사성적서" in text) else "수입신고서"
    schema = TestReport if kind == "시험성적서" else ImportDecl
    prompt = PROMPT_REPORT if kind == "시험성적서" else PROMPT_DECL
    got = call_structured(
        prompt, 2 if kind == "시험성적서" else 1, {"text": text[:MAX_CHARS]}, schema
    )  # type: ignore[type-var]
    if got is None:
        return kind, None, "none", [W_AI_OFF if text.strip() else W_READ_FAIL]
    return kind, got, "llm", warnings


def _norm_mat(materials: list, known: set[str]) -> tuple[list[str], list[str], list[str]]:
    """(이름 목록, 코드 목록, 경고). 이름은 가나다 순."""
    names, codes, warns = [], [], []
    for m in materials:
        name = (m.name if hasattr(m, "name") else str(m)).strip()
        code = (m.code if hasattr(m, "code") else "").strip()
        if not name:
            continue
        if known and name not in known:
            warns.append(f"재질 코드명 확인 필요: {name}")
        if name not in names:
            names.append(name)
            codes.append(code)
    order = sorted(range(len(names)), key=lambda i: names[i])
    return [names[i] for i in order], [codes[i] for i in order], warns


def _date(value: str | None) -> str:
    d = records.to_date(value)
    return d.isoformat() if d else ""


def make_candidate(
    shipper_id: str,
    kind: str,
    data: ImportDecl | TestReport | None,
    filename: str,
    doc_id: str,
    parser: str,
    warnings: list[str],
    known_materials: set[str],
) -> Candidate:
    c = Candidate(
        cand_id=uuid.uuid4().hex[:10],
        kind=kind,  # type: ignore[arg-type]
        filename=filename,
        doc_id=doc_id,
        parser=parser,  # type: ignore[arg-type]
        warnings=list(warnings),
    )
    if data is None:
        c.status = {"receipt_no": "need_check", "materials": "need_check"}
        return c
    if isinstance(data, ImportDecl):
        c.receipt_no = data.receipt_no
        c.product_en = data.product_en or ""
        c.product_ko = data.product_ko or ""
        c.model = model_from_name(c.product_en) or model_from_name(c.product_ko)
        c.materials, c.material_codes, w = _norm_mat(data.materials, known_materials)
        c.warnings += w
        c.maker_code = (data.maker_code or "").upper()
        c.maker_name = data.maker_name or ""
        c.maker_address = data.maker_address or ""
        it = data.inspection_type or ""
        c.inspection_type = "정밀" if "정밀" in it else ("서류" if "서류" in it else it)
        c.applied_on = _date(data.receipt_date)
        c.approved_on = _date(data.accepted_date)
        prev = latest_for_model(shipper_id, c.model)
        if prev and prev.get("receipt_no") != c.receipt_no:
            for key, label in (("materials", "재질"), ("maker_code", "제조업소")):
                old = prev.get(key)
                new = getattr(c, key)
                if old and old != new:
                    c.status[key] = "different"
                    c.previous[key] = ", ".join(old) if isinstance(old, list) else str(old)
                    c.warnings.append(f"이전 신고({prev.get('receipt_no')})와 {label}이(가) 다름")
    else:
        c.receipt_no = data.receipt_no
        c.sample_parts = dedupe_samples(data.samples)
        attach_test_units(c.sample_parts, data.tests)
        # '검체(1)'은 검체 번호지 재질이 아니다 → 재질에서 빼고 비고로 옮긴다(LSY 12/04). 재질은 수입신고서 기준
        for s in c.sample_parts:
            if is_sample_no(s.material):
                s.remark = s.remark or s.material.strip()
                s.material = ""
        mats = [s.material for s in c.sample_parts if s.material]
        if not mats:
            c.warnings.append(
                "시험성적서에 재질이 없음(검체 번호만) - 같은 접수번호 수입신고서 재질로 확인 필요"
            )
        c.materials, c.material_codes, w = _norm_mat(mats, known_materials)
        c.warnings += w
        c.approved_on = _date(data.approval_date)
        c.applied_on = _date(data.applied_date)
        c.maker_code = (data.maker_code or "").upper()
        c.maker_name = data.maker_name or ""
        c.inspection_type = "정밀"
        if data.models:
            c.model = data.models[0].upper()
    for key in ("receipt_no", "materials", "maker_code"):
        if not getattr(c, key):
            c.status.setdefault(key, "need_check")
        else:
            c.status.setdefault(key, "ok")
    if any(w.startswith("재질 코드명 확인 필요") for w in c.warnings):
        c.status["materials"] = "need_check"
    if not re.fullmatch(r"\d{12}", c.receipt_no or ""):
        c.status["receipt_no"] = "need_check"
    return c


SAMPLE_NO_RE = re.compile(r"검체\s*\(?\s*\d+\s*\)?")


def is_sample_no(material: str) -> bool:
    """재질 칸에 '검체(1)'·'검체(2) 흰색'·'검체' 등 검체 표기가 있으면 재질이 아니다(LSY 12/04)."""
    return "검체" in (material or "")


REMARK_SPEC_RE = re.compile(
    r"\(?\s*\d+(?:\.\d+)?\s*(?:cm|㎝|mm|㎜)?\s*(?:이상|미만|이하|초과)\s*\)?", re.I
)


_SAMPLE_NO = re.compile(r"검체\s*\(?\s*(\d+)")


def attach_test_units(samples: list, tests: list) -> None:
    """시험 항목(납·카드뮴) 단위를 검체에 붙인다(12/07 LSY). 비고의 '검체(n)'가 같은 줄끼리,
    검체가 하나뿐이면 모든 줄. 단위가 여러 개로 갈리면 붙이지 않는다(짐작하지 않음)."""
    for s in samples:
        if s.unit:
            continue
        m = _SAMPLE_NO.search(s.remark or "")
        mine = [
            t
            for t in tests
            if t.unit
            and (
                len(samples) == 1
                or (m and (n := _SAMPLE_NO.search(t.remark or "")) and n.group(1) == m.group(1))
            )
        ]
        units = {re.sub(r"\s", "", t.unit) for t in mine}
        if len(units) == 1:
            s.unit = mine[0].unit.strip()
        # 기준 수치(납 8 이하 → '납 8')도 남긴다 → 공전 표에서 같은 기준 행으로 용량 구간까지 짐작(12/07)
        lims = []
        for t in mine if len(units) == 1 else []:
            if (n := re.search(r"[\d.]+", t.limit or "")) and t.item.strip():
                # 측정값도 '→ 0'으로 남긴다 → 판정 그림 3-2(기준 안인가) (12/08 LSY)
                res = f" → {t.result.strip()}" if (t.result or "").strip() else ""
                # 성적서 판정 글자(적합·부적합)도 '= 적합'으로 남긴다 → 공전 대조(12/09 LSY)
                ver = f" = {t.verdict.strip()}" if res and (t.verdict or "").strip() else ""
                lims.append(f"{t.item.strip()} {n.group(0)}{res}{ver}")
        if lims:
            s.unit = " | ".join([s.unit, *lims])


def part_with_remark_spec(part: str, remark: str, unit: str = "") -> str:
    """부위 칸에 깊이가 없고 비고에만 있으면('검체(1) BRIGE BOWL(2.5 이상)') 부위 뒤에 붙인다(12/05 B사).
    실적에는 비고를 따로 저장하지 않아 판단(재질 구분)에 쓰려면 부위에 남겨야 한다."""
    part = (part or "").strip()
    if REMARK_SPEC_RE.search(part):
        return part
    m = REMARK_SPEC_RE.search(remark or "")
    if not m:
        # 깊이 글자가 없으면 시험 기준 단위를 남긴다 → 판단이 공전 표로 깊이를 짐작(12/07 LSY)
        return f"{part} [단위 {unit.strip()}]".strip() if unit.strip() else part
    spec = re.sub(r"\s+", " ", m.group(0).strip(" ()"))
    return f"{part} ({spec})".strip()


def _color_base(color: str) -> str:
    """'흰색(WHITE)' → '흰색'. 괄호 안 영문 표기만 다른 색은 같은 색으로 본다(12/04)."""
    return re.sub(r"\(.*?\)", "", color or "").replace(" ", "")


def dedupe_samples(samples: list) -> list:
    """같은 검체가 두 줄(색상 있는 줄 + 빈 줄, 비고 '검체(1) / 색' · '검체(1)')로 나오면 빈 줄을 뺀다(12/04).
    재질·부위가 같고 색이 '흰색(WHITE)'·'흰색'처럼 표기만 다르면 긴 표기 1줄만 남긴다."""
    by_key: dict[tuple[str, str, str], object] = {}
    for s in samples:
        key = (s.material, s.part, _color_base(s.color))
        if not key[2]:
            by_key[(s.material, s.part, f"#{id(s)}")] = s
            continue
        old = by_key.get(key)
        if old is None or len(s.color) > len(old.color):  # type: ignore[attr-defined]
            by_key[key] = s
    samples = [s for s in samples if s in by_key.values()]
    out = []
    for s in samples:
        dup = (
            not s.color
            and not s.part
            and any(
                o is not s
                and o.material == s.material
                and (o.color or o.part)
                and s.remark
                and o.remark.startswith(s.remark)
                for o in samples
            )
        )
        if not dup:
            out.append(s)
    return out


def save_original(shipper_id: str, data: bytes, filename: str) -> tuple[str, Path]:
    doc_id = uuid.uuid4().hex[:12]
    folder = get_settings().data_path / "registry" / shipper_id
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[\\/:*?\"<>|]", "_", filename)
    path = folder / f"{doc_id}_{safe}"
    path.write_bytes(data)
    return doc_id, path


def create_upload(
    shipper_id: str,
    files: list[tuple[str, bytes]],
    known: set[str],
    folders: list[str] | None = None,
    folder_names: list[str] | None = None,
) -> dict:
    cands: list[Candidate] = []
    for i, (filename, data) in enumerate(files):
        doc_id, path = save_original(shipper_id, data, filename)
        kind, parsed, parser, warns = read_file(path, filename)
        c = make_candidate(shipper_id, kind, parsed, filename, doc_id, parser, warns, known)
        c.folder = folders[i] if folders and i < len(folders) else ""
        c.folder_name = folder_names[i] if folder_names and i < len(folder_names) else ""
        cands.append(c)
    fill_missing_receipt_no(cands)
    upload_id = uuid.uuid4().hex[:12]
    body = {
        "upload_id": upload_id,
        "shipper_id": shipper_id,
        "candidates": [c.model_dump() for c in cands],
    }
    store.save_upload(upload_id, shipper_id, body)
    return body


def fill_missing_receipt_no(cands: list[Candidate]) -> None:
    """접수번호가 빈 시험성적서: ① 파일 이름의 12자리 → ② 같은 폴더 정밀 수입신고서 번호가 1개면 그 번호.
    채운 값은 '확인 필요'로 표시한다(12/04). 여러 개면 비워 두고 이유를 남긴다."""
    for c in cands:
        if c.kind != "시험성적서" or c.receipt_no:
            continue
        m = re.search(r"(?<!\d)(\d{12})(?!\d)", c.filename)
        if m:
            c.receipt_no = m.group(1)
            c.warnings.insert(0, "접수번호: 파일 이름에서 가져옴 - 확인 필요")
        elif c.folder:
            decls = [
                d for d in cands if d.kind == "수입신고서" and d.folder == c.folder and d.receipt_no
            ]
            nos = sorted({d.receipt_no for d in decls if d.inspection_type == "정밀"}) or sorted(
                {d.receipt_no for d in decls}
            )
            if len(nos) == 1:
                c.receipt_no = nos[0]
                c.warnings.insert(0, "접수번호: 같은 폴더 수입신고서 번호 사용 - 확인 필요")
            elif nos:
                c.warnings.insert(
                    0, f"접수번호 없음 - 같은 폴더 수입신고서 번호가 여러 개({', '.join(nos)})"
                )
        if not c.receipt_no and not any(w.startswith("접수번호") for w in c.warnings):
            c.warnings.insert(0, "접수번호 없음 - 파일 이름이나 폴더에서도 찾지 못함")
        c.status["receipt_no"] = "need_check"


_UNIT_TAG_RE = re.compile(r"\[단위[^\]]*\]")


def _sample_key(p: SamplePart) -> tuple[str, str, str]:
    return (p.material, p.part, p.color)


def _sample_words(p: SamplePart) -> tuple[str, frozenset[str]]:
    """같은 검체 판단용: (재질, 부위+색 낱말 묶음). 성적서마다 'CARIBBEAN BLUE SPOON (2.5 미만)'과
    부위 'SPOON (2.5 미만)'·색 'CARIBBEAN BLUE'처럼 다르게 적어도 같은 검체로 본다(HS 12/08 재수집 점검)."""
    text = re.sub(r"\[단위[^\]]*\]", " ", f"{p.part} {p.color}")
    words = frozenset(w for w in re.split(r"[^0-9A-Za-z가-힣.]+", text.upper()) if w)
    return (p.material.strip(), words)


def _add_sample(out: list[SamplePart], p: SamplePart) -> None:
    """검체 하나 넣기: 똑같거나 같은 검체(_sample_words)면 새로 넣지 않고, 기존 검체의 빈 색만 채운다."""
    if any(_sample_key(q) == _sample_key(p) for q in out):
        return
    key = _sample_words(p)
    same = next((q for q in out if key[1] and _sample_words(q) == key), None)
    if same is None:
        out.append(p)
        return
    if not same.color and p.color:
        same.color = p.color
    # 성적서 숫자 태그('[단위 mg/L | 납 0.5 → 0.0 …]')도 옮긴다 — 예전 검체(실적DB)와 같은 검체로 합쳐질 때
    # 버려져 재질 구분을 못 정하던 것(12/09 LSY). 새 태그가 있으면 새 것으로 바꾼다
    tag = _UNIT_TAG_RE.search(p.part or "")
    if tag:
        same.part = f"{_UNIT_TAG_RE.sub('', same.part or '').strip()} {tag.group(0)}".strip()


def _merge_samples(
    rec: Record,
    c: Candidate,
    new_parts: list[SamplePart],
    by_file: dict[str, list[SamplePart]] | None,
) -> None:
    """같은 접수번호 성적서 여러 개(시험성적서, 시험성적서(1) …)의 검체를 합친다(LSY 12/08).
    by_file(파일 이름 → 그 파일 검체)이 있으면 같은 파일을 다시 저장할 때 그 파일 검체만 새 값으로 바꾼다.
    어느 파일 것인지 모르는 예전 검체(실적DB 빈 칸 채우기로 들어온 부품·색상 등)는 늘 그대로 둔다
    (12/08 고침: 예전엔 근거가 이 파일뿐이면 지워서, 다시 가져올 때 채워 둔 색상·부품이 사라졌다)."""
    if by_file is None:
        for p in new_parts:
            _add_sample(rec.sample_parts, p)
        return
    known = {_sample_key(p) for parts in by_file.values() for p in parts}
    legacy = [p for p in rec.sample_parts if _sample_key(p) not in known]
    by_file[c.filename] = new_parts
    out: list[SamplePart] = []
    for p in [*legacy, *(q for parts in by_file.values() for q in parts)]:
        _add_sample(out, p.model_copy())
    rec.sample_parts = out


def _merge_record(
    rec: Record | None,
    c: Candidate,
    decl_materials: list[str] | None = None,
    by_file: dict[str, list[SamplePart]] | None = None,
) -> Record:
    rec = rec or Record(record_no=c.receipt_no)
    decl_materials = decl_materials or []
    # 예전 가져오기에서 재질로 잘못 들어간 '검체(1)'은 지운다(12/04)
    rec.materials = [m for m in rec.materials if not is_sample_no(m)]
    ev = Evidence(
        source="IMPORT_DECL" if c.kind == "수입신고서" else "TEST_REPORT",
        ref=c.doc_id or c.receipt_no,
        note=f"{c.kind} {c.filename}",
    )
    rec.factory_code = rec.factory_code or c.maker_code
    rec.factory_name = rec.factory_name or c.maker_name
    rec.factory_address = rec.factory_address or c.maker_address
    if c.kind == "시험성적서":
        new_parts = [
            SamplePart(
                material="" if is_sample_no(s.material) else s.material,
                part=part_with_remark_spec(s.part, s.remark, s.unit),
                color=s.color,
            )
            for s in c.sample_parts
        ]
        _merge_samples(rec, c, new_parts, by_file)
        # 실적 재질은 같은 접수번호 수입신고서 재질을 우선한다. 성적서 검체는 '검체(1)'처럼 부실할 때가 있다(LSY 12/04)
        if not any(e.source == "IMPORT_DECL" for e in rec.evidence):
            # 빈 '정밀 실적' 폴더로만 만든 실적(근거 RULE뿐)의 재질은 같은 모델 신고서에서 빌린 추정값이다.
            # 담당자가 만든 시험성적서 JSON이 오면 그 재질을 합친다(LSY 12/07: 바꾸면 성적서에 일부 검체만 있을 때
            # 다른 재질이 빠져 '실적이 재질을 다 포함하지 않음'이 됨 → 합집합)
            from_folder = bool(rec.evidence) and all(e.source == "RULE" for e in rec.evidence)
            if from_folder and c.materials and not decl_materials:
                rec.materials = sorted({*rec.materials, *c.materials})
            else:
                rec.materials = decl_materials or rec.materials or c.materials
        rec.approved_on = c.approved_on or rec.approved_on
        rec.applied_on = c.applied_on or rec.applied_on
    else:
        only_report = rec.evidence and all(e.source == "TEST_REPORT" for e in rec.evidence)
        base_mats = (
            [] if only_report else rec.materials
        )  # 성적서에서만 온 재질은 수입신고서 재질로 바꾼다
        rec.materials = sorted(set(base_mats) | set(c.materials))
        rec.approved_on = rec.approved_on or c.approved_on or None
        rec.applied_on = rec.applied_on or c.applied_on or None
    if c.model and c.model not in rec.products:
        rec.products.append(c.model)
    base = product_base(c.product_ko)
    if base and base not in rec.product_names:
        rec.product_names.append(base)
    if all(e.ref != ev.ref for e in rec.evidence):
        rec.evidence.append(ev)
    memos = []
    if rec.materials and all(e.source == "TEST_REPORT" for e in rec.evidence):
        # 수입신고서가 없어 성적서 재질을 임시로 씀(LSY 12/04 결정)
        memos.append("재질 확인 필요(시험성적서 재질 임시 사용 - 같은 접수번호 수입신고서 없음)")
    if not rec.approved_on:
        memos.append("승인일 확인 필요(유니패스 검사검역내역 조회)")
    if memos:
        rec.memo = " / ".join(memos)
    elif rec.memo.startswith(("재질 확인 필요", "승인일 확인 필요")):
        rec.memo = ""
    return rec


def _sample_files_path(shipper_id: str, receipt_no: str) -> Path:
    """접수번호별 '성적서 파일 → 검체' 기록(PC 안 DATA_DIR, 같은 파일 다시 저장 때 그 파일 검체만 바꾸려고, LSY 12/08)."""
    safe = re.sub(r"[^0-9A-Za-z_-]", "_", receipt_no)
    return get_settings().data_path / "registry" / shipper_id / "sample_files" / f"{safe}.json"


def _load_sample_files(shipper_id: str, receipt_no: str) -> dict[str, list[SamplePart]]:
    path = _sample_files_path(shipper_id, receipt_no)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        k: [SamplePart.model_validate(x) for x in v] for k, v in raw.items() if isinstance(v, list)
    }


def _save_sample_files(
    shipper_id: str, receipt_no: str, by_file: dict[str, list[SamplePart]]
) -> None:
    path = _sample_files_path(shipper_id, receipt_no)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {k: [p.model_dump() for p in v] for k, v in by_file.items()}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def commit_upload(upload_id: str, edits: list[dict]) -> dict:
    """담당자가 확인·수정한 후보를 저장. edits = 고친 후보(cand_id 기준, 빠지면 원래 값)."""
    body = store.get_upload(upload_id)
    if not body:
        raise AppError("not_found", "등록 후보가 없습니다. 다시 올려 주세요.", 404)
    shipper_id = body["shipper_id"]
    by_id = {e.get("cand_id"): e for e in edits}
    saved_products, saved_records, skipped, doc_only = 0, [], [], 0
    cands = [
        Candidate.model_validate({**raw, **by_id.get(raw["cand_id"], {})})
        for raw in body["candidates"]
    ]
    cands.sort(key=lambda c: c.kind != "수입신고서")  # 수입신고서 먼저 → 실적 재질의 기준
    decl_mats = {c.receipt_no: c.materials for c in cands if c.kind == "수입신고서" and c.materials}
    for c in cands:
        if by_id.get(c.cand_id, {}).get("skip"):
            continue
        if not c.receipt_no:
            skipped.append(f"{c.filename}: " + (c.warnings[0] if c.warnings else "접수번호 없음"))
            continue
        if c.kind == "수입신고서":
            save_product(
                shipper_id,
                {
                    "model": c.model,
                    "product_ko": c.product_ko,
                    "product_en": c.product_en,
                    "materials": c.materials,
                    "material_codes": c.material_codes,
                    "maker_code": c.maker_code,
                    "maker_name": c.maker_name,
                    "maker_address": c.maker_address,
                    "receipt_no": c.receipt_no,
                    "receipt_date": c.applied_on,
                    "accepted_date": c.approved_on,
                    "inspection_type": c.inspection_type,
                    "source": c.doc_id,
                    "folder_name": c.folder_name,
                },
            )
            saved_products += 1
            if c.inspection_type != "정밀":
                doc_only += 1  # 서류검사 신고: 이미 있는 실적을 빌려 쓴 건이라 새 실적이 아니다
                continue
        got = store.get_record(c.receipt_no)
        mats = decl_mats.get(c.receipt_no) or [
            m
            for p in products_for(shipper_id)
            if p.get("receipt_no") == c.receipt_no
            for m in p.get("materials", [])
        ]
        by_file = _load_sample_files(shipper_id, c.receipt_no) if c.kind == "시험성적서" else None
        rec = _merge_record(got[0] if got else None, c, mats, by_file)
        records.save(rec, shipper_id)
        if by_file is not None:
            _save_sample_files(shipper_id, c.receipt_no, by_file)
        saved_records.append(rec.record_no)
    return {
        "shipper_id": shipper_id,
        "products": saved_products,
        "records": saved_records,
        "skipped": skipped,
        "doc_only": doc_only,
    }
