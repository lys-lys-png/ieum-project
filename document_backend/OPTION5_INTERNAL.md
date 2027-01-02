# 대안 ⑤ 내부 채팅 저장소

## 적용 범위

`internal_migrations/001_option5_chat.sql`은 C의
`docs/c/option5-contract.sql`을 기준으로 한다. 내부 PostgreSQL 전용이며
문서 DB의 `migrate.py`와 AWS DB에는 적용하지 않는다.
Gateway는 DDL을 실행하지 않는다.

세션 상태는 GENERAL, PENDING, SECURE, CLOSED로 제한한다.
근거는 document 또는 ops 유형이며 기본 만료 시각은 생성 시점에서 15분 후다.
DB 제약은 상태 전이 순서, 소유권, 만료 시 접근 차단을 보장하지 않는다.
C의 Gateway에서 사용자와 세션 소유권을 함께 검사하고 만료된 근거를 거부해야 한다.
종료·로그아웃 시 근거 삭제 및 주기적 만료 정리는 C와 실행 주체를 합의한다.
근거 만료만으로 SECURE 상태를 해제하지 않는다.

## 적용 순서

1. B와 대상이 내부 PostgreSQL인지 확인하고 백업 및 적용 권한을 확인한다.
2. 마이그레이션 전용 계정의 접속 정보를 `INTERNAL_DATABASE_URL` 환경 변수로 안전하게 주입한다. 접속 정보를 저장소나 로그에 남기지 않는다.
3. `document_backend`에서 `python migrate_internal.py`를 실행한다.
4. `public.ieum_internal_migrations`의 적용 기록과 두 테이블 및 인덱스를 확인한다. 같은 명령의 재실행은 적용된 파일을 건너뛴다. 기존 스키마가 있고 적용 기록이 없다면 먼저 스키마를 비교한다. 자동으로 덮어쓰지 않는다.
5. B가 확정한 Gateway 전용 계정에 스키마 USAGE와 필요한 테이블 권한만 부여한다. C와 세션 갱신 및 근거 삭제에 필요한 권한을 확인한 뒤 Kubernetes에 연결한다. 계정 생성과 권한 부여는 이 마이그레이션에 포함하지 않는다.
6. Gateway 전용 계정의 접속 정보를 사용해 `python -m scripts.check_internal`을 실행한다. 읽기 전용으로 필수 열의 타입·NULL 제한과 CONNECT·USAGE·CRUD 권한을 확인한다. 제약조건 전체나 실제 Gateway 동작을 검사하지는 않는다.

## 로컬 검증

실제 서비스와 분리된 빈 폐기용 PostgreSQL을 준비한다.
`python -m pip install -r requirements-test.txt` 후
`TEST_INTERNAL_DATABASE_URL`을 해당 DB에만 지정하고
`python -m pytest -q -rs tests/test_internal_migration.py`를 실행한다.
시험은 스키마가 이미 있으면 중단하며 변경을 롤백한다.
변수가 없으면 통합 시험을 생략한다. 이 시험은 Gateway 권한과 TTL 정리 작업,
실제 Kubernetes 연동까지 검증하지 않는다.

최신 D 저장소의 `rag` 패키지와 해당 의존성을 로컬에 준비한 경우
`PYTHONPATH`에 그 저장소 루트를 지정하고 `IEUM_RAG_TEST=1`로
`tests/test_rag_resolve_contract.py`와 기존 D 계약 시험을 실행한다.
선택 구절의 부서·버전·페이지·등급 불일치 차단을 합성 자료로 확인한다.

## 12월 31일 통합 및 DR 확인 항목

* C와 문서 ID, 버전, 페이지, 청크 ID 및 READY 상태 계약을 대조한다.
* D와 합성 문서의 선택 구절 조회 및 전달 근거 ID 대조를 확인한다.
* B와 내부 DB 접근, 만료 근거 차단, 종료 시 폐기를 확인한다.
* A·B·C·D와 보안 전환 후 외부 호출 0건 및 내부 장애 시 차단을 확인한다.
* DR 복구 후 문서 버전과 상태, 선택 근거의 유효성을 대조한다.
  불일치하거나 확인할 수 없으면 근거를 사용하지 않고 재선택을 요청한다.
  실제 전환과 복구 시간은 담당자 승인과 격리 환경에서 측정한다.

문서 DB에서 읽기 전용 점검을 실행할 수 있다.

```sh
python -m scripts.check_evidence_version --document <문서 UUID> --version <기대 버전>
```

이 점검은 READY 상태, 버전, 청크 수와 모델·차원 정합성을 확인한다.
리전 간 복제 지연, 실제 선택 구절의 일치 및 접근 권한은 별도 검증이 필요하다.

## 문서 작업 지표와 워커 복구 시험

문서 DB에 기존 `migrate.py`로 004까지 적용한다. API와 Worker가 공유하는
jobs 테이블에서 상태와 시도 횟수를 읽고, DB 트리거로 완료된 시도의 처리 시간을 기록한다.
기존 작업의 과거 처리 시간은 소급 복원하지 않는다.
문서 DB 환경에서 다음 명령으로 Prometheus 텍스트를 조회한다.

```sh
python -m scripts.job_metrics
python -m scripts.job_metrics --serve
```

서버는 127.0.0.1:9108의 /metrics에만 바인딩한다. 외부 공개나 운영 수집 설정 변경은 별도 협의한다.
상태별 건수는 현재 보관 중인 작업의 게이지다. 대기는 PENDING과 QUEUED의 합이다.
재시도는 작업별 max(attempts-1, 0)의 합이다. 완료된 중복 메시지는 재선점하지 않아
시도와 재시도가 늘지 않는다. 프로세스 재시작 후에도 DB 집계는 유지되며 작업 삭제 시 감소할 수 있다.
처리 시간은 완료된 시도들의 합이다. 만료된 점유를 재선점할 때는 이전 시도의 종료를
점유 만료 시각으로 추정하므로 실제 강제 종료 시각과 차이가 날 수 있다.
처리 중인 시도의 시간은 완료 또는 재선점 때 반영된다.
라벨은 고정된 작업 상태만 사용한다.

B 브랜치의 `templates/monitoring/servicemonitor.yaml`은 app 네임스페이스에서
`metrics: enabled` 서비스의 http 포트 /metrics를 30초마다 수집한다.
이 구현은 로컬 검증용 루프백만 제공한다. 클러스터 수집 시에는 B와 Pod 내부
배치, 서비스 및 네트워크 접근 정책을 별도로 합의해야 한다.
동일 DB를 여러 타깃에서 수집하면 합산 시 중복되므로 DB별 단일 타깃을 사용한다.

강제 종료 시험은 일반 CI에서 기본 생략한다. 폐기 가능한 PostgreSQL과 pgvector,
Python 3.12, 저장소의 해시와 일치하는 CPU E5가 필요하다.
`TEST_DATABASE_URL`은 폐기용 DB에만 지정하고 `E5_DIR`에 모델 경로를 지정한다.
모델 준비 명령은 `python -m worker.embedding <모델폴더>`다.

```sh
RUN_WORKER_CRASH_TEST=1 python -m pytest -q -s -rs tests/test_worker_crash.py
```

시험은 격리 스키마와 합성 PDF를 사용한다. 첫 워커는 실제 선점 직후 시험용 대기 함수에서
멈춘다. PROCESSING을 확인한 뒤 해당 자식 프로세스만 종료한다.
새 워커는 원래 진입점으로 실행하고 2분 점유 만료를 기다린다.
SQL로 점유 기한이나 성공 상태를 변경하지 않는다.
복구 시간은 종료 확인부터 SUCCEEDED 관측까지이며 동일 PDF 정상 처리의 청크와 벡터를 대조한다.
