"""اختبارات وحدة لمدير المفاتيح."""

import time
import pytest
from core.key_manager import KeyManager, KeyStatus


class TestKeyManager:
    """اختبارات KeyManager."""

    def setup_method(self):
        """إعداد قبل كل اختبار."""
        self.km = KeyManager()

    def test_register_cloud_key(self):
        """تسجيل مفتاح سحابي."""
        self.km.register_key("test-openai", "openai", "OPENAI_API_KEY")
        key = self.km._keys["test-openai"]
        assert key.provider == "openai"
        assert key.api_key is None  # لا يوجد في env
        assert key.is_available is False

    def test_register_local_key(self):
        """تسجيل مفتاح محلي (Ollama)."""
        self.km.register_key("test-ollama", "ollama", "")
        key = self.km._keys["test-ollama"]
        assert key.provider == "ollama"
        assert key.api_key is None
        assert key.is_available is True  # محلي دائماً متاح

    def test_get_available_key_cloud_no_key(self):
        """المزود السحابي بدون مفتاح لا يُرجع."""
        self.km.register_key("test-openai", "openai", "OPENAI_API_KEY")
        assert self.km.get_available_key("openai") is None

    def test_get_available_key_local(self):
        """المزود المحلي يُرجع بدون مفتاح."""
        self.km.register_key("test-ollama", "ollama", "")
        key = self.km.get_available_key("ollama")
        assert key is not None
        assert key.provider == "ollama"

    def test_mark_success(self):
        """تسجيل نجاح."""
        self.km.register_key("test-ollama", "ollama", "")
        key = self.km.get_available_key("ollama")
        self.km.mark_success(key.name)
        assert key.success_count == 1
        assert key.total_requests == 1

    def test_mark_failure_triggers_cooldown(self):
        """الفشل يفعل التبريد."""
        self.km.register_key("test-ollama", "ollama", "")
        key = self.km.get_available_key("ollama")
        self.km.mark_failure(key.name, "Rate limit", cooldown_sec=1)
        assert key.is_available is False
        assert key.cooldown_until > time.time()

    def test_cooldown_expires(self):
        """انتهاء التبريد يعيد المفتاح."""
        self.km.register_key("test-ollama", "ollama", "")
        key = self.km.get_available_key("ollama")
        self.km.mark_failure(key.name, "Rate limit", cooldown_sec=0)
        # إجبار انتهاء التبريد
        key.cooldown_until = time.time() - 1
        self.km.release_cooldown(key.name)
        assert key.is_available is True