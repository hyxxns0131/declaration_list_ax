"""환경 변수(.env) 한 곳. 다른 파일은 settings만 import한다. 담당: KHS"""

import os
import re
from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
# backend/ 폴더. 규칙·프롬프트·양식은 여기 기준으로 찾는다(Vercel은 backend/만 묶어 올리므로 REPO_ROOT/backend가 없을 수 있다, 12/13)
BACKEND_DIR = Path(__file__).resolve().parents[2]
# 가상 샘플(samples/). 저장소 최상단 → backend/samples 순서로 있는 쪽
SAMPLES_DIR = next(
    (d for d in (REPO_ROOT / "samples", BACKEND_DIR / "samples") if d.is_dir()),
    REPO_ROOT / "samples",
)
# Vercel 서버리스: /tmp만 쓸 수 있고 끝나면 지워진다(VERCEL=1은 Vercel이 넣는 값)
ON_VERCEL = bool(os.environ.get("VERCEL"))
VERCEL_TMP = Path("/tmp/declaration_list")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # 0. 로그인 (RULES 7-4)
    auth_enabled: bool = True
    auth_secret_key: str = ""
    auth_session_hours: int = 12
    admin_username: str = ""
    admin_password: str = ""
    admin_display_name: str = "관리자"
    auth_max_failures: int = 5  # 틀린 횟수 한도 (RULES 7-4)
    auth_lock_minutes: int = 10

    # 1. 실행 환경
    app_env: str = "local"
    cors_origins: str = "http://localhost:3000"
    data_dir: str = "data"
    local_db_path: str = "data/app.db"

    # 2. AI (core/llm.py)
    llm_enabled: bool = True
    # AI는 OpenAI만 쓴다(HS 결정 11/26). 쓰지 않는 예전 .env 줄(AI_PROVIDER·ANTHROPIC_API_KEY·CLAUDE_MODEL·API_HOST·
    # API_PORT·SPREADSHEET_ID·ITEM_SPREADSHEET_ID·DRIVE_LAW_FOLDER_ID 등)은 남아 있어도 무시된다(extra="ignore", HS 12/08 정리)
    openai_api_key: str = ""
    openai_model: str = ""
    mask_shipper_names: bool = True

    # 3. 구글 (드라이브·Gmail). 파일이 없으면 연동을 끄고 로컬 사본만 둔다
    google_credentials_file: str = "credentials.json"
    google_token_file: str = "token.json"
    # token.json 파일을 둘 수 없는 곳(Vercel)용: refresh token을 환경 변수로 받는다(값이 있으면 DATA_DIR/token.json을 만든다)
    google_refresh_token: str = ""
    drive_inbox_folder_id: str = ""
    # OAuth 데스크톱 앱 클라이언트를 .env에서 읽는다(credentials.json 파일 대신, 값이 있으면 우선)
    google_client_type: str = "installed"
    google_client_id: str = ""
    google_client_secret: str = ""
    google_auth_uri: str = "https://accounts.google.com/o/oauth2/auth"
    google_token_uri: str = "https://oauth2.googleapis.com/token"
    google_redirect_uri: str = "http://localhost:8080/"
    # '선적서류 공유' 폴더. 비우면 이름으로 찾는다(검역 리스트 ① 드라이브에서 고르기, 공유 드라이브 지도 11/28)
    drive_shipping_folder_id: str = ""
    # 프로그램이 드라이브에 새로 만드는 폴더·파일·시트 이름 앞 글자(HS 요청 12/01: 기존 자료와 구별).
    # 이미 있는 폴더(접두어 없이 예전에 만든 것)는 찾아서 그대로 쓰고 이름을 바꾸지 않는다
    drive_new_name_prefix: str = "(AX 연습용) "
    # 검역 리스트 ① [DB에서 고르기](Supabase samc_files의 선적서류 가져오기). 같은 선적서류가 구글 드라이브에도 있어
    # 두 번 들어오므로 기본 꺼짐(HS 결정 11/30). /reader/db/* 가져오기만 막는다 — 화주명 목록·재질 코드·법령·
    # samc_* 이력 읽기 등 다른 Supabase 읽기는 그대로 쓴다.
    reader_db_import_enabled: bool = False
    # 쓰기용 연습 드라이브(11/30 LSY): 기존 공유 드라이브는 읽기 전용(프로그램 계정 뷰어). 폴더 만들기·업로드 사본·
    # 처리완료 이동·품목사항 시트는 이 폴더 안에서만. 비우면 드라이브에 쓰지 않는다(읽기는 그대로)
    drive_write_folder_id: str = ""
    gmail_sender: str = ""
    alert_email_to: str = ""
    # 화면 화주 목록에 보일 화주 id(쉼표). 비우면 전부. Vercel 배포에서는 비워 두면 기본 화주 A·B만(HS 12/13)
    visible_shipper_ids: str = ""

    @model_validator(mode="before")
    @classmethod
    def _drop_inline_comments(cls, data: object) -> object:
        """'값  # 설명'처럼 값 뒤에 붙은 주석과 감싼 따옴표를 뗀다. .env 파일은 원래 떼지만, .env를 Vercel 환경 변수 화면에
        붙여 넣으면 주석까지 값이 되어 숫자·참거짓 칸에서 서버가 켜지자마자 죽었다(HS 12/13)."""
        if not isinstance(data, dict):
            return data
        out = {}
        for k, v in data.items():
            if isinstance(v, str):
                # 주석을 뗀 경우에만 끝 공백을 정리한다(값 끝의 의도된 공백 — 예: 새 이름 앞 글자 '(AX 연습용) ' — 은 그대로)
                cut = re.sub(r"\s+#.*$", "", v)
                if cut != v:
                    v = cut.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
            out[k] = v
        return out

    @model_validator(mode="after")
    def _vercel_paths(self) -> "Settings":
        """Vercel에서는 저장소 폴더가 읽기 전용이라 상대 경로(data/…)를 /tmp 아래로 옮긴다. 절대 경로는 그대로."""
        if ON_VERCEL:
            if not Path(self.data_dir).is_absolute():
                self.data_dir = str(VERCEL_TMP / self.data_dir)
            if not Path(self.local_db_path).is_absolute():
                self.local_db_path = str(VERCEL_TMP / self.local_db_path)
        return self

    @model_validator(mode="after")
    def _one_drive_root(self) -> "Settings":
        """드라이브 읽기·쓰기 통합(12/08 LSY): 연습용 드라이브(DRIVE_WRITE_FOLDER_ID) 하나에서 읽고 쓴다.
        DRIVE_INBOX_FOLDER_ID가 비어 있으면 같은 폴더를 읽기 맨 위로 쓴다(따로 적으면 그 값 유지)."""
        if not self.drive_inbox_folder_id:
            self.drive_inbox_folder_id = self.drive_write_folder_id
        return self

    # 4. 유니패스 (mock | live). 신청서 작성·전송 코드는 만들지 않는다
    unipass_mode: str = "mock"
    unipass_cargo_api_key: str = ""
    unipass_fxrt_api_key: str = ""
    unipass_inspection_api_key: str = ""
    unipass_timeout_sec: float = 10.0

    # 5. 식약처 (공공데이터포털)
    mfds_overseas_maker_api_key: str = ""
    mfds_import_rcpt_entp_api_key: str = ""

    # 5-1. 기타 공공 API: 공전 개정 확인·[?] 요약(a2_registry/law_watch)과 연결 상태 화면
    law_api_oc: str = ""  # 법제처 OPEN API (등록한 공인 IP에서만 동작)
    foodsafety_api_key: str = ""  # 식품안전나라

    # 6. Supabase (읽기만. 쓰기는 PM 스크립트)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    # 통관고유부호 HMAC 키(화주 공유 표 shippers.code_hmac, 마이그레이션 20261210000000). 팀 공유·저장소 제외
    shipper_code_pepper: str = ""

    # 업무 수치 (법령·실무 규칙. 코드에 숫자를 박지 않는다, AGENTS 0-5)
    # 정밀검사 실적 유효기간: 승인일 + 5년 (SAMC 실무 규칙) — 근거 조항 최신본 확인 필요
    record_valid_years: int = 5
    alert_days_before: str = "90,30"  # 미팅 11/24: 3개월·1개월 전
    # 해외제조업소 코드 유효기간(년). 등록(갱신)일 + 2년 (A2-5, RULES 11-8-1)
    # 근거: 수입식품안전관리 특별법 시행규칙(해외제조업소 등록 유효기간) — 최신본 확인 필요
    factory_code_valid_years: int = 2
    # 해외제조업소 주소 유사도: 0.45 이상이고 2등과 0.1 이상 차이 (기존 도구 2026-11-13 확정)
    factory_addr_min_score: float = 0.45
    factory_addr_min_gap: float = 0.10
    # 실적 만료 임박 경고(검역이력 비고): 만료 n일 전부터 (기존 도구 EXPIRY_WARN_DAYS) — 확인 필요
    record_warn_days: int = 90

    @property
    def alert_days(self) -> list[int]:
        out = []
        for part in self.alert_days_before.split(","):
            part = part.strip()
            if part.isdigit():
                out.append(int(part))
        return sorted(out, reverse=True)

    @property
    def data_path(self) -> Path:
        p = self.path(self.data_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def visible_shippers(self) -> set[str] | None:
        """보일 화주 id. None이면 제한 없음."""
        raw = self.visible_shipper_ids or ("A,B" if ON_VERCEL else "")
        ids = {x.strip() for x in raw.split(",") if x.strip()}
        return ids or None

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def path(self, value: str) -> Path:
        p = Path(value)
        return p if p.is_absolute() else REPO_ROOT / p


@lru_cache
def get_settings() -> Settings:
    return Settings()
