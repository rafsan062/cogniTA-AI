"""Experiment 01B: Docling formula, picture, and chart enrichment.

Each feature is enabled alone on top of the Experiment 01 standard PDF pipeline.
Remote services stay off. AUTO_INLINE selects a local engine (Transformers on
this Mac when MLX is not installed). Previous Experiment 01 outputs are not
written to.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import platform
import resource
import shutil
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import psutil
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc.base import ImageRefMode

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = REPO_ROOT / "data" / "experiments" / "document_processing" / "samples"
BASELINE_METRICS = (
    REPO_ROOT
    / "data"
    / "experiments"
    / "document_processing"
    / "results"
    / "experiment_01"
    / "metrics.json"
)
RESULTS_DIR = (
    REPO_ROOT
    / "data"
    / "experiments"
    / "document_processing"
    / "results"
    / "experiment_01b"
)
DOCUMENT_TIMEOUT_S = 900.0
# OneDrive returns EDEADLK (errno 11) when a log on the synced tree is flushed
# on every record. Keep the live log outside that tree and copy it across.
LOCAL_LOG_ROOT = Path("/tmp/cognita_experiment_01b")

# Pages whose Experiment 01 Docling JSON contained the relevant element type.
FEATURES = {
    "formula": ["S05", "S06", "S07", "S08", "S09", "S23", "S24", "S25"],
    "picture": ["S10", "S15", "S16", "S17", "S18", "S22", "S24", "S25"],
    "chart": ["S10", "S11", "S12", "S13", "S14"],
}


def package_version(name: str) -> str:
    try:
        return version(name)
    except Exception:
        return "unavailable"


def peak_rss_bytes() -> int:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return int(usage)
    return int(usage) * 1024


def jsonable(value):
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, bytes):
        return {"__bytes_len__": len(value)}
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "model_dump"):
        return jsonable(value.model_dump(mode="json"))
    if hasattr(value, "value"):
        return jsonable(value.value)
    return str(value)


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(jsonable(payload), indent=2, ensure_ascii=False) + "\n"
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        if exc.errno != 11:
            raise
        fallback = LOCAL_LOG_ROOT / path.name
        fallback.parent.mkdir(parents=True, exist_ok=True)
        fallback.write_text(text, encoding="utf-8")
        logging.getLogger("experiment_01b").warning(
            "Write to %s hit errno 11; kept %s", path, fallback
        )


class _DeadlockTolerantFileHandler(logging.FileHandler):
    def emit(self, record) -> None:
        try:
            super().emit(record)
        except OSError as exc:
            if exc.errno != 11:
                raise


class _DeadlockTolerantStreamHandler(logging.StreamHandler):
    def emit(self, record) -> None:
        try:
            super().emit(record)
        except OSError as exc:
            if exc.errno != 11:
                raise


def publish_log(source: Path, dest: Path) -> None:
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
    except OSError as exc:
        logging.getLogger("experiment_01b").warning(
            "Could not copy log to %s: %s", dest, exc
        )


class RssSampler:
    def __init__(self, interval_s: float = 0.05):
        self.interval_s = interval_s
        self.process = psutil.Process()
        self.peak_bytes = 0
        self.before_bytes = 0
        self.after_bytes = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def __enter__(self) -> "RssSampler":
        self.before_bytes = self.process.memory_info().rss
        self.peak_bytes = self.before_bytes
        self._thread = threading.Thread(target=self._poll, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self.after_bytes = self.process.memory_info().rss
        self.peak_bytes = max(self.peak_bytes, self.after_bytes, peak_rss_bytes())

    def _poll(self) -> None:
        while not self._stop.is_set():
            current = self.process.memory_info().rss
            if current > self.peak_bytes:
                self.peak_bytes = current
            self._stop.wait(self.interval_s)


def base_options() -> PdfPipelineOptions:
    options = PdfPipelineOptions()
    options.do_ocr = True
    options.do_table_structure = True
    options.do_formula_enrichment = False
    options.do_code_enrichment = False
    options.do_picture_description = False
    options.do_picture_classification = False
    options.do_chart_extraction = False
    options.force_backend_text = False
    options.generate_page_images = False
    options.generate_picture_images = False
    options.enable_remote_services = False
    options.document_timeout = DOCUMENT_TIMEOUT_S
    return options


def feature_options(feature: str) -> PdfPipelineOptions:
    options = base_options()
    if feature == "formula":
        options.do_formula_enrichment = True
    elif feature == "picture":
        options.do_picture_description = True
    elif feature == "chart":
        options.do_chart_extraction = True
    else:
        raise SystemExit(f"Unknown feature {feature}")
    return options


def _repo_id(options) -> str | None:
    spec = getattr(options, "model_spec", None)
    return getattr(spec, "default_repo_id", None)


def configuration(feature: str) -> dict:
    options = feature_options(feature)
    formula = options.code_formula_options
    picture = options.picture_description_options
    chart = options.chart_extraction_options
    return {
        "feature": feature,
        "pipeline_cls": "StandardPdfPipeline",
        "enable_remote_services": False,
        "do_formula_enrichment": options.do_formula_enrichment,
        "do_picture_description": options.do_picture_description,
        "do_chart_extraction": options.do_chart_extraction,
        "do_picture_classification": options.do_picture_classification,
        "do_code_enrichment": options.do_code_enrichment,
        "do_ocr": options.do_ocr,
        "do_table_structure": options.do_table_structure,
        "formula_options_kind": getattr(formula, "kind", type(formula).__name__),
        "formula_repo": _repo_id(formula),
        "picture_options_kind": getattr(picture, "kind", type(picture).__name__),
        "picture_repo": _repo_id(picture),
        "chart_options_kind": getattr(chart, "kind", type(chart).__name__),
        "chart_repo": _repo_id(chart),
        "accelerator_device": str(options.accelerator_options.device),
        "document_timeout_s": options.document_timeout,
        "note": (
            "Chart extraction turns picture classification on inside the pipeline "
            "even when do_picture_classification stays false on the options object. "
            "Default engines are AUTO_INLINE local models, not paid APIs."
        ),
    }


def baseline_index() -> dict:
    if not BASELINE_METRICS.is_file():
        return {}
    payload = json.loads(BASELINE_METRICS.read_text(encoding="utf-8"))
    index = {}
    for record in payload.get("records", []):
        if record.get("method") == "docling":
            index[record["sample_id"]] = {
                "elapsed_s": record.get("elapsed_s"),
                "char_count": record.get("char_count"),
                "status": record.get("status"),
            }
    return index


def summarize_document(document) -> dict:
    formulas = []
    for item in document.texts:
        label = getattr(getattr(item, "label", None), "value", getattr(item, "label", None))
        if str(label) == "formula":
            formulas.append(item.text or "")
    pictures = []
    for picture in document.pictures:
        annotations = []
        for annotation in picture.annotations:
            kind = getattr(annotation, "kind", type(annotation).__name__)
            text = getattr(annotation, "text", None)
            annotations.append(
                {
                    "kind": str(kind),
                    "text_chars": len(text) if isinstance(text, str) else 0,
                    "has_text": bool(text),
                }
            )
        pictures.append({"annotation_count": len(annotations), "annotations": annotations})
    return {
        "formula_count": len(formulas),
        "formula_nonempty": sum(1 for text in formulas if text.strip()),
        "formula_chars": sum(len(text) for text in formulas),
        "picture_count": len(document.pictures),
        "pictures": pictures,
    }


def extract(converter: DocumentConverter, feature: str, path: Path) -> dict:
    sample_id = path.stem
    out_dir = RESULTS_DIR / feature
    markdown_path = out_dir / f"{sample_id}.md"
    structured_path = out_dir / f"{sample_id}.json"
    rss_before_peak = peak_rss_bytes()
    started = time.perf_counter()
    error = None
    text = ""
    status = "error"
    extra: dict = {}
    with RssSampler() as sampler:
        try:
            result = converter.convert(path, raises_on_error=False)
            status_value = str(result.status.value if hasattr(result.status, "value") else result.status)
            errors = [jsonable(item) for item in result.errors]
            document = result.document
            text = document.export_to_markdown(image_mode=ImageRefMode.PLACEHOLDER)
            markdown_path.parent.mkdir(parents=True, exist_ok=True)
            markdown_path.write_text(text, encoding="utf-8")
            document.save_as_json(
                structured_path,
                image_mode=ImageRefMode.PLACEHOLDER,
                indent=2,
                ensure_ascii=False,
            )
            extra = {
                "conversion_status": status_value,
                "conversion_errors": errors,
                "summary": summarize_document(document),
                "markdown_has_formula_placeholder": "formula-not-decoded" in text,
                "markdown_has_image_placeholder": "<!-- image -->" in text,
            }
            status = "success" if status_value in {"success", "partial_success"} else "error"
            if status == "error":
                error = {
                    "type": "ConversionStatus",
                    "message": status_value,
                    "conversion_errors": errors,
                }
        except Exception as exc:
            status = "error"
            error = {
                "type": type(exc).__name__,
                "message": str(exc),
                "traceback": traceback.format_exc(),
            }
    return {
        "sample_id": sample_id,
        "feature": feature,
        "status": status,
        "elapsed_s": time.perf_counter() - started,
        "char_count": len(text) if markdown_path.exists() else None,
        "markdown_path": str(markdown_path.relative_to(REPO_ROOT)) if markdown_path.exists() else None,
        "structured_path": str(structured_path.relative_to(REPO_ROOT)) if structured_path.exists() else None,
        "error": error,
        "rss_before_bytes": sampler.before_bytes,
        "rss_after_bytes": sampler.after_bytes,
        "peak_rss_during_call_bytes": sampler.peak_bytes,
        "process_peak_rss_bytes": peak_rss_bytes(),
        "process_peak_rss_increased": peak_rss_bytes() > rss_before_peak,
        **extra,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feature", required=True, choices=sorted(FEATURES))
    parser.add_argument("--only", nargs="+", help="Sample ids to run, such as S05.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    feature = args.feature
    wanted = FEATURES[feature]
    if args.only:
        only = {item if item.endswith(".pdf") else item.removesuffix(".pdf") for item in args.only}
        wanted = [item for item in wanted if item in only]
        missing = only - set(wanted)
        if missing:
            raise SystemExit(f"Not in the {feature} sample list: {', '.join(sorted(missing))}")
    paths = [SAMPLES_DIR / f"{sample_id}.pdf" for sample_id in wanted]
    missing_files = [path.name for path in paths if not path.is_file()]
    if missing_files:
        raise SystemExit(f"Missing samples: {', '.join(missing_files)}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    LOCAL_LOG_ROOT.mkdir(parents=True, exist_ok=True)
    log_path = LOCAL_LOG_ROOT / f"{feature}.log"
    published_log = RESULTS_DIR / f"{feature}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[
            _DeadlockTolerantFileHandler(log_path, mode="w", encoding="utf-8"),
            _DeadlockTolerantStreamHandler(),
        ],
        force=True,
    )
    log = logging.getLogger("experiment_01b")
    metadata = {
        "experiment": "experiment_01b",
        "feature": feature,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "platform": platform.platform(),
        "machine_ram_bytes": psutil.virtual_memory().total,
        "samples": [path.name for path in paths],
        "versions": {
            "docling": package_version("docling"),
            "docling-core": package_version("docling-core"),
            "torch": package_version("torch"),
            "transformers": package_version("transformers"),
            "mlx_vlm": package_version("mlx-vlm"),
            "bitsandbytes": package_version("bitsandbytes"),
        },
        "configuration": configuration(feature),
        "baseline": "experiment_01 Docling standard pipeline, enrichment off",
    }
    write_json(RESULTS_DIR / f"{feature}_metadata.json", metadata)

    log.info("Building converter for %s", feature)
    build_started = time.perf_counter()
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=feature_options(feature))}
    )
    build_elapsed = time.perf_counter() - build_started

    baseline = baseline_index()
    records = []
    metrics_path = RESULTS_DIR / f"{feature}_metrics.json"
    prior = {}
    if metrics_path.is_file():
        try:
            loaded = json.loads(metrics_path.read_text(encoding="utf-8"))
            for item in loaded.get("records", []):
                sample_id = item.get("sample_id")
                if sample_id:
                    prior[sample_id] = item
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Could not read existing metrics %s: %s", metrics_path, exc)
    run_stamp = metadata["started_at"].replace(":", "-")
    run_path = RESULTS_DIR / "runs" / f"{feature}_{run_stamp}.json"

    def checkpoint() -> None:
        merged = dict(prior)
        for item in records:
            merged[item["sample_id"]] = item
        ordered = [merged[key] for key in sorted(merged)]
        summary = {
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "feature": feature,
            "converter_init_s": build_elapsed,
            "total_s": sum(item["elapsed_s"] for item in records),
            "process_peak_rss_bytes": peak_rss_bytes(),
            "records": ordered,
            "this_run_samples": [item["sample_id"] for item in records],
            "complete": set(FEATURES[feature]).issubset(merged),
        }
        write_json(metrics_path, summary)
        write_json(
            run_path,
            {
                "started_at": metadata["started_at"],
                "finished_at": summary["finished_at"],
                "feature": feature,
                "samples_requested": [path.name for path in paths],
                "records": records,
            },
        )
        write_json(
            RESULTS_DIR / f"{feature}_errors.json",
            [item for item in ordered if item["status"] != "success" or item.get("error")],
        )
        publish_log(log_path, published_log)

    for path in paths:
        record = extract(converter, feature, path)
        base = baseline.get(record["sample_id"])
        if base:
            record["baseline_docling_elapsed_s"] = base["elapsed_s"]
            record["baseline_docling_char_count"] = base["char_count"]
        records.append(record)
        log.info(
            "%s %s status=%s elapsed=%.3fs chars=%s",
            feature,
            record["sample_id"],
            record["status"],
            record["elapsed_s"],
            record["char_count"],
        )
        checkpoint()

    log.info("Finished %s in %.3fs", feature, sum(record["elapsed_s"] for record in records))
    publish_log(log_path, published_log)


if __name__ == "__main__":
    main()
