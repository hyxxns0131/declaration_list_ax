# 제출용 zip 만들기 (main 최신본)

Git Bash에서 한 줄씩 실행한다.

## 1. 저장소 폴더로 이동
```bash
cd ~/declaration_list_ax
```
(PowerShell: `cd $HOME\declaration_list_ax`)

## 2. 상태 확인
```bash
git status
```
`nothing to commit, working tree clean`이면 다음으로.

## 3. main 최신본 받기
```bash
git fetch origin main
```

## 4. zip 만들기
```bash
git archive --format=zip -o 제출용.zip origin/main
```
- 아무 말 없이 끝나면 성공. 내 브랜치는 바뀌지 않는다.
- 내 브랜치 작업까지 넣으려면 `origin/main` 대신 `HEAD`.

## 5. 확인
```bash
ls -lh 제출용.zip
```
```bash
explorer .
```

## 6. 안전 확인
```bash
unzip -l 제출용.zip | grep -iE "\.env$|token|credential|mask_names|\.db$|data/|data_real|공유본|\.xlsx$"
```
- 아무것도 안 나오면 안전.
- 나와도 괜찮은 것: `.env.example`(이름만), `backend/templates/item_sheet.xlsx`(빈 양식), `samples/`(가상 서류).
- 그 밖의 파일이 나오면 제출 전에 PM에게 확인.

> `git archive`는 커밋된 파일만 담는다. `.env`, `data/`, `mask_names.json`, 실제 화주 서류처럼 git에서 뺀 파일은 들어가지 않는다.
