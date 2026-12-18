# Ovaj fajl sadrži Pydantic šeme.
# Opisuju kako izgledaju zahtevi i odgovori API-ja.

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ProcessRequest(BaseModel):
    text: str = Field(..., min_length=1, description="Tekst za obradu")
    model: str = Field(..., description="Naziv modela, npr. 'pystemmer'")
    task: Literal["stem", "lemma"] = "stem"


class TokenResult(BaseModel):
    word: str
    stem: Optional[str] = None
    lemma: Optional[str] = None
    pos: Optional[str] = None
    msd: Optional[str] = None
    processing_time_ms: float


class ProcessResponse(BaseModel):
    tokens: List[TokenResult]
    total_time_ms: float
    model: str
    token_count: int


class ExperimentCreate(BaseModel):
    name: str = Field(..., min_length=1, description="npr. 'PyStemmer na sample_sr'")
    model_name: str = Field(..., description="Naziv modela iz GET /api/models")
    dataset_name: str = Field(..., description="Naziv fajla u data/ (bez .txt)")
    notes: Optional[str] = None
    parameters: Optional[Dict[str, Any]] = Field(
        None, description="Opciono: chunk_chars, max_stored_results (podrazumevane vrednosti iz config.py)"
    )


class ExperimentOut(BaseModel):
    id: str
    name: str
    model_name: str
    model_version: Optional[str] = None
    dataset_name: str
    dataset_size: Optional[int] = None
    status: str
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    notes: Optional[str] = None
    progress: Optional[float] = None
    tokens_processed: Optional[int] = None

    model_config = {"from_attributes": True}


class ResultOut(BaseModel):
    word: str
    pos: Optional[str] = None
    msd: Optional[str] = None
    predicted_stem: Optional[str] = None
    predicted_lemma: Optional[str] = None
    gold_stem: Optional[str] = None
    gold_lemma: Optional[str] = None
    is_correct_stem: Optional[int] = None
    is_correct_lemma: Optional[int] = None
    processing_time_ms: Optional[float] = None

    model_config = {"from_attributes": True}


class ErrorOut(BaseModel):
    word: str
    pos: Optional[str] = None
    predicted: Optional[str] = None
    expected: Optional[str] = None
    error_type: Optional[str] = None
    category: Optional[str] = None

    model_config = {"from_attributes": True}


class LatencyMetrics(BaseModel):
    avg_ms: Optional[float] = None
    p50_ms: Optional[float] = None
    p95_ms: Optional[float] = None
    p99_ms: Optional[float] = None
    per_token_avg_ms: Optional[float] = None
    batch_tokens_avg: Optional[float] = None


class ThroughputMetrics(BaseModel):
    tokens_per_second: Optional[float] = None


class ResourceMetrics(BaseModel):
    cpu_avg_percent: Optional[float] = None
    memory_avg_mb: Optional[float] = None
    model_memory_mb: Optional[float] = None


class AccuracyMetrics(BaseModel):
    overall: Optional[float] = None
    by_pos: dict[str, float] = Field(default_factory=dict)
    overall_ci: Optional[List[float]] = None
    by_pos_ci: dict[str, List[float]] = Field(default_factory=dict)


class ConflationMetrics(BaseModel):
    under_stemming_index: Optional[float] = None
    over_stemming_index: Optional[float] = None
    stemming_weight: Optional[float] = None
    types: Optional[int] = None


class ExperimentMetrics(BaseModel):
    status: str
    accuracy: AccuracyMetrics
    conflation: ConflationMetrics = Field(default_factory=ConflationMetrics)
    latency: LatencyMetrics
    throughput: ThroughputMetrics
    resources: ResourceMetrics


class CompareRequest(BaseModel):
    experiment_ids: List[str] = Field(..., min_length=2)


class CompareRow(BaseModel):
    experiment_id: str
    name: str
    model: str
    status: str
    accuracy_overall: Optional[float] = None
    accuracy_ci: Optional[List[float]] = None
    under_stemming_index: Optional[float] = None
    over_stemming_index: Optional[float] = None
    latency_per_token_ms: Optional[float] = None
    throughput_tokens_per_second: Optional[float] = None
    cpu_avg_percent: Optional[float] = None
    memory_avg_mb: Optional[float] = None
    model_memory_mb: Optional[float] = None


class CompareResponse(BaseModel):
    comparison: List[CompareRow]
    winner_speed: Optional[str] = None
    winner_accuracy: Optional[str] = None


class AsyncProcessRequest(BaseModel):
    dataset: str = Field(..., description="Naziv dataseta iz GET /api/datasets")
    model: str
    task: Literal["stem", "lemma"] = "stem"
    name: Optional[str] = None


class AsyncProcessResponse(BaseModel):
    job_id: str
    status: str
    message: str


class JobStatus(BaseModel):
    job_id: str
    status: str
    progress: float
    tokens_processed: int
    tokens_total: Optional[int] = None
    elapsed_seconds: Optional[float] = None
    error: Optional[str] = None


class DatasetOut(BaseModel):
    name: str
    bytes: int
    has_gold_standard: bool


class SystemMetricOut(BaseModel):
    timestamp: datetime
    cpu_percent: Optional[float] = None
    memory_mb: Optional[float] = None
    gpu_memory_mb: Optional[float] = None

    model_config = {"from_attributes": True}


class LoadTestOut(BaseModel):
    id: int
    model_name: str
    task: Optional[str] = None
    users: int
    spawn_rate: Optional[float] = None
    duration_seconds: Optional[float] = None
    payload_tokens: Optional[int] = None
    requests: Optional[int] = None
    failures: Optional[int] = None
    failure_rate: Optional[float] = None
    rps: Optional[float] = None
    avg_ms: Optional[float] = None
    median_ms: Optional[float] = None
    p95_ms: Optional[float] = None
    p99_ms: Optional[float] = None
    tokens_per_second: Optional[float] = None
    cpu_avg_percent: Optional[float] = None
    memory_avg_mb: Optional[float] = None
    created_at: datetime
    notes: Optional[str] = None

    model_config = {"from_attributes": True}


class ModelUpload(BaseModel):
    filename: str = Field(..., description="Naziv fajla, npr. 'moj_stemer.py'")
    source: str = Field(..., min_length=1, description="Sadržaj Python fajla sa modelom")


class ModelUploadResult(BaseModel):
    models: List[str]


class ModelAdminRow(BaseModel):
    name: str
    label: str
    version: str
    tasks: List[str]
    origin: Literal["builtin", "plugin", "uploaded"]


class ModelAdminOut(BaseModel):
    upload_enabled: bool
    allowed_here: bool
    models: List[ModelAdminRow]
    failed: Dict[str, str]


class ModelInfo(BaseModel):
    name: str
    version: str
    tasks: List[str]
    label: Optional[str] = None
    color: Optional[str] = None
    speed_class: Optional[str] = None
    load_seconds: Optional[float] = None
    load_memory_mb: Optional[float] = None
