
"""JSONL storage for B-03 practice records."""

from __future__ import annotations

import os
import tempfile

from pathlib import Path
from threading import RLock
from typing import Literal

from pydantic import ValidationError, model_validator

from .contracts import (
    AlignmentResult,
    AttemptContext,
    Contract,
    PracticeSnapshot,
    QualityAssessment,
)

from .alignment import _validate_quality_context

from .snapshot import compute_supported_metrics


class StorageError(RuntimeError):
    """Invalid or unavailable practice storage."""


class StorageConflictError(StorageError):
    """Conflicting immutable record or version."""


class PracticeRecord(Contract):

    schema_version: Literal["practice-record.v1"]

    alignment: AlignmentResult
    snapshot: PracticeSnapshot
    quality: QualityAssessment

    @model_validator(mode="after")
    def validate_record(self):

        alignment = self.alignment
        snapshot = self.snapshot
        quality = self.quality

                # Reconstruct the attempt context from the stored snapshot.
        # Validate quality metadata using the same rules as S-07/S-08.

        context = AttemptContext(
            session_id=snapshot.session_id,
            attempt_id=snapshot.attempt_id,
            exercise_ref=snapshot.exercise_ref,
            clock_id=snapshot.clock_id,
            evidence_type=snapshot.evidence_type,
            input_source=snapshot.input_source,
            start_ms=snapshot.start_ms,
            end_ms=snapshot.end_ms,
        calibration_version=snapshot.calibration_version,
            geometry_version=snapshot.geometry_version,
            command_epoch=snapshot.command_epoch,
            actual_config=alignment.actual_config,
        )

        _validate_quality_context(quality, context)

        if snapshot.alignment_ref != alignment.alignment_id:
            raise ValueError("ALIGNMENT_REFERENCE_MISMATCH")

        if (
            snapshot.quality_ref != quality.quality_id
            or alignment.quality_ref != quality.quality_id
        ):
            raise ValueError("QUALITY_REFERENCE_MISMATCH")

        for field in (
            "session_id",
            "attempt_id",
            "exercise_ref",
            "clock_id",
            "input_source",
            "evidence_type",
            "command_epoch",
            "calibration_version",
            "geometry_version",
            "alignment_policy_version",
        ):

            if (
                getattr(snapshot, field)
                != getattr(alignment, field)
            ):
                raise ValueError(
                    f"RECORD_{field.upper()}_MISMATCH"
                )

        for field in (
            "session_id",
            "clock_id",
            "command_epoch",
            "calibration_version",
            "geometry_version",
        ):

            if (
                getattr(snapshot, field)
                != getattr(quality, field)
            ):
                raise ValueError(
                    f"QUALITY_{field.upper()}_MISMATCH"
                )

        if (
            snapshot.actual_config.model_dump()
            != alignment.actual_config.model_dump()
        ):
            raise ValueError("ACTUAL_CONFIG_MISMATCH")

        if (
            quality.config_version
            != snapshot.actual_config.config_version
        ):
            raise ValueError("QUALITY_CONFIG_MISMATCH")

        if (
            snapshot.observation_status
            != quality.quality_state
        ):
            raise ValueError("OBSERVATION_STATUS_MISMATCH")

        if (
            snapshot.observation_policy_version
            != quality.policy_version
        ):
            raise ValueError("QUALITY_POLICY_MISMATCH")

        computation = compute_supported_metrics(alignment)

        if (
            snapshot.metrics.model_dump()
            != computation.metrics.model_dump()
        ):
            raise ValueError("STORED_METRIC_MISMATCH")

        if (
            snapshot.denominators.model_dump()
            != computation.denominators.model_dump()
        ):
            raise ValueError("STORED_DENOMINATOR_MISMATCH")

        if (
            snapshot.timing_policy.model_dump()
            != alignment.timing_policy.model_dump()
        ):
            raise ValueError("TIMING_POLICY_MISMATCH")

        if (
            snapshot.formula_version
            != computation.formula_version
        ):
            raise ValueError("FORMULA_VERSION_MISMATCH")

        return self


class PracticeStore:
    """
    Single-writer JSONL practice store.

    Use one shared store instance for all writers
    within the application process.
    """

    def __init__(self, path: str | Path):

        self.path = Path(path)
        self._lock = RLock()

    @staticmethod
    def _is_new_record(
        record: PracticeRecord,
        existing: list[PracticeRecord],
    ) -> bool:

        snapshot = record.snapshot

        for previous in existing:

            old = previous.snapshot

            if old.snapshot_id == snapshot.snapshot_id:

                if previous == record:
                    return False

                raise StorageConflictError(
                    "SNAPSHOT_ID_CONFLICT"
                )

            if (
                previous.alignment.alignment_id
                == record.alignment.alignment_id
                and previous.alignment != record.alignment
            ):
                raise StorageConflictError(
                    "ALIGNMENT_ID_CONFLICT"
                )

            if (
                previous.quality.quality_id
                == record.quality.quality_id
                and previous.quality != record.quality
            ):
                raise StorageConflictError(
                    "QUALITY_ID_CONFLICT"
                )

        session_records = [
            item
            for item in existing
            if item.snapshot.session_id
            == snapshot.session_id
        ]

        if session_records:

            latest_version = max(
                item.snapshot.state_version
                for item in session_records
            )

            if snapshot.state_version <= latest_version:
                raise StorageConflictError(
                    "STATE_VERSION_NOT_INCREASING"
                )

        if snapshot.previous_snapshot_ref is not None:

            previous_exists = any(
                item.snapshot.snapshot_id
                == snapshot.previous_snapshot_ref
                for item in session_records
            )

            if not previous_exists:
                raise StorageConflictError(
                    "PREVIOUS_SNAPSHOT_NOT_FOUND"
                )

        return True

    def _read_all(self) -> list[PracticeRecord]:

        records = []

        try:

            with self.path.open(
                "r",
                encoding="utf-8",
            ) as handle:

                for line_number, line in enumerate(
                    handle,
                    start=1,
                ):

                    if not line.strip():
                        raise StorageError(
                            f"EMPTY_RECORD_LINE:{line_number}"
                        )

                    try:

                        record = PracticeRecord.model_validate_json(
                            line
                        )

                        is_new = self._is_new_record(
                            record,
                            records,
                        )

                        if not is_new:
                            raise StorageError(
                                "DUPLICATE_STORED_RECORD"
                            )

                    except (
                        ValidationError,
                        StorageError,
                    ) as exc:

                        raise StorageError(
                            f"INVALID_RECORD_LINE:{line_number}"
                        ) from exc

                    records.append(record)

        except FileNotFoundError:

            return []

        except OSError as exc:

            raise StorageError(
                "STORAGE_READ_FAILED"
            ) from exc

        return records

    def _write_all(
        self,
        records: list[PracticeRecord],
    ) -> None:

        temporary_path = None

        try:

            self.path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=self.path.parent,
                prefix=".practice-",
                suffix=".tmp",
                delete=False,
            ) as handle:

                temporary_path = Path(handle.name)

                for record in records:

                    handle.write(
                        record.model_dump_json() + "\n"
                    )

                handle.flush()
                os.fsync(handle.fileno())

            os.replace(
                temporary_path,
                self.path,
            )

        except OSError as exc:

            raise StorageError(
                "STORAGE_WRITE_FAILED"
            ) from exc

        finally:

            if temporary_path is not None:

                try:
                    temporary_path.unlink(
                        missing_ok=True
                    )
                except OSError:
                    pass

    def save(
        self,
        record: PracticeRecord,
    ) -> bool:
        """
        Return True for a newly stored record.

        Return False for an identical retry.
        Reject conflicting IDs and stale versions.
        """

        record = PracticeRecord.model_validate(
            record.model_dump()
        )

        with self._lock:

            records = self._read_all()

            if not self._is_new_record(record, records):
                return False

            records.append(record)

            self._write_all(records)

            return True

    def get_snapshot(
        self,
        snapshot_id: str,
        *,
        session_id: str,
    ) -> PracticeSnapshot | None:

        with self._lock:

            for record in self._read_all():

                snapshot = record.snapshot

                if (
                    snapshot.session_id == session_id
                    and snapshot.snapshot_id == snapshot_id
                ):
                    return snapshot

        return None

    def latest_snapshot(
        self,
        session_id: str,
    ) -> PracticeSnapshot | None:

        snapshots = self.list_snapshots(
            session_id
        )

        if not snapshots:
            return None

        return snapshots[-1]

    def list_snapshots(
        self,
        session_id: str,
    ) -> list[PracticeSnapshot]:

        with self._lock:

            snapshots = [
                record.snapshot
                for record in self._read_all()
                if record.snapshot.session_id == session_id
            ]

            return sorted(
                snapshots,
                key=lambda item: item.state_version,
            )

    def get_alignment(
        self,
        alignment_id: str,
        *,
        session_id: str,
    ) -> AlignmentResult | None:

        with self._lock:

            for record in self._read_all():

                alignment = record.alignment

                if (
                    alignment.session_id == session_id
                    and alignment.alignment_id
                    == alignment_id
                ):
                    return alignment

        return None

    def get_quality(
        self,
        quality_id: str,
        *,
        session_id: str,
    ) -> QualityAssessment | None:

        with self._lock:

            for record in self._read_all():

                quality = record.quality

                if (
                    quality.session_id == session_id
                    and quality.quality_id == quality_id
                ):
                    return quality

        return None
