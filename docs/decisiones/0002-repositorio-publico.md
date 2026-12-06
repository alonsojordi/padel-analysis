# 0002 — Repositorio público en GitHub

Fecha: 6 dic 2026 · Estado: aceptada

## Contexto
- GitHub Actions es gratuito sin límite de minutos en repositorios públicos con runners estándar; en privados, el plan Free incluye 2.000 minutos al mes. Los runners grandes se cobran siempre.
- La CI de la v0 (lint, tipos y tests sin vídeos) es ligera, pero se quiere margen para crecer (tests más pesados, varias versiones de Python).
- Objetivo a futuro: posible producto comercial.

## Decisión
Repositorio **público**, con estas condiciones:
1. **Sin licencia abierta por ahora** (`LICENSE` = todos los derechos reservados). Sin licencia se aplican los derechos de autor por defecto: nadie puede reproducir, distribuir ni crear obras derivadas. Al ser público, los Términos de Servicio de GitHub sí permiten a otros usuarios ver y hacer fork dentro de GitHub.
2. **Cero datos personales y cero material de partidos** en el repositorio (reglas en `CLAUDE.md` y comprobación automática en la CI).
3. **CI endurecida**: permisos mínimos, acciones fijadas por SHA, sin `pull_request_target`, sin secretos, solo runners estándar.
4. **Sin contribuciones externas** hasta decidir licencia (y, si se aceptan, con acuerdo de cesión de derechos).
5. Activar en GitHub: secret scanning y push protection, Dependabot alerts y security updates, protección de la rama `main` (PR + CI en verde) y aprobación obligatoria para ejecutar workflows de colaboradores externos.

## Consecuencias
- Cualquiera puede leer el código, los documentos y la hoja de ruta, incluida la competencia. Se acepta porque el valor está en el conjunto (datos propios, modelos ajustados, producto) y no en el código de la v0.
- Si más adelante se quiere ocultar, se puede pasar a privado, pero los forks y copias ya hechos seguirán existiendo.
- Antes de vender: decidir licencia (propietaria con repo privado, open core, o licencia abierta) en un nuevo ADR.
