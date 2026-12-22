"""CPU-only E5. Model files are provisioned before reading any documents."""
from pathlib import Path
import hashlib
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

MODEL_ID = "intfloat/multilingual-e5-small"
DIMENSIONS = 384
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
FILES = {
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    "onnx/model.onnx": "ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665",
}


def check_vector(values, dimensions=DIMENSIONS):
    vector = np.asarray(values, dtype=np.float32)
    if vector.shape != (dimensions,):
        raise ValueError("DIMENSION_MISMATCH")
    if not np.isfinite(vector).all() or abs(float(np.linalg.norm(vector)) - 1) > 1e-5:
        raise ValueError("INVALID_VECTOR")
    return vector.tolist()


class E5:
    def __init__(self, folder):
        folder = Path(folder)
        for name, digest in FILES.items():
            with (folder / Path(name).name).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError("MODEL_HASH_MISMATCH")
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.session = ort.InferenceSession(str(folder / "model.onnx"),
                                            providers=["CPUExecutionProvider"])

    def _encode(self, text):
        tokens = self.tokenizer.encode(text)
        inputs = {key: np.array([values], dtype=np.int64) for key, values in (
            ("input_ids", tokens.ids), ("attention_mask", tokens.attention_mask),
            ("token_type_ids", tokens.type_ids))}
        hidden = self.session.run(["last_hidden_state"], inputs)[0][0]
        pooled = hidden[np.asarray(tokens.attention_mask, dtype=bool)].mean(axis=0)
        return check_vector(pooled / max(float(np.linalg.norm(pooled)), 1e-12))

    def passage(self, content):
        return self._encode("passage: " + content)

    def query(self, question):
        return self._encode("query: " + question)


if __name__ == "__main__":
    # Explicit setup command only. No download fallback during inference.
    import sys
    from urllib.request import urlretrieve
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        target = folder / Path(name).name
        temp = target.with_suffix(".part")
        urlretrieve(f"https://huggingface.co/{MODEL_ID}/resolve/{REVISION}/{name}", temp)
        with temp.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("MODEL_HASH_MISMATCH")
        temp.replace(target)
