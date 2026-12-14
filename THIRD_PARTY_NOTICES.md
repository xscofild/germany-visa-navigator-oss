# Third-party components in Germany Visa Navigator V2

Project-owned source is licensed AGPL-3.0-only; see LICENSE. The references below identify dependencies and obligations for release review. These notices do not replace the terms of third-party components.

| Component | Upstream terms and packaging boundary |
| --- | --- |
| [PyMuPDF and MuPDF](https://artifex.com/licensing/) | AGPLv3 or commercial terms. The application imports PyMuPDF for both input and output. Before distribution or network use, resolve the license for the combined application and provide the required corresponding source. See [AGPLv3](https://opensource.org/license/agpl-v3). |
| Python libraries | FastAPI, AnyIO, Pydantic and jsonschema use MIT terms. Starlette and Uvicorn use BSD terms. [Pillow 13.0.0 upstream license](https://github.com/python-pillow/Pillow/blob/13.0.0/LICENSE) applies. Check [defusedxml](https://pypi.org/project/defusedxml/) and [pytesseract](https://pypi.org/project/pytesseract/) notices and all resolved wheel contents before bundling any environment. |
| [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) and [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) | Apache-2.0 upstream. Verify the origin and license of each language package installed by the operating system. |
| [Ollama](https://github.com/ollama/ollama/blob/main/LICENSE) and [Qwen3.5 9B Q4_K_M](https://ollama.com/library/qwen3.5:9b-q4_K_M) | The runtime uses MIT terms. The model tag lists Apache-2.0, consistent with the [upstream model card](https://huggingface.co/Qwen/Qwen3.5-9B). The client calls a separate local service. Record the actual digest and applicable notices before supplying weights. |
| PDF fonts | The report requests the standard sans-serif family from the PyMuPDF Story engine. Windows QA used the engine-provided Nimbus Sans, without loading installed Segoe UI or any external font file. The source archive includes no fonts; verify separate redistribution and embedding terms before bundling fonts or distributing generated documents. |
| Optional infrastructure and test tools | [Caddy](https://github.com/caddyserver/caddy) and [Playwright](https://github.com/microsoft/playwright-python) use Apache-2.0 upstream. Browser binaries, plugins, container layers and OS packages have separate terms. |

## Before redistributing a build

Inventory the actual wheels, native libraries, fonts, model layers and images by version and hash. Preserve applicable copyright, license and NOTICE files, identify changes and deliver any required corresponding source. A source-only release should omit downloaded binaries, model weights, generated PDF reports and browser profiles. Government links are references. Review rights before copying text, forms or logos.

The tested Windows lock uses [PyMuPDF 2.2](https://pypi.org/project/pymupdf/2.2/) and its exact runtime dependencies. The lock lists their distributions and hashes. The source archive does not redistribute wheel files, their bundled libraries, OCR binaries or model weights.
