# API de OCR para PDFs

API REST para extraer texto de archivos PDF usando FastAPI y PyMuPDF.

## 🚀 Inicio Rápido

### Opción 1: Script automático (Recomendado)
```bash
./start.sh
```

### Opción 2: Manual
```bash
# Crear entorno virtual
python3 -m venv .venv
source .venv/bin/activate  # En Windows: .venv\Scripts\activate

# Instalar dependencias
pip install -r requirements.txt

# Ejecutar
python run.py
```

## 🌐 Acceso en Red

La aplicación se expone automáticamente en todas las interfaces de red:

- **Local**: http://127.0.0.1:8000
- **Red LAN**: http://[TU_IP]:8000
- **Todas las interfaces**: http://0.0.0.0:8000

## 📋 Endpoints

### POST /pdf-to-text
Envía un PDF y recibe el texto extraído.

**Parámetros:**
- `file`: Archivo PDF (máximo 25MB, máximo 200 páginas)

**Respuesta:**
```json
{
  "text": "Texto extraído del PDF..."
}
```

### GET /
Información del estado de la API y URLs de acceso.

## 🐳 Docker

```bash
# Construir imagen
docker build -t ocr-api .

# Ejecutar contenedor
docker run -p 8000:8000 ocr-api
```

## ⚙️ Variables de Entorno

- `HOST`: Host de escucha (default: 0.0.0.0)
- `PORT`: Puerto de escucha (default: 8000)

## 🔧 Desarrollo

La aplicación incluye:
- Recarga automática en desarrollo
- Logs detallados
- CORS habilitado
- Validación de archivos
- Manejo de errores

## 📝 Notas

- **CORS**: Habilitado para todos los orígenes en desarrollo
- **Tamaño máximo**: 25MB por archivo
- **Páginas máximas**: 200 páginas por PDF
- **Formato**: Solo archivos PDF válidos
