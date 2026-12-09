# Componentes de terceros

Registra aquí cada dependencia y cada peso de modelo antes de usarlo. Comprueba la licencia en su fuente oficial (repositorio o PyPI), no en copias. Incluye las dependencias transitivas que resuelve `uv.lock`.

## Dependencias de ejecución
Se distribuyen con la aplicación. Solo licencias permitidas en `CLAUDE.md`.

| Componente | Versión | Licencia | Fuente | Uso | Verificado |
|---|---|---|---|---|---|
| pydantic | 2.14.4 | MIT | https://github.com/pydantic/pydantic | Esquemas de datos y validación de `padel.toml` | 6 dic 2026 |
| pydantic-core | 2.50.5 | MIT | https://github.com/pydantic/pydantic/tree/main/pydantic-core | Dependencia de pydantic | 6 dic 2026 |
| annotated-types | 0.8.0 | MIT | https://github.com/annotated-types/annotated-types | Dependencia de pydantic | 6 dic 2026 |
| typing-inspection | 0.4.5 | MIT | https://github.com/pydantic/typing-inspection | Dependencia de pydantic | 6 dic 2026 |
| typing-extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions | Dependencia de pydantic | 6 dic 2026 |
| typer | 0.29.3 | MIT | https://github.com/fastapi/typer | CLI | 6 dic 2026 |
| annotated-doc | 0.0.7 | MIT | https://github.com/fastapi/annotated-doc | Dependencia de typer | 6 dic 2026 |
| rich | 15.0.0 | MIT | https://github.com/Textualize/rich | Barras de progreso con tiempo restante; también dependencia de typer | 6 dic 2026 |
| markdown-it-py | 4.3.0 | MIT | https://github.com/executablebooks/markdown-it-py | Dependencia de rich | 6 dic 2026 |
| mdurl | 0.1.2 | MIT | https://github.com/executablebooks/mdurl | Dependencia de markdown-it-py | 6 dic 2026 |
| pygments | 2.21.0 | BSD-2-Clause | https://github.com/pygments/pygments | Dependencia de rich | 6 dic 2026 |
| shellingham | 1.5.4 | ISC | https://github.com/sarugaku/shellingham | Dependencia de typer | 6 dic 2026 |
| colorama | 0.4.6 | BSD-3-Clause | https://github.com/tartley/colorama | Dependencia de typer y pytest en Windows | 6 dic 2026 |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND CC0-1.0 (componentes incluidos; la rueda añade OpenBLAS, BSD-3-Clause) | https://github.com/numpy/numpy | Cálculo numérico (homografías, máscaras) | 6 dic 2026 |
| opencv-python | 5.1.0.95 | Apache-2.0 (OpenCV) + MIT (empaquetado). La rueda incluye como bibliotecas dinámicas separadas FFmpeg (LGPL-2.1) y otras (ver LICENSE-3RD-PARTY.txt) | https://github.com/opencv/opencv-python | Lectura de vídeo, homografía, ventana de calibración | 6 dic 2026 |
| onnxruntime | 1.32.0 | MIT | https://github.com/microsoft/onnxruntime | Inferencia de los detectores en CPU | 6 dic 2026 |
| protobuf | 7.36.2 | BSD-3-Clause | https://github.com/protocolbuffers/protobuf | Dependencia de onnxruntime | 6 dic 2026 |
| flatbuffers | 25.12.19 | Apache-2.0 | https://github.com/google/flatbuffers | Dependencia de onnxruntime | 6 dic 2026 |
| openvino | 2026.5.0 | Apache-2.0 (comprobado en los metadatos del paquete; incluye `licensing/runtime-third-party-programs.txt`) | https://github.com/openvinotoolkit/openvino | Detector en la gráfica integrada de Intel, a la vez que el procesador (T-84, ADR 0007). Solo se usa el runtime | 8 dic 2026 |
| openvino-telemetry | 2026.5.1 | Apache-2.0 | https://github.com/openvinotoolkit/telemetry | Dependencia obligatoria de openvino. Solo la usan sus herramientas de conversión, que la app no importa (un test lo comprueba): no se envía nada | 8 dic 2026 |

## Herramientas solo de desarrollo
No se distribuyen con la aplicación. Además de las licencias permitidas, aquí se acepta **MPL-2.0** (decisión del 6 dic 2026, ver `CLAUDE.md`).

| Componente | Versión | Licencia | Fuente | Uso | Verificado |
|---|---|---|---|---|---|
| uv / uv_build | 0.11 / 0.13 | MIT OR Apache-2.0 | https://github.com/astral-sh/uv | Entorno, dependencias y backend de construcción | 6 dic 2026 |
| ruff | 0.17.6 | MIT | https://github.com/astral-sh/ruff | Lint y formato | 6 dic 2026 |
| mypy | 2.4.1 | MIT | https://github.com/python/mypy | Tipos (`--strict`) | 6 dic 2026 |
| mypy-extensions | 1.2.0 | MIT | https://github.com/python/mypy_extensions | Dependencia de mypy | 6 dic 2026 |
| librt | 0.17.0 | MIT | https://pypi.org/project/librt/ | Dependencia de mypy | 6 dic 2026 |
| ast-serialize | 0.13.1 | MIT | https://pypi.org/project/ast-serialize/ | Dependencia de mypy | 6 dic 2026 |
| pathspec | 1.1.1 | **MPL-2.0** | https://github.com/cpburnz/python-pathspec | Dependencia de mypy | 6 dic 2026 |
| pytest | 9.2.0 | MIT | https://github.com/pytest-dev/pytest | Tests | 6 dic 2026 |
| pluggy | 1.7.0 | MIT | https://github.com/pytest-dev/pluggy | Dependencia de pytest | 6 dic 2026 |
| iniconfig | 2.3.1 | MIT | https://github.com/pytest-dev/iniconfig | Dependencia de pytest | 6 dic 2026 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging | Dependencia de pytest | 6 dic 2026 |

## Herramientas externas (no enlazadas)
| Componente | Licencia | Fuente | Uso |
|---|---|---|---|
| FFmpeg / ffprobe | LGPL-2.1+ (binario externo en el PATH) | https://ffmpeg.org/legal.html | Metadatos, proxies y clips (desde T-10) |

## Acciones de GitHub (CI)
| Acción | Versión (SHA fijado en el workflow) | Licencia | Fuente |
|---|---|---|---|
| actions/checkout | v7.0.1 (`3d3c42e5aac5ba805825da76410c181273ba90b1`) | MIT | https://github.com/actions/checkout |
| astral-sh/setup-uv | v10.4.2 (`36300bab3f61b84e19f32b6bd26b7897f3c7e951`) | MIT | https://github.com/astral-sh/setup-uv |

## Pesos de modelos
Ver el registro en `src/padel/models/registry.py`. Cada peso se añade aquí también.

| Peso | Versión | Licencia | Fuente | Uso | Verificado |
|---|---|---|---|---|---|
| yolox-s (ONNX) | 0.1.1rc0 | Apache-2.0 (repositorio; la página no indica otra licencia para los pesos) | https://github.com/Megvii-BaseDetection/YOLOX | Candidato de detector (banco T-04) | 6 dic 2026 |
| yolox-tiny (ONNX) | 0.1.1rc0 | Apache-2.0 (ídem) | https://github.com/Megvii-BaseDetection/YOLOX | Candidato de detector (banco T-04) | 6 dic 2026 |
| TrackNetV3 (código y pesos `TrackNet_best.pt`, exportado a ONNX) | 2024 (rama principal) | MIT; el archivo LICENSE incluye expresamente los «pretrained model checkpoints» (comprobado el 8 dic 2026). La licencia del conjunto de datos de entrenamiento (bádminton) no se indica en el repositorio | https://github.com/qaz812345/TrackNetV3 | Seguimiento de la bola (iteración 7); se exporta una vez con `scripts/export_tracknet.py` y se ejecuta con onnxruntime | 8 dic 2026 |
| PyTorch (solo para exportar, entorno aparte) | última | BSD-3-Clause | https://github.com/pytorch/pytorch | Exportar TrackNetV3 a ONNX; no se instala en el proyecto ni se distribuye | 8 dic 2026 |

## Datos
| Dataset | Licencia | Atribución requerida |
|---|---|---|
| PadelTracker100 (DOI 10.5281/zenodo.17020011) | CC BY 4.0 | Bada-Nerin et al., Data in Brief 65 (2026) 112546 |

## Prohibido
AGPL (Ultralytics YOLO y modelos entrenados con él), GPL enlazada, CC BY-NC, Roboflow PML 1.0. Ver `CLAUDE.md`.
