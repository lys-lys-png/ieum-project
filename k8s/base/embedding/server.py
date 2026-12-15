import os
from fastapi import FastAPI, HTTPException
from sentence_transformers import SentenceTransformer
app=FastAPI()
MODEL=os.environ["EMBEDDING_MODEL_ID"]
encoder=SentenceTransformer(os.environ.get("MODEL_PATH","/model"),device="cpu",local_files_only=True)
NORMALIZE=os.environ.get("NORMALIZE_EMBEDDINGS","true").lower()=="true"
@app.get("/healthz")
def health(): return {"status":"ok","model":MODEL,"dimension":encoder.get_sentence_embedding_dimension()}
@app.post("/v1/embeddings")
def embeddings(body:dict):
    if body.get("model")!=MODEL: raise HTTPException(400,"model mismatch")
    items=body.get("input")
    if isinstance(items,str): items=[items]
    if not isinstance(items,list) or not 1<=len(items)<=16 or not all(isinstance(x,str) and 0<len(x)<=4096 for x in items):
        raise HTTPException(400,"unsupported input")
    vectors=encoder.encode(items,normalize_embeddings=NORMALIZE).tolist()
    return {"object":"list","model":MODEL,"data":[{"object":"embedding","index":i,"embedding":v} for i,v in enumerate(vectors)]}
