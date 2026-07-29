"""Pydantic models for model_artifact.yaml.

Usage as module:
    from tools.schema import ModelArtifact
    artifact = ModelArtifact(**yaml.safe_load(open("model_artifact.yaml")))

Usage as CLI:
    python -m tools.schema --validate model_artifact.yaml
"""
from __future__ import annotations

import argparse
import sys
from enum import Enum
from typing import Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class _Strict(BaseModel):
    """Base for models where an unrecognized key is a bug, not free-form content.

    Silent-ignore is how `Source.sheet` was dropped for months: the gold wrote it,
    pydantic discarded it, nothing complained. A new sub-model inherits strictness
    here by default rather than by someone remembering to add a line.
    """
    model_config = ConfigDict(extra="forbid")


# --- Enums ---

class Confidence(str, Enum):
    high = "high"
    med = "med"
    medium = "medium"   # gold uses both spellings: 315 high, 8 med, 3 medium
    low = "low"


class FigureClassification(str, Enum):
    reproducible_now = "reproducible-now"
    needs_calibration = "needs-calibration"
    needs_vpop = "needs-vpop"
    table = "table"


class DigitizationStatus(str, Enum):
    done = "done"
    manual = "manual"
    failed = "failed"
    pending = "pending"


class DigitizedFigure(BaseModel):
    """One figure or table entry in the figure manifest."""
    label: str
    page: Optional[int] = None
    crop_coords: Optional[list[float]] = None
    classification: FigureClassification
    digitization_status: DigitizationStatus = DigitizationStatus.pending
    confidence: Optional[str] = None
    csv_path: Optional[str] = None
    manual_fallback_triggered: bool = False


class FigureManifest(BaseModel):
    """All figures identified in the paper with their digitization status."""
    figures: list[DigitizedFigure] = Field(default_factory=list)


# --- Sub-models ---

class Source(_Strict):
    """Locator for a value's origin in the paper.

    At minimum, `file` is required. Additional fields narrow the location.
    """
    file: str
    sheet: Optional[str] = None   # XLSX sheet name; gold already writes it
    page: Optional[int] = None
    equation: Optional[int] = None
    table: Optional[int] = None
    row: Optional[str] = None
    column: Optional[str] = None
    section: Optional[str] = None
    paragraph: Optional[int] = None
    figure: Optional[int] = None
    verbatim_text: Optional[str] = None  # quoted paper text confirming the value (≤200 chars)


class Meta(_Strict):
    """Paper-level metadata."""
    paper_title: str
    doi: str
    model_name: str
    extraction_date: str
    pdf_files: list[str] = Field(min_length=1)


class State(_Strict):
    """A model state variable (compartment)."""
    name: str
    initial: float | str          # float, or an expression evaluated at t=0 in $MAIN
    units: str
    source: Source
    # Baseline characterization — set by model-characterizer, confirmed by scientist
    steady_state_baseline: Optional[BaselineIntent] = None
    baseline_evidence: Optional[str] = None      # quoted paper text that motivated the flag
    baseline_intent_confirmed: bool = False       # True only after scientist confirms
    lower_bound: Optional[float] = None
    upper_bound: Optional[float] = None
    bound_source: Optional[Source] = None

    @field_validator("units")
    @classmethod
    def units_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("units must be a non-empty string")
        return v


class BoundMethod(str, Enum):
    paper_stated = "paper_stated"
    cv_derived = "cv_derived"
    rse_derived = "rse_derived"
    physiological = "physiological"
    constraint = "constraint"
    derived_propagated = "derived_propagated"
    no_bound_appropriate = "no_bound_appropriate"


class EntityType(str, Enum):
    """Modality of a therapeutic or biological entity.

    Used by the plausibility gate to select the correct prior range set.
    Set by the model-characterizer agent after reading the paper; confirmed by
    the scientist before any gate relies on it.
    """
    monoclonal_antibody  = "monoclonal_antibody"
    small_molecule       = "small_molecule"
    peptide              = "peptide"
    adc                  = "adc"               # antibody-drug conjugate
    endogenous_protein   = "endogenous_protein"
    cell_population      = "cell_population"
    other                = "other"


# Keep the old name as an alias so existing code doesn't break
Modality = EntityType


class BaselineIntent(str, Enum):
    """Whether the paper intends this state's IC to be a resting steady state.

    Set by the model-characterizer agent; MUST be confirmed by the scientist
    before the structural gate uses it. Never auto-decided silently.

      steady_state  — paper states ICs are a resting/drug-free steady state
      non_resting   — paper explicitly uses non-resting ICs (oscillatory,
                       circadian, mid-perturbation, active-turnover baseline)
      unknown       — paper does not state intent (gate treats as steady_state
                       but marks findings "unconfirmed baseline intent")
    """
    steady_state = "steady_state"
    non_resting  = "non_resting"
    unknown      = "unknown"


class Param(_Strict):
    """A model parameter with provenance."""
    name: str
    value: float
    units: str
    source: Source
    confidence: Confidence
    entity_type: Optional[EntityType] = None   # modality, set by characterizer
    modality_confirmed: bool = False            # True after scientist confirms
    lower_bound: Optional[float] = None
    upper_bound: Optional[float] = None
    bound_source: Optional[Source] = None
    bound_method: Optional[BoundMethod] = None
    no_bound_appropriate: Optional[bool] = None
    derived_from: Optional[list[str]] = None
    variability_note: Optional[str] = None
    entity_evidence: Optional[str] = None   # quoted paper text from model-characterizer
    note: Optional[str] = None    # free-text caveat, e.g. "held-constant parameter, no ODE"

    @field_validator("units")
    @classmethod
    def units_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("units must be a non-empty string")
        return v


class ODE(_Strict):
    """A single ODE: dState/dt = rhs."""
    state: str
    rhs: str
    latex: str
    source: Source

    @field_validator("rhs")
    @classmethod
    def rhs_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("ODE rhs must be a non-empty string")
        return v


class Observable(_Strict):
    """A model observable (derived quantity)."""
    name: str
    expr: str
    units: str
    source: Source

    @field_validator("units")
    @classmethod
    def units_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("units must be a non-empty string")
        return v


class DosingEntry(_Strict):
    """A dosing specification."""
    compartment: str
    amt: float
    units: str
    route: str
    schedule: str
    source: Source


class Gap(_Strict):
    """A paper-silent item: something the paper omits."""
    field: str
    reason: str
    suggested_action: str


class OutputConstraint(BaseModel):
    """Physiological range on an observable, as stated by the paper.

    Real extracted data -- the Hurez gold carries 14 of these. Nothing in the
    pipeline consumes them yet; they are recorded so a reviewer can check them
    against the paper.
    """
    observable: str
    lower_bound: Optional[float] = None
    upper_bound: Optional[float] = None
    units: str
    source: Optional[Source] = None
    note: Optional[str] = None


class GateMetric(str, Enum):
    aafe = "AAFE"                     # absolute average fold error
    within_band = "within_band"       # within paper's stated SD/CI
    rmse = "RMSE"
    r_squared = "R2"


class PhaseGate(BaseModel):
    """Pre-registered acceptance criterion for one phase gate.

    Defined before PK validation so the evaluator cannot relax the standard.
    """
    gate_id: str
    description: str
    metric: GateMetric
    threshold: float
    figures: list[str] = Field(default_factory=list)
    note: Optional[str] = None


class ModelContext(BaseModel):
    """High-level context from Gadkar Six-Stage Workflow (Stages 2-3)."""
    biological_scale: Optional[str] = None
    disease_area: Optional[str] = None
    species: Optional[str] = None
    calibration_data: list[str] = Field(default_factory=list)
    prediction_targets: list[str] = Field(default_factory=list)
    topology_description: Optional[str] = None
    key_assumptions: list[str] = Field(default_factory=list)


class ModelCharacterization(BaseModel):
    """Output of the model-characterizer step.

    Produced EARLY (before any gate runs) by reading the paper + SI.
    Every flag requires a quoted paper text (evidence) and must be confirmed
    by the scientist before the gates rely on it.

    Stored under model_artifact.yaml → characterization.
    """
    characterization_date: Optional[str] = None
    scientist_confirmed: bool = False      # True only after human sign-off
    # Per-state baseline intent (populated from states[].steady_state_baseline)
    # Convenience summary for the supervisor; the authoritative values live on
    # State objects.
    states_non_resting: list[str] = Field(default_factory=list)
    states_unknown: list[str] = Field(default_factory=list)
    # Per-param modality (populated from params[].entity_type)
    modalities_found: list[str] = Field(default_factory=list)
    characterization_notes: Optional[str] = None
    """High-level context from Gadkar Six-Stage Workflow (Stages 2-3)."""
    biological_scale: Optional[str] = None
    disease_area: Optional[str] = None
    species: Optional[str] = None
    calibration_data: list[str] = Field(default_factory=list)
    prediction_targets: list[str] = Field(default_factory=list)
    topology_description: Optional[str] = None
    key_assumptions: list[str] = Field(default_factory=list)


class ProvenanceSummary(BaseModel):
    """Summary statistics for parameter provenance."""
    total_params: int = Field(ge=0)
    round_trip_verified: int = Field(ge=0)


class CompartmentKind(str, Enum):
    """Which prior family supplies a missing volume for this compartment."""
    pk             = "pk"              # PK volume of distribution (Central, Peripheral)
    physiological  = "physiological"   # anatomical volume (Blood, Skin, Lymph Node)
    depot          = "depot"           # amount-only absorption site; no volume


class Compartment(_Strict):
    """A declared compartment.

    `name` is the symbol the model uses to refer to this compartment:
      - pk / physiological -> the volume-divisor token in ode[].rhs (e.g. `Central`)
      - depot              -> the dosing-target state name (e.g. `Anifrolumab_SC`)

    `volume_param` REFERENCES a params[] entry; it never holds the value itself,
    so params[] stays the single source of truth and recall against gold is unchanged.
    """
    name: str
    kind: CompartmentKind
    volume_param: Optional[str] = None   # None is required for kind == depot
    units: Optional[str] = None
    drug: Optional[str] = None
    source: Optional[Source] = None

    @model_validator(mode="after")
    def depot_has_no_volume(self):
        if self.kind is CompartmentKind.depot and self.volume_param is not None:
            raise ValueError("a depot compartment must have volume_param: null")
        if self.kind is not CompartmentKind.depot and not self.volume_param:
            raise ValueError(f"compartment {self.name!r} of kind {self.kind.value} needs volume_param")
        return self


class DerivedIntermediate(_Strict):
    """An assignment-rule quantity emitted into mrgsolve $MAIN.

    Visible to $ODE, unlike observables[], which are emitted to $TABLE and
    computed after the solve step.
    """
    name: str
    expr: str
    units: Optional[str] = None
    source: Optional[Source] = None

    @field_validator("expr")
    @classmethod
    def expr_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("derived_intermediates expr must be a non-empty string")
        return v


# --- Top-level model ---

class ModelArtifact(BaseModel):
    """Complete structured model artifact extracted from a QSP paper."""
    meta: Meta
    states: list[State] = Field(default_factory=list)
    compartments: list[Compartment] = Field(default_factory=list)
    derived_intermediates: list[DerivedIntermediate] = Field(default_factory=list)
    params: list[Param] = Field(default_factory=list)
    ode: list[ODE] = Field(default_factory=list)
    observables: list[Observable] = Field(default_factory=list)
    dosing: list[DosingEntry] = Field(default_factory=list)
    output_constraints: list[OutputConstraint] = Field(default_factory=list)
    phase_gates: list[PhaseGate] = Field(default_factory=list)
    characterization: Optional[ModelCharacterization] = None
    model_context: Optional[ModelContext] = None
    gaps: list[Gap] = Field(default_factory=list)
    provenance_summary: ProvenanceSummary


# --- CLI entrypoint ---

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate a model_artifact.yaml against the pydantic schema."
    )
    parser.add_argument(
        "--validate", required=True, type=str,
        help="Path to YAML file to validate",
    )
    args = parser.parse_args()

    try:
        with open(args.validate, "r") as f:
            data = yaml.safe_load(f)
        ModelArtifact(**data)
        print("VALID: artifact passes schema validation.")
        return 0
    except Exception as e:
        print(f"INVALID: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
