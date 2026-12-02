"""Extensible Application Settings Dialog (Visualizzazione section) & 15s confirmation dialog (V1.1.C)."""

from __future__ import annotations

import math
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gui_python.gui.design_system import (
    PROFILE_LABELS_IT,
    PROFILE_ORDER,
    RESOLUTION_PRESETS,
    WINDOW_MODE_LABELS_IT,
    DisplayApplyResult,
    DisplaySettingsSnapshot,
    LayoutProfile,
    ProfileSelectionMode,
    ScreenMetrics,
    WindowMode,
)
from gui_python.gui.responsive_controller import ResponsiveLayoutController
from gui_python.gui.theme import COLORS


def build_gear_icon(size: int = 18, color_hex: str = "#F1F5F9") -> QIcon:
    """Render a crisp vector gear icon via QPainter (immune to missing font glyphs)."""
    px = max(14, int(size))
    pm = QPixmap(px * 2, px * 2)
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(2.0)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    cx = px / 2.0
    cy = px / 2.0
    color = QColor(color_hex)

    # Outer teeth (8 radial spokes)
    tooth_pen = QPen(color, max(2.2, px * 0.14), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(tooth_pen)
    r_in = px * 0.28
    r_out = px * 0.42
    for i in range(8):
        ang = i * (math.pi / 4.0)
        p.drawLine(
            QPointF(cx + r_in * math.cos(ang), cy + r_in * math.sin(ang)),
            QPointF(cx + r_out * math.cos(ang), cy + r_out * math.sin(ang)),
        )

    # Gear ring body
    ring_r = px * 0.28
    p.setPen(QPen(color, max(2.0, px * 0.13)))
    p.setBrush(QBrush(QColor(COLORS["bg_panel"])))
    p.drawEllipse(QPointF(cx, cy), ring_r, ring_r)

    # Inner hub hole
    hole_r = px * 0.11
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(QColor(COLORS["bg_panel"])))
    p.drawEllipse(QPointF(cx, cy), hole_r, hole_r)

    p.end()
    return QIcon(pm)


class DisplayConfirmDialog(QDialog):
    """15-second timed confirmation dialog reverting risky display changes if unconfirmed (DISPLAY-06)."""

    def __init__(
        self,
        summary_text: str,
        *,
        timeout_s: int = 15,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Conferma configurazione visualizzazione")
        self.setModal(True)
        self.setMinimumWidth(420)
        self._remaining_s = max(1, int(timeout_s))
        self._timed_out = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        self.summary_label = QLabel(summary_text)
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

        self.countdown_label = QLabel()
        self.countdown_label.setObjectName("WarnBanner")
        self.countdown_label.setWordWrap(True)
        layout.addWidget(self.countdown_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.revert_btn = QPushButton("Ripristina ora")
        self.revert_btn.setObjectName("SecondaryBtn")
        self.revert_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.revert_btn)

        self.keep_btn = QPushButton("Mantieni configurazione")
        self.keep_btn.setObjectName("PrimaryBtn")
        self.keep_btn.setDefault(True)
        self.keep_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.keep_btn)
        layout.addLayout(btn_row)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_tick)
        self._update_countdown_text()

    @property
    def remaining_seconds(self) -> int:
        return self._remaining_s

    @property
    def timed_out(self) -> bool:
        return self._timed_out

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().closeEvent(event)

    def accept(self) -> None:
        self._timer.stop()
        super().accept()

    def reject(self) -> None:
        self._timer.stop()
        super().reject()

    def _on_tick(self) -> None:
        self._remaining_s -= 1
        if self._remaining_s <= 0:
            self._timed_out = True
            self._timer.stop()
            self.reject()
            return
        self._update_countdown_text()

    def _update_countdown_text(self) -> None:
        self.countdown_label.setText(
            f"La configurazione precedente verrà ripristinata automaticamente tra "
            f"{self._remaining_s} s se non confermata."
        )


class DisplaySettingsDialog(QDialog):
    """Extensible Settings dialog with the 'Visualizzazione' section (DISPLAY-01..06).

    Uses a category sidebar (`QListWidget`) + `QStackedWidget` so future sections can be
    added in later releases without altering the display settings implementation.
    Monitor information updates strictly via ResponsiveLayoutController signals (zero polling).
    """

    def __init__(
        self,
        *,
        initial_snapshot: DisplaySettingsSnapshot,
        responsive_controller: ResponsiveLayoutController,
        get_current_window_mode: Callable[[], WindowMode],
        on_apply: Callable[[DisplaySettingsSnapshot, bool], DisplayApplyResult],
        on_restore_snapshot: Callable[[DisplaySettingsSnapshot], DisplayApplyResult],
        on_reset_defaults: Callable[[], DisplayApplyResult],
        confirm_timeout_s: int = 15,
        confirm_callback: Optional[Callable[[DisplayApplyResult], bool]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Impostazioni — FT702LT Wind DAQ")
        self.setModal(True)
        self.setMinimumSize(700, 580)

        self._initial_snapshot = initial_snapshot
        self._committed_snapshot = initial_snapshot
        self._responsive = responsive_controller
        self._get_current_window_mode = get_current_window_mode
        self._on_apply = on_apply
        self._on_restore_snapshot = on_restore_snapshot
        self._on_reset_defaults = on_reset_defaults
        self._confirm_timeout_s = max(1, int(confirm_timeout_s))
        self._confirm_callback = confirm_callback
        self._applied_in_session = False
        self._last_result: Optional[DisplayApplyResult] = None

        self._build_ui()
        self._load_snapshot_into_controls(initial_snapshot)
        self._refresh_monitor_info(self._responsive.last_metrics)

        # Event-driven live monitor updates (ZERO polling timer!)
        self._responsive.metrics_updated.connect(self._refresh_monitor_info)
        self._responsive.profile_changed.connect(self._on_profile_changed)

    @property
    def last_apply_result(self) -> Optional[DisplayApplyResult]:
        return self._last_result

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 12)
        outer.setSpacing(10)

        # Body: Extensible Category Sidebar + Stacked Settings Pages
        body = QHBoxLayout()
        body.setSpacing(12)

        self.category_list = QListWidget()
        self.category_list.setFixedWidth(155)
        self.category_list.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding
        )
        disp_item = QListWidgetItem("Visualizzazione")
        self.category_list.addItem(disp_item)
        self.category_list.setCurrentRow(0)
        body.addWidget(self.category_list)

        self.pages_stack = QStackedWidget()
        self.display_page = self._build_display_page()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.display_page)
        self.pages_stack.addWidget(scroll)
        self.category_list.currentRowChanged.connect(self.pages_stack.setCurrentIndex)
        body.addWidget(self.pages_stack, stretch=1)

        outer.addLayout(body, stretch=1)

        # Separator
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {COLORS['border']};")
        outer.addWidget(sep)

        # Action Buttons (DISPLAY-06): Ripristina predefinite | Applica | OK | Annulla
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.reset_btn = QPushButton("Ripristina impostazioni predefinite")
        self.reset_btn.setObjectName("SecondaryBtn")
        self.reset_btn.clicked.connect(self._handle_reset_defaults)
        btn_row.addWidget(self.reset_btn)

        btn_row.addStretch(1)

        self.apply_btn = QPushButton("Applica")
        self.apply_btn.setObjectName("SecondaryBtn")
        self.apply_btn.clicked.connect(self._handle_apply)
        btn_row.addWidget(self.apply_btn)

        self.ok_btn = QPushButton("OK")
        self.ok_btn.setObjectName("PrimaryBtn")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self._handle_ok)
        btn_row.addWidget(self.ok_btn)

        self.cancel_btn = QPushButton("Annulla")
        self.cancel_btn.setObjectName("SecondaryBtn")
        self.cancel_btn.clicked.connect(self._handle_cancel)
        btn_row.addWidget(self.cancel_btn)

        outer.addLayout(btn_row)

    def _build_display_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 0, 2, 0)
        lay.setSpacing(10)

        # Section 1: Window & Layout Configuration (DISPLAY-02, DISPLAY-03, DISPLAY-04)
        cfg_box = QGroupBox("Configurazione Finestra e Layout")
        form = QFormLayout(cfg_box)
        form.setContentsMargins(12, 16, 12, 10)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.resolution_combo = QComboBox()
        for key, label in RESOLUTION_PRESETS:
            self.resolution_combo.addItem(label, key)
        self.resolution_combo.setToolTip(
            "Imposta la dimensione logica richiesta per la finestra applicativa (in modalità Finestra). "
            "Non modifica la risoluzione del sistema operativo."
        )
        form.addRow("Risoluzione finestra:", self.resolution_combo)

        self.window_mode_combo = QComboBox()
        for wm in (WindowMode.WINDOWED, WindowMode.MAXIMIZED, WindowMode.FULLSCREEN):
            self.window_mode_combo.addItem(WINDOW_MODE_LABELS_IT[wm], wm.value)
        self.window_mode_combo.currentIndexChanged.connect(self._on_window_mode_combo_changed)
        form.addRow("Modalità finestra:", self.window_mode_combo)

        self.profile_combo = QComboBox()
        self.profile_combo.addItem("Automatico (consigliato)", "AUTO")
        for prof in PROFILE_ORDER:
            self.profile_combo.addItem(PROFILE_LABELS_IT[prof], prof.value)
        self.profile_combo.setToolTip(
            "In modalità Automatico il profilo si adatta al viewport. "
            "Un profilo manuale incompatibile con lo spazio disponibile attiva un fallback sicuro."
        )
        form.addRow("Profilo layout:", self.profile_combo)

        self.mode_hint_label = QLabel(
            "Nota: la risoluzione selezionata modifica solo la finestra applicativa in modalità Finestra "
            "(nessuna modifica alla risoluzione di Windows). In Schermo intero premere ESC per uscire."
        )
        self.mode_hint_label.setWordWrap(True)
        self.mode_hint_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 8pt;")
        form.addRow("", self.mode_hint_label)
        lay.addWidget(cfg_box)

        # Notice banner for clamped resolution or profile fallback
        self.notice_label = QLabel("")
        self.notice_label.setObjectName("WarnBanner")
        self.notice_label.setWordWrap(True)
        self.notice_label.setVisible(False)
        lay.addWidget(self.notice_label)

        # Section 2: Live Monitor Info via ScreenMetrics (DISPLAY-05)
        info_box = QGroupBox("Informazioni sul Monitor e Viewport Attuale")
        info_form = QFormLayout(info_box)
        info_form.setContentsMargins(12, 16, 12, 10)
        info_form.setHorizontalSpacing(12)
        info_form.setVerticalSpacing(5)

        self.lbl_monitor = QLabel("—")
        self.lbl_physical_res = QLabel("—")
        self.lbl_logical_res = QLabel("—")
        self.lbl_dpi = QLabel("—")
        self.lbl_viewport = QLabel("—")
        self.lbl_applied_profile = QLabel("—")
        self.lbl_window_mode = QLabel("—")

        for lbl in (
            self.lbl_monitor,
            self.lbl_physical_res,
            self.lbl_logical_res,
            self.lbl_dpi,
            self.lbl_viewport,
            self.lbl_applied_profile,
            self.lbl_window_mode,
        ):
            lbl.setStyleSheet("font-weight: 600;")

        info_form.addRow("Monitor corrente:", self.lbl_monitor)
        info_form.addRow("Risoluzione fisica stimata:", self.lbl_physical_res)
        info_form.addRow("Risoluzione logica (area disp.):", self.lbl_logical_res)
        info_form.addRow("Scaling DPI:", self.lbl_dpi)
        info_form.addRow("Dimensione interna finestra:", self.lbl_viewport)
        info_form.addRow("Profilo attualmente applicato:", self.lbl_applied_profile)
        info_form.addRow("Modalità finestra corrente:", self.lbl_window_mode)
        lay.addWidget(info_box)

        lay.addStretch(1)
        return page

    def _load_snapshot_into_controls(self, snap: DisplaySettingsSnapshot) -> None:
        idx_res = self.resolution_combo.findData(snap.preferred_resolution)
        self.resolution_combo.setCurrentIndex(idx_res if idx_res >= 0 else 0)

        idx_wm = self.window_mode_combo.findData(snap.window_mode.value)
        self.window_mode_combo.setCurrentIndex(idx_wm if idx_wm >= 0 else 0)

        if snap.profile_selection_mode == ProfileSelectionMode.AUTO:
            self.profile_combo.setCurrentIndex(0)
        else:
            idx_prof = self.profile_combo.findData(snap.manual_profile.value)
            self.profile_combo.setCurrentIndex(idx_prof if idx_prof >= 0 else 0)

        self._on_window_mode_combo_changed()

    def _on_window_mode_combo_changed(self) -> None:
        wm_val = str(self.window_mode_combo.currentData() or WindowMode.WINDOWED.value)
        is_windowed = wm_val == WindowMode.WINDOWED.value
        self.resolution_combo.setEnabled(is_windowed)

    def build_snapshot_from_controls(self) -> DisplaySettingsSnapshot:
        res_key = str(self.resolution_combo.currentData() or "AUTO")
        wm = WindowMode(str(self.window_mode_combo.currentData() or WindowMode.WINDOWED.value))
        prof_data = str(self.profile_combo.currentData() or "AUTO")
        if prof_data == "AUTO":
            p_mode = ProfileSelectionMode.AUTO
            m_prof = self._committed_snapshot.manual_profile
        else:
            p_mode = ProfileSelectionMode.MANUAL
            m_prof = LayoutProfile(prof_data)
        return DisplaySettingsSnapshot(
            preferred_resolution=res_key,
            window_mode=wm,
            profile_selection_mode=p_mode,
            manual_profile=m_prof,
            window_width=self._committed_snapshot.window_width,
            window_height=self._committed_snapshot.window_height,
        )

    def _on_profile_changed(self, _tokens, metrics: ScreenMetrics) -> None:
        self._refresh_monitor_info(metrics)

    def _refresh_monitor_info(self, metrics: ScreenMetrics) -> None:
        self.lbl_monitor.setText(metrics.screen_name)
        self.lbl_physical_res.setText(
            f"{metrics.physical_width_px} × {metrics.physical_height_px} px"
        )
        self.lbl_logical_res.setText(
            f"{metrics.logical_width_dip} × {metrics.logical_height_dip} DIP "
            f"(disp. {metrics.available_width_dip} × {metrics.available_height_dip} DIP)"
        )
        self.lbl_dpi.setText(
            f"{metrics.scaling_percent}% (DPR {metrics.device_pixel_ratio:.2f}, {metrics.logical_dpi:.0f} DPI)"
        )
        self.lbl_viewport.setText(
            f"{metrics.viewport_width_dip} × {metrics.viewport_height_dip} DIP"
        )
        prof_name = PROFILE_LABELS_IT[self._responsive.current_profile]
        if self._responsive.fallback_active:
            prof_suffix = " (Fallback sicuro)"
        elif self._responsive.selection_mode == ProfileSelectionMode.MANUAL:
            prof_suffix = " (Manuale)"
        else:
            prof_suffix = " (Automatico)"
        self.lbl_applied_profile.setText(f"{prof_name}{prof_suffix}")
        self.lbl_window_mode.setText(WINDOW_MODE_LABELS_IT[self._get_current_window_mode()])

    def _set_notice(self, message: str) -> None:
        clean = message.strip()
        self.notice_label.setText(clean)
        self.notice_label.setVisible(bool(clean))
        if clean:
            self.adjustSize()

    def _handle_apply(self) -> bool:
        snap = self.build_snapshot_from_controls()
        res = self._on_apply(snap, True)
        self._last_result = res
        self._set_notice(res.notice_message)
        self._refresh_monitor_info(self._responsive.last_metrics)

        if res.needs_confirmation:
            if self._confirm_callback is not None:
                confirmed = bool(self._confirm_callback(res))
            else:
                confirm = DisplayConfirmDialog(
                    res.notice_message
                    or (
                        f"Applicata configurazione: {WINDOW_MODE_LABELS_IT[res.window_mode]}, "
                        f"{res.applied_width_dip}×{res.applied_height_dip} DIP, "
                        f"profilo {PROFILE_LABELS_IT[res.applied_profile]}."
                    ),
                    timeout_s=self._confirm_timeout_s,
                    parent=self,
                )
                confirmed = confirm.exec() == QDialog.DialogCode.Accepted
            if not confirmed:
                reverted = self._on_restore_snapshot(self._committed_snapshot)
                self._last_result = reverted
                self._load_snapshot_into_controls(self._committed_snapshot)
                self._set_notice("Configurazione precedente ripristinata.")
                self._refresh_monitor_info(self._responsive.last_metrics)
                return False

        self._committed_snapshot = DisplaySettingsSnapshot(
            preferred_resolution=snap.preferred_resolution,
            window_mode=res.window_mode,
            profile_selection_mode=res.profile_selection_mode,
            manual_profile=snap.manual_profile,
            window_width=res.applied_width_dip,
            window_height=res.applied_height_dip,
        )
        self._applied_in_session = True
        return True

    def _handle_ok(self) -> None:
        if self._handle_apply():
            self.accept()

    def _handle_cancel(self) -> None:
        if self._applied_in_session:
            self._on_restore_snapshot(self._initial_snapshot)
        self.reject()

    def _handle_reset_defaults(self) -> None:
        res = self._on_reset_defaults()
        self._last_result = res
        default_snap = DisplaySettingsSnapshot(
            preferred_resolution="AUTO",
            window_mode=WindowMode.WINDOWED,
            profile_selection_mode=ProfileSelectionMode.AUTO,
            manual_profile=LayoutProfile.FULL_HD,
            window_width=res.applied_width_dip,
            window_height=res.applied_height_dip,
        )
        self._committed_snapshot = default_snap
        self._applied_in_session = True
        self._load_snapshot_into_controls(default_snap)
        self._set_notice("Impostazioni predefinite ripristinate (Automatica / Finestra / Automatico).")
        self._refresh_monitor_info(self._responsive.last_metrics)

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            self._responsive.metrics_updated.disconnect(self._refresh_monitor_info)
        except (TypeError, RuntimeError):
            pass
        try:
            self._responsive.profile_changed.disconnect(self._on_profile_changed)
        except (TypeError, RuntimeError):
            pass
        super().closeEvent(event)
