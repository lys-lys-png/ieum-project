from fastapi import FastAPI, HTTPException
app = FastAPI()
MODEL = "mock-safedesk"
@app.get("/healthz")
def health(): return {"status":"ok", "mode":"mock"}
@app.get("/v1/models")
def models(): return {"object":"list", "data":[{"id":MODEL,"object":"model"}]}
@app.post("/v1/chat/completions")
def chat(body:dict):
    if body.get("model") != MODEL or body.get("stream",False):
        raise HTTPException(400,"unsupported mock request")
    return {"id":"mock-1","object":"chat.completion","created":0,"model":MODEL,"choices":[{"index":0,"message":{"role":"assistant","content":"[MOCK] 합성 테스트 응답"},"finish_reason":"stop"}]}
