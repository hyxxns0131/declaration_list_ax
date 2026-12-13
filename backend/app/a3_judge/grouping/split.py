"""행 → 신고건 묶음. 키가 같은 행끼리, 최대 행 수에서 끊는다. 순수 함수. 담당: LSY [개선] A3-4"""

import re

from app.a3_judge.grouping.arrival import latest_arrival
from app.a3_judge.grouping.keys import NO_CARGO_PREFIX, key_tuple, material_key, row_key
from app.a3_judge.grouping.order import effective_sort_by, sort_rows
from app.a3_judge.grouping.period import row_since, with_since
from app.a3_judge.history_lookup.model_key import norm_company, split_maker
from app.core.schema.declaration import Declaration, DeclarationKey
from app.core.schema.history import C_MAKER, C_RECORD, HistoryRow
from app.core.schema.shipper import ShipperSettings

W_NO_CARGO = "화물관리번호 없음: 모선명으로 묶음 (확인 필요)"
W_NO_FACTORY = "제조사 없음: 제조사 확인 후 다시 묶어야 함"
W_MULTI_RECORD = "한 신고에 실적번호가 여러 개 (one_record_per_declaration)"
W_NO_ARRIVAL = "반입일 없음"
W_NO_MATERIAL = "재질이 정해지지 않아 따로 둠 → 탭 2에 수입신고필증·시험성적서 등록 또는 재질 직접 입력 후 다시 묶음"


def _record_nos(rows: list[HistoryRow]) -> list[str]:
    out: list[str] = []
    for r in rows:
        no = r.text(C_RECORD).split(" ")[0].strip()
        if no and no not in out:
            out.append(no)
    return out


def _name_codes(rows: list[HistoryRow]) -> dict[str, str]:
    """회사명(정규화) → 업소 코드. 같은 이름에 코드가 하나뿐일 때만(12/04: 코드 없이 이름만 있는 행이 따로 묶이던 것)."""
    seen: dict[str, set[str]] = {}
    for r in rows:
        name, code = split_maker(r.text(C_MAKER))
        if code and norm_company(name):
            seen.setdefault(norm_company(name), set()).add(code.strip().upper())
    return {n: next(iter(c)) for n, c in seen.items() if len(c) == 1}


def _same_factory(k: DeclarationKey, codes: dict[str, str]) -> DeclarationKey:
    """제조업소 키 맞추기: 코드는 대문자·공백 없이, 이름만 있으면 같은 이름 행의 코드로."""
    fc = (k.factory_code or "").strip()
    code = codes.get(norm_company(fc)) if fc else None
    looks_code = bool(re.fullmatch(r"[A-Za-z0-9-]*\d[A-Za-z0-9-]*", fc))
    fixed = code or (fc.upper() if looks_code else fc)
    return k if fixed == k.factory_code else k.model_copy(update={"factory_code": fixed})


def group_rows(rows: list[HistoryRow], settings: ShipperSettings) -> list[Declaration]:
    """rows는 표 순서. 화주 설정 sort_by로 먼저 정렬하고(비우면 표 순서), 같은 키의 첫 행 순서대로 신고건을 만든다.

    규칙 기간(rule_since)이 다른 행은 키가 같아도 따로 묶는다(12/03 JUJ 요청). 신고건에는 그 기간을 적는다.
    """
    buckets: dict[tuple[str, ...], tuple[DeclarationKey, list[HistoryRow]]] = {}
    codes = _name_codes(rows)
    sort_by = effective_sort_by(
        list(getattr(settings, "sort_by", []) or []), getattr(settings, "folder_search_basis", None)
    )
    for r in sort_rows(rows, sort_by):
        k = _same_factory(row_key(r, settings), codes)
        bucket = (*key_tuple(k), row_since(r))
        if not material_key(r):
            # 재질이 정해지지 않은 행은 한 행씩 따로 둔다(재질 없는 행끼리 묶이지 않게, 11/26 LSY)
            bucket = (*bucket, "no-material", r.row_id)
        buckets.setdefault(bucket, (k, []))[1].append(r)

    max_rows = settings.max_rows_per_declaration
    one_record = getattr(settings, "one_record_per_declaration", True)
    by_vessel = getattr(settings, "group_by_vessel", True)
    by_maker = getattr(settings, "group_by_maker", True)
    out: list[Declaration] = []

    # 신고건 순서(12/07 LSY): 모선 → 제조업소 → 재질 → 색상 → 규칙 기간. 빈 값은 뒤로. 같은 키 안 행 순서는 위 sort_by
    def bucket_order(
        item: tuple[tuple[str, ...], tuple[DeclarationKey, list[HistoryRow]]],
    ) -> tuple[tuple[bool, str], ...]:
        return tuple((v == "", v) for v in item[0][:5])

    for _, (k, members) in sorted(buckets.items(), key=bucket_order):
        size = max_rows if max_rows and max_rows > 0 else len(members) or 1
        for i in range(0, len(members), size):
            chunk = members[i : i + size]
            warnings: list[str] = []
            # 모선·제조사 경고는 그 묶음 조건이 켜졌을 때만(꺼져 있으면 키가 일부러 빈 값, 12/09 JUJ 요청)
            if by_vessel and (k.vessel_key.startswith(NO_CARGO_PREFIX) or not k.vessel_key):
                warnings.append(W_NO_CARGO)
            if by_maker and not k.factory_code:
                warnings.append(W_NO_FACTORY)
            if not any(material_key(r) for r in chunk):
                warnings.append(W_NO_MATERIAL)
            records = _record_nos(chunk)
            if one_record and len(records) > 1:
                warnings.append(W_MULTI_RECORD)
            arrival = latest_arrival(chunk)
            if not arrival:
                warnings.append(W_NO_ARRIVAL)
            out.append(
                with_since(
                    Declaration(
                        declaration_id=f"{settings.shipper_id}-D{len(out) + 1:03d}",
                        shipper_id=settings.shipper_id,
                        key=k,
                        row_ids=[r.row_id for r in chunk],
                        record_nos=records,
                        arrival_date=arrival,
                        warnings=warnings,
                    ),
                    row_since(chunk[0]),
                )
            )
    return out
