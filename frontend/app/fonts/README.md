# Site fonts

Committed so that `next build` never contacts Google Fonts. Loaded with `next/font/local` in `app/layout.tsx`.

| File | Font | Weights used |
|---|---|---|
| `archivo/archivo-latin-wght-normal.woff2` | Archivo 2.001 (variable) | 400–700 |
| `ibm-plex/ibm-plex-sans-latin-wght-normal.woff2` | IBM Plex Sans 3.201 (variable) | 400–600 |
| `ibm-plex/ibm-plex-mono-latin-400-normal.woff2` | IBM Plex Mono 2.3 | 400 |
| `ibm-plex/ibm-plex-mono-latin-500-normal.woff2` | IBM Plex Mono 2.3 | 500 |

These are the unmodified latin-subset files served by Google Fonts. Other scripts fall back to the system fonts.

Both families are under the SIL Open Font License 1.1, not this repository's licence: see `OFL.txt` in each folder.
