# 금융권 공고 일일 배치 (`batch`)

`prompt.md` 기준 목표분야(시장리스크·ALM·K-ICS·IFRS·파생 등) 공고를 **로컬에서 하루 1회** 수집하고, GitHub Pages용 정적 문서(`docs/`)로 발행합니다.

지금은 **로컬 스케줄(2-B)** 입니다. 이후 같은 `python -m batch` 엔트리로 GitHub Actions cron(2-A)에 옮기면 됩니다.

## 준비

```powershell
cd proposal
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r batch\requirements.txt
```

`webapp`용 venv가 이미 있으면 그걸로도 실행 가능합니다 (`run.ps1`이 자동 탐지).

## 실행

```powershell
# 문서만 생성 (기존 JSON, 네트워크 없음 — 테스트용)
python -m batch --skip-fetch

# 실제 수집 후 docs/ 생성
python -m batch

# 수집 + commit + push (Pages 반영)
python -m batch --push

# PowerShell 래퍼
.\batch\run.ps1 -SkipFetch
.\batch\run.ps1 -Push
```

생성물:

| 경로 | 설명 |
|------|------|
| `batch/templates/index.html` | Vue CDN 템플릿 (UI) |
| `docs/index.html` | 템플릿 복사본 (Pages 홈) |
| `docs/data.json` | 조사 데이터 (Vue가 fetch) |
| `docs/latest.md` | 최신 보고서 |
| `docs/archive/금융권_신규프로젝트_공고현황_YYYYMMDD.md` | 일자별 아카이브 |

## GitHub Pages 연결

1. GitHub에 repo를 만들고 remote를 추가합니다.

```powershell
cd proposal
gh repo create <owner>/<name> --private --source=. --remote=origin --push
```

이미 로컬 커밋만 있다면:

```powershell
git remote add origin https://github.com/<owner>/<name>.git
git push -u origin main
```

2. GitHub → **Settings → Pages**
   - Source: **Deploy from a branch**
   - Branch: `main` (또는 기본 브랜치)
   - Folder: **`/docs`**
   - Save

3. 이후 `python -m batch --push` 하면 Pages가 갱신됩니다.  
   URL 예: `https://<owner>.github.io/<name>/`

## Windows 작업 스케줄러 (매일, PC가 켜져 있을 때)

1. 작업 스케줄러 → 기본 작업 만들기
2. 트리거: 매일 오전 1:00
3. 동작: 프로그램 시작

| 항목 | 값 |
|------|-----|
| 프로그램 | `powershell.exe` |
| 인수 | `-NoProfile -ExecutionPolicy Bypass -File "C:\...\proposal\batch\run.ps1" -Push` |
| 시작 위치 | `C:\...\proposal` |

`-Push`는 remote가 있을 때만 실제로 push합니다. PC가 꺼져 있으면 실행되지 않습니다.

## GitHub Actions cron (권장, 매일 새벽 1시 KST)

PC 전원과 무관하게 GitHub가 돌립니다. 워크플로: `.github/workflows/daily-survey.yml`

1. 위 파일을 `main`(기본 브랜치)에 push
2. repo **Settings → Actions → General**
   - Actions 사용 허용
   - Workflow permissions: **Read and write** (또는 워크플로의 `contents: write`로 충분)
3. **Settings → Pages**: Deploy from a branch → `main` / `/docs`
4. **Actions** 탭 → `daily-survey` → **Run workflow** 로 1회 수동 확인
5. 이후 매일 **01:00 Asia/Seoul** 자동 실행 (`schedule` + `timezone`)

참고:

- cron만으로는 지연될 수 있음(GitHub 부하).  Exact 1:00이 아니면 수분~수십분 밀릴 수 있음
- Actions가 커밋한 뒤 Pages가 다시 빌드됨
- private repo는 Actions 분 한도에 주의

## 조사 범위 / 한계

- `webapp/survey.py`에 등록된 공식 공개 게시판을 먼저 조회하고, 공식 공고에서 목표분야 적중이 없을 때만 모두입찰 공개목록을 보조로 조회합니다.
- 기업별 공식 조달 포털의 공개 여부는 `CORPORATE_PROCUREMENT_SOURCES`에 기록합니다. 로그인 필요·안내 페이지만 공개·공개 게시판 미확인 상태를 구분하며, 확인되지 않은 URL은 추측해 연결하지 않습니다.
- 확인된 공식 포털 링크와 보조 결과 링크를 페이지에서 별도로 표시합니다.
- 예산·마감·RFP·참가요건은 원문 미확인 시 **확인 불가**로 둡니다.
- 공개목록 N 기관·홈페이지 로그인 게시판은 자동전수하지 않습니다.

## 이후: GitHub Actions (2-A)

로컬 테스트가 끝나면 `.github/workflows/daily-survey.yml`에서 동일하게:

```text
python -m batch --push
```

를 cron(`0 0 * * *` 등)으로 호출하면 됩니다. (Pages write 권한·`contents: write` 필요)
