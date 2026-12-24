작성일시 2026-12-23 17:09 (KST)

최종 수정일시 2026-12-23 17:09 (KST)

# RedEye Corp 백엔드

[공용 Dev Container 진입 안내](../README.md) · [FE 실행 안내](../fe-redeye-corp/README.md)

- 개발 환경과 API 이미지의 공통 버전은 Python 3.14.11 및 uv 0.14.0
- FastAPI 0.168.4, Uvicorn 0.58.0, `app/main.py`의 `app.main:app` 진입점
- Compose 프로젝트 `redeye-corp`, 서비스 `api` 및 `db`, DB 이미지 `postgres:18.7-bookworm`
- `GET /health`의 확인 범위는 API 응답, DB 상태·SQL·내부 네트워크는 별도 검사 대상

## 1. 최초 설치와 경로 확인

공용 Dev Container의 Bash 터미널에서 아래 순서대로 실행

```bash
cd /workspace/redeye-corp/be-redeye-corp/
python --version
uv --version
uv lock --check
uv sync --locked
uv run --locked python -c 'import sys; from app.main import app; print(sys.executable, [route.path for route in app.routes])'
```

- `.venv/bin/python` 경로, `/health` 등록 및 잠금 파일 일치 확인
- Windows와 분리된 Linux 가상환경 볼륨 사용, 새 볼륨에서 동일 동기화 필요

## 2. 로컬 환경 파일 준비

- 대상은 현재 BE 디렉터리의 `.env` 한 개, 기존 파일이 있으면 생성 단계 생략
- 새 복제본에서만 아래 명령으로 임의 값 생성, Git 제외 확인 후 새 파일 전용 모드로 저장
- 이전 DB 볼륨이 남아 있을 경우 기존 `.env` 복구 우선, 초기화 후 환경변수 변경만으로 기존 DB 계정·비밀번호 변경 불가

| 변수 | 용도 |
| --- | --- |
| `POSTGRES_USER` | 최초 DB 초기화 계정 |
| `POSTGRES_DB` | 최초 생성 데이터베이스 |
| `POSTGRES_PASSWORD` | 초기화 계정의 로컬 전용 비밀번호 |

```bash
git check-ignore .env && python - <<'PY'
import os
import secrets
from pathlib import Path

os.umask(0o077)
with Path(".env").open("x", encoding="utf-8") as env:
    env.write(f"POSTGRES_USER=u_{secrets.token_hex(6)}\n")
    env.write(f"POSTGRES_DB=db_{secrets.token_hex(6)}\n")
    env.write(f"POSTGRES_PASSWORD={secrets.token_hex(32)}\n")
PY
```

- 동일한 이름의 셸 환경변수가 있으면 Compose에서 해당 값이 우선하므로 중복 설정 여부 확인
- `.env` 공유·커밋 및 값이 포함된 Compose 전체 설정 출력 금지
- API에는 내부 주소 `DB_HOST` 및 `DB_PORT`만 전달, DB 계정 정보는 `db`에서만 사용

```bash
git check-ignore .env
docker compose --env-file .env -f docker-compose.yml config --quiet
docker compose --env-file .env -f docker-compose.yml config --services
docker ps -a --filter label=com.docker.compose.project=redeye-corp
docker volume ls --filter name=redeye-corp_postgres_data
docker ps --filter publish=18080
```

- `.env` 제외, 구성 검사 종료 코드 0 및 `api`·`db` 두 서비스 확인
- 사용 중인 Windows 로컬 포트 18080, 같은 이름의 기존 프로젝트·볼륨 충돌 시 기존 서비스와 데이터 보존 우선

## 3. DB 단독 기동과 SQL 확인

최초 확인 시 API가 중지된 상태에서 진행

```bash
docker compose --env-file .env -f docker-compose.yml up -d db
docker compose --env-file .env -f docker-compose.yml ps
```

`db`만 실행 중이고 `healthy`로 전환된 후 아래 명령 실행

```bash
docker compose --env-file .env -f docker-compose.yml exec -T db \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -c "SHOW server_version" -c "SHOW data_directory" -c "SELECT 1"'
docker compose --env-file .env -f docker-compose.yml stop db
```

- PostgreSQL 18.7, 데이터 경로 `/var/lib/postgresql/18/docker`, 쿼리 결과 `1` 확인
- 명명 볼륨 `redeye-corp_postgres_data`의 마운트 지점은 상위 경로 `/var/lib/postgresql`
- `up -d db`는 이미 실행 중인 API를 중지하지 않으므로 DB 단독 확인 전 상태 점검 필요

## 4. 평소 전체 실행과 재빌드

```bash
cd /workspace/redeye-corp/be-redeye-corp/
docker compose --env-file .env -f docker-compose.yml up -d --build
docker compose --env-file .env -f docker-compose.yml ps
docker compose --env-file .env -f docker-compose.yml logs --tail 50 api db
```

- `pg_isready` 성공에 따른 `db`의 `healthy` 전환 후 `api` 시작, 초기화·기동 오류 여부 확인
- 소스와 잠금 파일을 이미지에 복사하는 방식으로, 코드·의존성 변경 시 같은 `up -d --build` 명령으로 재빌드
- Windows 브라우저에서 [http://127.0.0.1:18080/health](http://127.0.0.1:18080/health) 접속 후 HTTP 200 및 `{"status":"ok"}` 확인
- Docker Desktop의 호스트 18080에서 API 내부 8000으로 연결, VS Code 중복 포트 전달 불필요
- Dev Container의 `localhost`는 개발 컨테이너 자체 주소, Windows 호스트와 구분

### API 이미지와 DB 연결 경로 확인

```bash
docker compose --env-file .env -f docker-compose.yml exec -T api python --version
docker compose --env-file .env -f docker-compose.yml exec -T api python - <<'PY'
import os
import socket

host = os.environ["DB_HOST"]
port = int(os.environ["DB_PORT"])
socket.getaddrinfo(host, port)
print("DNS OK")
with socket.create_connection((host, port), timeout=5):
    print("TCP OK")
PY
```

- Python 3.14.11, 내부 서비스 `db:5432` 이름 해석 및 TCP 연결 성공 확인
- 전체 기동 후에도 3절의 `psql` 명령으로 서버 버전과 SQL 재확인
- DB 호스트 포트 공개 없음, 애플리케이션 계정의 SQL 인증 검사는 후속 범위

## 5. 개별 중지·재시작과 데이터 보존

최초 확인 시 다음 순서로 API만 중지한 뒤 DB 유지 여부와 재시작 전후 볼륨 이름 비교

```bash
docker compose --env-file .env -f docker-compose.yml stop api
docker compose --env-file .env -f docker-compose.yml ps
docker compose --env-file .env -f docker-compose.yml volumes
docker compose --env-file .env -f docker-compose.yml stop db
docker compose --env-file .env -f docker-compose.yml start db
docker compose --env-file .env -f docker-compose.yml ps
docker compose --env-file .env -f docker-compose.yml volumes
```

- DB 재시작 후 `healthy` 재확인, 동일한 `redeye-corp_postgres_data` 유지 확인
- 전체 정상 종료 시 아래 명령 사용, 데이터 볼륨 삭제 및 재초기화 금지

```bash
docker compose --env-file .env -f docker-compose.yml stop
```
