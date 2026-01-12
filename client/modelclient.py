from typing import Optional
from openai import OpenAI
import os
import pdb
import http.client
import json
import logging

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)
    
AVALIABLE_MODELS = [
    "gpt-5"
]
o3_mini_API_KEY = ""
gpt_5_API_KEY = "sk-LR8zmV836K35iCj6pLFlHayfQJQQTy1vMtKBH0CfZ0IeQD1o"
BASE_URL = "https://chrisapius.top/v1"

class BaseClient:
    def __init__(self, api_key: Optional[str] = None, base_url: str = BASE_URL, model: str = ""):
        
        self.models = AVALIABLE_MODELS
        if model in self.models:
            self.model = model
        else:
            raise ValueError(f"Model {model} is not available.")
        # Prefer explicitly provided key; otherwise load from environment
        if api_key:
            self.api_key = api_key
        else:
            env_map = {
                "o3-mini": o3_mini_API_KEY,
                "gpt-5": gpt_5_API_KEY,
            }
            # Try model-specific env var first, then fall back to OPENAI_API_KEY
            self.api_key = env_map.get(model, "")
            if not self.api_key:
                raise ValueError("API key not provided and not found in environment variables.")
        self.base_url = base_url
        self.client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url
        )

    def get_models(self):
        try:
            return self.client.models.list()
        except Exception:
            # Fallback to locally known models if remote listing is unavailable
            return self.models


class gpt5Client(BaseClient):
    def __init__(self):
        super().__init__(model = "gpt-5")

    def get_sdk_client(self) -> OpenAI:
        """
        暴露底层的 OpenAI SDK 客户端，方便外部直接调用 files / responses 等接口。
        """
        return self.client
        

    def get_response(self, prompt: list, reasoning_effort: str = "minimal"):
        
        try:    
            r = self.client.responses.create(
                model= "gpt-5",
                reasoning= {"effort": reasoning_effort}, # type: ignore[arg-type]
                input= prompt
            )
            
            
        except Exception as e:
            print(f"Error during API call: {e}")
            r = None
            
        return r
    
    def process_response(self, response):
        pdb.set_trace()
        print(response.output_text)

def get_client(model: str = ""):
    if model == "gpt-5":
        return gpt5Client()
    else:   
        raise ValueError(f"Model {model} is not supported.")
        
    