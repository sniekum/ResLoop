# Vendored libraries

Copied unchanged from their npm packages (no build step). To update one, download the package tarball from
`https://registry.npmjs.org/<name>/-/<name>-<version>.tgz` and copy the same files.

| Library | Version | Files | License |
|---|---|---|---|
| xterm.js (`@xterm/xterm`, `@xterm/addon-fit`) | see `xterm.js` | `xterm.js`, `xterm.css`, `addon-fit.js` | MIT, `LICENSE-xterm.txt` |
| marked | 18.4.1 | `marked.umd.js` (from `lib/`) | MIT, `LICENSE-marked.txt` |
| DOMPurify (`dompurify`) | 3.5.1 | `purify.min.js` (from `dist/`) | Apache-2.0 or MPL-2.0, `LICENSE-dompurify.txt` |
| KaTeX (`katex`) | 0.19.1 | `katex/katex.min.js`, `katex/katex.min.css`, `katex/fonts/*.woff2` (the other font formats aren't needed) | MIT, `katex/LICENSE.txt` |
| Mermaid (`@mermaid-js/tiny`) | 12.4.1 | `mermaid.tiny.js` (from `dist/`; loaded only when a page has a diagram) | MIT, `LICENSE-mermaid.txt`, `THIRD_PARTY_NOTICES-mermaid.txt` |
| QR Code Generator (`qrcode-generator`, Kazuhiko Arase) | 2.0.4 | `qrcode.js` (from `dist/`; the phone-access QR code) | MIT, in the file's header |
