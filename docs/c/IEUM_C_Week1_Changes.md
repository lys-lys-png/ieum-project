> 이전 버전 기록입니다. 현재 배포 방법과 API는 [계약 문서](../contract.md)를 따르세요.

# IEUM | 1주차 대비 C 구현 변경 기록

김기현 · Application & Security · 2026-12-20 · 2주차 시작 전 배포용 소스 정리

**핵심 변화**는 가상 로그인과 메모리 기반 D/E 응답에 의존하던 앱을 실제 설정으로 기동하는 구조로 정리한 것이다. 인증·권한·라우팅과 UI 코드를 프로젝트에 남기고, 외부 시스템을 대체하는 코드는 테스트에서만 실행한다. 실제 팀 환경 연동과 2주차 전체 완료 여부는 별도로 판정한다.

## 1. 비교 기준

| 구분 | 사용한 자료 |
|---|---|
| 1주차 | 업로드한 `docs.zip`의 원본 파일 15개. 디렉터리와 `__pycache__` 제외 |
| 중간 작업 | 12월 20일 `IEUM_C_CPU_Integration.zip`을 만든 작업 폴더 `IEUM_C/`의 Gateway와 UI |
| 이번 결과 | `gateway/` 17개, `ui/` 15개, `docs/c/` 2개. 총 34개 |
| 연동 판단 | IEUM-INT 1.0.0 · 2026-12-20 · IEUM-INT-001. 일정과 역할은 12월 11일 전체 계획, C 세부 범위는 2주차 v2 적용 |

같은 경로에서 바뀐 파일은 **10개**, 새 경로는 **24개**, 1주차에서 가져오지 않은 파일은 **5개**다. 아래 비교는 로컬 원본과 이번 묶음 사이의 차이다. 원격 Git 최신 커밋이나 별도 실습 ZIP을 1주차 원본으로 간주하지 않았다. 원본과 팀 저장소에서 삭제한 파일은 없다.

## 2. 같은 이름으로 교체하는 파일 10개

| 경로 | 1주차 | 이번 결과와 영향 |
|---|---|---|
| `gateway/main.py` | 전역 `app`, 실습 로그인·JWKS, 채팅·문서 경로, 메모리 `JOBS` | `production()`이 실제 설정으로 앱을 만든다. `--factory`가 필요하다. 문서 경로는 별도 모듈에서 등록한다. |
| `gateway/auth.py` | 가상 6계정과 시작 시 생성한 키로 토큰 발급·검증 | Cognito JWKS로 access token 검증. 사용자 ID는 검증된 `sub`를 쓴다. 이름·직급은 실제 프로필 연동 전 기본값이다. |
| `gateway/policy.py` | 관리자·부서·등급 조건과 고정 문자열 1개, PDF 해시 1개 | 기능 권한과 대상 부서·인가를 함께 검사한다. 일반 반출은 설정에서 주입한 승인 목록을 쓴다. 목록·삭제 권한 판정과 실제 API 구현은 구분한다. |
| `gateway/dlp.py` | 원문 정규식 검사와 입력 마스킹 | 원문과 Unicode NFKC 정규화·서식 문자 제거 사본을 검사한다. D 답변에도 패턴 마스킹을 적용한다. PDF 제한은 유지했다. |
| `gateway/router.py` | 기본 메모리 Mock, 선택한 로컬 모드에서 고정 포트 호출 | D/E와 내부·일반별 주소로 HTTP 요청을 만든다. 서비스 인증 실패는 502, 연결 장애는 503으로 구분한다. 내부 장애 시 외부 재시도는 없다. |
| `gateway/schemas.py` | 사용자·질문·상태 모델 위주 | 답변·출처·등록·작업 응답 모델을 추가했다. 예를 들어 출처의 페이지·버전이 1 미만이면 응답을 거부한다. |
| `ui/app.py` | 가상 계정 선택과 메뉴를 한 파일에서 처리 | 배포 모드 확인과 로그인·공통 화면 호출을 담당한다. 실행 명령은 아래 표를 따른다. |
| `ui/api_client.py` | 고정 `127.0.0.1:8000` 주소와 세션 초기화 | `GATEWAY_URL`을 읽는다. 사용자 인증 실패 시 재로그인을 안내하고 오류 종류와 C 요청 ID를 표시한다. |
| `ui/pages/chat.py` | 자유 질문과 이력, 답변·출처 표시 | `question`, `history`, `attachment`를 명시한다. UI의 첨부값은 현재 빈 문자열이다. 답변과 출처는 텍스트로 표시한다. |
| `ui/pages/admin_documents.py` | 등록 후 작업 상태와 모드를 표시 | 작업 상태와 문서 상태를 나누고, 제공된 실패 코드와 처리 시도 횟수를 보여준다. 현재 수동 새로고침 방식이다. |

## 3. 새로 추가된 24개 파일

| 범위 | 새 파일 | 수 |
|---|---|---:|
| Gateway 모듈 | `__init__.py`, `config.py`, `service_auth.py`, `document_routes.py` | 4 |
| UI 모듈 | `__init__.py`, `auth.py`, `shell.py`, `entrypoint/streamlit_app.py` | 4 |
| 두 서비스에 각각 추가 | `.env.example`, `.gitignore`, `requirements.txt`, `Dockerfile`, `Dockerfile.dockerignore` 각 2개 | 10 |
| 설정·검사 | `ui/secrets.example.toml`, `gateway/requirements-test.txt`, `gateway/tests/test_production.py`, `ui/tests/test_ui.py` | 4 |
| 기록 | `docs/c/IEUM_C_File_Guide.md`, `docs/c/IEUM_C_Week1_Changes.md` | 2 |

### 기존 파일 5개를 제외한 이유

| 기존 경로 | 보관 기준 |
|---|---|
| `gateway/approved.sha256` | 합성 PDF 승인값이므로 운영 설정에 사용하지 않는다. |
| `ui/testapp.py` | 역할을 선택해 메뉴를 시험하는 초기 화면이다. 현재 진입점에서 호출하지 않는다. |
| `fixtures/general.pdf`, `fixtures/private.pdf` | 실습 자료로 보관한다. 이번 자동 검사는 실행 중 합성 PDF를 생성한다. |
| `docs/contract.md` | 1주차 협의 초안으로 보관한다. 서비스 발급자 등 현재 규격은 최신 연동 명세를 따른다. |

## 4. 연동과 실행에 영향을 주는 변경

| 항목 | 현재 적용 방식 |
|---|---|
| Gateway 실행 | `python -m uvicorn gateway.main:production --factory --no-access-log` |
| Streamlit 실행 | `python -m streamlit run ui/entrypoint/streamlit_app.py` |
| 로그인 | Streamlit OIDC 직접 처리와 access token을 사용하도록 구성했다. 1주차 `/lab/login/{uid}` 및 `/lab/jwks`는 이번 앱에 없다. |
| 서비스 JWT | 1주차 `urn:safedesk:gateway`에서 합의한 `urn:ieum:gateway`로 변경했다. D는 RS256, `aud=D`, 60초다. 사용자 인증용 키와 서비스 서명 키를 분리한다. |
| C 공개키 | 이 구현의 `GET /.well-known/jwks.json`에서 서비스 공개키를 제공한다. D/E가 접근할 실제 전체 URL은 B와 확인한다. |
| D 요청과 응답 | 권한은 서비스 토큰에 넣는다. 본문은 질문·이력·첨부 3개 필드다. 성공 응답은 `answer`, `sources`, `ops_evidence`, `request_id`를 요구한다. 현재 운영 근거가 비어 있지 않으면 403으로 차단한다. |
| E 등록과 상태 | `POST /documents`의 202와 `GET /jobs/{id}`의 200을 가정했다. E 작업 ID 대신 C가 보호한 별칭을 반환한다. 재조회 시 부서·등급·권한·대상 주소를 다시 확인한다. 1주차 메모리 별칭은 호환되지 않는다. |
| 작업 완료 | `SUCCEEDED`만으로 문서가 `READY`라고 판단하지 않는다. 문서 상태를 E가 별도 API에서만 제공하면 추가 협의가 필요하다. |

### CPU 통합본에서 이번에 정리한 부분

- Cognito 검증, 서비스 서명, 작업 별칭, 세부 권한, DLP, D/E 요청·응답 검사는 CPU 통합 작업에서 도입한 내용을 이어받았다. 이번에 가상 로그인·시나리오 버튼·실습 관찰 코드·테스트 전송 분기와 실습 헤더를 배포 코드에서 분리했다.
- 로그인 처리는 `ui/auth.py`, 등록·상태 처리는 `gateway/document_routes.py`로 나눴다. Streamlit 자동 페이지 인식과 명시적 메뉴 등록이 겹치지 않도록 시작 파일을 `ui/entrypoint/`에 뒀다. UI가 사용자 변경 시 기존 대화와 작업을 지우는지 다시 검사했다.
- 서비스별 Dockerfile·설정 예시와 배포 진입점 전용 검사를 추가했다. 과거 CPU용 `run_gateway.py`, `lab/`, `fixtures/`를 이번 소스에 덮어쓰지 않는다. 이전 실습의 테스트 결과를 이번 결과에 합산하지 않았다.

## 5. 유지한 정책과 남은 확인 사항

**유지한 범위**는 UI의 Gateway 단일 경유, 동일 부서·인가 등급 검사, 기밀·미분류 질문의 내부 전용 처리, 내부 실패 시 외부 우회 금지다. PDF는 2,000,000바이트 이하, 1~10페이지, 각 페이지의 추출 텍스트가 필요하다. 실제 Cognito 그룹·계정, D/E 서버 코드, DB, 배포 토폴로지, 팀 일정은 변경하지 않았다.

| 담당 | 확인하거나 이어서 구현할 사항 |
|---|---|
| A/C | 실제 로그인·로그아웃, issuer·client ID·그룹 이름, callback 등록 및 토큰 전달. 현재 그룹 해석은 `employee/admin`, `dept_it/dept_hr/dept_finance`, `clearance_general/clearance_confidential`을 전제한다. |
| B/C | 두 이미지 빌드, 내부 HTTPS·키 마운트, 하위 API 직접 접근 차단, 서비스 공개키 접근, `/readyz`와 `/metrics` 연동. 현재 Gateway 상태 API는 `/healthz`다. |
| C/D | D가 실제 검색 전에 부서·인가·활성 버전·READY·모델을 제한하는지 검증한다. 출처 4개 필드만으로 Gateway가 원본 문서의 부서를 독립적으로 확인할 수 없다. 실제 인프라 조회 권한과 운영 근거 표시도 남아 있다. |
| C/E | E의 audience·필수 claim·상태 계약 및 재인가 확인. 목록·삭제 API와 제한된 주기 조회는 미구현이다. 미분류 PDF는 현재 C에서 등록 거부하며 전체 계획의 내부 처리 범위와 최종 정책을 협의한다. |
| C | 외부 승인 목록의 관리 주체와 실제 승인 데이터가 필요하다. 승인 목록이 없으면 일반 질문도 미분류로 처리될 수 있다. 미분류 질문은 내부 전달 후 정상 답변을 차단하므로 기존 01번 연차 질의를 그대로 성공 사례로 집계하지 않는다. |

정규식 마스킹에는 탐지 한계가 있다. 현재 UI는 사용자 질문을 세션에 원문으로 보관한다. 인증정보가 든 답변 전체 차단, 요청·응답의 실제 수신 바이트 한도, PDF 파서 격리는 완료 범위에 포함하지 않았다.

## 6. 이번 묶음의 검증 결과

- Python 3.12에서 Gateway 166건과 UI 1건, 총 167건 통과. 이 중 132건은 12개 부서·역할·인가 조합 × 11개 권한의 정책 검사다. 실제 Cognito 계정 12개로 로그인한 결과와 구분한다.
- 테스트용 키와 대체 HTTP 응답으로 서명·만료·그룹 오류, 잘못된 출처 형식, 관리자 등록·작업 조회, 내부 D/E 타임아웃 각각 503 및 외부 경로 호출 0회를 확인했다. FastAPI TestClient의 httpx 관련 지원 종료 예정 경고 1건이 발생했다.
- Streamlit AppTest에서 로그인 안내, 토큰 누락, 답변·출처 표시, 사용자 변경 시 대화 초기화, 관리자 페이지와 401 재로그인을 확인했다.
- Dockerfile이 복사하는 파일만 별도 폴더에 구성해 로컬 Uvicorn과 Streamlit을 기동했다. Gateway 상태, 무인증 `/me` 401, 실습 공개키 경로 404, Chromium 로그인 첫 화면을 확인했다.
- Docker 실행 환경이 없어 이미지 빌드는 미검증이다. 실제 Cognito, D/E, Kubernetes, AWS, H200, DB 및 임베딩은 연결하지 않았다. [배치와 실행 안내](IEUM_C_File_Guide.md)에 설정과 재검사 명령을 기록했다.
