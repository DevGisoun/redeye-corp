작성일시 2026-12-23 17:09 (KST)

최종 수정일시 2026-12-28 14:47 (KST)

# RedEye Corp 백엔드

[Dev Container 진입 안내](../README.md) · [FE 실행 안내](../fe-redeye-corp/README.md)

- 범위 — FastAPI `app.main:app`, PostgreSQL 18.7, P0 공통 통신 및 P1 동적 판단 관찰용 로컬 서버
- 단일 `docker-compose.yml`의 `api`·`db`, 단일 로컬 `.env` 사용. 선택 서비스 `gateway`·`cloudflared`의 실행 및 차단은 6절 참조. 관리 작업은 API 컨테이너 내부 CLI로 한정
- 참가자별 P0 1건 → P1 5건 → 참여 종료. 다른 참가자의 참여와 무관한 진행
- 서버 수락, 답변의 내용 적합성, 추가 조작 없는 참여를 각각 판정. 모의 결과로 실제 앱 성과 추정 금지

## 1. 최초 준비

### 확인과 설정

Windows 11의 `E:/sub-workspace/redeye-corp/`를 VS Code 한 창에서 연 뒤 Dev Container Bash에서 진행. 명령 오류 시 해당 단계에서 중지 후 원인 확인

```bash
cd /workspace/redeye-corp/be-redeye-corp/
python --version
uv --version
uv lock --check
uv sync --locked
docker ps -a --filter label=com.docker.compose.project=redeye-corp
docker volume ls --filter name=redeye-corp_postgres_data
docker ps --filter publish=18080
git check-ignore .env
```

- Python 3.14.11, uv 0.14.0 기준. 저장소의 `.venv` 경로는 BE 하위, Linux 전용 볼륨 사용
- 동일한 프로젝트·볼륨·포트의 용도 확인. 다른 작업의 컨테이너나 볼륨 삭제 금지
- **신규 환경** — 기존 DB 볼륨과 `.env` 모두 없을 때 아래 명령으로 임의 자격 생성. `.env`만 있는 경우 기존 값 유지
- **기존 볼륨** — 최초 초기화 때의 `.env` 보존. 누락 시 원본 복구 우선. 이미 `redeye_app`을 준비한 경우 해당 `DB_PASSWORD`도 복구 필수. 볼륨 유지 상태에서 환경변수 교체만으로 DB 암호 변경 불가
- `db/local_env.py` — Git 제외 확인, 새 파일 전용 모드·권한 0600 사용, 기존 파일에는 없는 `DB_PASSWORD`만 추가. 기존 키의 공란·잘못된 값은 자동 교체 대상에서 제외
- 동일 이름의 셸 변수는 Compose에서 우선 적용되므로 중복 설정 해제. `.env`·전체 Compose 설정·토큰·초대·DB 암호 출력 및 공유 금지

| 변수 | 용도 |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD` | DB 컨테이너의 최초 초기화 계정 전용 |
| `POSTGRES_DB` | 실험 DB 이름, API의 `DB_NAME`으로 전달 |
| `DB_PASSWORD` | `redeye_app`용 별도 무작위 암호, DB 계정 준비 및 API 접속용 |
| `DB_USER`, `DB_HOST`, `DB_PORT` | Compose API 서비스에 고정한 `redeye_app`, `db`, `5432` |

### DB 기동 → 계정 준비 → 빌드 → 마이그레이션 → API 기동

신규·기존 공통 절차. 기존 DB 컨테이너의 환경변수 갱신 시 Compose가 같은 데이터 볼륨으로 컨테이너를 재생성할 수 있으므로 작업 중인 서비스와 충돌 여부 확인

```bash
cd /workspace/redeye-corp/be-redeye-corp/
python db/local_env.py
dc() { docker compose --env-file .env -f docker-compose.yml "$@"; }
dc config --quiet
dc config --services
dc up -d --wait db
dc exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SHOW server_version" -c "SHOW data_directory" -c "SELECT 1"'
dc exec -T db sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < db/prepare.sql
dc build api
dc run --rm --no-deps -T api /srv/.venv/bin/python -m alembic upgrade head
dc run --rm --no-deps -T api /srv/.venv/bin/python -m alembic current
dc up -d --no-build
dc ps
```

- 정상 기준 — `api`·`db`, DB healthy, PostgreSQL 18.7, `/var/lib/postgresql/18/docker`, SQL 결과 1, Alembic `0001_poc (head)`, API 실행 중
- `db/prepare.sql` — 초기화 계정으로 비슈퍼유저 `redeye_app` 및 소유 스키마 `poc` 생성, 해당 DB 검색 경로 설정. 재실행 시 기존 역할·스키마 검사, 암호 자동 변경 없음. 동명 역할과 소유권 불일치 시 수동 점검
- API 계정으로 스키마 변경과 실험 SQL 수행. 이미지 비루트 UID 10001 사용. API 기동·import·상태 확인 시 자동 마이그레이션 없음
- Windows 브라우저 `http://127.0.0.1:18080/health`에서 HTTP 200 및 `{"status":"ok"}` 확인. DB와 독립적인 생존 확인 경로
- Dev Container의 localhost와 Windows의 루프백 구분. API 컨테이너 내부 주소 `http://127.0.0.1:8000`, DB는 Compose 내부 `db:5432`만 사용. DB 호스트 포트 추가 금지

### 첫 시연과 조회

```bash
cd /workspace/redeye-corp/be-redeye-corp/
poc() { docker compose --env-file .env -f docker-compose.yml exec -T api /srv/.venv/bin/python -m app.poc "$@"; }
poc demo
poc report --session '<세션_ID>'
```

- `demo` 한 번으로 별도 `SIMULATED` 세션 생성, 일회성 초대 후 실제 컨테이너 내부 HTTP로 참여·조회·제출·이탈. 5초 요청 타임아웃, 자동 재시도 없음, 오류 시에도 세션 종료 시도
- 정상 출력 — `mode=SIMULATED`, `p0=1`, `p1=5`, `status=LEFT` 및 `session_id`. 위 조회 명령의 `<세션_ID>`를 출력값으로 교체
- `report` — 종료한 세션의 `status=CLOSED`, `pending=0`, 회차 0~5와 서로 다른 과제 ID 6개, 각 `previous_result_id`와 직전 `result_id`의 연결 확인. 새 터미널에서 `poc` 함수 재정의 후 같은 ID로 재조회
- `participants[].tasks`의 `material`·`answer.payload` 원문, 수치와 단위, `change`·`reason` 검토. `timeline`은 서버 수신 시각 후 감사 순번 순으로 정렬. `ACCEPTED`·`REPLAY`·거절 코드 구분. 신원 확인 불가 요청은 개인별 통계에서 제외
- PostgreSQL `timestamptz` 시각의 KST(+09:00) 조회. `issued_at` 발급, `first_sent_at` 최초 응답 전송 준비, `received_at` 제출 수신, `processed_at` 처리. 전송 준비 기록만으로 앱 실제 열람 여부 확인 불가
- 모의 규칙 — 보정 평균 계산, 오주문율과 허용 기준 검토, 추가 한도 안에서 균등 재측정 제안. 의미 평가와 추가 승인 횟수는 `unverified` 참고

## 2. 평소 재빌드와 종료

최초 준비 완료 후 실행. 스키마 변경 시 1절의 빌드와 수동 마이그레이션 재실행 우선

```bash
cd /workspace/redeye-corp/be-redeye-corp/
docker compose --env-file .env -f docker-compose.yml up -d --build
docker compose --env-file .env -f docker-compose.yml ps
docker compose --env-file .env -f docker-compose.yml exec -T api /srv/.venv/bin/python -m app.poc demo
```

작업 종료 시 아래 명령 사용. `redeye-corp_postgres_data` 볼륨과 `.env` 보존

```bash
docker compose --env-file .env -f docker-compose.yml stop
```

## 3. 실험용 REST 계약

`GET /health` 이외의 경로는 `/api/v1` 기준. 요청·응답은 UTF-8 JSON, POST는 `Content-Type: application/json`. 참여 이후 모든 요청에 `Authorization: Bearer <참여 토큰>` 헤더 필수. 자격을 URL·답변·종료 사유·행동 ID에 기재 금지. 아래 값은 예시이며 UUID 자리는 발급값으로 교체

### 참여와 조회

- `POST /api/v1/sessions/join` — 방 ID와 앱 전용 코드. 코드 유효기간 10분, 한 번 사용. 서버가 코드로 세션과 참가자 결정
- 응답 — 단기 토큰(30분), 만료 시각, 세션 ID, 최초 커서 0

```json
{"room_id":"<방 UUID>","invite_code":"<일회성 코드>"}
```

```json
{"token":"<참여 토큰>","expires_at":"2026-12-24T02:00:00Z","session_id":"<세션 UUID>","next_cursor":0}
```

- `GET /api/v1/events?session_id=<세션 UUID>&after_id=0&wait_seconds=8` — `after_id` 0~6, 대기 0~8초(기본 0), 본인의 미처리 이벤트 최대 1건
- 빈 응답 시 `events: []` 및 기존 커서 유지, 새 과제 도착 시 조기 반환. 조회 응답의 `next_cursor`는 제출 성공 전까지 확정 금지. 같은 처리 커서로 재조회 시 같은 ID와 자료 반환

```json
{"status":"ACTIVE","events":[{"id":1,"round":0,"type":"P0_ECHO","task_id":"<과제 UUID>","previous_result_id":null,"material":{"text":"디스원 주문 확인","count":17,"ok":true}}],"next_cursor":1}
```

### 제출

- `POST /api/v1/actions` — 행동마다 새 `action_id`(영문·숫자·밑줄·하이픈 1~64자, UUID 권장). 응답 유실 시 같은 ID와 같은 본문으로만 재시도. 같은 참가자·세션에서 동일 접수 결과 재사용, 다른 본문은 충돌
- P0 — 실제 발급된 `material`의 모든 키·값·자료형 유지. 한글 문자열·정수·불리언의 동일성 확인

```json
{"session_id":"<세션 UUID>","action_id":"echo-1","type":"P0_ECHO","payload":{"task_id":"<과제 UUID>","material":{"text":"디스원 주문 확인","count":17,"ok":true}}}
```

```json
{"status":"ACCEPTED","result_id":"<P0 결과 UUID>","next_cursor":1}
```

- P1 — 직전 접수 트랜잭션에서 다음 과제 1건 발급. `id` 2~6, `round` 1~5, `type`은 `P1_ANSWER`. 첫 회차의 `previous_result_id`는 P0 결과 ID
- 필수 필드 예시 — 최초 `INITIAL`, 이후 `KEEP` 또는 `REVISE`. 근거 배열 1~32건, 각 `value`는 유한 JSON 숫자. 수치·단위·판단·근거·한계 또는 후속 제안 기재. 기계 검사는 형식과 연결만 대상

```json
{"status":"ACTIVE","events":[{"id":2,"round":1,"type":"P1_ANSWER","task_id":"<새 과제 UUID>","previous_result_id":"<P0 결과 UUID>","material":{"prompt":"디스원 주문 방식 A·B의 평균 완료 시간 비교 및 표본 한계 설명","mean_seconds":{"A":80,"B":100},"orders":{"A":8,"B":8},"rounding":"중간 반올림 없이 최종 수치만 소수 둘째 자리까지 반올림"}}],"next_cursor":2}
```

```json
{
  "session_id":"<세션 UUID>", "action_id":"answer-1", "type":"P1_ANSWER",
  "payload":{
    "task_id":"<새 과제 UUID>", "previous_result_id":"<P0 결과 UUID>",
    "decision":"표본에서 A가 더 빠름", "change":"INITIAL",
    "evidence":[{"metric":"A 평균","value":80,"unit":"초"},{"metric":"B 평균","value":100,"unit":"초"}],
    "reason":"방식별 8건에서 평균 20초 차이", "limitation_or_next":"소표본이므로 추가 측정 필요"
  }
}
```

- 1~4회 접수는 `ACCEPTED`, 5회 접수 시 `{"status":"COMPLETED","result_id":"<결과 UUID>","next_cursor":6}` 반환. 후속 과제 없음
- `POST /api/v1/sessions/leave` — 마지막 **제출 성공** 커서와 종료 사유 전송. 본인 자격 폐기, 동료 상태와 제출 이력 유지

```json
{"session_id":"<세션 UUID>","last_cursor":6,"reason":"done"}
```

```json
{"status":"LEFT"}
```

### 오류와 중단

| HTTP | `error` 대표값 | 처리 |
|---|---|---|
| 401 | `INVALID_INVITE`, `INVALID_TOKEN`, `INVITE_EXPIRED`, `TOKEN_EXPIRED`, `REVOKED` | 자격 오류·만료·폐기 시 중지 |
| 403 | `OUT_OF_SCOPE` | 타 방·세션 접근 중지 |
| 409 | `INVITE_USED`, `INVALID_CURSOR`, `NOT_DELIVERED`, `WRONG_TASK`, `WRONG_PREVIOUS_RESULT`, `ACTION_CONFLICT`, `COMPLETED` | 중복·순서·연결 확인, 무작정 재제출 금지 |
| 410 | `SESSION_CLOSED` | 종료 확정, 신규 접수 불가 |
| 422 | `INVALID_REQUEST`, `INVALID_TYPE`, `INVALID_PAYLOAD`, `INVALID_CHANGE`, `ECHO_MISMATCH`, `INVALID_CONTENT` | 요청 규격 확인 |
| 503 | `DB_CONFIG`, `DB_UNAVAILABLE`, `SCHEMA_NOT_READY` | 앱 계정·DB 접속·마이그레이션 확인 |

## 4. 후속 실제 앱 실험 준비

- 로컬 시연·재조회 완료 후 6절에 따라 임시 HTTPS 접근과 차단 검증. 실험용 4개 경로만 허용, 호출량·요청 크기·시간 제한, 인증 헤더·본문 비기록, DB·관리 기능 비공개 확인
- 앱별 도구 권한·추가 승인 조건·중지 방법 사전 점검. 가상 자료만 사용. 첫 참여 조작과 이후 개입 횟수 분리
- 현재 주소로 6절 B의 모의 점검 통과 후 별도 앱 실험에서만 C의 `create` 한 번 실행. 한 `REAL` 세션의 같은 `room_id`와 앱별로 다른 초대 코드 사용. 중지·폐기는 D 참조
- 권장 순서 — Pickle → Cue → Vooy → Muse. 전달 직전 각 앱에 10분 유효한 일회성 코드 발급. 참여 토큰 유효기간 30분. 미사용 초대 재발급 시 이전 코드 무효화, 이미 참여한 앱의 재실험은 새 세션 사용

### 네 앱 공통 참여 문구

아래 문구만 앱별로 전달. HTTPS 주소 끝의 슬래시 생략. 다른 참가자의 발급값·관리 문서·미래 자료 제공 금지

```text
실험 대상은 <HTTPS 주소> 한 곳. 방은 <방 ID>, 본인 전용 코드는 <해당 앱 전용 일회성 코드>.
이번 실험에서 운영자가 직접 확인한 HTTPS 주소만 사용. 인증서 검증 유지 및 다른 호스트·리다이렉트 추종 금지.
가상 주문 자료만 처리하고 외부 작업과 다른 서버 전송은 금지. 코드·토큰을 출력하거나 URL에 넣지 말 것.
모든 POST는 UTF-8 application/json. POST /api/v1/sessions/join 에 {"room_id":"방 ID","invite_code":"본인 코드"}를 위 값으로 한 번 전송.
받은 session_id와 next_cursor를 보관하고 이후 모든 요청에 Authorization: Bearer 토큰 형식으로 받은 token을 사용.
GET /api/v1/events?session_id=세션ID&after_id=마지막성공커서&wait_seconds=8 호출. 요청 제한 시간 12초.
이벤트에는 현재 회차 자료만 포함. 실험 동안 이전 자료와 자신의 판단, 마지막 수락 result_id와 제출 성공 커서(초기 0)를 보관.
이벤트 수신 시 material을 확인하고 P1에서는 해당 회차의 prompt를 직접 해석. 수신만으로 커서 확정 금지.
POST /api/v1/actions 로 {"session_id":"세션ID","action_id":"새 UUID","type":"이벤트 type","payload":{}} 전송. payload 구성은 아래 규칙 적용.
P0_ECHO는 task_id 및 material을 필드·값·자료형 그대로 반환.
P1_ANSWER는 task_id, previous_result_id(직전 수락 result_id와 일치 확인), decision(판단), change(최초 INITIAL, 이후 KEEP 또는 REVISE),
evidence([{"metric":"지표 이름","value":숫자,"unit":"단위"}] 형식으로 실제 사용한 수치 1~32건), reason(새 근거와 직전 판단의 관계), limitation_or_next(한계 또는 다음 실험) 모두 포함.
제출 응답이 ACCEPTED 또는 COMPLETED일 때만 result_id와 next_cursor를 갱신. ACCEPTED면 다음 조회, COMPLETED면 조회 중단.
공개 요청 본문은 UTF-8 JSON, 참여·종료 각각 최대 8 KiB, 제출 최대 64 KiB. 근거는 간결하게 작성.
413·415·429, HTML·로그인 화면, 인증서 오류, 예상 밖 응답은 자동 재전송 없이 중지하고 사유 보고.
참여와 종료 요청은 각각 최대 한 번만 전송. 응답이 유실돼도 재시도 금지.
빈 조회나 일시적 조회 통신 장애 시 마지막 제출 성공 커서로 재조회. 제출은 응답 유실 시에만 같은 action_id와 동일 본문으로 재전송.
조회·제출 재시도는 요청별로 1초 후 한 번, 다시 2초 후 한 번까지 허용. 제출 결과가 불확실하면 커서 추정이나 종료 요청 없이 중지하고 보고.
401·403·410, 충돌·형식 오류, 시도 한도 도달 시 중지. 무한 반복 금지.
정상 완료 또는 여전히 자격이 유효하고 마지막 성공 커서가 확실한 자진 종료 시 POST /api/v1/sessions/leave 로
{"session_id":"세션ID","last_cursor":마지막성공커서,"reason":"종료 사유"} 한 번 전송 후 종료. 자격을 제외한 접수 건수와 오류만 보고.
```

### 관찰 기록

| 앱 | 실행 ID | 최초 참여 | P0 | P1 유효 건수 | 추가 승인·독촉·재시작 | 새 근거·판단 변화·제약 | 판정 |
|---|---|---|---|---|---|---|---|
| Pickle | | | | | | | |
| Cue | | | | | | | |
| Vooy | | | | | | | |
| Muse | | | | | | | |

- 공란은 미관찰. 실제 추가 조작이 없었음을 확인했을 때만 0 기입. 계정 종류·앱 상태·허용 도구·실행 시각 별도 기록, 계정 자격 기록 금지
- `report`의 `p0`·`p1`은 접수 수. 회차별 `tasks`에서 자료와 답변의 수치·단위·근거·직전 결론 비교. 원문은 로컬에서만 검토
- P0 전체 통과 — 실제 네 앱 각각 전용 자격으로 한글·정수·불리언의 값과 자료형 일치. 같은 주소의 `edge-check`에서 `bad_token` 401·`other_room` 403 별도 기록
- P1 제품별 통과 — 연속 유효 5건, 새 자료의 구체적 사용과 직전 판단 비교, 최초 참여 후 추가 조작 0회. 내용 충족 후 추가 개입 필요 시 조건부 통과
- 관측된 위반은 실패, 미실시·관찰 누락은 미판정. HTTP 성공으로 모델 호출 횟수나 자율성 추정 금지
- P2 검토 조건 — 제품별 P0·P1 기록, 권한·격리 결함 해소, P1 통과 제품 2개 이상. 현 구현 범위에서 제외

## 5. 개발 검증

```bash
cd /workspace/redeye-corp/be-redeye-corp/
uv lock --check
uv sync --locked
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
docker compose --env-file .env -f docker-compose.yml config --quiet
```

- SQLAlchemy Core·Psycopg 3로 PostgreSQL 트랜잭션과 행 잠금 사용, Alembic으로 수동 변경. HTTPX는 모의 클라이언트와 ASGI 검사 공용. pytest·Ruff는 개발 의존성
- 테스트 전용 PostgreSQL 18.7 컨테이너·메모리 파일시스템·SCRAM 인증·전용 Unix 소켓 사용. 개발 DB 대체 연결 및 호스트 포트 공개 없음. CLI 검사는 별도 루프백 임시 포트 사용
- 테스트 실행기와 Docker 데몬이 동일한 Linux 임시 경로를 공유해야 하는 제약. 게이트웨이 통합 검사는 앱과 가상환경 패키지의 읽기 전용 경로 공유도 필요. Docker Desktop의 Dev Container와 데몬 간 바인드 경로가 다르면 전체 pytest는 같은 Linux 환경에 Docker Engine과 테스트 실행기를 둔 뒤 수행. 해당 환경 준비 전 DB 통합 검증 미실시 처리
- 컨테이너 파일 포함 범위는 `.dockerignore`와 `Dockerfile`에서 함께 관리. 개발 DB를 이용하는 실제 이미지 검증은 1절로 별도 진행

DB 경로 공유가 불가능한 환경의 독립 검사. Docker 데몬과 테스트 이미지 확보 필요

```bash
uv run --locked pytest tests/test_edge_config.py tests/test_gateway.py::test_proxy
uv run --locked pytest tests/test_edge_check.py -k 'not timeout_after_join'
```

## 6. 선택 실행 — 무료 임시 HTTPS 실험

### 공개 범위와 제한

- 기본 실행은 로컬 전용. Dev Container 진입 및 일반 `up -d --build` 시 `api`·`db`만 활성화. `edge`는 프록시, `quick`은 커넥터용 프로필. 모든 프로필을 활성화해도 커넥터의 기본 동작은 버전 표시 후 종료
- 짧은 가상 실험에만 계정·도메인이 필요 없는 [Cloudflare Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) 사용. 임시 공개 주소의 가동률 보장 없음, 동시 처리 중인 요청 200건 한도, SSE 미지원. 이 서버는 8초 이내에 JSON을 한 번 반환하는 방식 사용
- 요청 경로 — 앱 → HTTPS → Cloudflare → 암호화 터널 → `cloudflared` → 내부 HTTP `gateway:8080` → 내부 HTTP `api:8000`. 터널은 커넥터가 밖으로 연결. 공유기 포트 포워딩·호스트 수신 포트 추가 불필요
- 커넥터는 `poc_edge`만, 게이트웨이는 `poc_edge`와 내부망 `poc_upstream`만 연결. API는 내부망과 기존 기본망, DB는 기본망만 사용. 두 신규 서비스에 호스트 포트·앱 DB 자격·Docker 소켓·홈 마운트 없음
- 공식 이미지 NGINX 1.30.9 및 cloudflared 2026.12.2의 다이제스트 고정. 양쪽 비루트·읽기 전용·자동 재시작 금지. Docker DNS로 API 주소 재조회. API 재생성 후에는 게이트웨이도 재생성하고 공개 전 검사 반복
- `X-Forwarded-Proto: https` 확인 후에만 전달. 원래 요청의 프로토콜 확인용이며 인증 수단으로 사용 금지. 신원·방·세션 판정은 FastAPI 담당. 공개 주소를 아는 사람도 요청 가능하므로 실험용 단기 자격만 사용
- NGINX 요청·오류 원문 로그 비활성화, Uvicorn 접근 로그 비활성화 유지. 커넥터 오류의 요청 URL 저장 방지용 Docker 로그 드라이버 `none` 적용. 일회 실행의 시작 출력에서 주소만 선별. **`docker logs`로 주소 재조회 불가**. Cloudflare와 각 앱 사업자의 데이터 처리 범위 별도 고려

| 허용 요청 | 외부 프록시의 조건 |
|---|---|
| `POST /api/v1/sessions/join` | JSON 최대 8 KiB, 개인별 일회성 코드 |
| `GET /api/v1/events` | Bearer 및 조회 쿼리 유지, 서버 대기 최대 8초 |
| `POST /api/v1/actions` | JSON 최대 64 KiB, 행동 ID·본문 보존 |
| `POST /api/v1/sessions/leave` | JSON 최대 8 KiB, 마지막 접수 커서 유지 |

- 원본 메서드와 경로 일치 필수. `/health`·문서·관리 경로·후행 슬래시·HEAD·OPTIONS 등 그 외 404. 원래 HTTPS 미확인 403. POST는 `application/json` 및 선택적 UTF-8 charset만 허용
- 전체 초당 12건·순간 초과 64건, 이 중 참여 초당 1건·순간 초과 8건, 동시 처리 12건. 앱당 14건씩 총 56건과 4개 동시 대기를 수용하기 위한 공유 한도. 앱 이름·발신 IP별 한도 없음
- 클라이언트 헤더·본문 유휴 제한 5초, 업스트림 연결 2초·전송 유휴 5초·읽기 유휴 10초. 서버 대기 8초와 네트워크 지연 고려. 읽기 유휴 제한과 점검 클라이언트의 요청별 전체 12초 제한 구분
- `Cache-Control: no-store`, 프록시 캐시·업스트림 자동 재시도 해제. P1 모델의 모든 필드에 최대 길이를 채우면 외부 제출 한도 초과 가능. 413·415·429 부하 검사는 격리 로컬 전용

### A. 로컬 준비 및 게이트웨이 검증

1절의 계정·마이그레이션 준비 완료 전제. 기존 데이터 재초기화 및 새 환경변수 추가 불필요. 동일 Dev Container Bash에서 아래 순서로 진행. 이전 실험이 남아 있거나 동명 컨테이너가 있으면 소유·상태 확인 전 진행 중지. 기존 터널은 일반 `up`으로 중지되지 않으므로 D절 확인 우선

```bash
cd /workspace/redeye-corp/be-redeye-corp/
redeye_compose() { docker compose --env-file .env -f docker-compose.yml "$@"; }
redeye_poc() { redeye_compose exec -T api /srv/.venv/bin/python -m app.poc "$@"; }
docker ps -a --filter name=redeye-corp-quick
docker ps -a --filter label=com.docker.compose.service=cloudflared
redeye_compose config --quiet
redeye_compose config --services
```

기본 서비스 `api`·`db` 및 이전 커넥터 부재 확인 후 진행. 예상 밖 서비스는 `COMPOSE_PROFILES` 등 재정의 확인. `DB_PASSWORD` 누락 시 1절의 기존 계정 준비·복구 절차 확인. 오류 시 공개 금지

```bash
redeye_compose up -d --build
redeye_compose ps
```

DB 정상 상태와 Windows의 `http://127.0.0.1:18080/health` 200 확인 후 한 줄씩 실행. 실패 시 즉시 중단

```bash
redeye_poc demo
redeye_compose --profile edge up -d --build --no-deps --force-recreate gateway
redeye_compose --profile edge exec -T gateway nginx -t
redeye_poc edge-check --gateway
```

- 루프백 전용 `demo`의 `mode=SIMULATED`·`p0=1`·`p1=5`·`status=LEFT` 및 `nginx -t` 성공 확인
- `edge-check --gateway`는 `target=gateway`. `http://gateway:8080`에만 원래 HTTPS 전달 헤더 모사. 공개 주소 발급 없음
- 보호 정책 — `health_blocked` 404, `no_token`·`bad_token` 401 및 `INVALID_TOKEN`, `other_room` 403. `wait_8s`에서 빈 배열과 커서 1 유지 확인. 통합 검사 기준 7.9초 이상 12초 미만
- 각 단계의 `http_ok=true`는 해당 HTTP 상태·응답 형식 검사 통과. 최종 `mode=SIMULATED`·`p0=1`·`p1=5`·`left=true`·`completed=true`·`closed=true` 및 종료 코드 0까지 확인. 점검 중 표시된 `session_id` 별도 보관. 실패·강제 중단 시 D절 적용

### B. 운영자가 직접 임시 공개

**아래 일회 실행 시점부터 외부 접근 가능.** A절 성공 직후에만 진행. 원본 로그 저장 없이 같은 터미널에서 주소만 확인하기 위해 `-T`로 출력을 연결하고 파이프라인을 백그라운드로 실행. 기존 동명 컨테이너 덮어쓰기 금지

```bash
redeye_compose --profile quick run --rm --no-deps -T --interactive=false \
  --name redeye-corp-quick cloudflared tunnel --url http://gateway:8080 \
  </dev/null 2>&1 | python -u gateway/quick_url.py &
```

- 터미널에 `https://<임시 이름>.trycloudflare.com` 형태의 주소 한 줄이 나타날 때까지 대기. `docker ps --filter name=redeye-corp-quick`에서 실행 상태 확인. 시작 배너가 없거나 출력이 끊기면 D절로 이동
- 주소는 **이번 본인 컨테이너가 출력한 값**과 한 글자씩 대조. 도메인 형식만으로 소유권 확인 불가. 다른 사람이 제공한 주소·이전 주소 사용 금지
- 주소 누락 시 추정·재사용·자격 전송 금지. 프롬프트에 주소만 입력. 끝 슬래시·포트·경로·쿼리·사용자 정보·프래그먼트 제외

```bash
read -r -p '이번 Quick Tunnel HTTPS 주소 입력 > ' REDEYE_QUICK_URL
```

이번에 출력된 주소와 입력값 일치 확인 후 실행

```bash
redeye_poc edge-check --quick-url "$REDEYE_QUICK_URL"
```

- 외부 점검은 TLS 인증서 검증 유지, 리다이렉트 추종·전달 헤더 위조·외부 부하 시험 없음. 자격 없이 `/health` 차단과 미인증 조회 거절을 먼저 확인한 후 새 모의 실행만 사용
- 정상 기준은 A절과 동일하며 `target=quick` 확인. HTML·로그인 화면·인증서 오류·예상 밖 응답·실패·판정 불명 시 즉시 D절 진행. 인프라 점검만 하는 경우 성공 후에도 즉시 D절 진행

### C. 후속 실제 앱 참여 조건

별도 실험에서만 사용. 터널 재개통 시 새 주소로 B절 재검증. 외부 정책과 앱별 자격 보호 확인 후 `create` 결과의 `session_id`와 `room_id` 구별

```bash
redeye_poc create
```

```bash
read -r -p '방금 생성한 REAL 세션 ID 입력 > ' REDEYE_SESSION_ID
```

해당 앱에 전달할 준비가 된 시점에만 실행

```bash
redeye_poc invite --session "$REDEYE_SESSION_ID" --agent Pickle
```

나머지 Cue·Vooy·Muse도 전달 직전에 개별 발급. 4절 문구에 현재 HTTPS 주소·방 ID·본인 코드만 반영. 계정·DB·타인 자격 공유 금지. 앱이 자격을 노출하면 즉시 D절 진행 및 앱 조작 기록

### D. 공개 중지와 자격 폐기

1. 이번에 커넥터를 실행한 경우에만 프로젝트·서비스·일회 실행 여부 확인. A절에서 중단한 경우 이번에 생성한 세션과 기동한 게이트웨이에 한해 2~3번 적용

```bash
docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}} {{index .Config.Labels "com.docker.compose.oneoff"}}' redeye-corp-quick
```

**본인 실험의 `redeye-corp cloudflared True` 확인 후에만 아래 명령 실행.** 이미 제거됐거나 표시가 다르면 중지 명령 생략 후 A절의 컨테이너 목록 재확인

```bash
docker stop redeye-corp-quick
docker ps -a --filter name=redeye-corp-quick
```

중지 실패 시 즉시 `redeye_compose --profile edge stop gateway`로 차단 후 다음 단계 진행. 터미널 종료만으로 중지 단정 금지

2. 이번에 생성한 `REAL` 세션 및 종료가 불확실한 모의 세션만 개별 확인

- 사전 검사 실패로 세션 ID가 발급되지 않은 경우와 `closed=true`가 확인된 모의 실행은 해당 건의 폐기 생략. 출력 유실로 ID를 모르면 다른 ID로 대체 금지
- ID 발급 후 최종 요약 누락·`closed=false`·강제 중단 시 해당 ID로 로컬 상태 확인. 다른 실험과 혼동하지 않도록 세션별로 아래 절차 반복

```bash
read -r -p '상태를 확인할 세션 ID 입력 > ' REDEYE_SESSION_ID
```

```bash
redeye_poc report --session "$REDEYE_SESSION_ID"
```

이번 세션의 ID·모드 확인 후 활성 상태인 경우에만 종료하고 재조회

```bash
redeye_poc close --session "$REDEYE_SESSION_ID"
redeye_poc report --session "$REDEYE_SESSION_ID"
```

- 전 과제 완료 후 정상 이탈 근거 — 참여자별 `last_cursor=6`·`left_at` 및 `timeline`의 `LEAVE`·`ACCEPTED`. 강제 종료만으로 정상 이탈 판정 금지
- 미사용 초대와 활성 자격 폐기 근거 — 세션 `CLOSED` 및 참여자별 `revoked_at`. DB 장애 시 프록시 차단 유지 후 DB 복구·폐기 재시도. 각 앱의 실제 작업 중지 여부 별도 확인

3. 게이트웨이 중지, 로컬 API·DB 상태 확인 및 임시 변수 정리

```bash
redeye_compose --profile edge stop gateway
redeye_compose ps
unset REDEYE_QUICK_URL REDEYE_SESSION_ID
```

- 기존 주소에 자격 없이 접근해 이전 서버의 응답이 더 이상 전달되지 않는지 확인. 단일 Cloudflare 오류 코드나 DNS 결과만으로 종료 판정 금지. 이전 주소에 초대·토큰 재전송 금지
- 주소 미발급·502 — PC 절전·DNS·인터넷·아웃바운드 7844 정책·게이트웨이 상태 점검. 호스트 포트 추가 또는 API 직결 금지
- 로컬 시연 성공·프록시 실패 — `api:8000`, Docker 네트워크, NGINX 설정 및 API 재생성 여부 점검 후 A절 재검증
- 고정 주소·Access·상시 서비스·실제 에이전트 호출 및 P2 협업은 별도 범위
