"""모델 라벨 읽기 공개 함수. 담당: LSY [신규] (11/30, 뼈대)

흐름: 모델 자료 목록(model_docs) → 서버 안에서 원본 받기(fetch_for_server) → 사진·글자 꺼내기(media)
      → 사진 OCR(ocr) → 라벨 사진 고르기(label_score) → 항목 나누기·화주 정보 버리기(fields)
돌려주는 것: 쓰는 항목(재질·제조자 등)과 이유뿐. 원본 파일·사진·OCR 전체 글자는 돌려주지 않는다(화면 노출 금지).
다음 단계(규칙 확인 뒤): 재질 칸 → 재질 코드명 맞추기(material/codes·equiv), 못 맞춘 말만 AI 후보(ai_material).
"""

from pydantic import BaseModel
from pydantic import Field as PField

from app.a3_judge.label_read.fields import (
    TITLE_WIN,
    LabelFields,
    from_title,
    label_score,
    parse_fields,
)
from app.a3_judge.label_read.material_map import MaterialMap, map_label_materials
from app.a3_judge.label_read.media import extract_media
from app.a3_judge.label_read.ocr import FINE_GRID, LAST_ANGLE, TILE_GRID, read_lines, tiles
from app.a3_judge.material.codes import load_aliases, load_known_names
from app.a3_judge.model_docs import service as model_docs

MAX_SCAN = 15  # 이름이 안 맞을 때 실적번호 폴더에서 읽어 볼 파일 수(드라이브 받기 시간 제한)
LABEL_KINDS = (
    "excel",
    "image",
    "other",
)  # 모델 자료 종류 중 라벨이 있을 수 있는 것(other = PDF 등)


class LabelResult(BaseModel):
    ok: bool = False
    reason: str = ""
    fields: LabelFields | None = None
    materials: MaterialMap | None = None  # 재질 칸 → 재질 코드명(맞춘 것·못 맞춘 것)
    source: str = ""  # 어느 파일(가린 이름)에서 읽었는지
    notes: list[str] = PField(default_factory=list)
    model_optional: bool = False  # 실적번호 폴더 라벨: 모델명 없어도 정상


GOOD_LABEL = (
    TITLE_WIN + 2
)  # 제목 + 항목 2개 이상(재질 등)이면 충분 → 나머지 사진은 안 읽음(12/09 속도)


def read_label_lines(files: list[tuple[str, bytes]]) -> tuple[list[str], str, list[str]]:
    """(라벨로 보이는 글자 줄, 그 파일 이름, 메모). 글자 층을 먼저, 없으면 사진 OCR. 가장 라벨다운 것을 고른다.
    12/09 속도(Windows OCR은 한 번에 몇 초): ① 사진 통째로 먼저 다 읽고, 충분한 라벨이 나오면 바로 끝
    ② 없을 때만 사진을 조각내 다시 읽는다(조각은 돌려 읽지 않음)."""
    best: tuple[int, list[str], str] = (0, [], "")
    notes: list[str] = []
    ocr_failed = False
    seen: list[str] = []  # 못 찾았을 때 원인 보기용(파일마다 사진 수·읽은 글자 줄 수, 12/08 LSY)
    later: list[tuple[str, bytes, int]] = []  # 제목이 안 보인 사진 → ② 조각 읽기

    def take(lines: list[str], name: str) -> bool:
        nonlocal best
        s = label_score(lines)
        if s > best[0]:
            best = (s, lines, name)
        return best[0] >= GOOD_LABEL

    for name, data in files:
        m = extract_media(name, data)
        if m.texts and take(m.texts, name):
            return best[1], best[2], notes
        ocr_lines = 0
        for img in m.images:
            lines = read_lines(img)
            if lines is None:
                ocr_failed = True
                continue
            ocr_lines += len(lines)
            if take(lines, name):
                return best[1], best[2], notes
            if label_score(lines) < GOOD_LABEL:
                # 제목만 겨우 보이고 재질 등 항목을 못 읽은 사진도 조각 읽기 대상(12/09 B사: 제목 깨져 1줄만)
                # 누운 사진이면 조각도 같은 각도로 읽어야 글자가 나온다(12/09 B사: 조각 0줄)
                later.append((name, img, LAST_ANGLE["value"]))
        seen.append(f"사진 {len(m.images)}장·사진 글자 {ocr_lines}줄·칸 글자 {len(m.texts)}줄")
    # 충분한 라벨을 못 읽었으면 사진 일부의 작은 라벨일 수 있음 → 조각내 다시 읽기(12/09 LSY)
    # 2×2 먼저, 그래도 모자라면 3×3(느리므로 마지막에만)
    for grid in (TILE_GRID, FINE_GRID):
        for name, img, angle in later:
            for part in tiles(img, grid):
                got = read_lines(part, rotate=False, angle0=angle)
                if got and take(got, name):
                    return best[1], best[2], notes
    if ocr_failed:
        notes.append(
            "이 PC에서 사진 글자를 읽지 못함(Windows OCR 필요) — 사진은 외부로 보내지 않음"
        )
    if not best[1]:
        notes.append("읽은 것: " + " / ".join(seen) + " — 라벨 항목(재질·품명 등)을 못 찾음")
    return best[1], best[2], notes


def read_model_label(
    shipper_id: str, model: str, record_no: str = "", name_en: str = ""
) -> LabelResult:
    docs = model_docs.find_model_docs(shipper_id, model, record_no, name_en)
    if not docs.get("ok"):
        return LabelResult(reason=docs.get("reason", "모델 자료 없음"))
    targets = [
        f for f in docs["files"] if f["kind"] in LABEL_KINDS or f["name"].lower().endswith(".pdf")
    ]
    if docs.get("basis") == "record":
        # B사 실적번호 폴더: 다른 모델 자료가 섞여 있다 → 담당자가 고른 것, 없으면 제품명이 겹치는 것만 읽는다
        # 이름이 안 맞으면(예: '주방용품.xlsx') 폴더의 라벨 파일을 다 읽고 이 모델 번호가 나오는 것을 쓴다(12/08 LSY)
        chosen = [f for f in targets if f.get("chosen")]
        named = [f for f in targets if f.get("score", 0) > 0]
        targets = chosen or named or targets[:MAX_SCAN]
        if not targets:
            return LabelResult(reason="실적번호 폴더에 라벨·현품사진 파일 없음")
    files: list[tuple[str, bytes]] = []
    shown: dict[str, str] = {}
    for f in targets:
        got = model_docs.fetch_for_server(f["id"])
        if got:
            files.append(got)
            shown[got[0]] = f["name"]  # 받은 이름(구글 시트면 .xlsx가 붙음) → 화면용 가린 이름
    if not files:
        return LabelResult(reason="라벨·현품사진 파일 없음")
    lines, src, notes = read_label_lines(files)
    if not lines:
        return LabelResult(reason="라벨로 보이는 글자를 찾지 못함", notes=notes)
    fields = parse_fields(from_title(lines), expect_model=model)
    if not fields.model_confirmed and parse_fields(lines, expect_model=model).model_confirmed:
        fields.model_confirmed = True  # 모델명이 제목 위에 적힌 라벨
    optional = docs.get("basis") == "record"
    if not fields.model_confirmed and not optional:
        notes.append(f"라벨 글자에서 모델 {model}을(를) 찾지 못함 — 다른 모델 라벨인지 확인")
    mats = map_label_materials(fields.material, load_known_names(), load_aliases())
    if fields.material and mats.unknown:
        notes.append(
            f"재질 코드명으로 못 맞춘 표기: {', '.join(mats.unknown)} → 확인 필요(AI 후보 대상)"
        )
    if docs.get("basis") == "record" and fields.model_confirmed:
        # 이 모델 라벨이 나온 파일은 기억 → 다음엔 바로 그 파일(담당자가 고른 것과 같게, 12/08 LSY)
        from app.a3_judge.model_docs import photo_memory

        fid = next((f["id"] for f in targets if f["name"] == shown.get(src)), "")
        if fid and fid not in photo_memory.recall(shipper_id, model):
            photo_memory.toggle(shipper_id, model, fid, True)
    return LabelResult(
        ok=True,
        fields=fields,
        materials=mats,
        source=shown.get(src, ""),
        notes=notes,
        model_optional=optional,
    )


def read_and_store(shipper_id: str, model: str, record_no: str = "", name_en: str = "") -> dict:
    """[라벨 읽기] 버튼: 읽고 → 재질 관련 값만 저장 → 화면용 결과(제조자는 저장하지 않고 이번 응답에만)."""
    from app.a3_judge.label_read.store import StoredLabel, save

    res = read_model_label(shipper_id, model, record_no, name_en)
    if not res.ok or not res.fields:
        return {"ok": False, "reason": res.reason, "notes": res.notes}
    mats = res.materials or MaterialMap()
    stored = save(
        shipper_id,
        StoredLabel(
            model=model,
            model_confirmed=res.fields.model_confirmed,
            model_optional=res.model_optional,
            material_text=res.fields.material,
            code_names=mats.code_names,
            unknown=mats.unknown,
            terms=[t.model_dump() for t in mats.terms],
            source=res.source,
            notes=res.notes,
        ),
    )
    return {
        "ok": True,
        "stored": stored.model_dump(),
        # 저장하지 않는 값(이번 화면에만): 제조자 — 서류 제조사와 비교 표시용
        "maker": res.fields.maker,
        "dropped": res.fields.dropped,
    }
