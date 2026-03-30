"""
Comics Preview Docker for Krita

SPDX-FileCopyrightText: 2026 Contributors
SPDX-License-Identifier: GPL-3.0-or-later

A dock panel that displays page previews for a comic project managed by
Krita's Comics Project Management Tools (CPMT) plugin.

Features
--------
* Automatically detects the comic project when you open a page .kra file
  (walks up the directory tree looking for comicConfig.json).
* Shows the current page and follows the active document as you switch tabs.
* Spread (two-page) view and single-page view.
* Toggle between the lightweight preview thumbnail (preview.png) stored
  inside the .kra zip and the full merged composite (mergedimage.png).
* Manual project load via the folder button.
* Previous / Next navigation with keyboard-friendly toolbar buttons.
"""

import os
import zipfile
import json

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel,
        QSizePolicy, QToolButton, QFileDialog,
    )
    from PyQt6.QtGui import QImage, QPainter, QShortcut, QKeySequence
    from PyQt6.QtCore import QSize, Qt, QTimer
except ImportError:
    from PyQt5.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel,
        QSizePolicy, QToolButton, QFileDialog, QShortcut,
    )
    from PyQt5.QtGui import QImage, QPainter
    from PyQt5.QtCore import QSize, Qt, QTimer
    from PyQt5.QtGui import QKeySequence

from krita import DockWidget, DockWidgetFactory, DockWidgetFactoryBase, Krita

DOCKER_ID = "comics_preview_docker"
DOCKER_TITLE = "Comics Preview"

# How many directory levels to walk up when searching for comicConfig.json.
_CONFIG_SEARCH_DEPTH = 2


class PageViewer(QWidget):
    """Widget that scales a QImage to fill its area, respecting aspect ratio."""

    def __init__(self, alignment=Qt.AlignmentFlag.AlignCenter, parent=None):
        super().__init__(parent)
        self._image = QImage()
        self._alignment = alignment
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(40, 40)

    def set_image(self, image):
        self._image = image
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.darkGray)

        if self._image.isNull():
            painter.setPen(Qt.GlobalColor.gray)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "—")
            return

        dpr = self.devicePixelRatioF()
        target = QSize(int(self.width() * dpr), int(self.height() * dpr))

        mode = (
            Qt.TransformationMode.FastTransformation
            if self._image.width() <= target.width()
            else Qt.TransformationMode.SmoothTransformation
        )
        scaled = self._image.scaled(
            target, Qt.AspectRatioMode.KeepAspectRatio, mode
        )
        scaled.setDevicePixelRatio(dpr)

        free_w = self.width() - int(scaled.width() / dpr)
        free_h = self.height() - int(scaled.height() / dpr)

        align = self._alignment
        if align & Qt.AlignmentFlag.AlignLeft:
            x = 0
        elif align & Qt.AlignmentFlag.AlignRight:
            x = free_w
        else:
            x = free_w // 2
        y = free_h // 2

        painter.drawImage(x, y, scaled)

    def sizeHint(self):
        return QSize(160, 220)


class ComicsPreviewDocker(DockWidget):
    """Dock panel showing page previews from a CPMT comic project."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(DOCKER_TITLE)

        self._config_path = None
        self._project_url = ""
        self._pages = []          # list[str]  relative paths from comicConfig.json
        self._project_name = ""
        self._current_index = 0
        self._spread_mode = True
        self._use_merged = False  # False → preview.png  True → mergedimage.png
        self._rtl = False         # True = rightToLeft (manga)

        self._auto_reload_timer = QTimer(self)
        self._auto_reload_timer.setInterval(5000)  # 5 seconds
        self._auto_reload_timer.timeout.connect(self._slot_reload)

        self._build_ui()
        self._refresh_nav()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self):
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)

        # ── top bar ────────────────────────────────────────────────────
        top = QHBoxLayout()
        top.setSpacing(2)

        self._project_label = QLabel("No project")
        self._project_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self._project_label.setToolTip("Active comic project (comicConfig.json)")
        top.addWidget(self._project_label)

        self._open_btn = QToolButton()
        self._open_btn.setText("📂")
        self._open_btn.setToolTip("Open comicConfig.json manually")
        self._open_btn.clicked.connect(self._slot_open_project)
        top.addWidget(self._open_btn)

        self._spread_btn = QToolButton()
        self._spread_btn.setText("▣")
        self._spread_btn.setToolTip("Toggle two-page spread view")
        self._spread_btn.setCheckable(True)
        self._spread_btn.setChecked(True)  # spread on by default
        self._spread_btn.toggled.connect(self._slot_toggle_spread)
        top.addWidget(self._spread_btn)

        self._hq_btn = QToolButton()
        self._hq_btn.setText("HQ")
        self._hq_btn.setToolTip(
            "High quality: load full merged image (mergedimage.png) instead of "
            "the small preview thumbnail (preview.png).\n"
            "Warning: may be slow for large files."
        )
        self._hq_btn.setCheckable(True)
        self._hq_btn.toggled.connect(self._slot_toggle_quality)
        top.addWidget(self._hq_btn)

        self._reload_btn = QToolButton()
        self._reload_btn.setText("🔄")
        self._reload_btn.setToolTip("Reload project (re-read comicConfig.json and refresh images)")
        self._reload_btn.clicked.connect(self._slot_reload)
        top.addWidget(self._reload_btn)

        self._auto_reload_btn = QToolButton()
        self._auto_reload_btn.setText("⟳")
        self._auto_reload_btn.setToolTip(
            "Auto-reload: automatically reload the project every 5 seconds.\n"
            "Useful when page order is being changed externally."
        )
        self._auto_reload_btn.setCheckable(True)
        self._auto_reload_btn.toggled.connect(self._slot_toggle_auto_reload)
        top.addWidget(self._auto_reload_btn)

        layout.addLayout(top)

        # ── page viewer area ───────────────────────────────────────────
        viewer_container = QWidget()
        viewer_layout = QHBoxLayout(viewer_container)
        viewer_layout.setContentsMargins(0, 0, 0, 0)
        viewer_layout.setSpacing(1)

        self._left_viewer = PageViewer(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._right_viewer = PageViewer(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        # spread is on by default

        viewer_layout.addWidget(self._left_viewer)
        viewer_layout.addWidget(self._right_viewer)
        layout.addWidget(viewer_container, stretch=1)

        # ── navigation bar ─────────────────────────────────────────────
        nav = QHBoxLayout()
        nav.setSpacing(2)

        self._first_btn = QToolButton()
        self._first_btn.setText("⏮")
        self._first_btn.setToolTip("First page")
        self._first_btn.clicked.connect(self._slot_first)
        nav.addWidget(self._first_btn)

        self._prev_btn = QToolButton()
        self._prev_btn.setText("◀")
        self._prev_btn.setToolTip("Previous page")
        self._prev_btn.clicked.connect(self._slot_prev)
        nav.addWidget(self._prev_btn)

        self._page_label = QLabel("— / —")
        self._page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._page_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        nav.addWidget(self._page_label)

        self._next_btn = QToolButton()
        self._next_btn.setText("▶")
        self._next_btn.setToolTip("Next page")
        self._next_btn.clicked.connect(self._slot_next)
        nav.addWidget(self._next_btn)

        self._last_btn = QToolButton()
        self._last_btn.setText("⏭")
        self._last_btn.setToolTip("Last page")
        self._last_btn.clicked.connect(self._slot_last)
        nav.addWidget(self._last_btn)

        layout.addLayout(nav)

        # ── keyboard shortcuts (active when dock or a child has focus) ──
        root.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        ctx = Qt.ShortcutContext.WidgetWithChildrenShortcut
        for key, slot in (
            (Qt.Key.Key_Left,  self._slot_prev),
            (Qt.Key.Key_Right, self._slot_next),
            (Qt.Key.Key_Home,  self._slot_first),
            (Qt.Key.Key_End,   self._slot_last),
        ):
            sc = QShortcut(QKeySequence(key), root)
            sc.setContext(ctx)
            sc.activated.connect(slot)

        self.setWidget(root)

    # ------------------------------------------------------------------
    # Project loading
    # ------------------------------------------------------------------

    def _slot_open_project(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Comic Config",
            "",
            "Comic Config (comicConfig.json);;JSON Files (*.json)",
        )
        if path and os.path.exists(path):
            self._load_project(path)

    def _load_project(self, config_path):
        data = None
        for enc in ("utf-16", "utf-8"):
            try:
                with open(config_path, "r", newline="", encoding=enc) as f:
                    data = json.load(f)
                break
            except Exception:
                continue
        if data is None:
            return

        self._config_path = config_path
        self._project_url = os.path.dirname(config_path)
        self._pages = data.get("pages", [])
        self._project_name = data.get(
            "projectName", os.path.basename(self._project_url)
        )
        self._rtl = data.get("readingDirection", "leftToRight") == "rightToLeft"
        self._project_label.setText(self._project_name)
        self._project_label.setToolTip(
            "{} ({})".format(config_path, "右→左" if self._rtl else "左→右")
        )
        self._current_index = 0
        self._refresh_nav()
        self._render()

    def _find_config_for(self, doc_url):
        """
        Starting from the directory that contains *doc_url*, walk up the tree
        looking for ``comicConfig.json``.  Returns the path if found, else None.
        """
        if not doc_url:
            return None
        directory = os.path.dirname(os.path.abspath(doc_url))
        for _ in range(_CONFIG_SEARCH_DEPTH):
            candidate = os.path.join(directory, "comicConfig.json")
            if os.path.exists(candidate):
                return candidate
            parent = os.path.dirname(directory)
            if parent == directory:
                break
            directory = parent
        return None

    def _page_index_for(self, doc_url):
        """Return the index of *doc_url* in ``self._pages``, or None."""
        if not self._pages or not doc_url:
            return None
        doc_norm = os.path.normcase(os.path.abspath(doc_url))
        for i, rel in enumerate(self._pages):
            abs_page = os.path.normcase(
                os.path.abspath(os.path.join(self._project_url, rel))
            )
            if abs_page == doc_norm:
                return i
        # Fallback: match by filename only
        doc_base = os.path.basename(doc_url)
        for i, rel in enumerate(self._pages):
            if os.path.basename(rel) == doc_base:
                return i
        return None

    # ------------------------------------------------------------------
    # DockWidget interface
    # ------------------------------------------------------------------

    def canvasChanged(self, canvas):
        # Defer slightly so the active document is fully registered.
        QTimer.singleShot(100, self._sync_with_active_document)

    def _sync_with_active_document(self):
        doc = Krita.instance().activeDocument()
        if doc is None:
            return
        doc_url = doc.fileName()
        if not doc_url:
            return

        # Auto-load project if it changed.
        config = self._find_config_for(doc_url)
        if config and config != self._config_path:
            self._load_project(config)

        # Jump to the page that corresponds to the active document.
        if self._config_path:
            idx = self._page_index_for(doc_url)
            if idx is not None and idx != self._current_index:
                self._current_index = idx
                self._refresh_nav()
                self._render()

    # ------------------------------------------------------------------
    # Navigation slots
    # ------------------------------------------------------------------

    def _slot_first(self):
        # ⏮ = leftmost button = visually the leftmost page
        # RTL: leftmost = highest index  /  LTR: leftmost = index 0
        if self._rtl:
            if self._pages:
                self._current_index = len(self._pages) - 1
        else:
            self._current_index = 0
        self._refresh_nav()
        self._render()

    def _slot_prev(self):
        if not self._pages:
            return
        step = 2 if self._spread_mode else 1
        # RTL: ◀ = move left visually = higher index
        if self._rtl:
            self._current_index = min(len(self._pages) - 1, self._current_index + step)
        else:
            self._current_index = max(0, self._current_index - step)
        self._refresh_nav()
        self._render()

    def _slot_next(self):
        if not self._pages:
            return
        step = 2 if self._spread_mode else 1
        # RTL: ▶ = move right visually = lower index
        if self._rtl:
            self._current_index = max(0, self._current_index - step)
        else:
            self._current_index = min(len(self._pages) - 1, self._current_index + step)
        self._refresh_nav()
        self._render()

    def _slot_last(self):
        # ⏭ = rightmost button = visually the rightmost page
        # RTL: rightmost = index 0  /  LTR: rightmost = last index
        if self._rtl:
            self._current_index = 0
        else:
            if self._pages:
                self._current_index = len(self._pages) - 1
        self._refresh_nav()
        self._render()

    def _slot_toggle_spread(self, checked):
        self._spread_mode = checked
        if checked:
            self._right_viewer.show()
        else:
            self._right_viewer.hide()
        self._render()

    def _slot_toggle_quality(self, checked):
        self._use_merged = checked
        self._render()

    def _slot_reload(self):
        """Re-read comicConfig.json and refresh the current view."""
        if not self._config_path or not os.path.exists(self._config_path):
            return
        # Remember the current page filename so we can restore position after reload.
        current_page_rel = (
            self._pages[self._current_index]
            if self._pages and 0 <= self._current_index < len(self._pages)
            else None
        )
        self._load_project(self._config_path)
        # Restore position by filename if possible.
        if current_page_rel is not None:
            for i, rel in enumerate(self._pages):
                if os.path.normcase(rel) == os.path.normcase(current_page_rel):
                    self._current_index = i
                    break
        self._refresh_nav()
        self._render()

    def _slot_toggle_auto_reload(self, checked):
        if checked:
            self._auto_reload_timer.start()
        else:
            self._auto_reload_timer.stop()

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------

    def _refresh_nav(self):
        total = len(self._pages)
        idx = self._current_index
        has = total > 0
        can_go_lower = has and idx > 0
        can_go_higher = has and idx < total - 1
        # RTL: ⏮◀ are the "advance" buttons (toward higher index, i.e. visually left)
        #       ▶⏭ are the "back" buttons (toward lower index, i.e. visually right)
        if self._rtl:
            self._first_btn.setEnabled(can_go_higher)
            self._prev_btn.setEnabled(can_go_higher)
            self._next_btn.setEnabled(can_go_lower)
            self._last_btn.setEnabled(can_go_lower)
        else:
            self._first_btn.setEnabled(can_go_lower)
            self._prev_btn.setEnabled(can_go_lower)
            self._next_btn.setEnabled(can_go_higher)
            self._last_btn.setEnabled(can_go_higher)
        self._page_label.setText(
            "{} / {}".format(idx + 1, total) if has else "— / —"
        )

    def _load_image(self, index):
        """Load and return the page image at *index*, or an empty QImage."""
        if index < 0 or index >= len(self._pages):
            return QImage()
        abs_path = os.path.join(self._project_url, self._pages[index])
        if not os.path.exists(abs_path):
            return QImage()
        try:
            with zipfile.ZipFile(abs_path, "r") as zf:
                names = zf.namelist()
                if self._use_merged and "mergedimage.png" in names:
                    key = "mergedimage.png"
                elif "preview.png" in names:
                    key = "preview.png"
                else:
                    return QImage()
                img = QImage.fromData(zf.read(key))
                img.setDevicePixelRatio(self.devicePixelRatioF())
                return img
        except Exception:
            return QImage()

    def _render(self):
        """Update the viewer widget(s) for the current page index."""
        idx = self._current_index
        if self._spread_mode:
            # rightToLeft (manga): index 0 is on the right (recto).
            #   even index → right,  odd index → left
            # leftToRight (Western): index 0 is on the left (recto).
            #   even index → left,  odd index → right
            if self._rtl:
                if idx % 2 == 0:
                    left_idx, right_idx = idx + 1, idx
                else:
                    left_idx, right_idx = idx, idx - 1
            else:
                if idx % 2 == 0:
                    left_idx, right_idx = idx, idx + 1
                else:
                    left_idx, right_idx = idx - 1, idx
            self._left_viewer.set_image(self._load_image(left_idx))
            self._right_viewer.set_image(self._load_image(right_idx))
        else:
            self._left_viewer.set_image(self._load_image(idx))


# Register the docker with Krita.
Application.addDockWidgetFactory(
    DockWidgetFactory(
        DOCKER_ID,
        DockWidgetFactoryBase.DockPosition.DockRight,
        ComicsPreviewDocker,
    )
)
