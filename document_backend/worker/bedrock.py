import json
import os

import boto3


class Bedrock:
    model = "amazon.titan-embed-text-v2:0"

    def __init__(self):
        self.target = os.getenv("BEDROCK_EMBEDDING_MODEL_ARN") or os.environ["BEDROCK_EMBEDDING_MODEL_ID"]
        self.dimensions = int(os.getenv("BEDROCK_DIMENSIONS", "1024"))
        if self.target.split("/")[-1] != self.model or self.dimensions not in (256, 512, 1024):
            raise ValueError("UNSUPPORTED_MODEL")
        self.client = boto3.client("bedrock-runtime", region_name=os.environ["AWS_REGION"])

    def passage(self, content):
        body = dict(inputText=content, dimensions=self.dimensions, normalize=True)
        response = self.client.invoke_model(modelId=self.target, contentType="application/json",
                                            accept="application/json", body=json.dumps(body))
        return json.loads(response["body"].read())["embedding"]
