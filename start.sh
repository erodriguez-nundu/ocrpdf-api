#!/bin/bash

echo "🚀 Iniciando API de OCR..."

# Verificar si existe entorno virtual
if [ -d ".venv" ]; then
    echo "📦 Activando entorno virtual..."
    source .venv/bin/activate
else
    echo "⚠️  No se encontró entorno virtual. Creando uno..."
    python3 -m venv .venv
    source .venv/bin/activate
    echo "📦 Instalando dependencias..."
    pip install -r requirements.txt
fi

echo "🌐 Iniciando servidor en http://0.0.0.0:8000"
echo "📍 URLs de acceso:"
echo "   Local: http://127.0.0.1:8000"
echo "   Red: http://$(hostname -I | awk '{print $1}'):8000"
echo ""
echo "Presiona Ctrl+C para detener"
echo ""

python run.py
