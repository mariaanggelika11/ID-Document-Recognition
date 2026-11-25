# OCR processing

```mermaid
flowchart TD
 I[Upload bytes] --> S[Check media type, size, magic and decode bounds]
 S --> Q[Measure resolution / sharpness / brightness / contrast]
 Q --> D[Attempt card contour]
 D --> T[Apply conservative perspective transform if found]
 T --> O[Run pinned PaddleOCR models]
 O --> B[Text, scores and polygons mapped to source]
 B --> J[Header-weighted jurisdiction candidates]
 J --> P[Select compatible profile or generic fallback]
 P --> X[Label aliases and spatial evidence association]
 X --> N[Normalize without guessing]
 N --> V[Format and cross-field checks]
 V --> R[Review recommendation and structured response]
```

Image quality thresholds are development defaults, not an empirically validated admission classifier. Poor lighting/contrast should produce capture advice rather than fabricated fields. Contour absence cannot establish a cropped card or a non-license; it only weakens localization. Unknown layout must remain explicitly unknown. No coordinates for actual state layouts are invented.

Orientation support depends on configured Paddle models and explicit user rotation. Preserve the relation between OCR image and uploaded image when displaying evidence; the browser must not superimpose transformed coordinates on the wrong preview. Optional fields are nullable and a star/photo never determines authenticity or a personal attribute.

Date handling uses explicit MDY context for the US_DRIVER_LICENSE scope, retains raw text and context metadata, and flags invalid calendar dates. Unknown documents without order context keep ambiguous dates unresolved. License identifiers remain strings with leading zeros. Score factors include engine text scores and association strength, separately from validation. Scores remain uncalibrated; an acceptable format is not proof of correct reading.
