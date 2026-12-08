# AGENTS.md - تعليمات الوكلاء (Agent Instructions)

هذا الملف موجه للوكلاء الذين سيعملون على مشروع LLM Router.
يحتوي على إرشادات بناء النظام، هيكل الكود، وكيفية إضافة مزودين جدد.

---

## 📋 نظرة عامة على المشروع

**LLM Router** هي بوابة توجيه ذكية للنماذج اللغوية الكبيرة (LLM) تعمل محلياً، وتدمج جميع مزودي الذكاء الاصطناعي مع التبديل التلقائي الفوري عند انتهاء الحصة أو حدوث خطأ.

### المزودون المدعومون (مصنفون بالأولوية):

| المستوى | المزودون | الغرض |
|---------|----------|-------|
| المستوى 1 | Claude (Opus/Sonnet)، OpenAI (GPT/o-series)، Gemini Pro | القدرات القصوى والتفكير المعقد |
| المستوى 2 | DeepSeek (reasoner/chat)، Qwen Max/Coder، GLM-4، Kimi (Moonshot) | البرمجة والتحليل عالي الكفاءة |
| المستوى 3 | Gemini Flash، Groq/Cerebras، OpenRouter (مجاني) | السرعة العالية والمهام المتكررة |
| المستوى 4 | Ollama (محلي RTX 3060)، LM Studio، Ollama Server (ديل) | خط أمان محلي غير محدود |

---

## 🏗️ هيكل الكود

```
/opt/llm-router/
├── main.py              # نقطة الدخول - FastAPI server (OpenAI API compatible)
├── config/
│   └── providers.yaml   # إعدادات المزودين والنماذج
├── core/
│   ├── key_manager.py   # إدارة المفاتيح + Cooldown + تتبع الحالات
│   ├── router_engine.py # محرك التوجيه + Fallback تلقائي (< 1 sec)
│   ├── health_checker.py # فحص صحة المزودين والنماذج
│   └── usage_logger.py  # تسجيل الاستهلاك والأخطاء (JSONL)
├── tests/               # اختبارات(unit tests)
├── scripts/             # سكربتات مساعدة (install, benchmark, migrate)
├── docs/                # توثيق معماري
├── .github/workflows/   # GitHub Actions CI/CD
├── Dockerfile           # صورة Docker
├── docker-compose.yml   # تشغيل مع Ollama
├── requirements.txt     # تبعيات Python
├── pyproject.toml       # إعدادات البناء
└── .gitignore           # ملفات مستثناة من git
```

---

## 🔧 كيفية إضافة مزود جديد

### الخطوة 1: أضف المزود في `config/providers.yaml`
```yaml
provider_name:
  api_key_env: PROVIDER_API_KEY    # اسم متغير البيئة
  base_url: https://api.provider.com/v1
  models:
    - "model-1"
    - "model-2"
  priority_level: 2                # 1=أعلى، 4=أقل (محلي)
  timeout_sec: 30
  cost_per_1k_tokens: 0.001
```

### الخطوة 2: أضف المفتاح في `.env`
```env
PROVIDER_API_KEY=your-key-here
```

### الخطوة 3: إذا كان المزود يدعم تنسيق OpenAI API
سيعمل تلقائياً عبر `router_engine.py` دون تعديل كود.

### الخطوة 4: إذا كان المزود يحتاج تنسيق مخصص
أضف دالة مخصصة في `core/router_engine.py` مشابهة لدالة `_call_provider` الحالية.

---

## 🧪 كيفية تشغيل الاختبارات

```bash
# تثبيت تبعيات التطوير
pip install pytest pytest-asyncio

# تشغيل الاختبارات
pytest tests/ -v

# تشغيل مع تقرير تغطية
pytest tests/ --cov=core --cov-report=html
```

---

## 🐳 تشغيل باستخدام Docker

```bash
# بناء وتشغيل
docker-compose up -d

# عرض السجلات
docker-compose logs -f llm-router

# إيقاف
docker-compose down
```

---

## 🔐 إدارة المفاتيح السرية

**ملاحظة:** لا تقم برفع ملف `.env` إلى المستودع. استخدم `.env.example` كقالب.

لإضافة مفتاح API جديد:
1. أضفه إلى `.env` محلياً
2. أضف اسمه إلى `config/providers.yaml`
3. أعد تشغيل السيرفر

---

## 📡 نقاط النهاية (API Endpoints)

| المسار | الطريقة | الوصف |
|--------|---------|-------|
| `/` | GET | معلومات عامة عن البوابة |
| `/health` | GET | فحص صحة سريع |
| `/v1/models` | GET | قائمة جميع النماذج المتاحة |
| `/v1/chat/completions` | POST | محادثة (متوافقة مع OpenAI API) |
| `/v1/status` | GET | لوحة حالة المفاتيح والمزودين والإحصائيات |

### مثال على الطلب (curl):

```bash
curl -X POST http://127.0.0.1:4000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"مرحباً"}],"temperature":0.7}'
```

---

## 🔄 منطق التبديل التلقائي (Fallback)

1. يبدأ المحرك من المستوى 1 (أعلى أولوية)
2. إذا فشل المزود (429, 401, 402, 5xx, Timeout):
   - يتم تطبيق التبريد المؤقت (Cooldown) على المفتاح الفاشل لمدة 60 ثانية
   - ينتقل تلقائياً إلى النموذج التالي في نفس المستوى
   - إذا فشل جميع النماذج في المستوى، ينتقل للمستوى التالي
   - continues حتى المستوى 4 (النماذج المحلية) كخط أمان أخير

---

## 👥 المساهمون

- **Anwar Ali M Alalmi** - المطور الرئيسي

---

## 📄 الترخيص

MIT License - انظر ملف LICENSE للتفاصيل.