# Dockerfile

FROM python:3.11-slim

WORKDIR /app

# تثبيت متطلبات النظام
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# نسخ ملفات المتطلبات أولاً للاستفادة من طبقة Docker cache
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# نسخ الكود
COPY . .

# إنشاء مجلد السجلات
RUN mkdir -p logs

# تعريض المنفذ
EXPOSE 4000

# متغيرات البيئة الافتراضية
ENV PROVIDERS_CONFIG=config/providers.yaml
ENV PYTHONUNBUFFERED=1

# 명령 التشغيل
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "4000", "--workers", "4"]