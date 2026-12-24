작성일시 2026-12-23 17:08 (KST)

최종 수정일시 2026-12-23 17:08 (KST)

# RedEye Corp

- DevGisoun이 제시한 목표를 Pickle·Cue·Vooy·Muse가 나누어 수행하고, 상호 검토와 중간 지시를 반영해 최종본 하나를 제출하는 협업 공간
- 현재 범위는 공용 개발 컨테이너, 시작 화면 한 개, `GET /health`, PostgreSQL 개발 환경
- 채팅·인증·에이전트 연동·업무 데이터 저장·외부 공개는 후속 검토 대상

## 저장소 구조

| 경로 | 역할 |
| --- | --- |
| `.devcontainer/` | 도구 설치, 루트 마운트, Docker Desktop 연결 |
| [fe-redeye-corp/](./fe-redeye-corp/README.md) | Next.js 설치·시작 화면·타입 검사·린트·빌드 |
| [be-redeye-corp/](./be-redeye-corp/README.md) | uv 설치 동기화, 로컬 `.env` 준비, API·DB 실행과 SQL 확인 |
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

7. [FE 최초 설치](./fe-redeye-corp/README.md)와 [BE 동기화·환경 파일 준비](./be-redeye-corp/README.md) 순서로 수동 진행
8. 최초 확인 시 FE 화면·빌드, DB 단독 SQL, API·DB 동시 기동 순서로 하위 문서 참조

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

## 종료

`Ctrl+C`로 FE 종료 후 같은 터미널에서 BE 별도 중지

```bash
cd /workspace/redeye-corp/be-redeye-corp/
docker compose --env-file .env -f docker-compose.yml stop
```

- Compose 서비스 중지 후에도 DB 데이터 볼륨 유지
- Git 검토 시 두 프로젝트 잠금 파일 포함 여부와 `_docs/` 공개 범위 별도 확인
- 로컬 `.env`, 의존성·캐시·빌드 결과 및 CLI 자동 생성 `.devcontainer/devcontainer-lock.json` 제외
