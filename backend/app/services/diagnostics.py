"""Build opt-in in-memory development diagnostics. Never log these structures."""

from copy import deepcopy


def normalization_report(result):
    return {
        key: {
            "raw_value": value.raw_value,
            "normalized_value": value.value,
            "status": value.status,
            "source": value.source,
            "details": value.normalization,
            "evidence_ids": value.evidence_ids,
        }
        for key, value in result.fields.items()
    }


def refresh_review_diagnostics(result):
    if result.diagnostics is not None:
        result.diagnostics.setdefault("machine_normalization", deepcopy(result.diagnostics.get("normalization", {})))
        result.diagnostics["normalization"] = normalization_report(result)
        result.diagnostics["validation"] = result.validation
        result.diagnostics["warnings"] = [item.model_dump() for item in result.warnings]
        result.diagnostics["review_applied"] = True
    return result


def diagnostic_report(prepared, result, trace):
    return {
        "enabled": True,
        "sensitive": True,
        "retention": "Current response/session only; do not copy real-document diagnostics to logs or Git.",
        "preprocessing": prepared.quality.get("preprocessing", {}),
        "engine": result.processing,
        "layout": result.layout,
        "jurisdiction": result.issuing_jurisdiction.model_dump(),
        **trace,
        "normalization": normalization_report(result),
        "validation": result.validation,
        "warnings": [item.model_dump() for item in result.warnings],
    }
