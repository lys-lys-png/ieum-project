# ieum-project
Team IEUM - Cloud Infrastructure Project

## C · Security Gateway 및 Streamlit

[대안 ⑤ 팀별 전달 사항과 배포 순서](docs/c/option5.md) · 보안채팅과 근거 전달은 단계적으로 활성화합니다. AWS 운영 조회에는 관리자 권한과 별도 승인이 필요합니다.

문서 업로드·상태·삭제는 관리자 UI에서 Gateway를 거쳐 E로 전달합니다.
운영 전환 시 E의 삭제 지원 버전과 JWT 검증 설정을 먼저 확인하세요.
[현재 계약과 배포 점검표](docs/contract.md)를 먼저 확인하세요.

Python 3.12 가상환경에서 저장소 루트를 기준으로 실행합니다.

```sh
python -m pip install -r requirements.txt
python -m pytest -q
python -m uvicorn gateway.main:production --factory --no-access-log
# 별도 터미널에서 실행
python -m ui.start
```

환경변수는 gateway/.env.example 및 ui/.env.example을 참고해 프로세스에 주입합니다.
UI는 `ui/.env.example`에 있는 OIDC 환경변수 다섯 개가 주입되면 시작할 때 제한된 권한의 임시 설정 파일을 만듭니다. OIDC 변수를 하나도 주입하지 않으면 기존 `ui/secrets.example.toml` 방식으로 실행할 수 있습니다. 일부만 주입하면 누락된 키 이름을 표시하고 시작을 중단합니다.

Kubernetes에서는 [Secret 예제](kubernetes/streamlit-oidc-secret.example.yaml)를 복사해 실제 값을 배포 환경에서 채우고, [배포 패치](kubernetes/streamlit-oidc-envfrom.patch.yaml)를 UI 오버레이의 `patches`에 등록합니다. 실제 비밀값은 Git에 올리지 않습니다. 환경변수 인증을 지원하는 UI 이미지와 함께 오버레이를 적용합니다.

공개 통합 테스트의 `COGNITO_REDIRECT_URI`는 배포 패치에 `https://4ieum.cloud/oauth2callback`으로 설정돼 있습니다. Cognito 앱 클라이언트의 허용 콜백에도 같은 주소를 등록한 뒤 `https://4ieum.cloud`에서 로그인을 시작합니다. 배포 패치를 적용하면 UI Deployment가 새 설정으로 롤아웃됩니다.
자동화 테스트에서는 사용자 서명 키 조회와 D/E HTTP 전송을 대체합니다.

문서 API의 RS256 전환 순서와 [Gateway 배포 패치](kubernetes/gateway-document-rs256.patch.yaml) 적용 조건은 [문서 API 배포 절차](docs/contract.md#문서-api-배포-절차)에 정리했습니다.
