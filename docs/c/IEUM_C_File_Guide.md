> 이전 버전 기록입니다. 현재 배포 방법과 API는 [계약 문서](../contract.md)를 따르세요.

# IEUM | C 담당 파일 배치와 실행 안내

김기현 · Application & Security · 2026-12-20  
기준은 전체 구현계획 12월 11일 개정본, C 2주차 v2, IEUM-INT 1.0.0 (IEUM-INT-001)이다. [1주차와 달라진 점](IEUM_C_Week1_Changes.md)에서 교체 대상과 남은 작업을 확인할 수 있다.

## 1. 어디에 붙여넣나

**ZIP을 먼저 별도 위치에 풀고 그 안의 `gateway`, `ui`, `docs` 세 폴더를 `ieum-project/` 바로 아래에 합친다.** VS Code에서 팀 저장소를 열었을 때 `gateway/main.py`와 `ui/app.py`가 보여야 한다. 압축을 풀 때 생긴 상위 폴더명이나 `IEUM_C/`를 한 단계 더 넣지 않는다.

| 압축 안의 위치 | 저장소에서 보일 위치 | 용도 |
|---|---|---|
| `gateway/` | `ieum-project/gateway/` | FastAPI 인증, 권한, 분류, D/E 연동 |
| `ui/` | `ieum-project/ui/` | Streamlit 로그인, 직원 채팅, 관리자 문서 관리 |
| `docs/c/` | `ieum-project/docs/c/` | 이 안내와 1주차 대비 변경 기록 |

1. 저장소 루트에서 `git branch --show-current`로 `role/c-app-security`를 확인하고 `git status --short`로 기존 작업을 확인한다. 실제 원격 브랜치 최신 파일과 개인 PC의 수정본은 대조하지 못했다.
2. **폴더를 통째로 교체하지 않는다.** 같은 이름의 파일이 있으면 VS Code에서 두 파일을 비교한다. 1주차 원본 그대로인 10개는 함께 교체한다. 이후 수정한 파일과 기존 `.gitignore`가 있으면 필요한 내용만 병합한다. WSL에서는 숨김 파일도 포함한다.
3. 팀 공용 README, 루트 설정, 다른 담당자 문서와 코드, 기존 실습 ZIP은 유지한다. 과거 `ui/testapp.py`, `gateway/approved.sha256` 등이 남아 있어도 새 앱은 읽지 않는다. 이전 테스트 환경은 따로 보관한다.
4. 복사 후 `git status --short --untracked-files=all -- gateway ui docs/c`와 `git diff -- gateway ui docs/c`로 확인한다. 새 파일은 두 번째 명령에 나타나지 않는다. 실제 키, `.env`, `secrets.toml`이 추적 대상에 들어가지 않게 확인한다. 커밋과 Push는 수행하지 않았다.

## 2. 파일별 역할

### Gateway

| 파일 | 열어볼 때 |
|---|---|
| `gateway/main.py` | 앱 생성, 공통 인증, 오류 처리, 요청 ID, 상태·공개키·내 정보·채팅 API를 확인할 때 |
| `gateway/config.py` | D/E 주소, 요청 제한 시간, 외부 승인 목록 로딩과 주소 검사를 확인할 때. UI도 여기서 주소·시간 검증 함수를 가져온다. |
| `gateway/auth.py` | 사용자 access token의 서명·발급자·만료·앱 ID와 역할·부서·인가 그룹을 확인할 때 |
| `gateway/service_auth.py` | D/E용 서비스 JWT 발급, 서비스 공개키, 작업 ID 보호 방식을 확인할 때 |
| `gateway/policy.py` | 기능 권한, 부서·등급 조건, 질문·PDF의 내부/외부 경로를 확인할 때 |
| `gateway/dlp.py` | 원문·정규화 사본 검사, 패턴 마스킹, PDF 사전 검사를 확인할 때 |
| `gateway/schemas.py` | 사용자·질문, 답변·출처, 문서 등록·작업 응답의 자료형을 대조할 때 |
| `gateway/router.py` | D의 JSON 요청, E의 multipart 등록과 작업 조회, 하위 오류·응답 처리를 추적할 때 |
| `gateway/document_routes.py` | 관리자 업로드와 상태 조회에서 부서·등급·작업 별칭을 재검사하는 흐름을 볼 때 |

### UI

| 파일 | 역할 |
|---|---|
| `ui/entrypoint/streamlit_app.py` | **Streamlit 실행 파일.** 페이지 자동 등록을 피하고 매 실행 시 `ui.app.main()`을 호출한다. |
| `ui/app.py` | Gateway 모드 확인 → 로그인 확인 → 공통 화면 호출 |
| `ui/auth.py` | OIDC 로그인, 로그아웃, 토큰 누락과 만료 시 세션 처리 |
| `ui/api_client.py` | 사용자 토큰을 붙여 Gateway만 호출하고 상태별 오류를 표시 |
| `ui/shell.py` | `/me` 결과로 사용자 정보·메뉴 구성, 사용자 변경 시 이전 대화·작업 상태 초기화 |
| `ui/pages/chat.py` | 새 대화, 질문·이력 전송, 답변과 출처 4개 필드 표시 |
| `ui/pages/admin_documents.py` | 관리자 PDF 등록, 문서 ID·작업 상태·문서 상태·실패 코드와 시도 횟수 표시 |
| `ui/secrets.example.toml` | Streamlit OIDC 설정 양식. 실제 비밀값은 별도로 주입한다. |

### 프로젝트에 보관할 설정과 검사 파일

| 위치 | 역할 |
|---|---|
| 두 서비스의 `__init__.py` · `requirements.txt` | Python 패키지 표시와 서비스별 실행 의존성 |
| 두 서비스의 `.env.example` · `.gitignore` | 환경변수 이름 예시와 서비스 폴더 내부의 민감 파일·캐시 제외 규칙. 루트의 기존 Git 설정은 그대로 둔다. |
| 두 서비스의 `Dockerfile` · `Dockerfile.dockerignore` | 이미지별 실행 명령과 빌드에 포함할 파일 목록. 새 모듈을 추가하면 두 파일의 목록을 같이 확인한다. |
| `gateway/requirements-test.txt` | Gateway 실행 의존성과 pytest 설치 |
| `gateway/tests/test_production.py` | 배포용 앱을 불러와 권한표, 인증, 분류, D/E 전송과 오류 처리를 검사 |
| `ui/tests/test_ui.py` | Streamlit 실행 파일에서 모의 사용자와 Gateway 응답으로 화면·세션 처리 검사 |
| `docs/c/IEUM_C_File_Guide.md` · `docs/c/IEUM_C_Week1_Changes.md` | 파일 배치·실행 안내와 변경 이력 |

테스트는 저장소에 남기고 이미지에서 제외한다. 별도 실습 서버, 가상 로그인 메뉴, 합성 PDF, 실행 증빙 CSV는 이 묶음에 없다.

## 3. 복사 직후 확인하기

WSL Ubuntu에서 **저장소 루트**를 작업 디렉터리로 사용한다. Python 3.12 기준이다. 아래 검사는 실제 서비스 설정 없이 실행할 수 있다.

```bash
python3.12 -m venv "$HOME/.venvs/ieum-c"
source "$HOME/.venvs/ieum-c/bin/activate"
python -m pip install -r gateway/requirements-test.txt -r ui/requirements.txt
python -m pip check
python -m pytest -q gateway/tests ui/tests
```

이번 결과는 Gateway 166건, UI 1건이다. 사용자 키 조회와 D/E 전송을 테스트에서 대체한다. 개인 PC에 서버가 없어도 테스트에서 앱이 어떻게 동작하는지 확인할 수 있다.

## 4. 실서비스 설정을 받았을 때

두 프로세스에 필요한 값만 따로 주입한다. `.env.example`을 복사하는 것만으로 환경변수가 로드되지는 않는다. 실제 키와 설정 파일은 저장소 밖에 보관한다. 예시의 빈 문자열을 실제 설정으로 넘기지 않는다.

| 대상 | 필요한 설정과 협의 사항 |
|---|---|
| Gateway 기동 | A와 `COGNITO_ISSUER`, `COGNITO_JWKS_URL`, `COGNITO_CLIENT_ID` 확인. JWKS는 issuer 뒤에 `/.well-known/jwks.json`을 붙인다. `REQUEST_TIMEOUT`은 이 구현에서 양수 초 단위다. `SERVICE_KEY_FILE`은 Gateway 전용 RSA 개인키 PEM 경로, `SERVICE_KID`는 해당 키 ID다. |
| UI 기동 | `GATEWAY_URL`은 Gateway 기본 주소다. UI의 `REQUEST_TIMEOUT`은 미지정 시 10초를 기준으로 5초를 더한다. `ui/secrets.example.toml` 양식에 맞춘 실제 설정은 실행 사용자 홈의 `~/.streamlit/secrets.toml` 또는 UI 컨테이너의 `/app/.streamlit/secrets.toml`에 별도 제공한다. |
| A/C 로그인 | 공개 주소는 `https://4ieum.cloud`, Streamlit 직접 처리 시 콜백은 `https://4ieum.cloud/oauth2callback`, 로그아웃 후 주소는 `https://4ieum.cloud/`다. App Client, 메타데이터, access token 노출 설정과 그룹명을 대조한다. 앱 세션 종료와 Cognito 측 로그아웃 연동은 각각 확인한다. |
| D 연결 | `INTERNAL_RAG_URL`, `AWS_RAG_URL`은 기본 주소다. D에 C의 `/.well-known/jwks.json` 전체 주소를 알린다. D의 JWT 검증과 실제 접근 가능 여부는 공동 확인한다. |
| E 연결 | `INTERNAL_DOCUMENT_URL`, `AWS_DOCUMENT_URL`은 기본 주소다. `E_JWT_AUDIENCE`는 E의 확인값을 사용한다. `JOB_HANDLE_KEY_FILE`은 같은 배포의 Gateway 인스턴스가 공유하는 별도 Fernet 키 파일 경로다. 등록 전 필요하다. |
| 반출 승인 | `APPROVED_QUESTIONS_FILE`, `APPROVED_PDFS_FILE`은 각각 질문 UTF-8 원문과 PDF 원본의 SHA-256 목록 경로다. 한 줄에 소문자 64자리 한 건을 넣는다. 미설정 시 해당 외부 승인 없음. 실습용 해시를 운영 승인으로 복사하지 않는다. |

주소는 HTTPS 또는 루프백 HTTP를 허용한다. `/chat`, `/documents`는 코드가 붙인다. B의 내부 서비스가 일반 HTTP만 제공하면 배포 전에 통신 방식을 조율한다. 비밀키 파일은 컨테이너 실행 사용자 UID 10001이 읽을 수 있어야 한다. 파일 경로, 승인 목록, 초 단위, UID는 이 패키지의 구성 방식이다.

### 실행 명령

설정 주입 후 별도 터미널에서 같은 가상환경을 활성화한다. 첫 번째 명령은 Gateway, 두 번째는 UI다. 아래 주소는 로컬 기동 예시다.

```bash
python -m uvicorn gateway.main:production --factory --host 127.0.0.1 --port 8000 --no-access-log
```

```bash
python -m streamlit run ui/entrypoint/streamlit_app.py --server.address 127.0.0.1 --server.port 8501
```

`GET /healthz`의 `mode=live`는 앱의 기동 여부만 보여준다. 설정이 없으면 이전처럼 가상 계정으로 자동 전환하지 않는다. 이전 CPU ZIP의 실행기와 이 버전은 서로 섞지 않는다.

### 이미지 빌드

두 명령 모두 마지막 점이 저장소 루트를 가리킨다. 아래 태그는 로컬 예시다. 팀의 ECR 태그 및 배포 명령은 A/B와 확인한다.

```bash
docker build -f gateway/Dockerfile -t ieum-gateway:local .
docker build -f ui/Dockerfile -t ieum-ui:local .
```

A에는 두 Dockerfile 경로와 루트 빌드 기준을, B에는 포트 8000·8501, 서비스별 설정·키 마운트 및 Gateway `/healthz`를 전달한다. UI 이미지에는 Gateway의 설정 검증 모듈과 패키지 표시 파일만 같이 넣는다. 이 패키지로 기존 CI, Kubernetes, DNS 또는 보안 정책을 수정하지 않았다.
