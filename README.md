# ieum-project
Team IEUM - Cloud Infrastructure Project

## C · Security Gateway 및 Streamlit

2026-12-21 통합 명세의 D 검색 및 E 문서 API에 맞춘 배포본입니다.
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

Kubernetes에서는 [Secret 예제](kubernetes/streamlit-oidc-secret.example.yaml)를 복사해 실제 값을 배포 환경에서 채우고, [배포 패치](kubernetes/streamlit-oidc-envfrom.patch.yaml)를 UI 오버레이에 연결합니다. 실제 비밀값은 Git에 올리지 않습니다. 새 UI 이미지로 배포해야 시작 코드가 환경변수를 읽습니다.
테스트에서는 사용자 서명 키 조회와 D/E HTTP 전송을 대체합니다.
