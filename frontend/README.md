# Clearline frontend

Next.js 16 App Router, React 19, TypeScript, Tailwind CSS 3. The backend is a separate FastAPI service; no OCR response is synthesized by production frontend code.

From the repository root, run `python scripts/configure_local.py` (or the project virtual-environment Python) to generate matching private backend and frontend configuration. Then:

```sh
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:3000`. Camera capture requires localhost or HTTPS and user permission. The frontend needs `BACKEND_URL` and `BACKEND_API_KEY` in `.env.local`; the API key must match the backend's `OCR_API_KEY`. These variables are server-only. The local browser talks only to the same-origin Next.js proxy.

```sh
npm run format:check
npm run typecheck
npm run lint
npm run build
npm start
npm run test:e2e
```

Production `npm start` serves the standalone build on `127.0.0.1:3000`; options `--hostname` and `--port` are available after `--`. Docker runs the same standalone server with assets copied during its build. Production browser/API access needs the authenticated HTTPS gateway described in the root deployment guide.

On a host with Chrome already installed, avoid downloading a second browser:

```sh
PLAYWRIGHT_CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' npm run test:e2e
```

Otherwise install the supported Playwright browser with `npx playwright install chromium`. Browser tests explicitly mock the OCR API contract; they verify upload/error/cancellation, camera denial and synthetic video-frame capture, rotation, manual edits with provenance, revalidation, export, reset, mobile overflow, and proxy origin rejection. They do not measure real OCR accuracy.

The UI keeps the selected image, evidence, corrections, and result in memory for the current session. It revokes object URLs and stops camera tracks on close; it does not use localStorage, sessionStorage, IndexedDB, or analytics. Downloaded JSON and clipboard contents remain under user/browser control. HTTP responses use `no-store`. Inference already started by the backend may continue after browser cancellation.

Evidence polygons use original EXIF-transposed image pixel coordinates supplied by the backend. Rotating creates a new image file and discards the old extraction, requiring another scan. Uncalibrated OCR and association scores do not represent the probability of a correct field. Export is disabled while corrections are unsaved, and all corrections round-trip through backend validation with the signed machine result intact.

Framework implementation references: [Next.js installation](https://nextjs.org/docs/app/getting-started/installation), [route handlers](https://nextjs.org/docs/app/getting-started/route-handlers), and [standalone output](https://nextjs.org/docs/app/api-reference/config/next-config-js/output).
