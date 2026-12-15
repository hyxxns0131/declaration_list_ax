# Railway 배포안 — 발표 시연용 (LSY 정리 12/13, PM 확인 필요)

목적: 발표 때 **링크로 화면을 보여 주기**. 실제 신고·기업 실사용 배포 아님. 최종 산출물(Windows exe) 방침은 그대로.

## 1. 구성

| 서비스 | 소스 | 빌드 | 시작 | 비고 |
|---|---|---|---|---|
| backend | 저장소 **루트 전체**(Root Directory 비움) | `pip install -r backend/requirements.txt` | `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT` | Volume `/data` 붙임. 헬스 체크 `/api/core/health` |
| frontend | Root Directory `frontend` | `npm ci && npm run build` | `npx serve out -l $PORT` | 정적 export(`out/`), `trailingSlash: true`라 `/judge/` 주소 그대로 됨 |

- backend를 `backend` 폴더만 올리면 안 됨: `core/config.py`의 `REPO_ROOT`(저장소 루트)로 `backend/templates/item_sheet.xlsx`(품목사항 양식), `samples/mfds/`(가상 공장), `.env` 위치를 찾는다.
- Python 3.12 지정 방법(Railway 빌더 설정·`.python-version`)은 **확인 필요**.

## 2. 환경 변수

**backend** (PC `.env`에서 옮김, 저장소에 넣지 않음)
```
APP_ENV=demo
CORS_ORIGINS=https://<frontend>.up.railway.app
DATA_DIR=/data
LOCAL_DB_PATH=/data/app.db
GOOGLE_TOKEN_FILE=/data/token.json
GOOGLE_CREDENTIALS_FILE=/data/credentials.json
+ AUTH_*, ADMIN_*, OPENAI_*, LLM_ENABLED, SUPABASE_URL, SUPABASE_ANON_KEY, UNIPASS_*, MFDS_*, LAW_API_OC, FOODSAFETY_API_KEY, SHIPPER_CODE_PEPPER, DRIVE_* 폴더 ID 등
```
- `SUPABASE_SERVICE_ROLE_KEY`(secret 키)는 **넣지 않는다**(PM PC 전용, AGENTS 5-2).
- 빈 값(`이름=`)으로 두지 않는다. 빈 값은 기본값이 아니라 빈 글자로 읽혀 CORS 0개·저장 폴더 = 루트가 된다(12/13 확인).

**frontend**
```
NEXT_PUBLIC_API_BASE=https://<backend>.up.railway.app/api
```
- 빌드할 때 들어가는 값 → backend 주소가 정해진 뒤 빌드(바꾸면 다시 배포).

## 3. 배포 뒤 한 번 할 일
1. 구글 로그인 파일: 서버에서는 브라우저 로그인(`run_local_server`)을 못 한다 → **PC에서 만든 `token.json`·`credentials.json`을 Volume `/data`에 올림**(Railway 셸). 토큰이 취소·만료되면 PC에서 다시 만들어 올림.
2. 화주명 목록(`/data/mask_names.json`): 없으면 Supabase에서 자동 생성 시도 → 연결 설정 화면에서 "있음" 확인. 없으면 AI 판독이 꺼진다.
3. 시연 데이터: 가상 A사 선적 1건 가져오기 → 검역이력 → 품목사항까지 하루 전에 한 번 돌림.

## 4. 서버에서 안 되는 것 (발표에서 말할 것)
| 기능 | 이유 | 대안 |
|---|---|---|
| 라벨·현품 사진 재질 읽기, 스캔본 판독·화주명 가리기 | Windows 내장 OCR(`win_ocr.ps1`) 사용 → Linux 서버엔 없음 | 그 장면만 발표 PC(로컬 실행)로 시연 |
| 법령 개정 확인(법제처 API) | 등록한 공인 IP에서만 동작 | 서버 IP 등록 또는 시연 제외 |
| 오래 걸리는 가져오기 | 선적서류 여러 건 = 수 분 | 1건만 시연, 끊기는지 미리 확인 |

## 5. 코드 수정

**필수: 없음.** 위 설정(루트로 배포, 절대 경로 env, Volume에 로그인 파일)만으로 동작하도록 정리했다.

**있으면 좋은 것 (모두 PM 영역 — PM 결정)**
| # | 내용 | 파일 | 이유 |
|---|---|---|---|
| 1 | `.env`의 빈 값은 기본값으로 읽기(`env_ignore_empty=True`) | `backend/app/core/config.py` | 빈 값 실수로 CORS 0개·저장 폴더 루트 되는 것 방지 |
| 2 | `token.json` 내용을 환경 변수로도 받기(예: `GOOGLE_TOKEN_JSON`) | `backend/app/core/storage/google_auth.py` | Volume에 파일 올리는 수작업 없애기 |
| 3 | Python 버전 고정 파일 | 저장소 루트(`.python-version` 등) | 빌더가 3.12를 쓰게 |
| 4 | frontend 정적 파일 서버(`serve`) | `frontend/package.json` 또는 시작 명령 `npx` | 새 의존성 추가는 PM 승인(RULES 9장). `npx`면 package.json 변경 없음 |

## 6. PM님께 확인받을 것
- Railway 사용(유료, 사용량 기준 — 금액 확인 필요)과 결제 계정
- 서버에 OpenAI·Supabase(로그인 읽기)·유니패스·구글 토큰을 두는 것 동의 — 고객사 자료를 읽는 계정이 클라우드에 올라감
- 위 5번 "있으면 좋은 것" 중 할 것
- 시연 끝나면 서버·Volume 삭제 시점(토큰·DB 남지 않게)

## 12/13 추가: main의 Vercel 작업을 받은 뒤 Railway에서 할 것
- `vercel.json`·`.vercelignore`·`backend/main.py`는 Railway가 읽지 않는다. 지우지 않고 그대로 둔다.
- 시작 명령은 그대로 `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT` (backend/main.py를 써도 같음).
- 프론트: `/api` 기본값은 같은 주소일 때만 맞으므로, Railway처럼 주소가 둘이면 **빌드 전에** `NEXT_PUBLIC_API_BASE=https://<backend>.up.railway.app/api` 필수.
- 구글: `GOOGLE_REFRESH_TOKEN` + `GOOGLE_CLIENT_ID/SECRET`를 환경 변수로 넣으면 token.json 업로드가 필요 없다.
- `ON_VERCEL` 경로 변경(/tmp)은 Railway에서 안 켜진다 → `DATA_DIR=/data`(Volume) 그대로.
- 주석 떼기 처리가 생겨 `.env` 내용을 붙여 넣어도 되지만, `KEY=` 빈 값은 여전히 빈 문자열이 된다 → 빈 줄은 넣지 않는다.
- `.env.example`에 없는 이름(PM 추가 요청): `GOOGLE_REFRESH_TOKEN`, `NEXT_PUBLIC_API_BASE`(프론트 빌드용).

## 12/13 추가: 서버(Linux)에서 OCR 되게 하려면 (아직 안 고침)
- 지금 OCR은 Windows 기본 OCR(`win_ocr.ps1`)만 쓴다. Linux에서는 `ocr_lines`가 None을 돌려줘서 OCR 기능이 모두 꺼진다.
- OCR은 모두 `a0_reader/extract/redact.ocr_lines(png)` 한 함수만 거친다. 쓰는 곳: 화주명 가리기, 원본 보기, 스캔본 판독(scan_local), 라벨 읽기(a3 label_read), 선적서류 수입신고서(a2), B/L 읽기(a4).
  → 이 함수 하나에 "Windows가 아니면 Linux OCR" 분기만 넣으면 된다. 돌려주는 모양 `[{text, words:[{text,x,y,w,h}]}]`은 그대로 둔다. 고칠 양은 30~50줄 정도, 다른 파일은 안 고친다.
- Linux OCR 후보 (둘 다 **새 라이브러리 → RULES 9장, PM 확인 필요**):

| 후보 | 설치 | 한글 | 비고 |
|---|---|---|---|
| Tesseract + pytesseract | apt `tesseract-ocr tesseract-ocr-kor` + pip `pytesseract` | 됨 | Railway에서는 apt 설치 설정(nixpacks)이 필요함 |
| RapidOCR (onnxruntime) | pip `rapidocr-onnxruntime` | 모델 따로 받아야 함(확인 필요) | apt 없이 pip만으로 됨, 용량 큼 |

- 파일 담당: `redact.py`는 KHS 파일 → PM 임시 허락(12/11) 범위인지 확인한 뒤 고친다.
- 고친 뒤 확인할 것: Windows 결과가 그대로인지(분기만 추가), Linux에서 가림 PNG가 나오는지, 라벨 4칸 나누기(`label_read/ocr.py` tiles)도 같은 함수를 쓰므로 함께 확인.
- 시연만 할 거면: OCR 없이도 화면은 뜬다. 스캔본·라벨 사진 칸만 "직접 입력"으로 남는다.

## 12/13 정리: Railway 배포 방법 (처음부터 순서대로)

### 0. 준비
- GitHub 레포 연결 권한(Railway 로그인 → GitHub 연동), 배포할 브랜치(예: main) 정하기 — PM 확인 필요
- 값 준비(화면에만 넣고 커밋하지 않음): `AUTH_SECRET_KEY`(긴 무작위 글자), `ADMIN_USERNAME`·`ADMIN_PASSWORD`, `OPENAI_API_KEY`, `SUPABASE_URL`·`SUPABASE_ANON_KEY`(publishable만), 유니패스 키, 구글 `GOOGLE_CLIENT_ID`·`GOOGLE_CLIENT_SECRET`·`GOOGLE_REFRESH_TOKEN`, 드라이브 폴더 ID
- **넣지 않는 것:** `SUPABASE_SERVICE_ROLE_KEY`, 실제 화주 서류, `mask_names.json`을 레포에 올리기

### 1. 백엔드 서비스
1. New Project → Deploy from GitHub repo → 이 레포 선택
2. Settings → Root Directory: `backend`
3. Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. Volume 추가 → Mount path `/data` (지워지지 않는 저장 공간. 없으면 재배포 때 DB가 사라짐)
5. Variables:
   - `APP_ENV=demo`, `DATA_DIR=/data`, `LOCAL_DB_PATH=/data/app.db`
   - `GOOGLE_TOKEN_FILE=/data/token.json`, `GOOGLE_CREDENTIALS_FILE=/data/credentials.json`
   - `CORS_ORIGINS=https://<frontend 주소>` (3단계 뒤에 채움)
   - `UNIPASS_MODE=live`(키 있을 때), `LLM_ENABLED=true`, 나머지 키들
6. Settings → Networking → Generate Domain → 주소 복사
7. 확인: `https://<backend 주소>/api/core/health` 가 열리면 OK

### 2. 프론트엔드 서비스
1. 같은 Project에서 New → GitHub repo(같은 레포) 한 번 더
2. Root Directory: `frontend`
3. Build Command: `npm ci && npm run build` / Start Command: `npx serve out -l $PORT`
   - `serve`가 package.json에 없으면 npx가 받아 씀(첫 실행 느림). 넣으려면 PM 확인(RULES 9장)
4. Variables: `NEXT_PUBLIC_API_BASE=https://<backend 주소>/api` → **빌드 전에** 넣기. 바꾸면 다시 빌드(Redeploy)
5. Generate Domain → 이 주소를 백엔드 `CORS_ORIGINS`에 넣고 백엔드 Redeploy

### 3. 배포 뒤 확인 순서
| 순서 | 확인 | 안 되면 |
|---|---|---|
| 1 | health 주소 열림 | 백엔드 Deploy Logs에서 오류 확인(환경 변수 형식) |
| 2 | 프론트 주소 → 로그인 화면 | 빌드 로그 확인 |
| 3 | 로그인 성공 | 실패 + 콘솔에 CORS 오류 → `CORS_ORIGINS` 주소 오타·끝 `/` 확인 / 주소가 127.0.0.1이면 `NEXT_PUBLIC_API_BASE` 빠짐 |
| 4 | 화주 목록·규칙 보임 | Root Directory가 backend인지, rules/ 파일 확인 |
| 5 | 연결 설정 화면: 구글·OpenAI·Supabase·유니패스 | 해당 키 확인 |
| 6 | 재배포 후에도 데이터 남음 | Volume `/data` 연결 확인 |

### 4. 꼭 알아야 할 점
- **빈 값 금지:** `KEY=`처럼 빈 값은 기본값 대신 빈 글자가 된다 → 안 쓰는 이름은 아예 넣지 않는다
- **구글 로그인:** 서버에는 브라우저가 없어 새로 로그인할 수 없다 → `GOOGLE_REFRESH_TOKEN`(또는 Volume의 token.json) 필수
- **CORS:** 프론트 주소가 바뀌면(도메인 재생성) 백엔드 `CORS_ORIGINS`도 바꿔야 함
- **NEXT_PUBLIC_API_BASE:** 정적 화면이라 빌드할 때 박힌다 → 값 바꾸면 프론트 Redeploy
- **안 되는 기능:** OCR(Windows 전용, 위 OCR 메모 참고), 법제처 API(등록한 IP만) → 시연에서 빼거나 "PC에서만"이라고 말하기
- **화주명 가리기:** 서버에 `mask_names.json`이 없으면 DB에서 자동으로 만든다(시작 때). 실패하면 AI 전송이 막힘 → 연결 설정 화면에서 상태 확인
- **슬립·비용:** 무료/체험 크레딧 한도, 사용량 과금 → 비용은 PM 확인 필요. 시연 직전 한 번 열어 두기(첫 요청 느릴 수 있음)
- **보안:** 공개 주소라 누구나 로그인 화면을 볼 수 있다 → 강한 비밀번호, `AUTH_ENABLED=true` 유지, 시연 뒤 서비스 삭제 또는 정지(PM 결정)
- **Vercel 파일:** `vercel.json` 등은 Railway가 무시 → 지우지 않는다
- **브랜치:** Railway는 고른 브랜치에 push될 때마다 자동 재배포 → 시연 당일엔 그 브랜치 push 조심
