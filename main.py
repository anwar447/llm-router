"""الخادم الرئيسي لبوابة التوجيه الموحدة (LLM Router).
يدعم معيار OpenAI API على المنفذ 4000، مع التبديل التلقائي بين المزودين."""

import asyncio
import time
import logging
import yaml
import os
from typing import List, Optional, Dict, Any
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from core.key_manager import KeyManager
from core.router_engine import RouterEngine
from core.health_checker import HealthChecker
from core.usage_logger import UsageLogger

# -------------------------------------------------------------
# تحميل متغيرات البيئة
# -------------------------------------------------------------
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("llm-router")

# -------------------------------------------------------------
# تحميل إعدادات المزودين
# -------------------------------------------------------------
CONFIG_PATH = os.getenv("PROVIDERS_CONFIG", "config/providers.yaml")
with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    PROVIDERS_CONFIG = yaml.safe_load(f)

# -------------------------------------------------------------
# تهيئة المكونات الأساسية
# -------------------------------------------------------------
key_manager = KeyManager()
for provider_name, cfg in PROVIDERS_CONFIG.items():
    api_key_env = cfg.get("api_key_env", "")
    key_manager.register_key(name=provider_name, provider=provider_name, api_key_env=api_key_env)

router_engine = RouterEngine(key_manager=key_manager, providers_config=PROVIDERS_CONFIG)
health_checker = HealthChecker(providers_config=PROVIDERS_CONFIG, key_manager=key_manager)
usage_logger = UsageLogger(log_dir="logs")

# -------------------------------------------------------------
# نماذج الطلب والاستجابة (متوافقة مع OpenAI API)
# -------------------------------------------------------------
class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    model: Optional[str] = None
    messages: List[ChatMessage]
    temperature: Optional[float] = 0.7
    max_tokens: Optional[int] = None
    stream: Optional[bool] = False


class ChatCompletionResponse(BaseModel):
    id: str
    object: str = "chat.completion"
    created: int
    model: str
    choices: List[dict]
    usage: dict


# -------------------------------------------------------------
# إنشاء تطبيق FastAPI
# -------------------------------------------------------------
app = FastAPI(
    title="Smart Multi-Provider LLM Router",
    description="بوابة التوجيه الذكي للنماذج اللغوية مع التبديل التلقائي عند الفشل",
    version="1.0.0",
)


# -------------------------------------------------------------
# نقطة النهاية الرئيسية: محادثة (متوافقة مع OpenAI)
# -------------------------------------------------------------
@app.post("/v1/chat/completions")
async def chat_completions(
    request: ChatCompletionRequest,
    authorization: Optional[str] = Header(None),
):
    """استقبال طلب محادثة وتوجيهه إلى أفضل مزود متاح مع التبديل التلقائي عند الفشل."""
    start_time = time.time()

    messages = [{"role": m.role, "content": m.content} for m in request.messages]

    try:
        result = await router_engine.route(
            messages=messages,
            temperature=request.temperature or 0.7,
            max_tokens=request.max_tokens,
        )

        # تسجيل النجاح
        usage_logger.log_request(
            model=result.model_used,
            provider=result.provider_used,
            success=True,
            latency_ms=result.total_latency_ms,
        )

        return ChatCompletionResponse(
            id=f"chatcmpl-{int(time.time())}",
            created=int(time.time()),
            model=result.model_used,
            choices=[
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": result.content},
                    "finish_reason": "stop",
                }
            ],
            usage={
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            },
        )

    except RuntimeError as e:
        # جميع المزودين فشلوا
        usage_logger.log_request(
            model="unknown",
            provider="unknown",
            success=False,
            latency_ms=(time.time() - start_time) * 1000,
            error=str(e),
        )
        raise HTTPException(status_code=503, detail=str(e))


# -------------------------------------------------------------
# قائمة النماذج المتاحة
# -------------------------------------------------------------
@app.get("/v1/models")
async def list_models():
    """إرجاع قائمة جميع النماذج المتاحة عبر جميع المزودين."""
    models = []
    for provider_name, cfg in PROVIDERS_CONFIG.items():
        for model in cfg.get("models", []):
            models.append({
                "id": model,
                "object": "model",
                "owned_by": provider_name,
            })
    return {"object": "list", "data": models}


# -------------------------------------------------------------
# لوحة حالة المزودين (Status Dashboard)
# -------------------------------------------------------------
@app.get("/v1/status")
async def status():
    """إرجاع حالة جميع المزودين والمفاتيح والإحصائيات."""
    key_statuses = key_manager.get_all_status()
    usage_stats = usage_logger.get_stats()
    health = await health_checker.check_all()
    health_checker.update_cache(health)

    return {
        "timestamp": time.time(),
        "providers": health,
        "keys": key_statuses,
        "usage_stats": usage_stats,
        "router_endpoints": [
            {
                "provider": e.provider,
                "model": e.model_name,
                "priority_level": e.priority_level,
                "base_url": e.base_url,
            }
            for e in router_engine._endpoints
        ],
    }


# -------------------------------------------------------------
# نقطة فحص الصحة البسيطة
# -------------------------------------------------------------
@app.get("/health")
async def health():
    """فحص صحي سريع للبوابة."""
    return {"status": "healthy", "service": "llm-router", "timestamp": time.time()}


# -------------------------------------------------------------
# نقطة الجذر
# -------------------------------------------------------------
@app.get("/")
async def root():
    return {
        "service": "Smart Multi-Provider LLM Router",
        "version": "1.0.0",
        "endpoints": {
            "chat": "/v1/chat/completions",
            "models": "/v1/models",
            "status": "/v1/status",
            "health": "/health",
        },
        "base_url": "http://127.0.0.1:4000",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=4000)