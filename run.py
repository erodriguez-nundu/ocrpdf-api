#!/usr/bin/env python3
"""
Script de inicio para la API de OCR
"""
import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",  # Expone en todas las interfaces de red
        port=8000,
        reload=True,      # Recarga automática en desarrollo
        log_level="info"
    )
