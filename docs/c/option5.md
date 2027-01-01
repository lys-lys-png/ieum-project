# C · 대안 ⑤ 연동 메모

| 대상 | C 제공 | 함께 확인할 사항 |
|---|---|---|
| A | 승인 관리자만 운영 조회. 일반채팅 중 선택 구절 조회. 요청별 X-Request-ID와 전환·종료 시각 기록 | 승인 대상, D 경로의 서울·도쿄 ALB 반영, AWS 기록 대조 |
| B | Gateway → 내부 PostgreSQL 5432, 내부 RAG. Secret 파일 경로 CHAT_DSN_FILE | app/gateway ↔ data/pgvector 양쪽 NetworkPolicy, TLS·계정, UI·Gateway 동시 갱신 |
| D | 일반 구절 POST 경로는 설정값. 내부 POST /chat에 reference_evidence, include_ops=false | 아래 요청·응답안, 실제 입력 한도, 사용한 근거 ID |
| E | 사용자·대화별 임시 근거 15분. 종료 시 폐기 | [스키마 제안](option5-contract.sql)과 변경·삭제 반영 방식. 문서 API 전환 일정 별도 |

## 배포 순서

1. UI와 Gateway에 같은 커밋 태그를 사용한다. [기존 설정](../contract.md)을 유지한다. 두 기능 스위치는 기본값 false다. 기존 D 서비스 JWT와 E의 HS256/RS256 선택은 유지한다. 운영 조회는 모든 모드에서 관리자 + 별도 승인으로 제한한다. `INFRA_READ_SUBS_FILE`에 승인된 Cognito sub의 UTF-8 SHA-256을 소문자 64자리로 한 줄에 하나씩 마운트한다. 파일 누락·오류 시 거부한다. 토큰·sub·목록은 저장소에 올리지 않는다.
2. B·E가 내부 DB에 계약을 반영한 뒤 전용 계정의 PostgreSQL 접속 문자열 파일을 `CHAT_DSN_FILE`로 주입하고 `CHAT_ENABLED=true`를 설정한다. 운영은 인증서 검증 연결을 사용한다. Gateway는 DDL을 실행하지 않는다. `/ready`에서 스키마·CRUD 권한을 확인한다. 이 단계는 현재 D로도 가능하다. UI가 `/me`에서 활성 여부를 확인한다. 활성화 중에는 세션 없는 구형 /chat 요청을 거부한다. 혼합 버전으로 운영하지 않는다.
3. D의 내부 응답 규격과 A의 외부 라우팅 검증 후 `CHAT_REFERENCES_ENABLED=true`와 `CHAT_RESOLVE_PATH`를 설정한다. 경로 미설정 시 문서 선택이 숨겨진다. D `a451292`의 경로는 `/rag/evidence/resolve`다. A의 ALB가 이 경로를 RAG로 전달해야 한다. 기존 AWS_RAG_URL 뒤에 붙인다. 현재 B CPU 설정의 빈 AWS_RAG_URL로는 근거 기능을 켜지 않는다.
4. 합성 자료로 일반 조회 → 선택 → 동의 → 내부 답변 → 만료·종료를 확인한다. 장애 시 새 요청을 중지하고 활성 세션을 종료한 뒤 양쪽 이미지를 함께 복구한다. 사용 중인 보안 대화를 일반 모드로 전환하지 않는다.

## D 연동 규격과 오류 처리

- 선택 시 외부 D에 서비스 JWT와 `doc_id, version, page, chunk_id`를 보낸다. D는 부서·인가·활성 버전을 재검증하고 동일한 4개 값과 `status=READY, classification=GENERAL, excerpt`를 반환한다. 미승인·변경·민감 구절은 거부한다.
- 내부 요청의 `reference_evidence[]`는 공통 `evidence_id, kind`에 문서면 `kind=document`와 위 4개 값·excerpt, 운영이면 `kind=ops`와 `tool, region, observed_at, status, data`를 담는다. 최대 8개, JSON 기준 기본 8192바이트(`CHAT_REFERENCE_BYTES`). D `a451292`의 `MAX_REFERENCE_EVIDENCE_BYTES`도 같은 값으로 설정한다. 양쪽 모두 `len(json.dumps(refs, ensure_ascii=False).encode("utf-8"))`를 사용한다. JSON 구조와 공백까지 포함한다. H200 실측 시 시스템 지시, 질문, 검색 결과, 답변 토큰까지 고려해 조정한다.
- 9번째 선택은 외부 구절 조회 전에 거부한다. 직접 요청에서 ID 9개를 보내면 입력 검증 오류 422다. 선택 중 바이트 초과 또는 D의 근거 용량 초과는 413 `EVIDENCE_TOO_LARGE`로 처리한다. 기존 선택과 대화 버전은 유지한다. 사용자가 근거를 해제한 뒤 다시 질문한다. PDF 업로드 한도와는 별개다.
- 사용한 사전 근거 ID 배열 `reference_sources`와 요청과 동일한 `request_id`가 필요하다. 신규 AWS 조회와 구분해 `ops_evidence=[]`를 유지한다. 구버전 D의 필드 누락, 선택한 ID 일부 누락, 미전달 ID·중복 ID 인용은 502로 처리한다. 근거가 없으면 기존 D 요청 형식을 유지한다.

## 재요청과 인증 만료

- 채팅 전송이 지연되거나 일시적으로 실패하면 이전 질문을 확인하고 직접 다시 요청한다. 대화 ID, 버전, 모드, 선택 근거가 바뀐 경우에는 재전송하지 않는다. 이미 처리된 응답을 복구하는 기능은 없다. 세션 기능이 꺼져 있으면 서버 처리 여부를 확인할 수 없으므로 중복 추론이 가능하다.
- 등록 응답을 받지 못하면 같은 화면에서 같은 파일과 등급, 확인 동작 및 등록 키를 사용해 직접 재시도한다. 파일이나 등급을 바꾸면 새 요청이다. 작업 ID를 받은 뒤에는 처리 상태만 새로고침한다. 자동 조회는 3초 간격으로 최대 20회 진행하며 조회 오류 시 중지한다.
- 사용자 인증 오류 401은 화면의 세션 자료와 재요청을 지우고 다시 로그인하도록 안내한다. D·E 서비스 인증 실패는 Gateway 502로 전달하며 사용자를 로그아웃시키지 않는다.
- E `9fc15eb`부터 내부 전용 `document_backend/migrate_internal.py`로 스키마를 적용할 수 있다. 기존 수동 적용본이 있다면 스키마와 기록을 먼저 대조한다. 전용 계정에 DB CONNECT, 스키마 USAGE 및 두 테이블 SELECT·INSERT·UPDATE·DELETE를 따로 부여한다.

## 검증과 한계

- 전환 완료는 Gateway가 동의 후 SECURE 상태를 커밋한 시점이다. close는 행과 근거를 함께 삭제한다. 근거 만료는 후보 등록 후 15분이며 선택으로 연장되지 않는다. 사용 시 즉시 만료를 검사하며 유휴 대화 30분과 만료 자료는 30초 주기로 정리한다. 연결 장애나 토큰 만료로 종료 요청에 실패하면 만료 정책을 적용한다. 내부 상태를 잃으면 요청을 차단한다.
- `gateway_chat` 로그에서 confirm 이후 close까지 요청별 시각, state, route, external_attempts, external_retries를 확인한다. Gateway는 자동 재시도하지 않는다. 일반 요청을 대조군으로 두고 B·D·A의 기록과 함께 확인한다. 인증·모니터링 제외. 요청 ID는 ALB 고유 ID와 다르며 내부 대화 ID는 외부로 보내지 않는다. 증빙이 빠지면 판정을 보류한다.
- C를 통한 삭제 요청은 사전 근거를 무효화한다. 원격 변경·권한 회수는 내부에 통보되기 전까지 즉시 감지할 수 없다. 전환 후 AWS 재조회는 금지한다. E와 이벤트 반영·DR 버전 불일치 차단을 합의한다.
- 전용 시험 DB에 SQL을 적용하고 `IEUM_TEST_DSN_FILE`을 해당 접속 문자열 파일로 지정해 `python -m pytest -q`를 실행한다. 미설정 시 DB 연동 검사는 건너뛴다. 운영 DB에서 테스트를 실행하지 않는다.

### 12/25 C 검증 기록

- Python 3.12.14 + PostgreSQL 16.16 전용 권한 계정에서 257건 통과, 하위 검사 11건 통과. Starlette TestClient 사용 중 지원 종료 예정 경고 1건. 신규 D 응답과 사용자 인증은 합성 입력으로 검증했다.
- Linux amd64 이미지 두 개 빌드 및 개별 기동 확인. Gateway /health·/ready, UI /_stcore/health 정상. PDF 검사는 별도 Linux 프로세스에서 수행한다. 문서 상태는 3초 간격 최대 20회 자동 조회한다.
- D 76b8c5f의 JWT 검증과 기존 요청·응답 모델, E 8ad8200의 HS256 문서 API와 PostgreSQL 등록·중복·작업·문서 조회 확인. 해당 E에서 DELETE는 405다. 실제 Cognito·AWS·Kubernetes·H200·색인과 신규 D 계약은 팀 통합 검증이 남아 있다.

### 12/27 연동 기준

- E `e9d6497`은 문서 삭제를 지원한다. 현재 E 인증은 HS256, D 인증은 RS256이다. E가 등록 직후 또는 재시도 중에 반환하는 `QUEUED`는 대기 상태로 표시한다.
- 내부 경로를 먼저 [단계별로 배포](../../README.md)한다. D `b696905`의 `reference_sources`는 전달받은 사전 근거 ID를 나열한다. 실증 시에는 답변에 선택 구절의 내용이 실제 반영됐는지 별도 확인한다.
