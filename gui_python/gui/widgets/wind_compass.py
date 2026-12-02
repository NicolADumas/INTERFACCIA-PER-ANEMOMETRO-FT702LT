"""Custom Qt meteorological wind compass panel organized into 4 independent vertical areas."""

from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gui_python.core.models import (
    ConnectionState,
    DirectionReference,
    QualityCode,
    WindSample,
)
from gui_python.gui.design_system import DesignTokens
from gui_python.gui.theme import COLORS, build_badge_style


_CARDINAL_SECTORS_IT: tuple[str, ...] = (
    "N", "NNE", "NE", "ENE",
    "E", "ESE", "SE", "SSE",
    "S", "SSO", "SO", "OSO",
    "O", "ONO", "NO", "NNO",
)


def direction_to_cardinal_it(deg: Optional[float]) -> str:
    """Convert azimuth angle in degrees [0, 360) to Italian 16-point compass sector."""
    if deg is None or math.isnan(deg) or math.isinf(deg):
        return "—"
    idx = int(((float(deg) % 360.0) + 11.25) // 22.5) % 16
    return _CARDINAL_SECTORS_IT[idx]


class CompassDialCanvas(QWidget):
    """Dedicated QPainter widget (AREA B) drawing ONLY the circular meteorological compass.

    Guarantees:
    - Paints strictly within its own rect.
    - Always keeps a true circle centered inside rectangular containers.
    - Uses QFontMetrics to reserve outer margins so cardinal/intercardinal labels
      and ticks never clip or overflow at any DPI scaling.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._min_diameter = 105
        self._pref_diameter = 155
        self.setMinimumSize(self._min_diameter, self._min_diameter)

        self._direction_deg: Optional[float] = None
        self._is_active_valid: bool = False
        self._is_calm: bool = False

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._pref_diameter, self._pref_diameter)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._min_diameter, self._min_diameter)

    def set_diameter_bounds(self, min_diam: int, pref_diam: int) -> None:
        self._min_diameter = max(90, int(min_diam))
        self._pref_diameter = max(self._min_diameter, int(pref_diam))
        self.setMinimumSize(self._min_diameter, self._min_diameter)
        self.updateGeometry()
        self.update()

    @property
    def direction_deg(self) -> Optional[float]:
        return self._direction_deg

    @property
    def is_active_valid(self) -> bool:
        return self._is_active_valid

    @property
    def is_calm(self) -> bool:
        return self._is_calm

    def set_reading(
        self,
        *,
        direction_deg: Optional[float],
        is_active_valid: bool,
        is_calm: bool,
    ) -> None:
        self._direction_deg = direction_deg
        self._is_active_valid = is_active_valid
        self._is_calm = is_calm
        self.update()

    def compute_dial_geometry(self) -> tuple[float, float, float, float]:
        """Compute (cx, cy, circle_radius, label_margin) from real widget size & QFontMetrics."""
        rect = self.rect()
        card_font = QFont(self.font())
        card_font.setPointSize(max(9, min(11, int(min(rect.width(), rect.height()) / 22))))
        card_font.setBold(True)
        fm = QFontMetrics(card_font)
        label_pad = max(fm.horizontalAdvance("NO"), fm.height()) + 6.0

        cx = rect.width() / 2.0
        cy = rect.height() / 2.0
        usable_side = min(rect.width(), rect.height()) - 2.0 * (label_pad + 4.0)
        radius = max(24.0, usable_side / 2.0)
        return cx, cy, radius, label_pad

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = self.rect()
        if rect.width() < 80 or rect.height() < 80:
            return

        cx, cy, radius, label_pad = self.compute_dial_geometry()

        # 1. Outer circular dial background (strictly circular: rx == ry == radius)
        painter.setPen(QPen(QColor(COLORS["border"]), 2.0))
        painter.setBrush(QBrush(QColor(COLORS["bg_input"])))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # 2. Inner concentric reference rings
        painter.setPen(QPen(QColor("#1E293B"), 1.0, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), radius * 0.65, radius * 0.65)
        painter.drawEllipse(QPointF(cx, cy), radius * 0.32, radius * 0.32)

        # Crosshair axes
        painter.setPen(QPen(QColor("#1E293B"), 1.0))
        painter.drawLine(QPointF(cx - radius * 0.80, cy), QPointF(cx + radius * 0.80, cy))
        painter.drawLine(QPointF(cx, cy - radius * 0.80), QPointF(cx, cy + radius * 0.80))

        # 3. Graduated angular ticks (every 10°, medium every 30°, major every 90°)
        for deg in range(0, 360, 10):
            rad = math.radians(deg - 90.0)
            cos_a = math.cos(rad)
            sin_a = math.sin(rad)
            if deg % 90 == 0:
                inner = radius * 0.82
                pen = QPen(QColor(COLORS["accent_cyan"]), 2.2)
            elif deg % 30 == 0:
                inner = radius * 0.87
                pen = QPen(QColor(COLORS["text_secondary"]), 1.5)
            else:
                inner = radius * 0.92
                pen = QPen(QColor(COLORS["border"]), 1.0)
            painter.setPen(pen)
            painter.drawLine(
                QPointF(cx + inner * cos_a, cy + inner * sin_a),
                QPointF(cx + radius * 0.99 * cos_a, cy + radius * 0.99 * sin_a),
            )

        # 4. Cardinal (N, E, S, O) & intercardinal (NE, SE, SO, NO) labels outside rim
        #    sized with QFontMetrics so they stay strictly within widget rect
        base_pt = max(8, min(11, int(radius / 8.0)))
        card_font = QFont(self.font())
        card_font.setPointSize(base_pt)
        card_font.setBold(True)
        inter_font = QFont(self.font())
        inter_font.setPointSize(max(7, base_pt - 2))
        inter_font.setBold(False)

        fm_card = QFontMetrics(card_font)
        fm_inter = QFontMetrics(inter_font)

        labels = (
            (0, "N", True),
            (45, "NE", False),
            (90, "E", True),
            (135, "SE", False),
            (180, "S", True),
            (225, "SO", False),
            (270, "O", True),
            (315, "NO", False),
        )
        show_intercardinal = radius >= 48.0
        for deg, text, is_cardinal in labels:
            if not is_cardinal and not show_intercardinal:
                continue
            rad = math.radians(deg - 90.0)
            fm = fm_card if is_cardinal else fm_inter
            w_txt = fm.horizontalAdvance(text) + 4.0
            h_txt = fm.height() + 2.0
            dist = radius + (label_pad * 0.52)
            lx = cx + dist * math.cos(rad)
            ly = cy + dist * math.sin(rad)

            # Clamp box strictly inside widget rect
            left = max(1.0, min(rect.width() - w_txt - 1.0, lx - w_txt / 2.0))
            top = max(1.0, min(rect.height() - h_txt - 1.0, ly - h_txt / 2.0))

            painter.setFont(card_font if is_cardinal else inter_font)
            color = (
                COLORS["err_red"]
                if text == "N"
                else (COLORS["text_primary"] if is_cardinal else COLORS["text_secondary"])
            )
            painter.setPen(QColor(color))
            painter.drawText(QRectF(left, top, w_txt, h_txt), Qt.AlignmentFlag.AlignCenter, text)

        # 5. Meteorological wind-origin vector (drawn ONLY when direction is present & not CALM)
        if self._direction_deg is not None and not self._is_calm:
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(self._direction_deg)

            if self._is_active_valid:
                shaft_color = QColor(COLORS["accent_cyan"])
                head_color = QColor(COLORS["warn_amber"])
            else:
                # Dimmed pointer for stale/disconnected states (never shown as active live)
                shaft_color = QColor(100, 116, 139, 100)
                head_color = QColor(100, 116, 139, 80)

            outer_y = -radius * 0.80
            head_len = max(10.0, min(18.0, radius * 0.22))
            head_half_w = head_len * 0.45

            # Outer triangle sits at wind-origin azimuth; shaft points inward toward center
            origin_marker = QPolygonF(
                [
                    QPointF(0.0, outer_y),
                    QPointF(-head_half_w, outer_y + head_len),
                    QPointF(head_half_w, outer_y + head_len),
                ]
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(head_color))
            painter.drawPolygon(origin_marker)

            painter.setPen(QPen(shaft_color, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(0.0, outer_y + head_len - 2.0), QPointF(0.0, 0.0))
            painter.restore()

        # 6. Center hub indicator (always visible as clean reference center)
        hub_color = (
            QColor(COLORS["accent_cyan"])
            if self._is_active_valid
            else QColor(COLORS["muted"])
        )
        painter.setPen(QPen(QColor(COLORS["bg_input"]), 1.5))
        painter.setBrush(QBrush(hub_color))
        painter.drawEllipse(QPointF(cx, cy), 5.0, 5.0)


class WindCompassWidget(QFrame):
    """Wind direction panel organized strictly into 4 independent vertical areas (GUI-R04):

    AREA A — Header (title + measurement status badge)
    AREA B — Compass graphic canvas (QPainter ONLY, circular)
    AREA C — Numeric readout (degrees + cardinal sector + CALM/STALE/error details)
    AREA D — Directional configuration (Offset [°] + Reference, always below dial & readout)
    """

    offset_changed = Signal(float)
    reference_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CompassPanelFrame")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(250, 235)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(4)

        # ---- AREA A: Header (Title + measurement status badge) ----
        self.header_area = QWidget(self)
        header_lay = QHBoxLayout(self.header_area)
        header_lay.setContentsMargins(2, 0, 2, 0)
        header_lay.setSpacing(6)

        self.title_label = QLabel("Direzione del vento")
        self.title_label.setStyleSheet(
            f"color: {COLORS['accent_cyan']}; font-weight: 700; font-size: 12px;"
        )
        header_lay.addWidget(self.title_label)
        header_lay.addStretch(1)

        self.status_badge = QLabel("DISCONNESSO")
        self.status_badge.setStyleSheet(build_badge_style(COLORS["muted"], "#FFFFFF"))
        header_lay.addWidget(self.status_badge)
        root.addWidget(self.header_area, stretch=0)

        # ---- AREA B: Compass graphic canvas (exclusively QPainter dial) ----
        self.dial = CompassDialCanvas(self)
        root.addWidget(self.dial, stretch=1)

        # ---- AREA C: Numeric readout (below dial) ----
        self.readout_area = QFrame(self)
        self.readout_area.setObjectName("CompassSubSection")
        readout_lay = QVBoxLayout(self.readout_area)
        readout_lay.setContentsMargins(6, 3, 6, 3)
        readout_lay.setSpacing(1)

        self.numeric_dir_label = QLabel("---° — —")
        self.numeric_dir_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.numeric_dir_label.setStyleSheet(
            f"color: {COLORS['muted']}; font-size: 14px; font-weight: 700;"
        )
        readout_lay.addWidget(self.numeric_dir_label)

        self.detail_label = QLabel("Provenienza vento • Sorgente disconnessa")
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setWordWrap(True)
        self.detail_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 10px;")
        readout_lay.addWidget(self.detail_label)
        root.addWidget(self.readout_area, stretch=0)

        # ---- AREA D: Directional configuration (strictly below dial & readout) ----
        self.config_area = QFrame(self)
        self.config_area.setObjectName("CompassSubSection")
        form = QFormLayout(self.config_area)
        form.setContentsMargins(6, 4, 6, 4)
        form.setHorizontalSpacing(6)
        form.setVerticalSpacing(4)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.offset_label = QLabel("Offset [°]:")
        self.offset_spin = QDoubleSpinBox()
        self.offset_spin.setRange(0.0, 359.9)
        self.offset_spin.setSingleStep(1.0)
        self.offset_spin.setDecimals(1)
        self.offset_spin.setSuffix(" °")
        self.offset_spin.setToolTip(
            "Offset software applicato a: (direzione_grezza + offset) % 360. "
            "Non modifica il datum interno del sensore."
        )
        self.offset_spin.valueChanged.connect(self.offset_changed.emit)
        form.addRow(self.offset_label, self.offset_spin)

        self.ref_label = QLabel("Riferimento:")
        self.ref_combo = QComboBox()
        self.ref_combo.addItem("Relativo al sensore", DirectionReference.SENSOR_RELATIVE.value)
        self.ref_combo.addItem("Nord geografico verificato", DirectionReference.TRUE_NORTH_VERIFIED.value)
        self.ref_combo.currentIndexChanged.connect(
            lambda: self.reference_changed.emit(str(self.ref_combo.currentData()))
        )
        form.addRow(self.ref_label, self.ref_combo)

        root.addWidget(self.config_area, stretch=0)

    def apply_tokens(self, tokens: DesignTokens) -> None:
        """Apply responsive DesignTokens while strictly preserving the 4 vertical areas."""
        lay = self.layout()
        if lay is not None:
            m = max(6, tokens.panel_padding - 2)
            lay.setContentsMargins(m, max(5, m - 2), m, max(5, m - 2))
            lay.setSpacing(max(4, tokens.widget_spacing - 2))
        self.dial.set_diameter_bounds(
            tokens.compass_min_diameter, tokens.compass_preferred_diameter
        )
        self.title_label.setStyleSheet(
            f"color: {COLORS['accent_cyan']}; font-weight: 700; font-size: {tokens.heading_font_pt}pt;"
        )
        self.setMinimumWidth(tokens.compass_panel_min_width)

    def set_controls_locked(self, locked: bool) -> None:
        """Lock offset and reference controls during an active recording session."""
        self.offset_spin.setEnabled(not locked)
        self.ref_combo.setEnabled(not locked)

    def update_state(
        self,
        *,
        conn_state: ConnectionState,
        last_sample: Optional[WindSample],
        last_valid_sample: Optional[WindSample],
        is_stale: bool,
        last_valid_age_s: Optional[float],
    ) -> None:
        if conn_state in (
            ConnectionState.DISCONNECTED,
            ConnectionState.ERROR,
            ConnectionState.CONNECTING,
        ):
            badge_txt = "ERRORE" if conn_state == ConnectionState.ERROR else "DISCONNESSO"
            badge_col = COLORS["err_red"] if conn_state == ConnectionState.ERROR else COLORS["muted"]
            self.status_badge.setText(badge_txt)
            self.status_badge.setStyleSheet(build_badge_style(badge_col, "#FFFFFF"))
            self.dial.set_reading(direction_deg=None, is_active_valid=False, is_calm=False)
            self.numeric_dir_label.setText("---°")
            self.numeric_dir_label.setStyleSheet(
                f"color: {COLORS['muted']}; font-size: 16px; font-weight: 700;"
            )
            self.detail_label.setText("Provenienza vento • Sorgente non connessa")
            return

        if last_sample is None:
            self.status_badge.setText("ATTESA DATI")
            self.status_badge.setStyleSheet(build_badge_style(COLORS["warn_amber"], "#0B1220"))
            self.dial.set_reading(direction_deg=None, is_active_valid=False, is_calm=False)
            self.numeric_dir_label.setText("---°")
            self.numeric_dir_label.setStyleSheet(
                f"color: {COLORS['muted']}; font-size: 16px; font-weight: 700;"
            )
            self.detail_label.setText("In attesa della prima risposta valida FT702LT...")
            return

        if is_stale:
            age_txt = f"{last_valid_age_s:.1f} s" if last_valid_age_s is not None else "?"
            self.status_badge.setText("STALE")
            self.status_badge.setStyleSheet(build_badge_style(COLORS["warn_amber"], "#0B1220"))
            self.dial.set_reading(
                direction_deg=(
                    last_valid_sample.wind_dir_corrected_deg if last_valid_sample else None
                ),
                is_active_valid=False,
                is_calm=False,
            )
            self.numeric_dir_label.setText("---° — STALE")
            self.numeric_dir_label.setStyleSheet(
                f"color: {COLORS['warn_amber']}; font-size: 15px; font-weight: 700;"
            )
            if last_valid_sample and last_valid_sample.wind_dir_corrected_deg is not None:
                self.detail_label.setText(
                    f"Dato obsoleto — ultima valida: {last_valid_sample.wind_dir_corrected_deg:05.1f}° ({age_txt} fa)"
                )
            else:
                self.detail_label.setText(f"Dato obsoleto ({age_txt} fa)")
            return

        if not last_sample.is_valid:
            # Never present last valid direction as an active live reading
            age_txt = f" ({last_valid_age_s:.1f} s fa)" if last_valid_age_s is not None else ""
            self.status_badge.setText(last_sample.quality_code.value)
            self.status_badge.setStyleSheet(build_badge_style(COLORS["err_red"], "#FFFFFF"))
            self.dial.set_reading(direction_deg=None, is_active_valid=False, is_calm=False)
            self.numeric_dir_label.setText("---° — ERRORE")
            self.numeric_dir_label.setStyleSheet(
                f"color: {COLORS['err_red']}; font-size: 15px; font-weight: 700;"
            )
            if last_valid_sample and last_valid_sample.wind_dir_corrected_deg is not None:
                self.detail_label.setText(
                    f"Misura non valida [{last_sample.quality_code.value}] • "
                    f"ultima valida: {last_valid_sample.wind_dir_corrected_deg:05.1f}°{age_txt}"
                )
            else:
                self.detail_label.setText(f"Misura non valida: {last_sample.quality_code.value}")
            return

        if last_sample.quality_code == QualityCode.CALM:
            self.status_badge.setText("CALMA")
            self.status_badge.setStyleSheet(build_badge_style(COLORS["accent_cyan"], "#0B1220"))
            self.dial.set_reading(
                direction_deg=last_sample.wind_dir_corrected_deg,
                is_active_valid=True,
                is_calm=True,
            )
            self.numeric_dir_label.setText("CALMA — dir. N/S")
            self.numeric_dir_label.setStyleSheet(
                f"color: {COLORS['accent_cyan']}; font-size: 15px; font-weight: 700;"
            )
            self.detail_label.setText(
                f"0.0 m/s • direzione grezza {last_sample.wind_dir_raw_deg}° non significativa"
            )
            return

        # Valid active wind reading
        corr = float(last_sample.wind_dir_corrected_deg or 0.0)
        sector = direction_to_cardinal_it(corr)
        self.status_badge.setText("LIVE")
        self.status_badge.setStyleSheet(build_badge_style(COLORS["ok_green"], "#0B1220"))
        self.dial.set_reading(direction_deg=corr, is_active_valid=True, is_calm=False)
        self.numeric_dir_label.setText(f"{corr:05.1f}° — {sector}")
        self.numeric_dir_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 16px; font-weight: 700;"
        )
        spd_txt = (
            f"{last_sample.wind_speed_mps:.1f} m/s"
            if last_sample.wind_speed_mps is not None
            else "--.- m/s"
        )
        self.detail_label.setText(
            f"Provenienza • {spd_txt} • Grezza: {last_sample.wind_dir_raw_deg}°"
        )
