"""Persistent storage for verified B-07 reports."""

from __future__ import annotations

import os
import tempfile

from pathlib import Path
from threading import RLock
from typing import Literal

from pydantic import ValidationError

from .contracts import FrozenContract

from .report_contracts import VerifiedReport

from .storage import (
    StorageError,
    StorageConflictError,
)


ReportOutcome = Literal[
    "verified",
    "partially_supported",
    "withheld_report",
]


class ReportRecord(FrozenContract):

    schema_version: Literal[
        "report-record.v1"
    ] = "report-record.v1"

    report: VerifiedReport

    composition_outcome: Literal[
        "draft_ready",
        "limited_report",
    ]

    verification_outcome: ReportOutcome


class ReportStore:
    """
    Single-writer JSONL report storage.

    Use one shared store instance within the process.

    Persistence does not confirm client delivery.
    """

    def __init__(self, path: str | Path):

        self.path = Path(path)
        self._lock = RLock()

    # --------------------------------------------------
    # 1. Duplicate and conflict validation
    # --------------------------------------------------

    @staticmethod
    def _is_new_record(
        record: ReportRecord,
        existing: list[ReportRecord],
    ) -> bool:

        for previous in existing:

            if (
                previous.report.report_id
                == record.report.report_id
            ):

                if previous == record:
                    return False

                raise StorageConflictError(
                    "REPORT_ID_CONFLICT"
                )

        return True

    # --------------------------------------------------
    # 2. Read stored records
    # --------------------------------------------------

    def _read_all(self) -> list[ReportRecord]:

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
                            f"EMPTY_REPORT_LINE:{line_number}"
                        )

                    try:

                        record = (
                            ReportRecord.model_validate_json(
                                line
                            )
                        )

                        if not self._is_new_record(
                            record,
                            records,
                        ):

                            raise StorageError(
                                "DUPLICATE_STORED_REPORT"
                            )

                    except (
                        ValidationError,
                        StorageError,
                    ) as exc:

                        raise StorageError(
                            f"INVALID_REPORT_LINE:{line_number}"
                        ) from exc

                    records.append(record)

        except FileNotFoundError:

            return []

        except (OSError, UnicodeError) as exc:

            raise StorageError(
                "REPORT_STORAGE_READ_FAILED"
            ) from exc

        return records

    # --------------------------------------------------
    # 3. Atomic file replacement
    # --------------------------------------------------

    def _write_all(
        self,
        records: list[ReportRecord],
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
                prefix=".report-",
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
                "REPORT_STORAGE_WRITE_FAILED"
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
    # 4. Save report
    # --------------------------------------------------

    def save(
        self,
        record: ReportRecord,
    ) -> bool:
        """
        Return True for a newly stored report.
        Return False for an identical retry.
        Reject conflicting report identities.
        """

        record = ReportRecord.model_validate(
            record.model_dump()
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
    # 5. Retrieve complete report record
    # --------------------------------------------------

    def get_record(
        self,
        report_id: str,
        *,
        session_id: str,
    ) -> ReportRecord | None:

        with self._lock:

            for record in self._read_all():

                if (
                    record.report.report_id == report_id
                    and record.report.session_id
                    == session_id
                ):

                    return record

        return None

    # --------------------------------------------------
    # 6. Retrieve verified report
    # --------------------------------------------------

    def get_report(
        self,
        report_id: str,
        *,
        session_id: str,
    ) -> VerifiedReport | None:

        record = self.get_record(
            report_id,
            session_id=session_id,
        )

        if record is None:

            return None

        return record.report

    # --------------------------------------------------
    # 7. List reports
    # --------------------------------------------------

    def list_reports(
        self,
        session_id: str,
    ) -> list[VerifiedReport]:

        with self._lock:

            return [
                record.report

                for record in self._read_all()

                if record.report.session_id
                == session_id
            ]

    # --------------------------------------------------
    # 8. Retrieve latest stored report
    # --------------------------------------------------

    def latest_report(
        self,
        session_id: str,
    ) -> VerifiedReport | None:

        reports = self.list_reports(
            session_id
        )

        if not reports:

            return None

        return reports[-1]