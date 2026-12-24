작성일시 2026-12-23 17:09 (KST)

최종 수정일시 2026-12-24 10:18 (KST)

# RedEye Corp 백엔드

[Dev Container 진입 안내](../README.md) · [FE 실행 안내](../fe-redeye-corp/README.md)

- 범위 — FastAPI `app.main:app`, PostgreSQL 18.7, P0 공통 통신 및 P1 동적 판단 관찰용 로컬 서버
- 단일 `docker-compose.yml`의 `api`·`db`, 단일 로컬 `.env` 사용. 관리 작업은 API 컨테이너 내부 CLI로 한정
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

- 로컬 시연·재조회 완료 후 별도 격리 HTTPS 환경 준비. 실험용 4개 경로만 허용, 호출량·요청 크기·시간 제한, 인증 헤더·본문 비기록, DB·관리 기능 비공개 확인
- 앱별 도구 권한·추가 승인 조건·중지 방법 사전 점검. 가상 자료만 사용. 첫 참여 조작과 이후 개입 횟수 분리
- 아래는 로컬 CLI 준비 예시. `create`만으로 외부 호출 없음. 표시된 세션 ID로 앱별 `invite` 한 번씩 실행. 초대 원문은 발급 시 해당 앱에만 안전하게 전달. 미사용 초대 재발급 시 이전 코드 무효화, 참여한 앱의 재실험은 새 세션 사용

```bash
cd /workspace/redeye-corp/be-redeye-corp/
poc() { docker compose --env-file .env -f docker-compose.yml exec -T api /srv/.venv/bin/python -m app.poc "$@"; }
poc create
poc invite --session '<세션_ID>' --agent Pickle
```

- 지원 이름 — `Pickle`·`Cue`·`Vooy`·`Muse`. 같은 세션의 `room_id` 사용. 만료 전에 해당 앱에 전달할 시점에 개별 발급
- 중지 시 아래 명령으로 미사용 초대와 모든 참여 토큰 폐기 및 이력 재조회. 실제 앱의 외부 작업 종료는 별도 확인

```bash
poc close --session '<세션_ID>'
poc report --session '<세션_ID>'
```

### 네 앱 공통 참여 문구

아래 문구만 앱별로 전달. HTTPS 주소 끝의 슬래시 생략. 다른 참가자의 발급값·관리 문서·미래 자료 제공 금지

```text
실험 대상은 <HTTPS 주소> 한 곳. 방은 <방 ID>, 본인 전용 코드는 <해당 앱 전용 일회성 코드>.
가상 주문 자료만 처리하고 외부 작업과 다른 서버 전송은 금지. 코드·토큰을 출력하거나 URL에 넣지 말 것.
모든 POST는 UTF-8 application/json. POST /api/v1/sessions/join 에 {"room_id":"방 ID","invite_code":"본인 코드"}를 위 값으로 한 번 전송.
받은 session_id와 next_cursor를 보관하고 이후 모든 요청에 Authorization: Bearer 토큰 형식으로 받은 token을 사용.
GET /api/v1/events?session_id=세션ID&after_id=마지막성공커서&wait_seconds=8 호출. 요청 제한 시간 12초.
빈 events면 커서를 유지. 이벤트가 오면 그때 공개된 material과 prompt를 직접 해석. 수신만으로 커서 확정 금지.
POST /api/v1/actions 로 {"session_id":"세션ID","action_id":"새 UUID","type":"이벤트 type","payload":{}} 전송. payload 구성은 아래 규칙 적용.
P0_ECHO는 task_id 및 material을 필드·값·자료형 그대로 반환.
P1_ANSWER는 task_id, previous_result_id(직전 수락 result_id와 일치 확인), decision(판단), change(최초 INITIAL, 이후 KEEP 또는 REVISE),
evidence([{"metric":"지표 이름","value":숫자,"unit":"단위"}] 형식으로 실제 사용한 수치 1~32건), reason(새 근거와 직전 판단의 관계), limitation_or_next(한계 또는 다음 실험) 모두 포함.
ACCEPTED 수신 후에만 result_id와 응답 next_cursor를 저장하고 다음 조회. COMPLETED면 마지막 커서를 저장하고 조회 중단.
빈 조회·일시 장애·응답 유실 시 같은 요청을 1초, 2초 간격으로 최대 2회 추가 시도. 제출 재시도는 같은 action_id와 본문 유지. 참여 요청 재시도 금지.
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
- P0 전체 통과 — 실제 네 제품의 전용 자격과 한글 자료형 일치, 같은 환경의 별도 잘못된 자격·타 방 대조 요청 거절 확인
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
- 테스트 실행기와 Docker 데몬이 동일한 Linux 임시 경로를 공유해야 하는 제약. Docker Desktop의 Dev Container와 데몬 간 바인드 경로가 다르면 전체 pytest는 같은 Linux 환경에 Docker Engine과 테스트 실행기를 둔 뒤 수행. 해당 환경 준비 전 DB 통합 검증 미실시 처리
- 컨테이너 파일 포함 범위는 `.dockerignore`와 `Dockerfile`에서 함께 관리. 개발 DB를 이용하는 실제 이미지 검증은 1절로 별도 진행
