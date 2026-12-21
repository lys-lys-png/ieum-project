# 테스트 요청은 FastAPI TestClient로 실행하고 실제 외부 서비스는 호출하지 않는다.
from pathlib import Path
import httpx, pytest
from fastapi.testclient import TestClient
from gateway import auth, router, main
from gateway.dlp import mask
from gateway.policy import SAFE
from gateway.schemas import Question

api = TestClient(main.app)
@pytest.fixture(autouse=True)
def clear(monkeypatch):
    monkeypatch.setattr(router,"MODE","mock")
    router.CALLS.clear()
    router.DOCS.clear()
    main.JOBS.clear()

def headers(uid="EMP-001", **kwargs):
    return {"Authorization":"Bearer "+auth.issue(uid,**kwargs)}

def ask(uid="EMP-001", q=SAFE, **extra):
    return api.post("/chat",json=dict(question=q,**extra),headers=headers(uid))

def upload(uid="ADM-001", grade="general", pdf="general", dept="IT"):
    return api.post("/documents",headers=headers(uid),
        data=dict(department=dept,classification=grade),
        files={"file":("sample.pdf",Path("fixtures/"+pdf+".pdf").read_bytes(),"application/pdf")})

def test_health():
    assert api.get("/healthz").json()["status"] == "ok"
    assert api.get("/me",headers=headers()).json()["role"] == "employee"

@pytest.mark.parametrize("bad",[{"exp":1},{"iss":"other"},{"client_id":"other"},{"token_use":"id"}])
def test_claims(bad):
    assert api.get("/me",headers=headers(**bad)).status_code == 401

def test_signature():
    token = auth.issue("EMP-001")
    a,b,c = token.split(".")
    altered = a+"."+b+"."+("A" if c[0]!="A" else "B")+c[1:]
    assert api.get("/me",headers={"Authorization":"Bearer "+altered}).status_code == 401
    assert api.get("/me").status_code == 401

def test_groups():
    assert api.get("/me",headers=headers(**{"cognito:groups":["admin","employee","dept_it","clearance_general"]})).status_code == 403

def test_access():
    assert upload("EMP-001").status_code == 403
    assert upload(dept="HR").status_code == 403
    assert upload(grade="unclassified").status_code == 403
    assert upload(pdf="private").status_code == 403
    assert not router.CALLS

@pytest.mark.parametrize("args",[dict(q="기밀"),dict(q="알 수 없는 질의"),
    dict(history=["010-0000-0000"]),dict(attachment="demo@example.invalid"),dict(q="password=TEST")])
def test_internal(args):
    assert ask(**args).status_code == 200
    assert router.CALLS == {"internal":1}

def test_mask():
    assert mask("전화 010-0000-0000") == "전화 [MASKED]"

def test_flow():
    r = upload()
    assert r.status_code == 202
    url = "/jobs/"+r.json()["job_id"]
    assert api.get(url,headers=headers("ADM-001")).json()["status"] == "READY"
    for uid in ["ADM-003","EMP-001"]:
        assert api.get(url,headers=headers(uid)).status_code == 403
    assert ask().json()["sources"][0]["doc_id"] == r.json()["document_id"]
    assert ask("EMP-003",role="admin",department="IT").json()["sources"] == []
    assert router.CALLS["internal"] == 0

def test_private():
    assert upload("ADM-002", pdf="private").status_code == 202
    assert not ask(q="기밀").json()["sources"]
    assert ask("EMP-002",q="기밀").json()["sources"]
    assert router.CALLS["external"] == 0

def test_timeout(monkeypatch):
    def fail(*args):
        raise httpx.ReadTimeout("lab")
    monkeypatch.setattr(router,"mock",fail)
    assert ask(q="기밀").status_code == 503
    assert router.CALLS == {"internal":1}

def test_bad_response(monkeypatch):
    monkeypatch.setattr(router,"mock",lambda *a: {"answer":"test","sources":[{}]})
    assert ask().status_code == 502

def test_private_mask(monkeypatch):
    def capture(route, service, path, u, grade, payload, data):
        assert route == "internal" and grade == "confidential"
        assert payload["attachment"] == "[MASKED]"
        return {"answer":"ok","sources":[]}
    monkeypatch.setattr(router,"mock",capture)
    assert ask(attachment="demo@example.invalid").status_code == 200

def test_bad_pdf():
    r = api.post("/documents",headers=headers("ADM-001"),
        data=dict(department="IT",classification="general"),
        files={"file":("sample.pdf",b"broken","application/pdf")})
    assert r.status_code == 400 and not router.CALLS

def test_local_contract(monkeypatch):
    # HTTP 전송 직전에 가로채서 D/E 요청 URL과 서비스용 서명을 검사한다.
    seen = []
    def wire(self, request, **kwargs):
        seen.append(request.url.port)
        aud = "D" if request.url.port == 8102 else "E"
        claims = auth.jwt.decode(request.headers["Authorization"].split()[1],
            auth.KEY.public_key(), algorithms=["RS256"], audience=aud,issuer="urn:safedesk:gateway")
        assert claims["route"] == "external" and claims["department"] == "IT"
        body = {"/documents":{"job_id":"J","document_id":"X"},"/jobs/J":{"status":"READY"},
                "/chat":{"answer":"ok","sources":[]}}[request.url.path]
        return httpx.Response(200,request=request,json=body)
    monkeypatch.setattr(router,"MODE","local")
    original = httpx.Client.send
    monkeypatch.setattr(httpx.Client,"send",lambda self,req,**kw: original(self,req,**kw)
                        if self is api else wire(self,req,**kw))
    job = upload().json()["job_id"]
    assert api.get("/jobs/"+job,headers=headers("ADM-001")).status_code == 200
    assert ask().status_code == 200 and seen == [8202,8202,8102]
