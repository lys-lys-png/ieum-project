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
python -m streamlit run ui/entrypoint/streamlit_app.py
```

환경변수는 gateway/.env.example 및 ui/.env.example을 참고해 프로세스에 주입합니다.
UI의 Streamlit OIDC 설정은 ui/secrets.example.toml을 참고합니다.
테스트에서는 사용자 서명 키 조회와 D/E HTTP 전송을 대체합니다.
