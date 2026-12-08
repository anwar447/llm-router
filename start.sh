#!/bin/bash
# start_llm_router.sh - تشغيل بوابة التوجيه الموحدة

set -e

ROUTER_DIR="/opt/llm-router"
cd "$ROUTER_DIR"

echo "🚀 تشغيل LLM Router..."
echo "📁 الدليل: $ROUTER_DIR"

# التحقق من وجود البيئة الافتراضية
if [ ! -d "venv" ]; then
    echo "🔧 إنشاء البيئة الافتراضية..."
    python3 -m venv venv
fi

# تفعيل البيئة الافتراضية وتثبيت المتطلبات
echo "📦 تثبيت المتطلبات..."
source venv/bin/activate
pip install -q --upgrade pip
pip install -q -r requirements.txt

# التحقق من ملف الإعدادات
if [ ! -f "config/providers.yaml" ]; then
    echo "❌ ملف config/providers.yaml غير موجود!"
    exit 1
fi

# التحقق من .env
if [ ! -f ".env" ]; then
    echo "⚠️ ملف .env غير موجود، سيتم استخدام القيم الافتراضية"
fi

# تشغيل السيرفر
echo "🌐 بدء الخادم على http://0.0.0.0:4000"
echo "📚 التوثيق: http://127.0.0.1:4000/docs"
echo "📊 لوحة الحالة: http://127.0.0.1:4000/v1/status"
echo ""

uvicorn main:app --host 0.0.0.0 --port 4000 --log-level info