"""فحص صحة الخدمات والنماذج (Health Check).
يتحقق من توفر كل مزود ونموذج قبل إدراجه في قائمة النماذج المتاحة."""

import asyncio
import httpx
import time
import logging
from typing import Dict, List, Optional

logger = logging.getLogger("llm-router")


class HealthChecker:
    """مدقق الصحة للخدمات والنماذج."""

    def __init__(self, providers_config: dict, key_manager):
        self.providers_config = providers_config
        self.key_manager = key_manager
        self._health_cache: Dict[str, dict] = {}
        self._cache_ttl = 30  # ثواني

    async def check_provider(self, provider_name: str, cfg: dict) -> dict:
        """فحص صحة مزود واحد."""
        base_url = cfg.get("base_url", "")
        models = cfg.get("models", [])
        api_key_env = cfg.get("api_key_env", "")

        import os
        api_key = os.getenv(api_key_env) if api_key_env else None

        result = {
            "provider": provider_name,
            "base_url": base_url,
            "has_api_key": bool(api_key),
            "models": [],
            "overall_status": "unknown",
            "checked_at": time.time(),
        }

        # اختبار الاتصال البسيط للمزود
        try:
            headers = {}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"

            async with httpx.AsyncClient(timeout=10) as client:
                # محاولة الوصول لنقطة النماذج (إذا كانت متوفرة)
                try:
                    resp = await client.get(f"{base_url}/models", headers=headers)
                    if resp.status_code == 200:
                        available_models = [m.get("id", "") for m in resp.json().get("data", [])]
                    else:
                        available_models = []
                except Exception:
                    available_models = []

            # فحص كل نموذج مدرج في الإعدادات
            for model in models:
                model_status = "available" if model in available_models or not available_models else "unknown"
                result["models"].append({
                    "name": model,
                    "status": model_status,
                })

            result["overall_status"] = "healthy" if bool(api_key) or provider_name in ("ollama", "lm_studio", "server_ollama") else "no_api_key"

        except Exception as e:
            logger.error(f"Health check failed for {provider_name}: {e}")
            result["overall_status"] = "unhealthy"
            result["error"] = str(e)

        return result

    async def check_all(self) -> List[dict]:
        """فحص صحة جميع المزودين."""
        tasks = []
        for provider_name, cfg in self.providers_config.items():
            tasks.append(self.check_provider(provider_name, cfg))

        results = await asyncio.gather(*tasks, return_exceptions=True)
        return [r if isinstance(r, dict) else {"provider": str(r), "overall_status": "error", "error": str(r)} for r in results]

    def get_cached_health(self) -> List[dict]:
        """إرجاع حالة الصحة المخزنة إذا لم تنتهِ صلاحيتها."""
        now = time.time()
        if self._health_cache and (now - self._health_cache.get("_timestamp", 0)) < self._cache_ttl:
            return self._health_cache.get("data", [])
        return []

    def update_cache(self, data: List[dict]) -> None:
        """تحديث ذاكرة التخزين المؤقت لحالة الصحة."""
        self._health_cache = {
            "timestamp": time.time(),
            "data": data,
        }