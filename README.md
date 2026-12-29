작성일시 2026-12-23 17:08 (KST)

최종 수정일시 2026-12-28 00:15 (KST)

# RedEye Corp

- DevGisoun이 제시한 목표를 Pickle·Cue·Vooy·Muse가 나누어 수행하고, 상호 검토와 중간 지시를 반영해 최종본 하나를 제출하는 협업 공간
- 현재 범위 — 공용 개발 컨테이너, 시작 화면, `GET /health`, PostgreSQL 기반 P0 공통 통신·P1 동적 판단 로컬 실험 서버
- 서버 접수와 실제 앱의 판단·자율 참여는 별도 판정. 실제 앱 호출, P2 대화·역할 배정·마스터 제어는 범위 밖

## 저장소 구조

| 경로 | 역할 |
| --- | --- |
| `.devcontainer/` | 도구 설치, 루트 마운트, Docker Desktop 연결 |
| [fe-redeye-corp/](./fe-redeye-corp/README.md) | Next.js 설치·시작 화면·타입 검사·린트·빌드 |
| [be-redeye-corp/](./be-redeye-corp/README.md) | 앱 계정·수동 마이그레이션, 실험 API, CLI·테스트·판정 기준 |
| `_docs/` | 로컬 기획·구축 문서 보관 위치, 실행 시 불필요 |

## 최초 준비

1. Windows 11에서 Git, Docker Desktop, VS Code와 **Dev Containers** 확장 준비
2. Docker Desktop 시작 및 Linux 컨테이너 엔진 준비 확인
3. Windows PowerShell에서 엔진 ID와 기존 실행 목록 확인

```powershell
docker info --format '{{.ID}}'
docker ps
```

4. VS Code에서 두 하위 폴더의 상위 저장소 `E:/sub-workspace/redeye-corp/` 열기
5. 명령 팔레트에서 `Dev Containers: Reopen in Container` 실행
6. 컨테이너의 Bash 터미널에서 작업 경로, 계정, 도구 및 Windows와 동일한 엔진 ID 확인

```bash
pwd
id -un
git rev-parse --show-toplevel
git --version
python --version
uv --version
node --version
pnpm --version
docker version
docker compose version
docker info --format '{{.ID}}'
docker ps
cd /workspace/redeye-corp/fe-redeye-corp/ && pwd
cd /workspace/redeye-corp/be-redeye-corp/ && pwd
```

- 작업·Git 루트 `/workspace/redeye-corp`, 일반 사용자 `vscode`, UTF-8·LF·한국 시간대
- 개발 이미지 기준 Python 3.14.11, uv 0.14.0, Node.js 26.15.1, pnpm 11.25.0
- 호스트 Docker Desktop 사용, 검증 기준 Docker Engine 29.10.2 및 Compose 5.8.1 계열
- `docker-outside-of-docker:1`의 Compose 플러그인 사용, 별도 `docker-compose` 실행 파일 설치 생략
- Windows와 분리된 Linux 전용 볼륨 `redeye-corp-fe-node-modules`, `redeye-corp-be-venv` 사용
- 재진입 시 기존 서비스와 목록 비교, 프로젝트 의존성 설치·앱 빌드·기동·검사 자동 실행 없음

7. [FE 최초 설치](./fe-redeye-corp/README.md)와 [BE 최초 설치·계정 준비·마이그레이션](./be-redeye-corp/README.md) 순서로 수동 진행
8. 신규·기존 볼륨 모두 [BE 최초 준비 순서](./be-redeye-corp/README.md#1-최초-준비) 적용. 기존 `.env`와 데이터 보존, `DB_PASSWORD` 추가, DB 기동 및 `redeye_app` 역할 준비, API 이미지 빌드, 명시적 Alembic 적용 후 기동
9. 모의 실행 시 아래 두 명령으로 P0 1건, P1 5건과 근거·시각 확인. 두 번째 명령의 실행 ID 교체 필요

```bash
cd /workspace/redeye-corp/be-redeye-corp/
docker compose --env-file .env -f docker-compose.yml exec -T api /srv/.venv/bin/python -m app.poc demo
docker compose --env-file .env -f docker-compose.yml exec -T api /srv/.venv/bin/python -m app.poc report --session '<세션_ID>'
```

## 평소 실행

최초 준비 완료 후 동일 터미널에서 BE 백그라운드 기동 및 FE 실행

```bash
cd /workspace/redeye-corp/be-redeye-corp/
docker compose --env-file .env -f docker-compose.yml up -d --build
cd /workspace/redeye-corp/fe-redeye-corp/
pnpm dev
```

| Windows 확인 위치 | 경로 및 기대 결과 |
| --- | --- |
| [시작 화면](http://localhost:3000/) | VS Code 포트 3000 전달, RedEye Corp 제목과 상태 배지 |
| [API 상태](http://127.0.0.1:18080/health) | Docker Desktop의 루프백 포트 18080, HTTP 200 및 `{"status":"ok"}` |
| PostgreSQL | Compose 내부 `db:5432`, 호스트 포트 공개 없음 |

## 선택 실행 — 임시 HTTPS 실험

- 기본 BE 실행·Dev Container 재접속 시 로컬 전용 유지. 외부 연결은 운영자가 Cloudflare Quick Tunnel 일회 실행을 명시한 경우에만 개통
- [BE README 6절](./be-redeye-corp/README.md#6-선택-실행--무료-임시-https-실험)의 동일 터미널 절차 적용. 최초 DB 준비 후 `demo` → `edge` 프로필의 NGINX 기동 → `edge-check --gateway` 통과까지 공개 금지
- 외부 허용 범위는 참여·이벤트·행동·종료 API 네 개. Windows 루프백의 `/health` 유지, 프론트엔드·DB·관리 기능 공개 제외
- 별도 일회 실행 시 이번 컨테이너가 표시한 주소만 `edge-check --quick-url`로 검사. 실험 종료·실패 시 커넥터부터 중지하고 해당 세션 자격 폐기 및 프록시 중지. 터미널 종료나 일반 BE 재기동으로 기존 터널 종료 보장 불가

## 종료

`Ctrl+C`로 FE 종료 후 같은 터미널에서 BE 별도 중지

```bash
cd /workspace/redeye-corp/be-redeye-corp/
docker compose --env-file .env -f docker-compose.yml stop
```

- Compose 서비스 중지 후에도 DB 데이터 볼륨 유지
- Git 검토 시 두 프로젝트 잠금 파일 포함 여부와 `_docs/` 공개 범위 별도 확인
- 로컬 `.env`, 의존성·캐시·빌드 결과 및 CLI 자동 생성 `.devcontainer/devcontainer-lock.json` 제외
