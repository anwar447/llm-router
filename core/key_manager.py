"""إدارة مفاتيح API: تخزين، استرجاع، آلية التبريد (Cooldown)، وتتبع حالة كل مفتاح."""

import os
import time
import threading
from dataclasses import dataclass, field
from typing import Dict, Optional, List
from collections import defaultdict


@dataclass
class KeyStatus:
    """حالة مفتاح API واحد."""
    name: str
    provider: str
    api_key: Optional[str]
    is_available: bool = True
    cooldown_until: float = 0.0
    success_count: int = 0
    failure_count: int = 0
    last_error: Optional[str] = None
    last_error_time: Optional[float] = None
    total_requests: int = 0
    lock: threading.RLock = field(default_factory=threading.RLock)


class KeyManager:
    """مدير المفاتيح المركزي. يتعامل مع:
    - تحميل المفاتيح من متغيرات البيئة (env)
    - آلية التبريد المؤقت للمفاتيح التي وصلت للحد الأقصى
    - تتبع النجاح والفشل لكل مفتاح
    - توفّر المفتاح للاستخدام"""

    def __init__(self):
        self._keys: Dict[str, KeyStatus] = {}
        self._lock = threading.RLock()

    # المزودين المحليين الذين لا يحتاجون مفتاح API
    LOCAL_PROVIDERS = {"ollama", "lm_studio", "server_ollama"}

    def register_key(self, name: str, provider: str, api_key_env: str) -> None:
        """تسجيل مفتاح جديد من متغير البيئة."""
        is_local = provider in self.LOCAL_PROVIDERS
        api_key = os.getenv(api_key_env) if api_key_env else None
        
        # للمزودين المحليين: متاح دائماً حتى بدون مفتاح
        # للمزودين السحابيين: يحتاج مفتاح API صالح
        available = True if is_local else (api_key is not None and len(api_key) > 0)
        
        with self._lock:
            self._keys[name] = KeyStatus(
                name=name,
                provider=provider,
                api_key=api_key,
                is_available=available,
            )

    def get_available_key(self, provider: str) -> Optional[KeyStatus]:
        """إرجاع أول مفتاح متاح للمزود المطلوب، أو None إذا لم يكن هناك أي مفتاح متاح."""
        now = time.time()
        is_local = provider in self.LOCAL_PROVIDERS
        
        with self._lock:
            for key in self._keys.values():
                if key.provider != provider:
                    continue
                # للمزودين المحليين: لا نحتاج مفتاح API
                # للمزودين السحابيين: يجب أن يكون هناك مفتاح
                if not is_local and not key.api_key:
                    continue
                if key.cooldown_until > now:
                    continue  # لا يزال في فترة التبريد
                if not key.is_available:
                    continue
                return key
        return None

    def mark_success(self, key_name: str) -> None:
        """تسجيل طلب ناجح للمفتاح."""
        with self._lock:
            key = self._keys.get(key_name)
            if key:
                key.success_count += 1
                key.total_requests += 1

    def mark_failure(self, key_name: str, error: str, cooldown_sec: int = 60) -> None:
        """تسجيل فشل وتفعيل التبريد المؤقت للمفتاح."""
        now = time.time()
        with self._lock:
            key = self._keys.get(key_name)
            if key:
                key.failure_count += 1
                key.total_requests += 1
                key.last_error = error
                key.last_error_time = now
                key.cooldown_until = now + cooldown_sec
                key.is_available = False

    def release_cooldown(self, key_name: str) -> None:
        """إعادة المفتاح إلى الحالة المتاحة بعد انتهاء فترة التبريد."""
        now = time.time()
        with self._lock:
            key = self._keys.get(key_name)
            if key and key.cooldown_until <= now:
                key.is_available = True
                key.cooldown_until = 0.0

    def get_all_status(self) -> List[dict]:
        """إرجاع حالة جميع المفاتيح للوحة المراقبة."""
        now = time.time()
        result = []
        with self._lock:
            for key in self._keys.values():
                result.append({
                    "name": key.name,
                    "provider": key.provider,
                    "has_key": bool(key.api_key),
                    "available": key.is_available,
                    "cooldown_remaining": max(0, int(key.cooldown_until - now)),
                    "success_count": key.success_count,
                    "failure_count": key.failure_count,
                    "total_requests": key.total_requests,
                    "last_error": key.last_error,
                })
        return result