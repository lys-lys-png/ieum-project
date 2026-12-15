from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from app.routes.documents import router

app = FastAPI()
app.include_router(router)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "INVALID_REQUEST"}, status_code=422)


@app.get("/healthz")
def health():
    return {"status": "ok"}
