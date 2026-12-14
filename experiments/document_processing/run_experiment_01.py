"""Experiment 01: native PyMuPDF text vs Docling structured extraction.

Approach A uses Page.get_text only. It does not call OCR or a layout model.
Approach B uses Docling's standard PDF pipeline (layout, OCR, table structure).
Picture description, formula enrichment, chart extraction, and the VLM pipeline
stay off.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import platform
import resource
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import psutil
import pymupdf
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc.base import ImageRefMode

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = REPO_ROOT / "data" / "experiments" / "document_processing" / "samples"
RESULTS_DIR = (
    REPO_ROOT / "data" / "experiments" / "document_processing" / "results" / "experiment_01"
)

PYMUPDF_TEXT_FLAGS = pymupdf.TEXTFLAGS_TEXT
PYMUPDF_DICT_FLAGS = pymupdf.TEXTFLAGS_DICT
DOCUMENT_TIMEOUT_S = 600.0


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
    path.write_text(
        json.dumps(jsonable(payload), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


class RssSampler:
    """Poll current RSS so a short extraction still has a measured peak."""

    def __init__(self, interval_s: float = 0.02):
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


def sample_paths(only: list[str] | None) -> list[Path]:
    paths = sorted(SAMPLES_DIR.glob("S*.pdf"))
    if not paths:
        raise SystemExit(f"No sample PDFs found in {SAMPLES_DIR}")
    if only:
        wanted = {item if item.endswith(".pdf") else f"{item}.pdf" for item in only}
        paths = [path for path in paths if path.name in wanted]
        missing = wanted - {path.name for path in paths}
        if missing:
            raise SystemExit(f"Missing samples: {', '.join(sorted(missing))}")
    return paths


def docling_options() -> PdfPipelineOptions:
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
    options.document_timeout = DOCUMENT_TIMEOUT_S
    return options


def configuration() -> dict:
    options = docling_options()
    return {
        "A_pymupdf": {
            "description": "Native PDF text extraction. No OCR and no layout model.",
            "api": "pymupdf.Page.get_text",
            "markdown_option": "text",
            "structured_option": "dict",
            "sort": True,
            "text_flags": PYMUPDF_TEXT_FLAGS,
            "dict_flags": PYMUPDF_DICT_FLAGS,
        },
        "B_docling": {
            "description": (
                "Docling StandardPdfPipeline. Layout analysis, automatic OCR, "
                "and TableFormer table structure. VLM stages are disabled."
            ),
            "pipeline_cls": "StandardPdfPipeline",
            "backend": "ThreadedDoclingParseDocumentBackend",
            "do_ocr": options.do_ocr,
            "ocr_options_kind": options.ocr_options.kind,
            "ocr_mode": str(options.ocr_options.mode),
            "do_table_structure": options.do_table_structure,
            "table_structure_kind": options.table_structure_options.kind,
            "table_structure_mode": str(options.table_structure_options.mode),
            "do_cell_matching": options.table_structure_options.do_cell_matching,
            "do_formula_enrichment": options.do_formula_enrichment,
            "do_code_enrichment": options.do_code_enrichment,
            "do_picture_description": options.do_picture_description,
            "do_picture_classification": options.do_picture_classification,
            "do_chart_extraction": options.do_chart_extraction,
            "force_backend_text": options.force_backend_text,
            "layout_options_kind": options.layout_options.kind,
            "accelerator_device": str(options.accelerator_options.device),
            "accelerator_num_threads": options.accelerator_options.num_threads,
            "document_timeout_s": options.document_timeout,
            "markdown_image_mode": "placeholder",
            "json_image_mode": "placeholder",
            "vlm_pipeline": False,
        },
    }


def run_metadata(samples: list[Path]) -> dict:
    return {
        "experiment": "experiment_01",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "platform": platform.platform(),
        "samples": [path.name for path in samples],
        "versions": {
            "pymupdf": package_version("pymupdf"),
            "mupdf": pymupdf.version[1] if isinstance(pymupdf.version, tuple) else str(pymupdf.version),
            "pymupdf_version_tuple": list(pymupdf.version) if isinstance(pymupdf.version, tuple) else str(pymupdf.version),
            "docling": package_version("docling"),
            "docling-core": package_version("docling-core"),
            "docling-parse": package_version("docling-parse"),
            "docling-ibm-models": package_version("docling-ibm-models"),
            "torch": package_version("torch"),
            "rapidocr": package_version("rapidocr"),
            "psutil": package_version("psutil"),
        },
        "configuration": configuration(),
        "notes": [
            "pymupdf4llm is installed with PyMuPDF 2.2 and is not used.",
            "Peak RSS is the high-water mark of the process during that sample, sampled every 20 ms, and also includes getrusage ru_maxrss.",
            "ru_maxrss is monotonic for the process, so a later sample's peak is at least the earlier high-water mark.",
            "The sampled peak_rss_during_call_bytes is the high-water mark observed while that call was running.",
        ],
    }


def memory_fields(sampler: RssSampler, rss_before_process_peak: int) -> dict:
    process_peak = peak_rss_bytes()
    return {
        "rss_before_bytes": sampler.before_bytes,
        "rss_after_bytes": sampler.after_bytes,
        "peak_rss_during_call_bytes": sampler.peak_bytes,
        "process_peak_rss_bytes": process_peak,
        "process_peak_rss_increased": process_peak > rss_before_process_peak,
    }


def extract_pymupdf(path: Path, out_dir: Path) -> dict:
    sample_id = path.stem
    markdown_path = out_dir / "pymupdf" / f"{sample_id}.md"
    structured_path = out_dir / "pymupdf" / f"{sample_id}.json"
    rss_before_peak = peak_rss_bytes()
    started = time.perf_counter()
    error = None
    text = ""
    page_count = None
    with RssSampler() as sampler:
        try:
            with pymupdf.open(path) as document:
                page_count = document.page_count
                parts = []
                pages = []
                for index, page in enumerate(document):
                    parts.append(page.get_text("text", sort=True, flags=PYMUPDF_TEXT_FLAGS))
                    pages.append(
                        {
                            "page_number": index + 1,
                            "width": page.rect.width,
                            "height": page.rect.height,
                            "text_dict": page.get_text("dict", sort=True, flags=PYMUPDF_DICT_FLAGS),
                        }
                    )
                text = "\n".join(parts)
            markdown_path.parent.mkdir(parents=True, exist_ok=True)
            markdown_path.write_text(text, encoding="utf-8")
            write_json(
                structured_path,
                {
                    "sample_id": sample_id,
                    "source": str(path.relative_to(REPO_ROOT)),
                    "page_count": page_count,
                    "option": "dict",
                    "sort": True,
                    "flags": PYMUPDF_DICT_FLAGS,
                    "pages": pages,
                },
            )
            status = "success"
        except Exception as exc:
            status = "error"
            error = {
                "type": type(exc).__name__,
                "message": str(exc),
                "traceback": traceback.format_exc(),
            }
    elapsed = time.perf_counter() - started
    return {
        "sample_id": sample_id,
        "method": "pymupdf",
        "source": str(path.relative_to(REPO_ROOT)),
        "status": status,
        "elapsed_s": elapsed,
        "page_count": page_count,
        "char_count": len(text) if status == "success" else None,
        "markdown_path": str(markdown_path.relative_to(REPO_ROOT)) if status == "success" else None,
        "structured_path": str(structured_path.relative_to(REPO_ROOT)) if status == "success" else None,
        "error": error,
        **memory_fields(sampler, rss_before_peak),
    }


def build_converter() -> DocumentConverter:
    options = docling_options()
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )


def extract_docling(converter: DocumentConverter, path: Path, out_dir: Path) -> dict:
    sample_id = path.stem
    markdown_path = out_dir / "docling" / f"{sample_id}.md"
    structured_path = out_dir / "docling" / f"{sample_id}.json"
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
            extra = {
                "conversion_status": status_value,
                "conversion_errors": errors,
                "timings": jsonable(result.timings),
                "confidence": jsonable(result.confidence),
            }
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
            status = "success" if status_value in {"success", "partial_success"} else "error"
            if status == "error" and not error:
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
    elapsed = time.perf_counter() - started
    return {
        "sample_id": sample_id,
        "method": "docling",
        "source": str(path.relative_to(REPO_ROOT)),
        "status": status,
        "elapsed_s": elapsed,
        "char_count": len(text) if markdown_path.exists() else None,
        "markdown_path": str(markdown_path.relative_to(REPO_ROOT)) if markdown_path.exists() else None,
        "structured_path": str(structured_path.relative_to(REPO_ROOT)) if structured_path.exists() else None,
        "error": error,
        **extra,
        **memory_fields(sampler, rss_before_peak),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only",
        nargs="+",
        help="Sample ids to run, such as S01. Default: every S*.pdf in the sample directory.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    samples = sample_paths(args.only)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = RESULTS_DIR / "run.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[
            logging.FileHandler(log_path, mode="w", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    log = logging.getLogger("experiment_01")
    metadata = run_metadata(samples)
    write_json(RESULTS_DIR / "run_metadata.json", metadata)

    metrics = []
    log.info("PyMuPDF on %d sample(s)", len(samples))
    pymupdf_started = time.perf_counter()
    for path in samples:
        record = extract_pymupdf(path, RESULTS_DIR)
        metrics.append(record)
        log.info(
            "pymupdf %s status=%s elapsed=%.3fs chars=%s",
            record["sample_id"],
            record["status"],
            record["elapsed_s"],
            record["char_count"],
        )
    pymupdf_elapsed = time.perf_counter() - pymupdf_started

    log.info("Building Docling converter")
    build_started = time.perf_counter()
    converter = build_converter()
    build_elapsed = time.perf_counter() - build_started
    log.info("Docling converter constructed in %.3fs", build_elapsed)

    log.info("Docling on %d sample(s)", len(samples))
    docling_started = time.perf_counter()
    for path in samples:
        record = extract_docling(converter, path, RESULTS_DIR)
        metrics.append(record)
        log.info(
            "docling %s status=%s conversion=%s elapsed=%.3fs chars=%s",
            record["sample_id"],
            record["status"],
            record.get("conversion_status"),
            record["elapsed_s"],
            record["char_count"],
        )
    docling_elapsed = time.perf_counter() - docling_started

    summary = {
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "pymupdf_total_s": pymupdf_elapsed,
        "docling_converter_init_s": build_elapsed,
        "docling_total_s": docling_elapsed,
        "process_peak_rss_bytes": peak_rss_bytes(),
        "records": metrics,
    }
    write_json(RESULTS_DIR / "metrics.json", summary)
    errors = [record for record in metrics if record["status"] != "success" or record.get("error")]
    write_json(RESULTS_DIR / "errors.json", errors)
    log.info(
        "Finished. PyMuPDF %.3fs, Docling %.3fs, errors %d",
        pymupdf_elapsed,
        docling_elapsed,
        len(errors),
    )


if __name__ == "__main__":
    main()
