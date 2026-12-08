"""محرك التوجيه والتبديل التلقائي بين مزودي النماذج.
يعمل على OpenAI API specification ويدعم تبديل فوري (< 1 ثانية) عند الفشل أو انتهاء الحصة."""

import asyncio
import time
import httpx
import json
import logging
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass

from core.key_manager import KeyManager, KeyStatus

logger = logging.getLogger("llm-router")


@dataclass
class ModelEndpoint:
    """نقطة نهاية لنموذج معين مع مزوده."""
    provider: str
    model_name: str
    base_url: str
    priority_level: int  # 1 = أعلى أولوية، 4 = أقل أولوية (الLocal)
    cost_per_1k_tokens: float
    timeout_sec: int = 30


@dataclass
class RouterResult:
    """نتيجة طلب التوجيه."""
    content: str
    model_used: str
    provider_used: str
    attempts: int
    total_latency_ms: float
    fallback_occurred: bool


class RouterEngine:
    """محرك التوجيه المركزي. يدير قائمة النماذج المرتبة بالأولوية,
    ويقوم بالتبديل التلقائي إلى النموذج التالي عند حدوث خطأ أو انتهاء الحصة."""

    # رموز حالة HTTP التي تستدعي التبديل الفوري
    FALLBACK_STATUS_CODES = {401, 402, 429, 500, 502, 503, 504}

    def __init__(self, key_manager: KeyManager, providers_config: dict):
        self.key_manager = key_manager
        self.providers_config = providers_config
        self._endpoints: List[ModelEndpoint] = []
        self._build_endpoints()
        self._lock = asyncio.Lock()

    def _build_endpoints(self) -> None:
        """بناء قائمة نقاط النهاية من ملف الإعدادات، مرتبة حسب الأولوية."""
        for provider_name, cfg in self.providers_config.items():
            base_url = cfg.get("base_url", "")
            models = cfg.get("models", [])
            priority = cfg.get("priority_level", 99)
            cost = cfg.get("cost_per_1k_tokens", 0.0)
            timeout = cfg.get("timeout_sec", 30)

            for model in models:
                self._endpoints.append(ModelEndpoint(
                    provider=provider_name,
                    model_name=model,
                    base_url=base_url,
                    priority_level=priority,
                    cost_per_1k_tokens=cost,
                    timeout_sec=timeout,
                ))

        # ترتيب حسب الأولوية (الأقل رقمًا = أولوية أعلى)
        self._endpoints.sort(key=lambda e: e.priority_level)

    def _get_endpoints_by_level(self, level: int) -> List[ModelEndpoint]:
        """إرجاع جميع نقاط النهاية لمستوى أولوية معين."""
        return [e for e in self._endpoints if e.priority_level == level]

    async def _call_provider(
        self,
        endpoint: ModelEndpoint,
        key: KeyStatus,
        messages: List[dict],
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        timeout_sec: int = 30,
    ) -> Tuple[bool, Optional[str], Optional[str]]:
        """إجراء استدعاء واحد لمزود واحد.
        يعيد (نجاح، المحتوى، رسالة الخطأ).
        يدعم تنسيق OpenAI API للمزودين المتوافقة."""
        try:
            headers = {
                "Authorization": f"Bearer {key.api_key}",
                "Content-Type": "application/json",
            }

            payload = {
                "model": endpoint.model_name,
                "messages": messages,
                "temperature": temperature,
                "stream": False,
            }
            if max_tokens:
                payload["max_tokens"] = max_tokens

            async with httpx.AsyncClient(timeout=timeout_sec) as client:
                # المزودون المتوافقون مع OpenAI API يستخدمون المسار /v1/chat/completions
                url = f"{endpoint.base_url.rstrip('/')}/v1/chat/completions"
                response = await client.post(
                    url,
                    headers=headers,
                    json=payload,
                )

                if response.status_code in self.FALLBACK_STATUS_CODES:
                    error_msg = f"HTTP {response.status_code}: {response.text[:200]}"
                    logger.warning(f"Fallback triggered for {endpoint.provider}/{endpoint.model_name}: {error_msg}")
                    return False, None, error_msg

                response.raise_for_status()
                data = response.json()
                content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                return True, content, None

        except httpx.TimeoutException as e:
            return False, None, f"Timeout: {str(e)}"
        except httpx.HTTPStatusError as e:
            return False, None, f"HTTP {e.response.status_code}: {str(e)}"
        except Exception as e:
            return False, None, f"Error: {str(e)}"

    async def route(
        self,
        messages: List[dict],
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        preferred_level: Optional[int] = None,
    ) -> RouterResult:
        """توجيه الطلب عبر النماذج مع التبديل التلقائي عند الفشل.

        Args:
            messages: رسائل المحادثة بتنسيق OpenAI
            temperature: درجة الإبداع (0-1)
            max_tokens: الحد الأقصى للرموز المولدة
            preferred_level: مستوى أولوية مفضل (1-4) أو None للتجربة من الأعلى

        Returns:
            RouterResult يحتوي على الاستجابة والمزود المستخدم وعدد المحاولات
        """
        start_time = time.time()
        attempts = 0
        fallback_occurred = False

        # تحديد مستويات الأولوية للتجربة
        levels_to_try = [preferred_level] if preferred_level else [1, 2, 3, 4]

        for level in levels_to_try:
            endpoints = self._get_endpoints_by_level(level)
            if not endpoints:
                continue

            for endpoint in endpoints:
                attempts += 1

                # الحصول على مفتاح متاح لهذا المزود
                key = self.key_manager.get_available_key(endpoint.provider)
                if not key:
                    logger.warning(f"No available key for {endpoint.provider}, skipping")
                    fallback_occurred = True
                    continue

                # محاولة الاستدعاء
                success, content, error = await self._call_provider(
                    endpoint=endpoint,
                    key=key,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout_sec=endpoint.timeout_sec if hasattr(endpoint, 'timeout_sec') else 30,
                )

                if success and content:
                    self.key_manager.mark_success(key.name)
                    total_latency = (time.time() - start_time) * 1000
                    return RouterResult(
                        content=content,
                        model_used=endpoint.model_name,
                        provider_used=endpoint.provider,
                        attempts=attempts,
                        total_latency_ms=total_latency,
                        fallback_occurred=fallback_occurred,
                    )

                # فشل - تطبيق التبريد والانتقال للنموذج التالي
                self.key_manager.mark_failure(key.name, error, cooldown_sec=60)
                fallback_occurred = True
                logger.info(f"Falling back from {endpoint.provider}/{endpoint.model_name}: {error}")

        # جميع المحاولات فشلت
        total_latency = (time.time() - start_time) * 1000
        raise RuntimeError(f"جميع المزودين فشلوا بعد {attempts} محاولة")