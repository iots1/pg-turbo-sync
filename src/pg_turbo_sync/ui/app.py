"""App — root CTk window and view router."""

from __future__ import annotations

import customtkinter as ctk

from pg_turbo_sync.application.transfer_service import TransferService
from pg_turbo_sync.domain.models import RetainedDump, TransferJob, TransferResult
from pg_turbo_sync.infrastructure.connection_tester import PsycopgConnectionTester
from pg_turbo_sync.infrastructure.streaming_engine import DirectoryFormatEngine
from pg_turbo_sync.ui.controller import TransferController
from pg_turbo_sync.ui.theme import T
from pg_turbo_sync.ui.views.connection_form import ConnectionForm
from pg_turbo_sync.ui.views.transfer_view import TransferView


class App(ctk.CTk):
    def __init__(self) -> None:
        T.apply_global()
        super().__init__()

        self.title("pg-turbo-sync")
        self.geometry("1100x720")
        self.minsize(860, 580)
        self.configure(fg_color=T.BG)

        # Wiring: infrastructure → application → controller
        engine   = DirectoryFormatEngine()
        tester   = PsycopgConnectionTester()
        service  = TransferService(tester=tester, engine=engine)
        self._ctrl = TransferController(service)
        self._current_job: TransferJob | None = None

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._conn_form   = ConnectionForm(self, on_start=self._start_transfer)
        self._xfer_view   = TransferView(
            self,
            on_cancel=self._cancel,
            on_retry=self._retry_restore,
            on_back=self._show_connection_form,
        )

        self._show_connection_form()

    # ------------------------------------------------------------------
    def _show_connection_form(self) -> None:
        self._xfer_view.grid_forget()
        self._conn_form.grid(row=0, column=0, sticky="nsew")

    def _show_transfer_view(self) -> None:
        self._conn_form.grid_forget()
        self._xfer_view.grid(row=0, column=0, sticky="nsew")

    # ------------------------------------------------------------------
    def _start_transfer(self, job: TransferJob) -> None:
        self._current_job = job
        self._xfer_view.reset()
        self._show_transfer_view()
        self._ctrl.start(
            job,
            on_event=self._xfer_view.on_event,
            on_done=self._on_done,
        )

    def _retry_restore(self, dump: RetainedDump) -> None:
        if self._current_job is None:
            return
        self._ctrl.retry_restore(
            self._current_job,
            dump,
            on_event=self._xfer_view.on_event,
            on_done=self._on_done,
        )

    def _cancel(self) -> None:
        self._ctrl.cancel()

    def _on_done(self, result: TransferResult) -> None:
        # Called from worker thread — must be scheduled on UI thread.
        self.after(0, self._xfer_view.on_result, result)
