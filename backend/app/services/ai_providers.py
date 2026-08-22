# app/services/ai_providers.py
# AI 供应商封装：Embedding / Reranker / LLM 构建工厂
import logging
import time
from typing import List

import httpx
from langchain_core.embeddings import Embeddings
from langchain_openai import ChatOpenAI

from app.core.config import settings
from app.core.constants import AIModelConstants
from app.services.config_service import ConfigService

logger = logging.getLogger("AIProviders")


class AliyunEmbeddingWrapper(Embeddings):
    def __init__(self, model, api_key, base_url):
        self.model, self.api_key = model, api_key
        self.url = base_url.replace(AIModelConstants.COMPATIBLE_MODE_PATH, AIModelConstants.ALIYUN_EMBEDDING_PATH)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        results = []
        limits = httpx.Limits(max_keepalive_connections=5, max_connections=10)
        with httpx.Client(timeout=120.0, limits=limits) as client:
            for i in range(0, len(texts), 15):
                batch = [str(t) for t in texts[i: i + 15]]
                payload = {"model": self.model, "input": batch}
                headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

                max_retries = 3
                for attempt in range(max_retries):
                    try:
                        resp = client.post(self.url, json=payload, headers=headers)
                        if resp.status_code != 200:
                            raise Exception(f"Embedding API Error: {resp.status_code} - {resp.text}")
                        data = resp.json()
                        results.extend([item["embedding"] for item in data["data"]])
                        break
                    except Exception as e:
                        logger.warning(f"⚠️ 阿里云 Embedding 请求断开 (尝试 {attempt + 1}/{max_retries}): {e}")
                        if attempt == max_retries - 1:
                            raise Exception(f"Embedding 最终失败: {e}")
                        time.sleep(2)

                time.sleep(0.5)

        return results

    def embed_query(self, text: str) -> List[float]:
        return self.embed_documents([text])[0]


class AliyunReranker:
    def __init__(self, api_key, base_url=None):
        self.api_key = api_key
        self.url = AIModelConstants.ALIYUN_RERANK_URL

    def rerank(self, query: str, documents: List[str], top_n: int = 10) -> List[dict]:
        payload = {
            "model": AIModelConstants.DEFAULT_RERANK_MODEL,
            "input": {"query": query, "documents": documents},
            "parameters": {"return_documents": False, "top_n": top_n}
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(self.url, json=payload, headers=headers)

            if resp.status_code == 200:
                data = resp.json()
                if "output" in data and "results" in data["output"]:
                    return data["output"]["results"]
                return []
            logger.error(f"Rerank API Error: {resp.text}")
            return []
        except Exception as e:
            logger.error(f"Rerank Exception: {e}")
            return []


def resolve_llm_params(db, current_user=None):
    """统一解析 LLM 连接参数：全局配置 + 用户 BYOK 覆盖"""
    llm_cfg = ConfigService.get_active_config(db, "llm")
    if not llm_cfg:
        raise Exception("LLM 配置缺失")

    user_prefs = current_user.ai_preferences if (current_user and current_user.ai_preferences) else {}
    model = user_prefs.get("llm_model") or llm_cfg.model_name
    api_key = user_prefs.get("llm_key") or llm_cfg.api_key
    base_url = llm_cfg.base_url or settings.OPENAI_BASE_URL
    if not base_url and "deepseek" in model.lower():
        base_url = AIModelConstants.DEEPSEEK_BASE_URL
    return model, api_key, base_url


def build_chat_llm(db, current_user=None, temperature=0.3, streaming=True) -> ChatOpenAI:
    model, api_key, base_url = resolve_llm_params(db, current_user)
    return ChatOpenAI(
        model=model,
        openai_api_key=api_key,
        openai_api_base=base_url,
        temperature=temperature,
        streaming=streaming
    )
