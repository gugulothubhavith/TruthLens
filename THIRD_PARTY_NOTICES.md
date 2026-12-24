# Third-party notices

[LICENSE](LICENSE) applies to TruthLens-authored files. Retain the following notices when redistributing bundled components.

| Component | Where it appears | License and provenance |
| --- | --- | --- |
| SearXNG | [Upstream source snapshot](third_party/searxng-source/) and the separate SearchGrid container | [AGPL-3.0-or-later license](third_party/searxng-source/LICENSE) and [upstream commit record](third_party/SEARXNG_UPSTREAM.md) |
| Manrope | [Frontend font assets](frontend/assets/) | [SIL Open Font License 1.1 and copyright notice](frontend/assets/LICENSE-Manrope.txt) |
| Liquid Glass web engine | [Frontend vendor module](frontend/js/vendor/liquid-glass.js) | [MIT license and copyright notice](frontend/js/vendor/LICENSE-liquid-glass.txt) |

SearchGrid configuration and the TruthLens adapter are part of this repository. SearXNG runs as a separate upstream service. When redistributing an image or deploying a modified SearXNG service, review the license and preserve the notices and source information for the version actually used. The bundled snapshot has its own recorded upstream commit.

Runtime images and installed Python and npm dependencies carry their own licenses. The manifests and Compose files identify these dependencies. Source excerpts, uploaded files, and case exports can contain material owned by other parties. The project’s software license does not grant rights to that material.
