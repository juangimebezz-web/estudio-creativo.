# API privada de Estudio Creativo

Este directorio es un servicio web independiente para Render. No cambia el sitio estático existente.

## Crear el servicio en Render (cuando se autorice el despliegue)

- New + → Web Service
- Repositorio: `juangimebezz-web/estudio-creativo.`
- Branch: `feature/estudio-creativo-proxy`
- Root Directory: `api`
- Runtime: Python
- Build Command: `pip install -r requirements.txt`
- Start Command: `gunicorn app:app`
- Plan: Free (si está disponible en la cuenta)

## Variables privadas del servicio proxy

- `ESTUDIO_ACCESS_CODE`: una clave de acceso larga, aleatoria y privada que se entrega al administrador. No se incluye en GitHub ni en el navegador.
- `ESTUDIO_CREATIVO_LLOS_TOKEN`: mismo valor secreto configurado en el servicio LLOS para `ESTUDIO_CREATIVO_LLOS_TOKEN`.
- `LLOS_API_URL`: `https://llos-personal.onrender.com/api/estudio-creativo/generar`
- `ALLOWED_ORIGINS`: `https://estudio-creativo-y0gv.onrender.com`

## Variables privadas que también deben configurarse en LLOS

- `ESTUDIO_CREATIVO_LLOS_TOKEN`: mismo token compartido con el proxy.
- `ESTUDIO_CREATIVO_ALLOWED_ORIGINS`: `https://estudio-creativo-y0gv.onrender.com`

No configurar ni pegar secretos en el frontend o en GitHub.

## Comprobación

- `GET /health` devuelve sólo el estado general del proxy.
- `POST /api/estudio-creativo/generar` requiere origen permitido y clave privada de acceso.
- El proxy valida el brief y reenvía a LLOS con un token server-side.
- No publica, no envía mensajes, no modifica datos de negocio y no compra anuncios.

El proxy y LLOS todavía necesitan configuración de variables privadas y despliegue antes de que la IA real funcione. Este repositorio no despliega nada automáticamente.
