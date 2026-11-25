# Authored OCR robustness fixtures

These 24 images are schematic, fictitious credentials authored by `backend/scripts/create_robustness_fixtures.py`. They contain no portraits, real identity information, official security artwork or purported state-design reproductions. State names provide issuer-header test context only.

Six layouts exercise abbreviated name labels, numbered labels, stacked family/given names with a suffix, inline fields, separate columns and an explicit full name. Name annotations include apostrophes, hyphens, compound surnames and multiple given names. They are assertions in the test runner and are not imported by production extraction.

Each layout has four conditions:

- `clean`: 1600×1000 PNG.
- `camera_light`: brightness reduced to 78%, Gaussian blur radius 0.45, 3° tilt, JPEG quality 80.
- `framed_perspective`: a smaller skewed card in a 2000×1400 scene with outside article text.
- `rotated`: the clean card rotated 90°, 180° or 270° counterclockwise, without EXIF orientation.

Run real local model inference:

```sh
.venv/bin/python backend/scripts/check_robustness.py --reuse-fixtures \
  --report /private/tmp/clearline-robustness.json
```

The report counts only printed field values as OCR accuracy. Expected absent name components are checked separately, so null outputs do not inflate recognized-name counts. It also reports exact whole-name cases and name character errors. Each input is hashed so before/after runs can prove they used the same images. Full responses go into a private temporary directory.

These are development regression fixtures. They do not establish accuracy on physical cameras, actual state card designs, heavily blurred text, glare, occlusion or arbitrary photos. Real deployment evaluation requires an authorized, representative document dataset and independent annotations.
