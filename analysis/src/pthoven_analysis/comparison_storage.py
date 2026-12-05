"""Persistent storage for B-06 comparison results."""

from __future__ import annotations

import os
import tempfile

from pathlib import Path
from threading import RLock
from typing import Literal

from pydantic import ValidationError

from .contracts import FrozenContract

from .b06 import (
    B06Result,
    ReassessmentEvent,
)

from .comparison import ComparabilityReport

from .intervention import InterventionComparison

from .storage import (
    StorageError,
    StorageConflictError,
)


# --------------------------------------------------
# Comparison record contract
# --------------------------------------------------


class ComparisonRecord(FrozenContract):

    schema_version: Literal["comparison-record.v1"]

    result: B06Result


# --------------------------------------------------
# Persistent comparison store
# --------------------------------------------------


class ComparisonStore:
    """
    Single-writer JSONL storage for B-06 results.

    Use one shared store instance within the process.

    Persist comparison evidence, not event delivery
    acknowledgements or executed coaching commands.
    """

    def __init__(self, path: str | Path):

        self.path = Path(path)
        self._lock = RLock()

    # --------------------------------------------------
    # Duplicate and conflict validation
    # --------------------------------------------------

    @staticmethod
    def _is_new_record(
        record: ComparisonRecord,
        existing: list[ComparisonRecord],
    ) -> bool:

        result = record.result
        event = result.reassessment_event

        for previous in existing:

            old = previous.result
            old_event = old.reassessment_event

            if old.comparison_id == result.comparison_id:

                if previous == record:
                    return False

                raise StorageConflictError(
                    "COMPARISON_ID_CONFLICT"
                )

            if old_event.event_id == event.event_id:

                raise StorageConflictError(
                    "REASSESSMENT_EVENT_ID_CONFLICT"
                )

        return True

    # --------------------------------------------------
    # Read persisted records
    # --------------------------------------------------

    def _read_all(self) -> list[ComparisonRecord]:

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
                            f"EMPTY_COMPARISON_LINE:{line_number}"
                        )

                    try:

                        record = (
                            ComparisonRecord.model_validate_json(
                                line
                            )
                        )

                        is_new = self._is_new_record(
                            record,
                            records,
                        )

                        if not is_new:

                            raise StorageError(
                                "DUPLICATE_STORED_COMPARISON"
                            )

                    except (
                        ValidationError,
                        StorageError,
                    ) as exc:

                        raise StorageError(
                            f"INVALID_COMPARISON_LINE:{line_number}"
                        ) from exc

                    records.append(record)

        except FileNotFoundError:

            return []

        except (OSError, UnicodeError) as exc:

            raise StorageError(
                "COMPARISON_STORAGE_READ_FAILED"
            ) from exc

        return records

    # --------------------------------------------------
    # Atomic file replacement
    # --------------------------------------------------

    def _write_all(
        self,
        records: list[ComparisonRecord],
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
                prefix=".comparison-",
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
                "COMPARISON_STORAGE_WRITE_FAILED"
            ) from exc

        finally:

            if temporary_path is not None:

                try:

                    temporary_path.unlink(
                        missing_ok=True
                    )

                except OSError:

                    pass

    # --------------------------------------------------
    # Save
    # --------------------------------------------------

    def save(
        self,
        result: B06Result,
    ) -> bool:
        """
        Return True for a newly persisted result.

        Return False for an identical retry.

        Reject reused comparison or event IDs
        when their contents conflict.
        """

        record = ComparisonRecord.model_validate(
            {
                "schema_version": "comparison-record.v1",
                "result": result.model_dump(),
            }
        )

        with self._lock:

            records = self._read_all()

            if not self._is_new_record(
                record,
                records,
            ):

                return False

            records.append(record)

            self._write_all(records)

            return True

    # --------------------------------------------------
    # Retrieve complete result
    # --------------------------------------------------

    def get_result(
        self,
        comparison_id: str,
        *,
        session_id: str,
    ) -> B06Result | None:

        with self._lock:

            for record in self._read_all():

                result = record.result

                if (
                    result.comparison_id == comparison_id

                    and result.comparability_report.session_id
                    == session_id
                ):

                    return result

        return None

    # --------------------------------------------------
    # Retrieve S-16 result
    # --------------------------------------------------

    def get_comparability_report(
        self,
        comparison_id: str,
        *,
        session_id: str,
    ) -> ComparabilityReport | None:

        result = self.get_result(
            comparison_id,
            session_id=session_id,
        )

        if result is None:

            return None

        return result.comparability_report

    # --------------------------------------------------
    # Retrieve S-17 result
    # --------------------------------------------------

    def get_intervention_comparison(
        self,
        comparison_id: str,
        *,
        session_id: str,
    ) -> InterventionComparison | None:

        result = self.get_result(
            comparison_id,
            session_id=session_id,
        )

        if result is None:

            return None

        return result.intervention_comparison

    # --------------------------------------------------
    # Retrieve reassessment event
    # --------------------------------------------------

    def get_reassessment_event(
        self,
        event_id: str,
        *,
        session_id: str,
    ) -> ReassessmentEvent | None:

        with self._lock:

            for record in self._read_all():

                event = record.result.reassessment_event

                if (
                    event.session_id == session_id
                    and event.event_id == event_id
                ):

                    return event

        return None

    # --------------------------------------------------
    # List comparison results
    # --------------------------------------------------

    def list_results(
        self,
        session_id: str,
    ) -> list[B06Result]:

        with self._lock:

            results = [

                record.result

                for record in self._read_all()

                if (
                    record.result.comparability_report.session_id
                    == session_id
                )
            ]

        return results