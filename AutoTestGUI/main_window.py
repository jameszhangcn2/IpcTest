import os
import sys
import yaml
import json
import cv2
from PyQt5.QtCore import Qt, QTimer, QDateTime, QPoint, pyqtSignal, QUrl, QThread
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QComboBox, QLineEdit,
    QPushButton, QTextEdit, QLabel, QGroupBox, QSpinBox, QMessageBox,
    QInputDialog, QCheckBox, QFileDialog, QHeaderView, QFrame, QProgressBar
)
from PyQt5.QtGui import QBrush, QColor, QImage, QPixmap, QPainter, QPen, QDesktopServices
from run_controller import TestRunner
from datetime import datetime
from report_generator import generate_html_report
from roi_calib_panel import RoiCalibWidget
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from case_status_panel import CaseStatusPanel

LANG_CONFIG_PATH = "config/lang_setting.json"
I18N_FOLDER = "i18n"

def global_except_hook(exc_type, exc_value, exc_traceback):
    import traceback
    err_msg = "====Uncaught Exception====\n" + "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    print(err_msg)
    try:
        if 'win' in globals() and hasattr(win, "txt_log"):
            win.txt_log.append(err_msg)
    except Exception:
        pass
sys.excepthook = global_except_hook


class CaseDirMonitorHandler(FileSystemEventHandler):
    def __init__(self, sig_refresh):
        super().__init__()
        self.sig_refresh = sig_refresh
        self._debounce_timer = None

    def on_any_event(self, event):
        if event.is_directory or (event.src_path and event.src_path.lower().endswith(".py")):
            if self._debounce_timer is not None:
                try:
                    self._debounce_timer.cancel()
                except Exception:
                    pass
            from threading import Timer
            self._debounce_timer = Timer(0.3, lambda: self.sig_refresh.emit())
            self._debounce_timer.start()


class ProjectCaseTree(QTreeWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(1)
        self._header_label_key = "test_case_title"
        self.setHeaderLabels(["test_case_title"])
        self._is_program_change = False
        self.itemChanged.connect(self._on_item_check_changed)

    def update_header_text(self, text):
        self.setHeaderLabels([text])

    def reload_all_cases(self, proj_dict):
        self.clear()
        for proj_name, proj_info in proj_dict.items():
            proj_item = QTreeWidgetItem([proj_name])
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
            proj_item.setFlags(flags)
            proj_item.setCheckState(0, Qt.Unchecked)
            case_rel_dir = proj_info.get("case_dir", "")
            if case_rel_dir:
                base_cfg = os.path.dirname(os.path.abspath("config/canoe_config.yaml"))
                abs_case_dir = os.path.abspath(os.path.join(base_cfg, case_rel_dir))
                if os.path.isdir(abs_case_dir):
                    for module_name in sorted(os.listdir(abs_case_dir)):
                        module_full = os.path.join(abs_case_dir, module_name)
                        if not os.path.isdir(module_full):
                            continue
                        mod_item = QTreeWidgetItem([module_name])
                        mod_flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
                        mod_item.setFlags(mod_flags)
                        mod_item.setCheckState(0, Qt.Unchecked)
                        for fname in sorted(os.listdir(module_full)):
                            if fname.startswith("test_") and fname.lower().endswith(".py"):
                                full_path = os.path.abspath(os.path.join(module_full, fname))
                                case_item = QTreeWidgetItem(mod_item, [fname])
                                case_flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
                                case_item.setFlags(case_flags)
                                case_item.setCheckState(0, Qt.Unchecked)
                                case_item.setData(0, Qt.UserRole, full_path)
                        if mod_item.childCount() > 0:
                            proj_item.addChild(mod_item)
            proj_item.setExpanded(True)
            self.addTopLevelItem(proj_item)

    def _on_item_check_changed(self, item, col):
        if col != 0:
            return
        if self._is_program_change:
            return
        parent = item.parent()
        self._is_program_change = True
        try:
            if parent is None or parent.parent() is None:
                state = item.checkState(0)
                for idx in range(item.childCount()):
                    child = item.child(idx)
                    child.setCheckState(0, state)
            self._update_ancestor_check_state(item)
        finally:
            self._is_program_change = False

    def _update_ancestor_check_state(self, item):
        parent = item.parent()
        if parent is None:
            return
        all_checked = True
        any_checked = False
        for idx in range(parent.childCount()):
            s = parent.child(idx).checkState(0)
            if s == Qt.Checked:
                any_checked = True
            else:
                all_checked = False
        if all_checked:
            parent.setCheckState(0, Qt.Checked)
        elif any_checked:
            parent.setCheckState(0, Qt.PartiallyChecked)
        else:
            parent.setCheckState(0, Qt.Unchecked)
        self._update_ancestor_check_state(parent)

    def get_checked_case_list(self):
        res = []
        for top_idx in range(self.topLevelItemCount()):
            proj_item = self.topLevelItem(top_idx)
            for mod_idx in range(proj_item.childCount()):
                mod_item = proj_item.child(mod_idx)
                for case_idx in range(mod_item.childCount()):
                    case_item = mod_item.child(case_idx)
                    if case_item.checkState(0) == Qt.Checked:
                        res.append(case_item.data(0, Qt.UserRole))
        return res

    def select_all_enabled(self):
        self._is_program_change = True
        try:
            for top_idx in range(self.topLevelItemCount()):
                proj_item = self.topLevelItem(top_idx)
                for mod_idx in range(proj_item.childCount()):
                    mod_item = proj_item.child(mod_idx)
                    for case_idx in range(mod_item.childCount()):
                        case_item = mod_item.child(case_idx)
                        case_item.setCheckState(0, Qt.Checked)
        finally:
            self._is_program_change = False

    def clear_all_selection(self):
        self._is_program_change = True
        try:
            for top_idx in range(self.topLevelItemCount()):
                proj_item = self.topLevelItem(top_idx)
                proj_item.setCheckState(0, Qt.Unchecked)
        finally:
            self._is_program_change = False

    def reset_case_color(self):
        it = QTreeWidgetItemIterator(self)
        while it.value():
            item = it.value()
            if item.childCount() == 0 and item.data(0, Qt.UserRole):
                item.setForeground(0, QBrush(QColor("#000000")))
            it += 1

    def set_case_result_color(self, case_full_path: str, is_pass: bool):
        self.setUpdatesEnabled(False)
        it = QTreeWidgetItemIterator(self)
        while it.value():
            item = it.value()
            ud = item.data(0, Qt.UserRole)
            if ud and ud == case_full_path:
                if is_pass:
                    item.setForeground(0, QBrush(QColor("#16a34a")))
                else:
                    item.setForeground(0, QBrush(QColor("#dc2626")))
                break
            it += 1
        self.setUpdatesEnabled(True)


class NoEditColumnTreeWidget(QTreeWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.col_name_key = "tbl_name"
        self.col_path_key = "tbl_file_path"
        self.col_ch_key = "label_channel_no"
        self.col_baud_key = "tbl_baud"

    def update_headers(self, name_txt, path_txt, ch_txt, baud_txt):
        self.setHeaderLabels([name_txt, path_txt, ch_txt, baud_txt])

    def mouseDoubleClickEvent(self, event):
        index = self.indexAt(event.pos())
        if index.isValid():
            col = index.column()
            item = self.itemFromIndex(index)
            ud = item.data(0, Qt.UserRole)
            if ud:
                if ud["type"] == "project" and col == 1:
                    event.accept()
                    return
                if ud["type"] == "channel" and col == 1:
                    event.accept()
                    return
        super().mouseDoubleClickEvent(event)


class RunnerThread(QThread):
    sig_log = pyqtSignal(str)
    sig_case_start = pyqtSignal(str)
    sig_case_done = pyqtSignal(str, bool, float)
    sig_pause = pyqtSignal()

    def __init__(self, runner, run_args):
        super().__init__()
        self.runner = runner
        self.run_args = run_args
        self.runner.log_callback = self.sig_log.emit
        self.runner.case_start_callback = self.sig_case_start.emit
        self.runner.case_result_callback = self.sig_case_done.emit
        self.runner.on_pause_callback = self.sig_pause.emit

    def run(self):
        self.runner.run(**self.run_args)


class ROIPreviewLabel(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background:black;")
        self.setMouseTracking(True)
        self._src_w = 0
        self._src_h = 0
        self._display_w = 0
        self._display_h = 0
        self._offset_x = 0
        self._offset_y = 0
        self.drawing = False
        self.start_pos = QPoint()
        self.end_pos = QPoint()
        self.current_roi_rect = None
        self.roi_callback = None

    def set_frame(self, src_w, src_h, qimg):
        self._src_w = src_w
        self._src_h = src_h
        scaled = QPixmap.fromImage(qimg).scaled(
            self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self._display_w = scaled.width()
        self._display_h = scaled.height()
        self._offset_x = (self.width() - scaled.width()) // 2
        self._offset_y = (self.height() - scaled.height()) // 2
        self.setPixmap(scaled)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.pixmap() is None:
            return
        painter = QPainter(self)
        pen = QPen(Qt.red, 2, Qt.SolidLine)
        painter.setPen(pen)
        if self.drawing and not self.start_pos.isNull() and not self.end_pos.isNull():
            x1 = min(self.start_pos.x(), self.end_pos.x())
            y1 = min(self.start_pos.y(), self.end_pos.y())
            w = abs(self.end_pos.x() - self.start_pos.x())
            h = abs(self.end_pos.y() - self.start_pos.y())
            painter.drawRect(x1, y1, w, h)
        elif self.current_roi_rect is not None:
            x, y, w, h = self.current_roi_rect
            painter.drawRect(x, y, w, h)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drawing = True
            self.start_pos = event.pos()
            self.end_pos = event.pos()
            self.current_roi_rect = None
            self.update()

    def mouseMoveEvent(self, event):
        if self.drawing:
            self.end_pos = event.pos()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.drawing:
            self.drawing = False
            if self.start_pos.isNull() or self.end_pos.isNull():
                return
            if self._display_w <= 0 or self._display_h <= 0:
                return
            x1 = max(0, min(self.start_pos.x(), self.end_pos.x()) - self._offset_x)
            y1 = max(0, min(self.start_pos.y(), self.end_pos.y()) - self._offset_y)
            x2 = max(0, max(self.start_pos.x(), self.end_pos.x()) - self._offset_x)
            y2 = max(0, max(self.start_pos.y(), self.end_pos.y()) - self._offset_y)
            x1 = min(x1, self._display_w)
            y1 = min(y1, self._display_h)
            x2 = min(x2, self._display_w)
            y2 = min(y2, self._display_h)
            scale_x = self._src_w / self._display_w
            scale_y = self._src_h / self._display_h
            roi_x = int(x1 * scale_x)
            roi_y = int(y1 * scale_y)
            roi_w = int((x2 - x1) * scale_x)
            roi_h = int((y2 - y1) * scale_y)
            if roi_w > 0 and roi_h > 0:
                self.current_roi_rect = (x1 + self._offset_x, y1 + self._offset_y, x2 - x1, y2 - y1)
                if self.roi_callback:
                    self.roi_callback(roi_x, roi_y, roi_w, roi_h)
            self.update()


class CameraManager(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_win = parent
        self.camera_config_file = "config/camera_config.yaml"
        self.all_cam_indices = []
        self.cam_name_map = {}
        self.cap_prev = None
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_preview)
        self.recording = False
        self.video_writer = None
        self.video_out_path = ""
        self.rec_cap = None
        self.rec_timer = None

        self.gb_scan = None
        self.btn_scan = None
        self.lab_cam_list = None
        self.gb_sel = None
        self.lbl_photo_cam = None
        self.cbo_photo_cam = None
        self.lbl_video_cam = None
        self.cbo_video_cam = None
        self.gb_param = None
        self.lbl_photo_res = None
        self.cbo_photo_res = None
        self.lbl_video_res = None
        self.cbo_video_res = None
        self.lbl_roi = None
        self.edt_roi_x = None
        self.edt_roi_y = None
        self.edt_roi_w = None
        self.edt_roi_h = None
        self.lbl_algo = None
        self.cbo_algo = None
        self.gb_preview = None
        self.lab_preview = None
        self.btn_start_preview = None
        self.btn_stop_preview = None
        self.btn_capture = None
        self.btn_rec_start = None
        self.btn_rec_stop = None
        self.btn_save_cfg = None
        self.btn_load_cfg = None

        self._build_ui()
        self.scan_cameras()
        self.load_camera_config()
        os.makedirs("camera_captures", exist_ok=True)
        os.makedirs("camera_records", exist_ok=True)

    def tr(self, key):
        return self.main_win.tr_text(key)

    @staticmethod
    def parse_res(s: str):
        try:
            w, h = map(int, s.split("x"))
            return w, h
        except Exception:
            return 640, 480

    def _build_ui(self):
        layout = QVBoxLayout(self)
        self.gb_scan = QGroupBox("")
        scan_layout = QHBoxLayout(self.gb_scan)
        self.btn_scan = QPushButton("")
        self.lab_cam_list = QLabel("")
        scan_layout.addWidget(self.btn_scan)
        scan_layout.addWidget(self.lab_cam_list)
        self.btn_scan.clicked.connect(self.scan_cameras)

        self.gb_sel = QGroupBox("")
        sel_layout = QHBoxLayout(self.gb_sel)
        self.lbl_photo_cam = QLabel("")
        self.cbo_photo_cam = QComboBox()
        sel_layout.addWidget(self.lbl_photo_cam)
        sel_layout.addWidget(self.cbo_photo_cam)
        self.lbl_video_cam = QLabel("")
        self.cbo_video_cam = QComboBox()
        sel_layout.addWidget(self.lbl_video_cam)
        sel_layout.addWidget(self.cbo_video_cam)

        self.gb_param = QGroupBox("")
        param_layout = QVBoxLayout(self.gb_param)
        res_layout = QHBoxLayout()
        self.lbl_photo_res = QLabel("")
        self.cbo_photo_res = QComboBox()
        self.cbo_photo_res.addItems(["640x480", "1280x720", "1920x1080", "自定义"])
        res_layout.addWidget(self.lbl_photo_res)
        res_layout.addWidget(self.cbo_photo_res)
        self.lbl_video_res = QLabel("")
        self.cbo_video_res = QComboBox()
        self.cbo_video_res.addItems(["640x480", "1280x720", "1920x1080", "自定义"])
        res_layout.addWidget(self.lbl_video_res)
        res_layout.addWidget(self.cbo_video_res)
        roi_layout = QHBoxLayout()
        self.lbl_roi = QLabel("")
        self.edt_roi_x = QLineEdit("0")
        self.edt_roi_y = QLineEdit("0")
        self.edt_roi_w = QLineEdit("640")
        self.edt_roi_h = QLineEdit("480")
        roi_layout.addWidget(self.lbl_roi)
        roi_layout.addWidget(self.edt_roi_x)
        roi_layout.addWidget(self.edt_roi_y)
        roi_layout.addWidget(self.edt_roi_w)
        roi_layout.addWidget(self.edt_roi_h)
        algo_layout = QHBoxLayout()
        self.lbl_algo = QLabel("")
        self.cbo_algo = QComboBox()
        self.cbo_algo.addItems(["opencv_template", "sift"])
        algo_layout.addWidget(self.lbl_algo)
        algo_layout.addWidget(self.cbo_algo)
        param_layout.addLayout(res_layout)
        param_layout.addLayout(roi_layout)
        param_layout.addLayout(algo_layout)

        self.gb_preview = QGroupBox("")
        prev_layout = QVBoxLayout(self.gb_preview)
        self.lab_preview = ROIPreviewLabel()
        self.lab_preview.setFixedSize(640, 360)
        self.lab_preview.roi_callback = self.on_roi_selected
        prev_layout.addWidget(self.lab_preview)
        btn_layout = QHBoxLayout()
        self.btn_start_preview = QPushButton("")
        self.btn_stop_preview = QPushButton("")
        self.btn_capture = QPushButton("")
        self.btn_rec_start = QPushButton("")
        self.btn_rec_stop = QPushButton("")
        self.btn_save_cfg = QPushButton("")
        self.btn_load_cfg = QPushButton("")
        self.btn_rec_stop.setEnabled(False)
        btn_layout.addWidget(self.btn_start_preview)
        btn_layout.addWidget(self.btn_stop_preview)
        btn_layout.addWidget(self.btn_capture)
        btn_layout.addWidget(self.btn_rec_start)
        btn_layout.addWidget(self.btn_rec_stop)
        btn_layout.addWidget(self.btn_save_cfg)
        btn_layout.addWidget(self.btn_load_cfg)
        self.btn_start_preview.clicked.connect(self.start_preview)
        self.btn_stop_preview.clicked.connect(self.stop_preview)
        self.btn_capture.clicked.connect(self.do_capture)
        self.btn_rec_start.clicked.connect(self.start_record)
        self.btn_rec_stop.clicked.connect(self.stop_record)
        self.btn_save_cfg.clicked.connect(self.save_camera_config)
        self.btn_load_cfg.clicked.connect(self.load_camera_config)

        layout.addWidget(self.gb_scan)
        layout.addWidget(self.gb_sel)
        layout.addWidget(self.gb_param)
        layout.addWidget(self.gb_preview)
        layout.addLayout(btn_layout)
        layout.addStretch()

    def retranslate_ui(self):
        self.gb_scan.setTitle(self.tr("group_camera_list"))
        self.btn_scan.setText(self.tr("btn_scan_cam"))
        self.gb_sel.setTitle("")
        self.lbl_photo_cam.setText(self.tr("label_photo_cam"))
        self.lbl_video_cam.setText(self.tr("label_video_cam"))
        self.gb_param.setTitle(self.tr("group_camera_param"))
        self.lbl_photo_res.setText(self.tr("label_photo_res"))
        self.lbl_video_res.setText(self.tr("label_video_res"))
        self.lbl_roi.setText(self.tr("label_roi"))
        self.lbl_algo.setText(self.tr("label_algo"))
        self.gb_preview.setTitle(self.tr("group_preview"))
        self.btn_start_preview.setText(self.tr("btn_start_preview"))
        self.btn_stop_preview.setText(self.tr("btn_stop_preview"))
        self.btn_capture.setText(self.tr("btn_capture"))
        self.btn_rec_start.setText(self.tr("btn_rec_start"))
        self.btn_rec_stop.setText(self.tr("btn_rec_stop"))
        self.btn_save_cfg.setText(self.tr("btn_save_cfg"))
        self.btn_load_cfg.setText(self.tr("btn_load_cfg"))

    def on_roi_selected(self, x, y, w, h):
        self.edt_roi_x.setText(str(x))
        self.edt_roi_y.setText(str(y))
        self.edt_roi_w.setText(str(w))
        self.edt_roi_h.setText(str(h))

    def get_current_param(self):
        try:
            roi = {"x": int(self.edt_roi_x.text()), "y": int(self.edt_roi_y.text()), "w": int(self.edt_roi_w.text()), "h": int(self.edt_roi_h.text())}
        except ValueError:
            roi = {"x": 0, "y": 0, "w": 640, "h": 480}
        return {"photo_res": self.cbo_photo_res.currentText(), "video_res": self.cbo_video_res.currentText(), "roi": roi, "algorithm": self.cbo_algo.currentText()}

    def scan_cameras(self):
        self.all_cam_indices = []
        self.cam_name_map = {}
        for idx in range(10):
            cap = None
            try:
                cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
                if cap.isOpened():
                    self.all_cam_indices.append(idx)
                    self.cam_name_map[idx] = f"Camera {idx}"
            except Exception:
                pass
            finally:
                if cap is not None:
                    cap.release()
        self.cbo_photo_cam.clear()
        self.cbo_video_cam.clear()
        for i in self.all_cam_indices:
            self.cbo_photo_cam.addItem(f"{i} | {self.cam_name_map[i]}", i)
            self.cbo_video_cam.addItem(f"{i} | {self.cam_name_map[i]}", i)
        self.lab_cam_list.setText(f"{self.tr('cam_detected_prefix')}：{self.all_cam_indices}")

    def get_selected_photo_idx(self):
        return self.cbo_photo_cam.currentData()

    def get_selected_video_idx(self):
        return self.cbo_video_cam.currentData()

    def start_preview(self):
        idx = self.get_selected_photo_idx()
        if idx is None:
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("msg_no_project"))
            return
        self.stop_preview()
        try:
            self.cap_prev = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
            photo_res_str = self.cbo_photo_res.currentText()
            pw, ph = self.parse_res(photo_res_str)
            self.cap_prev.set(cv2.CAP_PROP_FRAME_WIDTH, pw)
            self.cap_prev.set(cv2.CAP_PROP_FRAME_HEIGHT, ph)
            if not self.cap_prev.isOpened():
                QMessageBox.warning(self, self.tr("msg_error"), "无法打开预览摄像头")
                self.cap_prev = None
                return
            real_w = int(self.cap_prev.get(cv2.CAP_PROP_FRAME_WIDTH))
            real_h = int(self.cap_prev.get(cv2.CAP_PROP_FRAME_HEIGHT))
            print(f"[ROI Calib] Camera actual resolution: {real_w} x {real_h}")
            self.timer.start(30)
        except Exception as e:
            QMessageBox.warning(self, self.tr("msg_error"), f"打开摄像头失败：{str(e)}")

    def update_preview(self):
        if self.cap_prev is None or not self.cap_prev.isOpened():
            return
        try:
            ret, frame = self.cap_prev.read()
            if not ret:
                return
            if self.recording and self.video_writer is not None:
                self.video_writer.write(frame)
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            src_h, src_w, ch = frame_rgb.shape
            bytes_per_line = ch * src_w
            qimg = QImage(frame_rgb.data, src_w, src_h, bytes_per_line, QImage.Format_RGB888)
            self.lab_preview.set_frame(src_w, src_h, qimg)
        except Exception:
            pass

    def stop_preview(self):
        self.timer.stop()
        if self.cap_prev:
            try:
                self.cap_prev.release()
            except Exception:
                pass
            self.cap_prev = None
        self.lab_preview.clear()

    def do_capture(self):
        idx = self.get_selected_photo_idx()
        if idx is None:
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("msg_no_project"))
            return
        cap = None
        try:
            if self.cap_prev and self.cap_prev.isOpened():
                cap = self.cap_prev
            else:
                cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
                photo_res_str = self.cbo_photo_res.currentText()
                pw, ph = self.parse_res(photo_res_str)
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, pw)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, ph)
                if not cap.isOpened():
                    QMessageBox.warning(self, self.tr("msg_error"), "打开拍照摄像头失败")
                    return
            ret, frame = cap.read()
            if not ret:
                QMessageBox.warning(self, self.tr("msg_error"), "读取图像失败")
                return
            ts = QDateTime.currentDateTime().toString("yyyyMMdd_HHmmss")
            fname = os.path.join("camera_captures", f"cap_{ts}.jpg")
            cv2.imwrite(fname, frame)
            QMessageBox.information(self, self.tr("msg_ok"), f"保存路径：{fname}")
        except Exception as e:
            QMessageBox.warning(self, self.tr("msg_error"), f"拍照失败：{str(e)}")
        finally:
            if cap is not None and cap is not self.cap_prev:
                cap.release()

    def start_record(self):
        idx = self.get_selected_video_idx()
        if idx is None:
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("msg_no_project"))
            return
        if self.recording:
            return
        try:
            self.rec_cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
            video_res_str = self.cbo_video_res.currentText()
            vw, vh = self.parse_res(video_res_str)
            self.rec_cap.set(cv2.CAP_PROP_FRAME_WIDTH, vw)
            self.rec_cap.set(cv2.CAP_PROP_FRAME_HEIGHT, vh)
            if not self.rec_cap.isOpened():
                QMessageBox.warning(self, self.tr("msg_error"), "录像摄像头打开失败")
                return
            w = int(self.rec_cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(self.rec_cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = self.rec_cap.get(cv2.CAP_PROP_FPS)
            if fps <= 0:
                fps = 25
            print(f"录像实际分辨率: {w} x {h}")
            ts = QDateTime.currentDateTime().toString("yyyyMMdd_HHmmss")
            self.video_out_path = os.path.join("camera_records", f"rec_{ts}.mp4")
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            self.video_writer = cv2.VideoWriter(self.video_out_path, fourcc, fps, (w, h))
            self.recording = True
            self.btn_rec_start.setEnabled(False)
            self.btn_rec_stop.setEnabled(True)
            self.cbo_video_cam.setEnabled(False)
            self.rec_timer = QTimer()
            self.rec_timer.timeout.connect(self._record_frame)
            self.rec_timer.start(int(1000 / fps))
            QMessageBox.information(self, self.tr("msg_info"), f"保存至：{self.video_out_path}")
        except Exception as e:
            QMessageBox.warning(self, self.tr("msg_error"), f"启动录像失败：{str(e)}")

    def _record_frame(self):
        if not self.recording or self.video_writer is None or self.rec_cap is None:
            return
        try:
            ret, frame = self.rec_cap.read()
            if ret:
                self.video_writer.write(frame)
        except Exception:
            pass

    def stop_record(self):
        if not self.recording:
            return
        try:
            self.recording = False
            if self.rec_timer:
                self.rec_timer.stop()
            if self.rec_cap:
                self.rec_cap.release()
            if self.video_writer:
                self.video_writer.release()
            self.video_writer = None
            self.rec_cap = None
            self.btn_rec_start.setEnabled(True)
            self.btn_rec_stop.setEnabled(False)
            self.cbo_video_cam.setEnabled(True)
            QMessageBox.information(self, self.tr("msg_info"), f"视频保存：{self.video_out_path}")
        except Exception as e:
            QMessageBox.warning(self, self.tr("msg_error"), f"停止录像异常：{str(e)}")

    def save_camera_config(self):
        try:
            param = self.get_current_param()
            data = {
                "photo_camera_index": self.get_selected_photo_idx(),
                "video_camera_index": self.get_selected_video_idx(),
                "photo_resolution": param["photo_res"],
                "video_resolution": param["video_res"],
                "roi": param["roi"],
                "algorithm": param["algorithm"],
            }
            with open(self.camera_config_file, "w", encoding="utf‑8") as f:
                yaml.dump(data, f, sort_keys=False, allow_unicode=True)
            QMessageBox.information(self, self.tr("msg_save_ok"), f"已保存到 {self.camera_config_file}")
        except Exception as e:
            QMessageBox.warning(self, self.tr("msg_warn"), str(e))

    def load_camera_config(self):
        if not os.path.exists(self.camera_config_file):
            return
        try:
            with open(self.camera_config_file, "r", encoding="utf‑8") as f:
                data = yaml.safe_load(f) or {}
            photo_idx = data.get("photo_camera_index")
            video_idx = data.get("video_camera_index")
            for i in range(self.cbo_photo_cam.count()):
                if self.cbo_photo_cam.itemData(i) == photo_idx:
                    self.cbo_photo_cam.setCurrentIndex(i)
                    break
            for i in range(self.cbo_video_cam.count()):
                if self.cbo_video_cam.itemData(i) == video_idx:
                    self.cbo_video_cam.setCurrentIndex(i)
                    break
            photo_res_text = data.get("photo_resolution", "640x480")
            video_res_text = data.get("video_resolution", "640x480")
            self.cbo_photo_res.setCurrentText(photo_res_text)
            self.cbo_video_res.setCurrentText(video_res_text)
            roi = data.get("roi", {"x": 0, "y": 0, "w": 640, "h": 480})
            self.edt_roi_x.setText(str(roi.get("x", 0)))
            self.edt_roi_y.setText(str(roi.get("y", 0)))
            self.edt_roi_w.setText(str(roi.get("w", 640)))
            self.edt_roi_h.setText(str(roi.get("h", 480)))
            algo = data.get("algorithm", "opencv_template")
            self.cbo_algo.setCurrentText(algo)
        except Exception as e:
            QMessageBox.warning(self, self.tr("msg_warn"), str(e))

    def closeEvent(self, event):
        self.stop_preview()
        if self.recording:
            self.stop_record()
        super().closeEvent(event)


class MainWindow(QMainWindow):
    sig_refresh_case_tree = pyqtSignal()
    sig_language_changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        global win
        win = self
        self.setWindowTitle("Auto Test Control GUI")
        self.resize(1350, 800)
        self.canoe_config_path = "config/canoe_config.yaml"
        self.group_file = "config/case_groups.yaml"
        self.preset_file = "config/presets.json"
        self.config_base_dir = os.path.dirname(os.path.abspath(self.canoe_config_path))
        self.canoe_cfg = {}
        self.group_data = {}
        self.presets = {}
        self.runner = TestRunner()
        self.run_thread = None
        self._current_edit_item = None
        self._run_state = "idle"
        self._total_task_count = 0
        self._finished_task_count = 0
        self._is_running_test = False
        self._log_buffer = []
        self._ui_flush_pending = False

        self.lang_code = "zh"
        self.lang_data = {}
        self._load_lang_setting()
        self._load_lang_dict(self.lang_code)

        self.observer = Observer()
        self.monitor_handler = CaseDirMonitorHandler(self.sig_refresh_case_tree)
        self.sig_refresh_case_tree.connect(self.refresh_case_tree)

        self.lbl_lang = None
        self.cbo_language = None
        self.tab_widget = None
        self.tab_run = None
        self.tab_canoe_cfg = None
        self.tab_camera = None
        self.roi_calib = None

        self.gb_case = None
        self.tree_cases = None
        self.btn_select_all = None
        self.btn_clear_sel = None
        self.lbl_preset = None
        self.cbo_preset = None
        self.btn_save_preset = None
        self.btn_load_preset = None

        self.gb_runtime = None
        self.lbl_sel_proj = None
        self.cbo_select_project = None
        self.lbl_run_times = None
        self.spin_run_times = None
        self.btn_start = None
        self.btn_stop = None
        self.chk_pause_fail = None
        self.btn_resume = None
        self.btn_export_html_report = None
        self.progress_bar = None
        self.label_progress_text = None
        self.gb_log = None
        self.txt_log = None

        self.gb_canoe_tree = None
        self.tree_project = None
        self.btn_add_project = None
        self.btn_add_channel = None
        self.btn_del_item = None
        self.btn_save_ch = None
        self.btn_refresh_ch = None
        self.panel_gb = None
        self.lbl_file_tip = None
        self.le_file_path = None
        self.btn_browse_file = None
        self.lbl_case_dir = None
        self.le_case_dir = None
        self.btn_browse_case_dir = None
        self.lbl_ch_no = None
        self.le_ch_no = None
        self.lbl_baud = None
        self.le_baud = None
        self.btn_apply_panel = None

        self.tab_case_status = None
        self._run_start_datetime: Optional[datetime] = None

        self._init_ui()
        self.sig_language_changed.emit()
        self.load_canoe_config()
        self.load_presets()
        self.restart_file_monitor()
        self._update_ui_run_buttons()

    def _load_lang_setting(self):
        if os.path.exists(LANG_CONFIG_PATH):
            try:
                with open(LANG_CONFIG_PATH, "r", encoding="utf-8") as f:
                    d = json.load(f)
                    self.lang_code = d.get("lang", "zh")
            except Exception:
                self.lang_code = "zh"

    def _save_lang_setting(self):
        os.makedirs("config", exist_ok=True)
        with open(LANG_CONFIG_PATH, "w", encoding="utf‑8") as f:
            json.dump({"lang": self.lang_code}, f, ensure_ascii=False, indent=2)

    def _load_lang_dict(self, code: str):
        fname = f"lang_{code}.json"
        path = os.path.join(I18N_FOLDER, fname)
        with open(path, "r", encoding="utf‑8") as f:
            self.lang_data = json.load(f)

    def tr_text(self, key: str) -> str:
        return self.lang_data.get(key, key)

    def restart_file_monitor(self):
        self.observer.unschedule_all()
        proj_dict = self.canoe_cfg.get("projects", {})
        base_cfg = os.path.dirname(os.path.abspath(self.canoe_config_path))
        for _, proj_info in proj_dict.items():
            rel_dir = proj_info.get("case_dir", "")
            if not rel_dir:
                continue
            abs_dir = os.path.abspath(os.path.join(base_cfg, rel_dir))
            if os.path.isdir(abs_dir):
                self.observer.schedule(self.monitor_handler, abs_dir, recursive=True)
        try:
            if not self.observer.is_alive():
                self.observer.start()
        except Exception as e:
            print(f"watchdog 启动警告:{e}")

    def refresh_case_tree(self):
        if self._is_running_test:
            return
        proj_dict = self.canoe_cfg.get("projects", {})
        self.tree_cases.reload_all_cases(proj_dict)

    def _abs_to_rel_config(self, abs_path):
        if not abs_path:
            return ""
        try:
            rel = os.path.relpath(os.path.abspath(abs_path), self.config_base_dir)
            return rel.replace("\\", "/")
        except ValueError:
            return abs_path

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)

        top_bar_layout = QHBoxLayout()
        top_bar_layout.addStretch()
        self.lbl_lang = QLabel("")
        self.cbo_language = QComboBox()
        self.cbo_language.addItem("", "zh")
        self.cbo_language.addItem("", "en")
        idx = 0 if self.lang_code == "zh" else 1
        self.cbo_language.setCurrentIndex(idx)
        self.cbo_language.currentIndexChanged.connect(self._on_language_switch)
        top_bar_layout.addWidget(self.lbl_lang)
        top_bar_layout.addWidget(self.cbo_language)
        main_layout.addLayout(top_bar_layout)

        self.tab_widget = QTabWidget()
        self.tab_run = QWidget()
        self.tab_canoe_cfg = QWidget()
        self.tab_camera = CameraManager(self)
        self.roi_calib = RoiCalibWidget()
        self.roi_calib.set_main_window(self)
        self.tab_case_status = CaseStatusPanel()
        self.tab_case_status.main_win = self
        self.tab_case_status.sig_request_export.connect(self.export_html_report)
        self.tab_widget.addTab(self.tab_run, "")
        self.tab_widget.addTab(self.tab_case_status, "")
        self.tab_widget.addTab(self.tab_canoe_cfg, "")
        self.tab_widget.addTab(self.tab_camera, "")
        self.tab_widget.addTab(self.roi_calib, "")
        self.tab_widget.currentChanged.connect(self.on_tab_changed)
        self.sig_language_changed.connect(self.tab_camera.retranslate_ui)
        self.sig_language_changed.connect(self.roi_calib.retranslate_ui)
        self.sig_language_changed.connect(self.tab_case_status.retranslate_ui)

        self._build_run_tab()
        self._build_canoe_cfg_tab()
        main_layout.addWidget(self.tab_widget)
        self.retranslate_all_main_ui()

    def _on_language_switch(self):
        self.lang_code = self.cbo_language.currentData()
        self._load_lang_dict(self.lang_code)
        self._save_lang_setting()
        self.retranslate_all_main_ui()
        self.sig_language_changed.emit()

    def retranslate_all_main_ui(self):
        self.setWindowTitle(self.tr_text("window_title"))
        self.tab_widget.setTabText(0, self.tr_text("tab_test_run"))
        self.tab_widget.setTabText(1, self.tr_text("tab_case_status"))
        self.tab_widget.setTabText(2, self.tr_text("tab_canoe_cfg"))
        self.tab_widget.setTabText(3, self.tr_text("tab_camera"))
        self.tab_widget.setTabText(4, self.tr_text("tab_roi"))
        self.lbl_lang.setText(self.tr_text("combo_language"))
        self.cbo_language.setItemText(0, self.tr_text("lang_chinese"))
        self.cbo_language.setItemText(1, self.tr_text("lang_english"))
        self.tree_cases.update_header_text(self.tr_text("test_case_title"))

        self.gb_case.setTitle(self.tr_text("group_case_select"))
        self.btn_select_all.setText(self.tr_text("btn_select_all"))
        self.btn_clear_sel.setText(self.tr_text("btn_clear_sel"))
        self.lbl_preset.setText(self.tr_text("label_preset"))
        self.btn_save_preset.setText(self.tr_text("btn_save_preset"))
        self.btn_load_preset.setText(self.tr_text("btn_load_preset"))

        self.gb_runtime.setTitle(self.tr_text("group_runtime"))
        self.lbl_sel_proj.setText(self.tr_text("label_select_project"))
        self.lbl_run_times.setText(self.tr_text("label_run_times"))
        self.btn_start.setText(self.tr_text("btn_start"))
        self.btn_stop.setText(self.tr_text("btn_stop"))
        self.chk_pause_fail.setText(self.tr_text("chk_pause_fail"))
        self.btn_resume.setText(self.tr_text("btn_resume"))
        self.btn_export_html_report.setText(self.tr_text("btn_export_html"))
        self.gb_log.setTitle(self.tr_text("group_log"))

        self.gb_canoe_tree.setTitle(self.tr_text("group_canoe_tree"))
        self.btn_add_project.setText(self.tr_text("btn_add_proj"))
        self.btn_add_channel.setText(self.tr_text("btn_add_channel"))
        self.btn_del_item.setText(self.tr_text("btn_del_item"))
        self.btn_save_ch.setText(self.tr_text("btn_save_canoe_cfg"))
        self.btn_refresh_ch.setText(self.tr_text("btn_refresh_list"))
        self.panel_gb.setTitle(self.tr_text("group_edit_panel"))
        self.lbl_file_tip.setText(self.tr_text("label_canoe_cfg"))
        self.lbl_case_dir.setText(self.tr_text("label_testcase_dir"))
        self.btn_browse_file.setText(self.tr_text("btn_browse_file"))
        self.btn_browse_case_dir.setText(self.tr_text("btn_browse_folder"))
        self.lbl_ch_no.setText(self.tr_text("label_channel_no"))
        self.lbl_baud.setText(self.tr_text("label_baudrate"))
        self.btn_apply_panel.setText(self.tr_text("btn_apply_change"))

        self.tree_project.update_headers(
            self.tr_text("tbl_name"),
            self.tr_text("tbl_file_path"),
            self.tr_text("label_channel_no"),
            self.tr_text("tbl_baud")
        )

    def on_tab_changed(self, index):
        tab_text = self.tab_widget.tabText(index)
        if tab_text == self.tr_text("tab_roi"):
            proj_dict = self.canoe_cfg.get("projects", {})
            self.roi_calib.refresh_project_list(list(proj_dict.keys()))

    def _build_run_tab(self):
        layout = QHBoxLayout(self.tab_run)
        splitter = QSplitter(Qt.Horizontal)
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        self.gb_case = QGroupBox("")
        case_layout = QVBoxLayout(self.gb_case)
        self.tree_cases = ProjectCaseTree()
        btn_bar = QHBoxLayout()
        self.btn_select_all = QPushButton("")
        self.btn_clear_sel = QPushButton("")
        self.btn_select_all.clicked.connect(self.tree_cases.select_all_enabled)
        self.btn_clear_sel.clicked.connect(self.tree_cases.clear_all_selection)
        btn_bar.addWidget(self.btn_select_all)
        btn_bar.addWidget(self.btn_clear_sel)
        preset_bar = QHBoxLayout()
        self.lbl_preset = QLabel("")
        self.cbo_preset = QComboBox()
        self.btn_save_preset = QPushButton("")
        self.btn_load_preset = QPushButton("")
        self.btn_save_preset.clicked.connect(self.save_check_preset)
        self.btn_load_preset.clicked.connect(self.load_selected_preset)
        preset_bar.addWidget(self.lbl_preset)
        preset_bar.addWidget(self.cbo_preset)
        preset_bar.addWidget(self.btn_save_preset)
        preset_bar.addWidget(self.btn_load_preset)
        case_layout.addLayout(preset_bar)
        case_layout.addWidget(self.tree_cases)
        case_layout.addLayout(btn_bar)
        left_layout.addWidget(self.gb_case)
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        self.gb_runtime = QGroupBox("")
        rt_layout = QVBoxLayout(self.gb_runtime)
        row_sel_ch = QHBoxLayout()
        self.lbl_sel_proj = QLabel("")
        self.cbo_select_project = QComboBox()
        row_sel_ch.addWidget(self.lbl_sel_proj)
        row_sel_ch.addWidget(self.cbo_select_project)
        rt_layout.addLayout(row_sel_ch)

        row_repeat = QHBoxLayout()
        self.lbl_run_times = QLabel("")
        self.spin_run_times = QSpinBox()
        self.spin_run_times.setRange(1, 9999)
        self.spin_run_times.setValue(1)
        row_repeat.addWidget(self.lbl_run_times)
        row_repeat.addWidget(self.spin_run_times)
        rt_layout.addLayout(row_repeat)

        ctrl_bar = QHBoxLayout()
        self.btn_start = QPushButton("")
        self.btn_stop = QPushButton("")
        self.chk_pause_fail = QCheckBox("")
        self.btn_resume = QPushButton("")
        self.btn_export_html_report = QPushButton("")
        ctrl_bar.addWidget(self.btn_start)
        ctrl_bar.addWidget(self.btn_stop)
        ctrl_bar.addWidget(self.chk_pause_fail)
        ctrl_bar.addWidget(self.btn_resume)
        ctrl_bar.addWidget(self.btn_export_html_report)
        self.btn_start.clicked.connect(self.start_test)
        self.btn_stop.clicked.connect(self.stop_test)
        self.chk_pause_fail.toggled.connect(self.runner.set_pause_enable)
        self.btn_resume.clicked.connect(self.resume_test)
        self.btn_export_html_report.clicked.connect(self.export_html_report)

        progress_bar_layout = QHBoxLayout()
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.label_progress_text = QLabel("")
        progress_bar_layout.addWidget(self.progress_bar)
        progress_bar_layout.addWidget(self.label_progress_text)

        self.gb_log = QGroupBox("")
        log_layout = QVBoxLayout(self.gb_log)
        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        log_layout.addWidget(self.txt_log)

        right_layout.addWidget(self.gb_runtime)
        right_layout.addLayout(ctrl_bar)
        right_layout.addLayout(progress_bar_layout)
        right_layout.addWidget(self.gb_log)
        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter)

    def _update_progress_ui(self):
        if self._total_task_count <= 0:
            pct = 0
        else:
            pct = int(100 * self._finished_task_count / self._total_task_count)
        self.progress_bar.setValue(pct)
        fmt = self.tr_text("label_progress")
        self.label_progress_text.setText(fmt.format(self._finished_task_count, self._total_task_count, pct))

    def _safe_append_log(self, text):
        self._log_buffer.append(text)
        if not self._ui_flush_pending:
            self._ui_flush_pending = True
            QTimer.singleShot(50, self._flush_ui_buffer)

    def _flush_ui_buffer(self):
        try:
            for line in self._log_buffer:
                self.txt_log.append(line)
            self._log_buffer.clear()
            cursor = self.txt_log.textCursor()
            cursor.movePosition(cursor.End)
            self.txt_log.setTextCursor(cursor)
            self.txt_log.ensureCursorVisible()
            self._update_progress_ui()
        finally:
            self._ui_flush_pending = False

    def _build_canoe_cfg_tab(self):
        layout = QVBoxLayout(self.tab_canoe_cfg)
        self.gb_canoe_tree = QGroupBox("")
        g_layout = QVBoxLayout(self.gb_canoe_tree)
        self.tree_project = NoEditColumnTreeWidget()
        self.tree_project.setColumnCount(4)
        self.tree_project.setHeaderLabels(["", "", "", ""])
        self.tree_project.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tree_project.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree_project.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tree_project.header().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tree_project.itemSelectionChanged.connect(self._on_tree_sel_changed)
        btn_layout = QHBoxLayout()
        self.btn_add_project = QPushButton("")
        self.btn_add_channel = QPushButton("")
        self.btn_del_item = QPushButton("")
        self.btn_save_ch = QPushButton("")
        self.btn_refresh_ch = QPushButton("")
        self.btn_add_project.clicked.connect(self._add_new_project)
        self.btn_add_channel.clicked.connect(self._add_channel_under_selected_project)
        self.btn_del_item.clicked.connect(self._delete_selected_tree_item)
        self.btn_save_ch.clicked.connect(self._save_canoe_config)
        self.btn_refresh_ch.clicked.connect(self.load_canoe_config)
        btn_layout.addWidget(self.btn_add_project)
        btn_layout.addWidget(self.btn_add_channel)
        btn_layout.addWidget(self.btn_del_item)
        btn_layout.addWidget(self.btn_save_ch)
        btn_layout.addWidget(self.btn_refresh_ch)
        btn_layout.addStretch()
        g_layout.addWidget(self.tree_project)
        g_layout.addLayout(btn_layout)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        g_layout.addWidget(line)
        self.panel_gb = QGroupBox("")
        panel_layout = QVBoxLayout(self.panel_gb)
        row_file = QHBoxLayout()
        self.lbl_file_tip = QLabel("")
        self.le_file_path = QLineEdit()
        self.btn_browse_file = QPushButton("")
        self.btn_browse_file.clicked.connect(self._on_browse_file)
        row_file.addWidget(self.lbl_file_tip)
        row_file.addWidget(self.le_file_path)
        row_file.addWidget(self.btn_browse_file)
        panel_layout.addLayout(row_file)
        row_case_dir = QHBoxLayout()
        self.lbl_case_dir = QLabel("")
        self.le_case_dir = QLineEdit()
        self.btn_browse_case_dir = QPushButton("")
        self.btn_browse_case_dir.clicked.connect(self._on_browse_case_dir)
        row_case_dir.addWidget(self.lbl_case_dir)
        row_case_dir.addWidget(self.le_case_dir)
        row_case_dir.addWidget(self.btn_browse_case_dir)
        panel_layout.addLayout(row_case_dir)
        row_ch_no = QHBoxLayout()
        self.lbl_ch_no = QLabel("")
        self.le_ch_no = QLineEdit("0")
        row_ch_no.addWidget(self.lbl_ch_no)
        row_ch_no.addWidget(self.le_ch_no)
        row_ch_no.addStretch()
        panel_layout.addLayout(row_ch_no)
        row_baud = QHBoxLayout()
        self.lbl_baud = QLabel("")
        self.le_baud = QLineEdit("500000")
        row_baud.addWidget(self.lbl_baud)
        row_baud.addWidget(self.le_baud)
        row_baud.addStretch()
        panel_layout.addLayout(row_baud)
        row_apply = QHBoxLayout()
        self.btn_apply_panel = QPushButton("")
        self.btn_apply_panel.clicked.connect(self._apply_panel_change)
        row_apply.addStretch()
        row_apply.addWidget(self.btn_apply_panel)
        panel_layout.addLayout(row_apply)
        g_layout.addWidget(self.panel_gb)
        layout.addWidget(self.gb_canoe_tree)
        layout.addStretch()
        self._set_panel_enable(False, False)

    def _set_panel_enable(self, enable: bool, is_project_node: bool = False):
        self.lbl_file_tip.setText(self.tr_text("label_canoe_cfg") if is_project_node else self.tr_text("label_dbc_file"))
        self.le_file_path.setEnabled(enable)
        self.btn_browse_file.setEnabled(enable)
        self.lbl_case_dir.setEnabled(enable and is_project_node)
        self.le_case_dir.setEnabled(enable and is_project_node)
        self.btn_browse_case_dir.setEnabled(enable and is_project_node)
        self.le_ch_no.setEnabled(enable and not is_project_node)
        self.le_baud.setEnabled(enable and not is_project_node)
        self.btn_apply_panel.setEnabled(enable)

    def _on_tree_sel_changed(self):
        items = self.tree_project.selectedItems()
        self._current_edit_item = None
        self.le_file_path.setText("")
        self.le_case_dir.setText("")
        self.le_ch_no.setText("")
        self.le_baud.setText("")
        if not items:
            self._set_panel_enable(False, False)
            return
        item = items[0]
        ud = item.data(0, Qt.UserRole)
        if not ud:
            self._set_panel_enable(False, False)
            return
        self._current_edit_item = item
        if ud["type"] == "project":
            self._set_panel_enable(True, is_project_node=True)
            self.le_file_path.setText(item.text(1))
            self.le_case_dir.setText(ud["data"].get("case_dir", ""))
            self.le_ch_no.setText("")
            self.le_baud.setText("")
        else:
            self._set_panel_enable(True, is_project_node=False)
            self.le_file_path.setText(item.text(1))
            self.le_case_dir.setText("")
            self.le_ch_no.setText(item.text(2))
            self.le_baud.setText(item.text(3))

    def _on_browse_file(self):
        item = self._current_edit_item
        if item is None:
            return
        ud = item.data(0, Qt.UserRole)
        cur = self.le_file_path.text().strip()
        start_dir = ""
        if cur:
            abs_cur = os.path.abspath(os.path.join(self.config_base_dir, cur))
            if os.path.exists(abs_cur):
                start_dir = os.path.dirname(abs_cur)
        if ud["type"] == "project":
            filter_str = "CANoe cfg(*.cfg);;所有文件(*)"
            title = "选择CANoe工程cfg文件"
        else:
            filter_str = "DBC(*.dbc);;所有文件(*)"
            title = "选择DBC文件"
        path, _ = QFileDialog.getOpenFileName(self, title, start_dir, filter_str)
        if not path:
            return
        rel_path = self._abs_to_rel_config(path)
        self.le_file_path.setText(rel_path)

    def _on_browse_case_dir(self):
        cur = self.le_case_dir.text().strip()
        start_dir = ""
        if cur:
            abs_cur = os.path.abspath(os.path.join(self.config_base_dir, cur))
            if os.path.isdir(abs_cur):
                start_dir = abs_cur
        folder = QFileDialog.getExistingDirectory(self, "选择Testcase用例目录", start_dir)
        if not folder:
            return
        rel_folder = self._abs_to_rel_config(folder)
        self.le_case_dir.setText(rel_folder)

    def _apply_panel_change(self):
        item = self._current_edit_item
        if item is None:
            QMessageBox.warning(self, self.tr_text("msg_info"), self.tr_text("msg_info"))
            return
        ud = item.data(0, Qt.UserRole)
        cfg_val = self.le_file_path.text().strip()
        case_val = self.le_case_dir.text().strip()
        if ud["type"] == "project":
            ud["data"]["canoe_cfg"] = cfg_val
            ud["data"]["case_dir"] = case_val
            item.setText(1, cfg_val)
            item.setData(0, Qt.UserRole, ud)
            if not cfg_val:
                QMessageBox.warning(self, self.tr_text("msg_warn"), "当前项目CANoe cfg为空！")
            if not case_val:
                QMessageBox.warning(self, self.tr_text("msg_warn"), "当前项目Testcase目录为空！")
        else:
            dbc_val = self.le_file_path.text().strip()
            ch_no = self.le_ch_no.text().strip()
            baud = self.le_baud.text().strip()
            ud["data"]["dbc"] = dbc_val
            ud["data"]["channel_no"] = ch_no
            ud["data"]["baudrate"] = baud
            item.setText(1, dbc_val)
            item.setText(2, ch_no)
            item.setText(3, baud)
            item.setData(0, Qt.UserRole, ud)
        QMessageBox.information(self, self.tr_text("msg_ok"), "面板修改已经写入树形内存！记得点击【保存配置到canoe_config.yaml】持久化到文件")

    def _fill_project_tree(self):
        self.tree_project.clear()
        self._current_edit_item = None
        self._set_panel_enable(False, False)
        self.le_file_path.setText("")
        self.le_case_dir.setText("")
        self.le_ch_no.setText("")
        self.le_baud.setText("")
        projects_dict = self.canoe_cfg.get("projects", {})
        for proj_name, proj_data in projects_dict.items():
            proj_item = QTreeWidgetItem([proj_name, proj_data.get("canoe_cfg", "")])
            proj_item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
            proj_item.setExpanded(True)
            proj_item.setData(0, Qt.UserRole, {"type": "project", "proj_name": proj_name, "data": proj_data})
            channels = proj_data.get("channels", {})
            for ch_name, ch_data in channels.items():
                ch_item = QTreeWidgetItem([
                    ch_name,
                    ch_data.get("dbc", ""),
                    str(ch_data.get("channel_no", 0)),
                    str(ch_data.get("baudrate", 500000))
                ])
                ch_item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
                ch_item.setData(0, Qt.UserRole, {"type": "channel", "ch_name": ch_name, "data": ch_data})
                proj_item.addChild(ch_item)
            self.tree_project.addTopLevelItem(proj_item)
        self.cbo_select_project.clear()
        for p_name in projects_dict.keys():
            self.cbo_select_project.addItem(p_name)
        proj_name_list = list(projects_dict.keys())
        self.roi_calib.refresh_project_list(proj_name_list)
        self.refresh_case_tree()

    def _add_new_project(self):
        name, ok = QInputDialog.getText(self, "新增项目", "输入项目名称：")
        if not ok or not name.strip():
            return
        proj_item = QTreeWidgetItem([name.strip(), ""])
        proj_item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
        proj_item.setExpanded(True)
        proj_data = {"canoe_cfg": "", "case_dir": "", "channels": {}}
        proj_item.setData(0, Qt.UserRole, {"type": "project", "proj_name": name.strip(), "data": proj_data})
        self.tree_project.addTopLevelItem(proj_item)

    def _add_channel_under_selected_project(self):
        cur_item = self.tree_project.currentItem()
        if cur_item is None:
            QMessageBox.warning(self, self.tr_text("msg_info"), "请选中一级【项目】节点")
            return
        ud = cur_item.data(0, Qt.UserRole)
        if not ud or ud["type"] != "project":
            QMessageBox.warning(self, self.tr_text("msg_info"), "请选中项目节点，不是Channel")
            return
        ch_name, ok = QInputDialog.getText(self, "新增Channel", "输入Channel名称")
        if not ok or not ch_name.strip():
            return
        ch_item = QTreeWidgetItem([ch_name.strip(), "", "0", "500000"])
        ch_item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
        ch_item.setData(0, Qt.UserRole, {"type": "channel", "ch_name": ch_name.strip(), "data": {}})
        cur_item.addChild(ch_item)
        cur_item.setExpanded(True)

    def _delete_selected_tree_item(self):
        item = self.tree_project.currentItem()
        if item is None:
            QMessageBox.warning(self, self.tr_text("msg_info"), "请选中节点")
            return
        ud = item.data(0, Qt.UserRole)
        if ud["type"] == "project":
            ret = QMessageBox.question(self, "确认删除", f"确定删除项目【{item.text(0)}】以及全部Channel？", QMessageBox.Yes | QMessageBox.No)
        else:
            ret = QMessageBox.question(self, "确认删除", f"确定删除Channel【{item.text(0)}】？", QMessageBox.Yes | QMessageBox.No)
        if ret != QMessageBox.Yes:
            return
        parent = item.parent()
        if parent:
            parent.removeChild(item)
        else:
            idx = self.tree_project.indexOfTopLevelItem(item)
            self.tree_project.takeTopLevelItem(idx)
        self._on_tree_sel_changed()

    def _save_canoe_config(self):
        out_projects = {}
        top_cnt = self.tree_project.topLevelItemCount()
        warn_msg_list = []
        for top_idx in range(top_cnt):
            proj_item = self.tree_project.topLevelItem(top_idx)
            p_name = proj_item.text(0).strip()
            if not p_name:
                raise ValueError("项目名称不能为空")
            ud_data = proj_item.data(0, Qt.UserRole)["data"]
            canoe_cfg_val = proj_item.text(1).strip()
            case_dir_val = ud_data.get("case_dir", "").strip()
            if not canoe_cfg_val:
                warn_msg_list.append(f"项目【{p_name}】：CANoe工程cfg为空")
            if not case_dir_val:
                warn_msg_list.append(f"项目【{p_name}】：Testcase目录case_dir为空")
            proj_dict = {
                "canoe_cfg": canoe_cfg_val,
                "case_dir": case_dir_val,
                "channels": {}
            }
            ch_cnt = proj_item.childCount()
            for ci in range(ch_cnt):
                ch_item = proj_item.child(ci)
                ch_name = ch_item.text(0).strip()
                if not ch_name:
                    raise ValueError(f"项目[{p_name}]下Channel名称不能为空")
                dbc = ch_item.text(1).strip()
                try:
                    ch_no = int(ch_item.text(2).strip())
                    baud = int(ch_item.text(3).strip())
                except ValueError:
                    raise ValueError(f"项目[{p_name}] Channel[{ch_name}] 通道号、波特率必须是数字")
                proj_dict["channels"][ch_name] = {
                    "dbc": dbc,
                    "channel_no": ch_no,
                    "baudrate": baud
                }
            out_projects[p_name] = proj_dict
        if len(warn_msg_list) > 0:
            warn_text = "\n".join(warn_msg_list)
            res = QMessageBox.question(self, self.tr_text("msg_warn"), f"检测到以下配置为空，仍然要保存吗？\n{warn_text}", QMessageBox.Yes | QMessageBox.No)
            if res == QMessageBox.No:
                return
        save_data = {"projects": out_projects}
        try:
            with open(self.canoe_config_path, "w", encoding="utf‑8") as f:
                yaml.dump(save_data, f, sort_keys=False, allow_unicode=True)
            QMessageBox.information(self, self.tr_text("msg_save_ok"), f"已保存 {self.canoe_config_path}")
            self.load_canoe_config()
        except Exception as e:
            QMessageBox.critical(self, self.tr_text("msg_error"), str(e))

    def load_canoe_config(self):
        if not os.path.exists(self.canoe_config_path):
            self.canoe_cfg = {"projects": {}}
            self._fill_project_tree()
            self.restart_file_monitor()
            return
        try:
            with open(self.canoe_config_path, "r", encoding="utf‑8") as f:
                raw = yaml.safe_load(f) or {}
            self.canoe_cfg = raw
            self._fill_project_tree()
            self.restart_file_monitor()
        except Exception as e:
            QMessageBox.critical(self, self.tr_text("msg_error"), str(e))

    def get_selected_cases(self):
        return self.tree_cases.get_checked_case_list()

    def save_check_preset(self):
        name, ok = QInputDialog.getText(self, "保存勾选预设", "预设名称：")
        if not ok or not name.strip():
            return
        self.presets[name] = self.get_selected_cases()
        self._write_presets()
        self.refresh_preset_cbo()

    def load_selected_preset(self):
        key = self.cbo_preset.currentText()
        if key not in self.presets:
            return
        paths_set = set(self.presets[key])
        for top_idx in range(self.tree_cases.topLevelItemCount()):
            proj_item = self.tree_cases.topLevelItem(top_idx)
            for mod_idx in range(proj_item.childCount()):
                mod_item = proj_item.child(mod_idx)
                for case_idx in range(mod_item.childCount()):
                    case_item = mod_item.child(case_idx)
                    pth = case_item.data(0, Qt.UserRole)
                    if pth in paths_set:
                        case_item.setCheckState(0, Qt.Checked)
                    else:
                        case_item.setCheckState(0, Qt.Unchecked)

    def refresh_preset_cbo(self):
        self.cbo_preset.clear()
        self.cbo_preset.addItems(list(self.presets.keys()))

    def load_presets(self):
        if os.path.exists(self.preset_file):
            try:
                with open(self.preset_file, "r", encoding="utf‑8") as f:
                    self.presets = json.load(f)
            except Exception:
                self.presets = {}
        self.refresh_preset_cbo()

    def _write_presets(self):
        try:
            with open(self.preset_file, "w", encoding="utf‑8") as f:
                json.dump(self.presets, f, ensure_ascii=False, indent=2)
        except Exception as e:
            QMessageBox.critical(self, self.tr_text("msg_error"), str(e))

    def _update_ui_run_buttons(self):
        state = self._run_state
        print("[DEBUG] _update_ui_run_buttons, state =", self._run_state)
        if state == "idle":
            self.btn_start.setEnabled(True)
            self.btn_stop.setEnabled(False)
            self.btn_resume.setEnabled(False)
        elif state == "running":
            self.btn_start.setEnabled(False)
            self.btn_stop.setEnabled(True)
            self.btn_resume.setEnabled(False)
        elif state == "paused":
            self.btn_start.setEnabled(False)
            self.btn_stop.setEnabled(True)
            self.btn_resume.setEnabled(True)
        else:
            self.btn_start.setEnabled(True)
            self.btn_stop.setEnabled(False)
            self.btn_resume.setEnabled(False)

    def start_test(self):
        base_cases = self.get_selected_cases()
        if not base_cases:
            QMessageBox.warning(self, self.tr_text("msg_info"), self.tr_text("msg_no_case"))
            return
        if self.run_thread is not None and self.run_thread.isRunning():
            QMessageBox.warning(self, self.tr_text("msg_warn"), self.tr_text("msg_running"))
            return
        selected_proj = self.cbo_select_project.currentText()
        if not selected_proj:
            QMessageBox.warning(self, self.tr_text("msg_info"), self.tr_text("msg_no_project"))
            return
        run_times = self.spin_run_times.value()
        case_list = []
        for _ in range(run_times):
            case_list.extend(base_cases)

        self.tree_cases.reset_case_color()
        self._total_task_count = len(case_list)
        self._finished_task_count = 0
        self._update_progress_ui()
        self._log_buffer.clear()
        self._ui_flush_pending = False
        self.txt_log.clear()

        self._is_running_test = True
        self._run_start_datetime = datetime.now()
        
        run_args = {
            "case_list": case_list,
            "selected_project": selected_proj,
            "log_dir": "testlogs",
        }
        # 新增：初始化实时状态面板 + 实时Excel元数据
        meta = {
            "selected_project": selected_proj,
            "run_start": self._run_start_datetime.strftime("%Y‑%m‑%d %H:%M:%S"),
            "total_cases": len(case_list)
        }
        self.tab_case_status.start_new_run(len(case_list), meta)
        self._run_state = "running"
        self._update_ui_run_buttons()
        self.run_thread = RunnerThread(self.runner, run_args)
        self.run_thread.sig_log.connect(self._safe_append_log)
        self.run_thread.sig_case_start.connect(self._on_case_start_ui)
        self.run_thread.sig_case_done.connect(self._on_case_result_ui)
        self.run_thread.sig_pause.connect(self._on_test_paused_ui)
        self.run_thread.finished.connect(self._on_run_finish_ui)
        self.run_thread.start()

    def stop_test(self):
        self.runner.stop()
        self._run_state = "idle"
        self._is_running_test = False
        # 如果有正在运行，标记为STOPPED
        self.tab_case_status.finalize_report()
        self._update_ui_run_buttons()

    def resume_test(self):
        self.runner.resume_test()
        self._run_state = "running"
        self._update_ui_run_buttons()

    def _on_case_start_ui(self, path):
        self._safe_append_log(f"\n>>> 开始：{path}")
        # 新增转发
        case_name = os.path.basename(path)
        self.tab_case_status.on_case_start(path, case_name, datetime.now())

    def _on_case_result_ui(self, path, passed, duration):
        self._finished_task_count += 1
        self.tree_cases.set_case_result_color(path, passed)
        # 新增转发
        self.tab_case_status.on_case_done(path, datetime.now(), duration, passed)
        if passed:
            self._safe_append_log(f"<<< 完成：{path} ✅  ({duration:.2f}s)")
        else:
            self._safe_append_log(f"<<< 失败：{path} ❌  ({duration:.2f}s)")

    def _on_test_paused_ui(self):
        self._run_state = "paused"
        self._update_ui_run_buttons()

    def _on_run_finish_ui(self):
        if self._run_state == "paused":
            return
        self._run_state = "idle"
        self._update_ui_run_buttons()
        self.run_thread = None
        self._is_running_test = False
        # 完成实时excel收尾保存
        self.tab_case_status.finalize_report()
        self.export_html_report(auto=True)

    def _build_report_meta(self):
        selected_proj = self.cbo_select_project.currentText()
        return {
            "project": "Auto Test Control GUI",
            "selected_project": selected_proj,
            "start_time": datetime.now().strftime("%Y‑%m‑%d %H:%M:%S"),
            "end_time": datetime.now().strftime("%Y‑%m‑%d %H:%M:%S"),
        }

    def export_html_report(self, auto=False):
        results = self.runner.results
        if not results:
            results = self.runner.load_saved_results()
        if not results:
            if not auto:
                QMessageBox.warning(self, self.tr_text("msg_info"), self.tr_text("msg_no_result"))
            return
        out_path = None
        if not auto:
            default_name = f"test_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
            default_full = os.path.join(os.getcwd(), "reports", default_name)
            out_path, _ = QFileDialog.getSaveFileName(self, "保存HTML测试报告", default_full, "HTML文件 (*.html)")
            if not out_path:
                return
        try:
            report_file = generate_html_report(results, self._build_report_meta(), out_path)
        except Exception as e:
            QMessageBox.critical(self, self.tr_text("msg_error"), str(e))
            return
        passed_cnt = sum(1 for r in results if r["status"] == "PASS")
        fail_cnt = len(results) - passed_cnt
        self._safe_append_log(f"\n【HTML报告】已生成 {report_file} | 通过:{passed_cnt} 失败:{fail_cnt}")
        if not auto:
            ans = QMessageBox.question(self, self.tr_text("msg_ok"),
                                        f"报告路径:\n{report_file}\n\n是否打开报告？",
                                        QMessageBox.Yes | QMessageBox.No)
            if ans == QMessageBox.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(report_file))

    def closeEvent(self, event):
        self.runner.stop()
        self.tab_camera.stop_preview()
        if self.tab_camera.recording:
            self.tab_camera.stop_record()
        self._log_buffer.clear()
        self._ui_flush_pending = False
        if hasattr(self, "monitor_handler") and self.monitor_handler._debounce_timer:
            try:
                self.monitor_handler._debounce_timer.cancel()
            except Exception:
                pass
        if hasattr(self, "tab_case_status"):
            self.tab_case_status.finalize_report()
        self.observer.stop()
        self.observer.join()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())
