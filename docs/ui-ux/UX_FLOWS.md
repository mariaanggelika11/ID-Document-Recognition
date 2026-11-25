# UX flows

Primary journey: open workspace → upload/drag-drop or explicitly open camera → preview ready → automatic OCR (default, can be disabled) → actual pending request → review image and fields → edit → save/revalidate → copy/download JSON → reset.

Camera requests permission only after operator action, displays a card guide, supports capture/retake, and stops media tracks on close/unmount. Denied permission offers upload recovery. A guide does not prove alignment, liveness or authenticity. Uploading or capturing a new decoded image starts inference by default. The operator can disable auto-scan and start manually. Fingerprint deduplication prevents repeated automatic scans of unchanged bytes, and stale responses cannot replace a newer image. Camera capture remains explicit; no decorative auto-capture control or fictional progress percentage.

Missing values stay blank. Review-needed output uses warnings and per-field indicators rather than a success claim. Unsaved edits are distinct from revalidated corrections. Original OCR evidence persists for this browser session and associates a focused field with its polygons. Cancel ends client waiting; backend inference may continue until its bounded worker completes.
