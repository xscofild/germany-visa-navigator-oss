# Dependency license inventory

Scope: 40 exact distributions in the Windows Python 3.12 requirements.lock. The source archive does not ship any of their wheels or bundled binaries. Read each distribution's upstream terms before redistributing it. The table records the installed package declarations; it is not legal advice or clearance for generated documents or for future releases.

| Declared terms | Distributions |
| --- | --- |
| MIT | annotated-doc, annotated-types, anyio, attrs, fastapi, h11, jsonschema, jsonschema-specifications, onnxruntime, pydantic, pydantic-core, PyYAML, referencing, rpds-py, tabulate, typing-inspection |
| BSD-3-Clause | click, httpcore, httpx, idna, networkx, protobuf, psutil, starlette, uvicorn |
| Apache-2.0 | flatbuffers, opentelemetry-api, playwright, pytesseract, tzdata |
| MPL-2.0 | certifi |
| PSF-derived license | defusedxml |
| PSF-2.0 | typing-extensions |
| MIT AND PSF-2.0 | greenlet |
| Apache-2.0 OR BSD-2-Clause | packaging |
| MIT-CMU | Pillow |
| BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | NumPy (includes bundled notices) |
| AGPLv3 or Artifex Commercial License | PyMuPDF 2.2 |
| No standalone declaration in the installed compatibility stub | pymupdf-layout, pymupdf4llm; upstream functionality is integrated into PyMuPDF 2.2. Do not treat either stub as independently cleared for binary redistribution. |

Sources: exact official PyPI releases and installed distribution metadata/license files. See [PyMuPDF 2.2](https://pypi.org/project/pymupdf/2.2/), the [provider's licensing page](https://pymupdf.io/licensing) and THIRD_PARTY_NOTICES.md for additional scope.

Generated PDFs can embed fonts from the PDF engine. This source archive contains neither font binaries nor generated PDFs. No permission to redistribute generated documents or standalone fonts is implied.
