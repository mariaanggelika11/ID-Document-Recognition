# Training decision and executable preparation

No training was executed. The user confirmed that authorized real camera/scan images are unavailable. The concrete alias/compound-name defects are ordinary extraction bugs: replacing the detector or retraining recognition does not repair label matching on already correct text.

Use the paired diagnostic runner before selecting a training target. A correct oracle extraction with wrong image OCR indicates the detector/recognizer side; correct raw OCR with a wrong field indicates mapping. Manual crop success is evidence to inspect automatic crop/geometry. An unresolved category remains unresolved rather than being assigned by confidence.

## Data/export contract

`evaluation/training_export.py` is implemented and tested. It requires a validated registry and separately recorded `authorization.training_permitted=true`; permission to benchmark never grants training permission. Real/specimen text-region annotations must be human verified. Test identities are never exported. Synthetic data needs an explicit `--allow-synthetic` and remains synthetic in all reports.

An oracle annotation uses the EXIF-oriented original frame:

```json
{
  "annotation_status": "human_verified",
  "reviewers": ["opaque-reviewer-id"],
  "image_sha256": "sha256-of-original-file",
  "coordinate_space": "original_exif_oriented",
  "all_text_regions_reviewed": true,
  "tokens": [
    {"id":"t1","text":"printed text","bbox":[[10,20],[150,20],[150,45],[10,45]]}
  ]
}
```

`human_verified` is a recorded human review, not an AI transcription or an empty placeholder. Detection training requires all text regions annotated; field-only boxes must not silently teach the detector to ignore other text. Recognition exports retain Unicode and punctuation, rectify quadrilaterals from original pixels, and do not synthesize characters.

Order each quadrilateral in text-reading orientation: top-left, top-right, bottom-right, bottom-left. Convexity alone does not establish upright transcription. This exporter rejects the Paddle ignore marker `###` rather than training it as literal text. Its no-test guarantee applies to the supplied combined registry; include all known held-out card groups so externally kept test identities can also be checked for overlap.

```sh
.venv/bin/python -m evaluation.training_export PRIVATE_DATASET.json --inspect
# After real permissions, reviewed labels and grouped dev/validation are ready:
.venv/bin/python -m evaluation.training_export PRIVATE_DATASET.json \
  --output artifacts/private/training-export --detector
```

An empty or blocked dataset produces `not_ready` on inspection. Export fails if development/validation are missing or would overwrite files. Output permissions are private; no labels/images are committed by this workflow.

Exported formats:

- `det_train.txt` / `det_val.txt`: `images/sample.png<TAB>[{"transcription":"text","points":[...]}]`.
- `rec_train.txt` / `rec_val.txt`: `crops/sample-line.png<TAB>text`.
- Export summary records image/line counts and `training_executed=false`; it is not a training metric.

## Pinned future experiment

[training-recipes.json](../../evaluation/training-recipes.json) pins the current model family and source tag. Config paths were checked against the official [v3.7.0 detector configuration](https://github.com/PaddlePaddle/PaddleOCR/blob/v3.7.0/configs/det/PP-OCRv5/PP-OCRv5_mobile_det.yml) and [v3.7.0 English v4 recognizer configuration](https://github.com/PaddlePaddle/PaddleOCR/blob/v3.7.0/configs/rec/PP-OCRv4/en_PP-OCRv4_mobile_rec.yml). No additional inference model was installed or promoted.

The following commands are a prepared future experiment, **not commands run during this audit**. They require a separate compatible training environment, a reviewed upstream source checkout, a matching training checkpoint (`.pdparams`, not cached inference-only weights), sufficient resources and the completed private export. Validate the model/weight license and dictionary before execution. Upstream English v4 defaults to maximum text length25; long names and characters absent from its dictionary require coordinated decoder/augmentation/dictionary changes before training, not truncation of reference names.

From a PaddleOCR checkout at tag `v3.7.0`, substitute absolute approved paths:

```sh
python tools/train.py -c configs/det/PP-OCRv5/PP-OCRv5_mobile_det.yml \
  -o Global.pretrained_model=/APPROVED/CHECKPOINT/detector.pdparams \
     Train.dataset.data_dir=/PRIVATE/EXPORT \
     Train.dataset.label_file_list='[/PRIVATE/EXPORT/det_train.txt]' \
     Eval.dataset.data_dir=/PRIVATE/EXPORT \
     Eval.dataset.label_file_list='[/PRIVATE/EXPORT/det_val.txt]'

python tools/train.py -c configs/rec/PP-OCRv4/en_PP-OCRv4_mobile_rec.yml \
  -o Global.pretrained_model=/APPROVED/CHECKPOINT/recognizer.pdparams \
     Train.dataset.data_dir=/PRIVATE/EXPORT \
     Train.dataset.label_file_list='[/PRIVATE/EXPORT/rec_train.txt]' \
     Eval.dataset.data_dir=/PRIVATE/EXPORT \
     Eval.dataset.label_file_list='[/PRIVATE/EXPORT/rec_val.txt]'

python tools/eval.py -c configs/rec/PP-OCRv4/en_PP-OCRv4_mobile_rec.yml \
  -o Global.pretrained_model=/PRIVATE/OUTPUT/best_accuracy.pdparams \
     Eval.dataset.data_dir=/PRIVATE/EXPORT \
     Eval.dataset.label_file_list='[/PRIVATE/EXPORT/rec_val.txt]'
```

This follows the official local [training/evaluation workflow for text detection](https://www.paddleocr.ai/main/en/version3.x/module_usage/text_detection.html#42-model-training) and [text recognition](https://www.paddleocr.ai/main/en/version3.x/module_usage/text_recognition.html#42-model-training). Upstream benchmark speed is not this application's measured latency. Training cannot be declared useful until application-level critical-document accuracy and latency improve on approved independent data.

## Current blockers and next decision

The missing inputs are independently reviewed real original images/regions, training-specific permission, grouped development/validation, an untouched test set, and a verified compatible training checkpoint/environment. Collection quantities and layout priorities are tracked separately in the data plan. No claim of improved real-photo accuracy or a model fine-tuning experiment is made from generated training files or synthetic unit tests.
