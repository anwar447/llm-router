"""تسجيل الاستهلاك والأخطاء (Logging & Monitoring).
يسجل كل طلب، مزود، نموذج، نتيجة، زمن الاستجابة، والأخطاء لتحليل الأداء."""

import json
import time
import threading
from datetime import datetime
from typing import List, Dict, Optional
from pathlib import Path


class UsageLogger:
    """مسجل الاستخدام والأ_errors."""

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.requests_log = self.log_dir / "requests.jsonl"
        self.errors_log = self.log_dir / "errors.jsonl"
        self.stats_lock = threading.RLock()

        # إحصائيات في الذاكرة
        self._stats: Dict[str, dict] = {}
        self._provider_stats: Dict[str, dict] = {}

    def log_request(
        self,
        model: str,
        provider: str,
        success: bool,
        latency_ms: float,
        tokens_in: Optional[int] = None,
        tokens_out: Optional[int] = None,
        error: Optional[str] = None,
    ) -> None:
        """تسجيل طلب واحد."""
        entry = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "model": model,
            "provider": provider,
            "success": success,
            "latency_ms": round(latency_ms, 2),
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "error": error,
        }

        # كتابة إلى ملف السجل
        log_file = self.requests_log if success else self.errors_log
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

        # تحديث الإحصائيات في الذاكرة
        with self.stats_lock:
            key = f"{provider}:{model}"
            if key not in self._stats:
                self._stats[key] = {
                    "provider": provider,
                    "model": model,
                    "total_requests": 0,
                    "successful": 0,
                    "failed": 0,
                    "total_latency_ms": 0.0,
                }
            s = self._stats[key]
            s["total_requests"] += 1
            if success:
                s["successful"] += 1
            else:
                s["failed"] += 1
            s["total_latency_ms"] += latency_ms

    def get_stats(self) -> List[dict]:
        """إرجاع الإحصائيات المجمعة."""
        with self.stats_lock:
            result = []
            for key, s in self._stats.items():
                avg_latency = s["total_latency_ms"] / s["total_requests"] if s["total_requests"] > 0 else 0
                result.append({
                    "provider": s["provider"],
                    "model": s["model"],
                    "total_requests": s["total_requests"],
                    "successful": s["successful"],
                    "failed": s["failed"],
                    "success_rate": round(s["successful"] / s["total_requests"] * 100, 2) if s["total_requests"] > 0 else 0,
                    "avg_latency_ms": round(avg_latency, 2),
                })
            # ترتيب حسب عدد الطلبات التنازلي
            result.sort(key=lambda x: x["total_requests"], reverse=True)
            return result

    def get_recent_errors(self, limit: int = 50) -> List[dict]:
        """إرجاع أحدث الأخطاء المسجلة."""
        errors = []
        if self.errors_log.exists():
            with open(self.errors_log, "r", encoding="utf-8") as f:
                lines = f.readlines()
                for line in lines[-limit:]:
                    errors.append(json.loads(line.strip()))
        return errors