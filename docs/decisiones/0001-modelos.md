# 0001 — ¿Partir de un proyecto open source o hacerlo propio?

Fecha: 6 dic 2026 · Estado: aceptada (a confirmar con los resultados de la v0)

## Contexto
- Queremos poder modificarlo todo y, en el futuro, quizá venderlo.
- Cámara: móvil en trípode detrás del cristal, a 1-2 m de altura.
- Hardware: portátil Windows sin GPU. Presupuesto 0 €. Todo en local.

## Opciones evaluadas
| Opción | Licencia | Encaje | Problema |
|---|---|---|---|
| Fork de padel_analytics (Joao-M-Silva) | CC BY-NC-SA 4.0 | Funcionalidad parecida (posiciones, mapas de calor, tasa de error) | No comercial: impide venderlo. Pide ≥ 8 GB de VRAM y cámara fija. |
| Fork de Padex (rondo-labs) | GPLv3 + Ultralytics YOLO (AGPL-3.0) | Pipeline completo (puntos, ganadores/errores, informes) | Alfa (0.1.0), pensado para retransmisiones de TV. Copyleft: vender en cerrado exige licencia Enterprise de Ultralytics. |
| Todo desde cero (incluidos modelos) | Propia | Control total | Meses de trabajo y miles de imágenes etiquetadas solo para igualar lo que ya existe. |
| **Híbrido: pipeline propio + modelos con licencia permisiva + ajuste fino con datos propios** | Apache 2.0 / MIT | Control total de la lógica y libertad de licencia | Hay que etiquetar algo de material propio. |

## Decisión: híbrido
1. **Código propio** para todo lo que da valor: orquestación, calibración, lógica de puntos, golpes y métricas, revisión, informes y app.
2. **Modelos de terceros como piezas intercambiables**, solo con licencia permisiva:
   - Detección de jugadores (y quizá bola): RF-DETR, tamaños Nano/Small/Medium/Large (Apache 2.0); alternativa YOLOX/RTMDet vía `rtmlib` (Apache 2.0).
   - Seguimiento de bola: TrackNetV3 (MIT, verificar LICENSE).
   - Pose (v2-v3): RTMPose vía `rtmlib` (Apache 2.0, funciona en CPU con ONNX Runtime).
   - Se evita Ultralytics YOLO por la AGPL-3.0.
3. **Proyectos de referencia** (leer ideas, no copiar código): padel_analytics y Padex.
4. **Datos:** PadelTracker100 (CC BY 4.0) para preentrenar. Su cámara es de retransmisión (7,6 m de altura, 15,5 m detrás del cristal), muy distinta a la nuestra, así que habrá que ajustar con fotogramas propios.
5. **Bucle de mejora:** cada corrección en la pantalla de Revisión se guarda como dato etiquetado para reentrenar.
6. **Abstracción:** cada modelo detrás de una interfaz (`PlayerDetector`, `Tracker`, `BallTracker`, `PoseEstimator`) para poder cambiarlo sin tocar el resto.

## Riesgos abiertos
- **Entrenar sin GPU:** la inferencia en CPU es viable; el ajuste fino en CPU es muy lento. Opciones: GPU gratuita en la nube (exige subir fotogramas, choca con "nada sale del ordenador"), entrenar en CPU de noche o usar un PC con GPU prestado. Decidir tras la v0.
- **Bola desde el fondo a 1-2 m de altura:** es la parte con más riesgo; medirla en la v0.
- Revisar la licencia de cada peso concreto antes de usarlo (algunos tamaños de RF-DETR están bajo la Roboflow PML 1.0, no Apache 2.0).
