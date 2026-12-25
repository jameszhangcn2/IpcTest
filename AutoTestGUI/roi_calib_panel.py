# roi_calib_panel.py
import sys
import yaml
import cv2
import pandas as pd
from pathlib import Path
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLineEdit,
                             QLabel, QListWidget, QListWidgetItem, QMessageBox, QSpinBox,
                             QFileDialog, QComboBox, QInputDialog)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QImage, QPixmap
from utils.image_check import template_match, sift_match
import os
os.environ["OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS"] = "0"
from config.config import CAMERA_PIC_WIDTH, CAMERA_PIC_HEIGHT

CONFIG_FILE = "config/roi_config.yaml"
CAPTURE_ROOT = Path("./captures")


class RoiCalibWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_win = None
        self._project_placeholder = "--Please select project--"

        self.cam_id = 0
        self.cap = None
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_frame)
        self.frame = None
        self.drawing = False
        self.start_pt = None
        self.end_pt = None
        self.roi_list = []
        self.selected_filter_row = -1
        self.match_rect = None
        self.match_score = None
        self.sift_matches = None

        self.lbl_cam_id = None
        self.btn_switch_cam = None
        self.btn_stop_cam = None
        self.btn_restart_cam = None
        self.lbl_project = None
        self.lbl_page = None
        self.lbl_roi_name = None
        self.btn_save_roi = None
        self.btn_del_roi = None
        self.btn_reload = None
        self.btn_export = None
        self.lbl_th_template = None
        self.lbl_th_sift = None
        self.btn_test_template = None
        self.btn_test_sift = None
        self.btn_clear_match = None
        self.lbl_roi_list_title = None
        self.lbl_roi_info = None
        self.lbl_bbox_title = None
        self.btn_apply_coord = None

        self.load_config()
        self.init_ui()
        self.open_camera()

    def set_main_window(self, mw):
        self.main_win = mw

    def set_project_placeholder(self, text):
        self._project_placeholder = text
        if hasattr(self, "cbo_project"):
            idx = self.cbo_project.findData("")
            if idx >= 0:
                self.cbo_project.setItemText(idx, text)

    def tr(self, key: str) -> str:
        if self.main_win is not None and hasattr(self.main_win, "tr_text"):
            return self.main_win.tr_text(key)
        return key

    def showEvent(self, event):
        super().showEvent(event)
        self.retranslate_ui()

    def retranslate_ui(self):
        if self.main_win is None:
            return
        self.lbl_cam_id.setText(self.tr("roi_lbl_cam_id"))
        self.btn_switch_cam.setText(self.tr("roi_btn_switch_cam"))
        self.btn_stop_cam.setText(self.tr("roi_btn_stop_cam"))
        self.btn_restart_cam.setText(self.tr("roi_btn_restart_cam"))
        self.lbl_project.setText(self.tr("roi_label_project"))
        self.lbl_page.setText(self.tr("roi_label_page"))
        self.lbl_roi_name.setText(self.tr("roi_label_roi_name"))
        self.btn_save_roi.setText(self.tr("roi_btn_save_roi"))
        self.btn_del_roi.setText(self.tr("roi_btn_del"))
        self.btn_reload.setText(self.tr("roi_btn_reload"))
        self.btn_export.setText(self.tr("roi_btn_export_excel"))
        self.lbl_th_template.setText(self.tr("roi_label_template_th"))
        self.lbl_th_sift.setText(self.tr("roi_label_sift_th"))
        self.btn_test_template.setText(self.tr("roi_btn_test_template"))
        self.btn_test_sift.setText(self.tr("roi_btn_test_sift"))
        self.btn_clear_match.setText(self.tr("roi_btn_clear_match"))
        self.lbl_roi_list_title.setText(self.tr("roi_label_roi_list"))
        self.lbl_roi_info.setText(self.tr("roi_label_info_default"))
        self.lbl_bbox_title.setText(self.tr("roi_label_bbox"))
        self.btn_apply_coord.setText(self.tr("roi_btn_apply_coord"))

        # 刷新项目下拉占位
        self.set_project_placeholder(self._project_placeholder)

    def init_ui(self):
        main_layout = QHBoxLayout(self)
        self.preview_label = QLabel()
        self.preview_label.setFixedSize(CAMERA_PIC_WIDTH, CAMERA_PIC_HEIGHT)
        self.preview_label.setStyleSheet("border:1px solid #888;")
        self.preview_label.mousePressEvent = self.on_mouse_down
        self.preview_label.mouseMoveEvent = self.on_mouse_move
        self.preview_label.mouseReleaseEvent = self.on_mouse_up

        right = QVBoxLayout()

        # Camera row
        cam_layout = QHBoxLayout()
        self.lbl_cam_id = QLabel()
        self.cam_spin = QSpinBox()
        self.cam_spin.setRange(0, 10)
        self.cam_spin.setValue(self.cam_id)
        self.btn_switch_cam = QPushButton()
        self.btn_switch_cam.clicked.connect(self.switch_camera)
        self.btn_stop_cam = QPushButton()
        self.btn_stop_cam.clicked.connect(self.stop_camera)
        self.btn_restart_cam = QPushButton()
        self.btn_restart_cam.clicked.connect(self.open_camera)
        cam_layout.addWidget(self.lbl_cam_id)
        cam_layout.addWidget(self.cam_spin)
        cam_layout.addWidget(self.btn_switch_cam)
        cam_layout.addWidget(self.btn_stop_cam)
        cam_layout.addWidget(self.btn_restart_cam)
        right.addLayout(cam_layout)

        # Project
        proj_layout = QHBoxLayout()
        self.lbl_project = QLabel()
        self.cbo_project = QComboBox()
        self.cbo_project.addItem(self._project_placeholder, "")
        proj_layout.addWidget(self.lbl_project)
        proj_layout.addWidget(self.cbo_project)
        right.addLayout(proj_layout)
        self.cbo_project.currentIndexChanged.connect(self._on_project_changed)

        # Page
        page_layout = QHBoxLayout()
        self.lbl_page = QLabel()
        self.cbo_page = QComboBox()
        self.cbo_page.setEditable(False)
        page_layout.addWidget(self.lbl_page)
        page_layout.addWidget(self.cbo_page)
        right.addLayout(page_layout)
        self.cbo_page.activated.connect(self._on_page_activated)
        self.cbo_page.currentIndexChanged.connect(self.refresh_list)

        # ROI name
        roi_name_layout = QHBoxLayout()
        self.lbl_roi_name = QLabel()
        self.edit_roi_name = QLineEdit("icon_01")
        roi_name_layout.addWidget(self.lbl_roi_name)
        roi_name_layout.addWidget(self.edit_roi_name)
        right.addLayout(roi_name_layout)

        # Button row 1
        btn_layout1 = QHBoxLayout()
        self.btn_save_roi = QPushButton()
        self.btn_save_roi.clicked.connect(self.save_roi)
        self.btn_del_roi = QPushButton()
        self.btn_del_roi.clicked.connect(self.del_selected)
        self.btn_reload = QPushButton()
        self.btn_reload.clicked.connect(self.reload_config)
        self.btn_export = QPushButton()
        self.btn_export.clicked.connect(self.export_excel)
        btn_layout1.addWidget(self.btn_save_roi)
        btn_layout1.addWidget(self.btn_del_roi)
        btn_layout1.addWidget(self.btn_reload)
        btn_layout1.addWidget(self.btn_export)
        right.addLayout(btn_layout1)

        # Threshold
        th_template_layout = QHBoxLayout()
        self.lbl_th_template = QLabel()
        self.ed_th_template = QLineEdit("0.7")
        th_template_layout.addWidget(self.lbl_th_template)
        th_template_layout.addWidget(self.ed_th_template)
        right.addLayout(th_template_layout)

        th_sift_layout = QHBoxLayout()
        self.lbl_th_sift = QLabel()
        self.ed_th_sift = QLineEdit("0.75")
        th_sift_layout.addWidget(self.lbl_th_sift)
        th_sift_layout.addWidget(self.ed_th_sift)
        right.addLayout(th_sift_layout)

        # Test match
        btn_layout2 = QHBoxLayout()
        self.btn_test_template = QPushButton()
        self.btn_test_template.clicked.connect(self.test_match_template)
        self.btn_test_sift = QPushButton()
        self.btn_test_sift.clicked.connect(self.test_sift)
        self.btn_clear_match = QPushButton()
        self.btn_clear_match.clicked.connect(self.clear_matches)
        btn_layout2.addWidget(self.btn_test_template)
        btn_layout2.addWidget(self.btn_test_sift)
        btn_layout2.addWidget(self.btn_clear_match)
        right.addLayout(btn_layout2)

        # ROI list
        self.lbl_roi_list_title = QLabel()
        right.addWidget(self.lbl_roi_list_title)
        self.list_widget = QListWidget()
        self.list_widget.currentRowChanged.connect(self.on_list_select)
        right.addWidget(self.list_widget)

        self.lbl_roi_info = QLabel()
        self.lbl_roi_info.setStyleSheet("padding:6px; background:#f0f0f0;")
        right.addWidget(self.lbl_roi_info)

        # BBox
        self.lbl_bbox_title = QLabel()
        right.addWidget(self.lbl_bbox_title)
        coord_layout = QHBoxLayout()
        self.ed_xmin = QLineEdit("0")
        self.ed_ymin = QLineEdit("0")
        self.ed_xmax = QLineEdit("0")
        self.ed_ymax = QLineEdit("0")
        coord_layout.addWidget(QLabel("xmin"))
        coord_layout.addWidget(self.ed_xmin)
        coord_layout.addWidget(QLabel("ymin"))
        coord_layout.addWidget(self.ed_ymin)
        coord_layout.addWidget(QLabel("xmax"))
        coord_layout.addWidget(self.ed_xmax)
        coord_layout.addWidget(QLabel("ymax"))
        coord_layout.addWidget(self.ed_ymax)
        right.addLayout(coord_layout)

        self.btn_apply_coord = QPushButton()
        self.btn_apply_coord.clicked.connect(self.apply_edited_bbox)
        right.addWidget(self.btn_apply_coord)

        self.refresh_list()
        main_layout.addWidget(self.preview_label)
        main_layout.addLayout(right)

    def get_filtered_roi(self):
        sel_proj = self.cbo_project.currentData()
        sel_page = self.cbo_page.currentData()
        if not sel_proj or not sel_page or sel_page == "__NEW_PAGE__":
            return []
        return [r for r in self.roi_list if r.get("project") == sel_proj and r.get("page") == sel_page]

    def refresh_project_list(self, project_name_list):
        self.cbo_project.blockSignals(True)
        self.cbo_project.clear()
        self.cbo_project.addItem(self._project_placeholder, "")
        for name in project_name_list:
            self.cbo_project.addItem(name, name)
        self.cbo_project.blockSignals(False)
        self._refresh_page_combobox()

    def _on_project_changed(self):
        self._refresh_page_combobox()
        self.refresh_list()

    def _refresh_page_combobox(self):
        sel_proj = self.cbo_project.currentData()
        self.cbo_page.blockSignals(True)
        self.cbo_page.clear()
        if not sel_proj:
            self.cbo_page.blockSignals(False)
            return
        page_set = set()
        for item in self.roi_list:
            p = item.get("project", "")
            pg = item.get("page", "")
            if p == sel_proj and pg:
                page_set.add(pg)
        for pg_name in sorted(page_set):
            self.cbo_page.addItem(pg_name, pg_name)
        self.cbo_page.addItem(self.tr("roi_add_new_page"), "__NEW_PAGE__")
        self.cbo_page.blockSignals(False)

    def _on_page_activated(self, index):
        data = self.cbo_page.itemData(index)
        if data != "__NEW_PAGE__":
            return
        new_page, ok = QInputDialog.getText(self,
                                           self.tr("roi_dlg_newpage_title"),
                                           self.tr("roi_dlg_newpage_prompt"))
        if ok and new_page.strip():
            new_page = new_page.strip()
            exists = False
            insert_pos = self.cbo_page.count() - 1
            for i in range(self.cbo_page.count()):
                d = self.cbo_page.itemData(i)
                if d == new_page:
                    exists = True
                    self.cbo_page.setCurrentIndex(i)
                    break
            if not exists:
                self.cbo_page.insertItem(insert_pos, new_page, new_page)
                self.cbo_page.setCurrentIndex(insert_pos)
        else:
            if self.cbo_page.count() >= 2:
                self.cbo_page.setCurrentIndex(0)
        self.refresh_list()

    def open_camera(self):
        if self.cap is not None:
            self.cap.release()
        self.cap = cv2.VideoCapture(self.cam_id, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            QMessageBox.critical(self, self.tr("msg_error"),
                                 f"{self.tr('roi_msg_cam_open_fail')} {self.cam_id}")
            self.timer.stop()
            self.preview_label.setText(self.tr("roi_lbl_cam_failed"))
            return
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_PIC_WIDTH)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_PIC_HEIGHT)
        real_w = self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)
        real_h = self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        print(f"[ROI Calib] Camera actual resolution: {real_w} x {real_h}")
        self.timer.start(30)

    def stop_camera(self):
        self.timer.stop()
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.frame = None
        self.match_rect = None
        self.match_score = None
        self.sift_matches = None
        self.start_pt = None
        self.end_pt = None
        self.drawing = False
        self.preview_label.clear()
        self.preview_label.setText(self.tr("roi_lbl_cam_stopped"))

    def switch_camera(self):
        self.cam_id = self.cam_spin.value()
        self.open_camera()

    def update_frame(self):
        if self.cap is None or not self.cap.isOpened():
            return
        ret, frame = self.cap.read()
        if not ret:
            return
        self.frame = frame.copy()
        draw = frame.copy()
        filter_roi = self.get_filtered_roi()
        for idx, item in enumerate(filter_roi):
            x1, y1, x2, y2 = item["bbox"]
            color = (255, 0, 0)
            if idx == self.selected_filter_row:
                color = (0, 165, 255)
            cv2.rectangle(draw, (x1, y1), (x2, y2), color, 2)
        if self.drawing and self.start_pt and self.end_pt:
            cv2.rectangle(draw, self.start_pt, self.end_pt, (0, 255, 0), 2)
        if self.match_rect is not None:
            x, y, w, h = self.match_rect
            cv2.rectangle(draw, (x, y), (x + w, y + h), (0, 255, 255), 2)
            if self.match_score is not None:
                cv2.putText(draw, f"score:{self.match_score:.3f}",
                            (x, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
        if self.sift_matches is not None:
            for kp in self.sift_matches:
                pt = (int(kp.pt[0]), int(kp.pt[1]))
                cv2.circle(draw, pt, 3, (255, 0, 255), -1)
        rgb = cv2.cvtColor(draw, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qimg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        pix = QPixmap.fromImage(qimg).scaled(CAMERA_PIC_WIDTH, CAMERA_PIC_HEIGHT, Qt.KeepAspectRatio)
        self.preview_label.setPixmap(pix)

    def get_scale(self):
        if self.frame is None:
            return 1, 1
        fh, fw = self.frame.shape[:2]
        lw, lh = self.preview_label.width(), self.preview_label.height()
        return fw / lw, fh / lh

    def on_mouse_down(self, event):
        if self.frame is None:
            return
        self.drawing = True
        sx, sy = self.get_scale()
        self.start_pt = (int(event.x() * sx), int(event.y() * sy))
        self.end_pt = self.start_pt

    def on_mouse_move(self, event):
        if not self.drawing or self.frame is None:
            return
        sx, sy = self.get_scale()
        self.end_pt = (int(event.x() * sx), int(event.y() * sy))

    def on_mouse_up(self, event):
        self.drawing = False

    def on_list_select(self, row):
        self.selected_filter_row = -1
        filter_items = self.get_filtered_roi()
        if row < 0 or row >= len(filter_items):
            self.lbl_roi_info.setText(self.tr("roi_label_info_default"))
            self.ed_xmin.setText("0")
            self.ed_ymin.setText("0")
            self.ed_xmax.setText("0")
            self.ed_ymax.setText("0")
            self.ed_th_template.setText("0.7")
            self.ed_th_sift.setText("0.75")
            self.match_rect = None
            self.match_score = None
            self.sift_matches = None
            return
        self.selected_filter_row = row
        selected_filter_item = filter_items[row]
        it = selected_filter_item
        b = it["bbox"]
        template_th = it.get("template_th", 0.7)
        sift_ratio = it.get("sift_ratio", 0.75)
        proj = it.get("project", "")
        page = it.get("page", "")
        txt = (
            f"project: {proj}\n"
            f"page: {page}\n"
            f"roi: {it['roi']}\n"
            f"xmin={b[0]}, ymin={b[1]}, xmax={b[2]}, ymax={b[3]}\n"
            f"template_th={template_th}\n"
            f"sift_ratio={sift_ratio}"
        )
        self.lbl_roi_info.setText(txt)
        self.ed_xmin.setText(str(b[0]))
        self.ed_ymin.setText(str(b[1]))
        self.ed_xmax.setText(str(b[2]))
        self.ed_ymax.setText(str(b[3]))
        self.ed_th_template.setText(str(template_th))
        self.ed_th_sift.setText(str(sift_ratio))

    def apply_edited_bbox(self):
        filter_items = self.get_filtered_roi()
        if self.selected_filter_row < 0 or self.selected_filter_row >= len(filter_items):
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("roi_msg_no_select_roi"))
            return
        if self.frame is None:
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("roi_msg_no_frame"))
            return
        try:
            xmin = int(self.ed_xmin.text())
            ymin = int(self.ed_ymin.text())
            xmax = int(self.ed_xmax.text())
            ymax = int(self.ed_ymax.text())
            new_template_th = float(self.ed_th_template.text())
            new_sift = float(self.ed_th_sift.text())
        except ValueError:
            QMessageBox.critical(self, self.tr("msg_error"), self.tr("roi_msg_warn_input"))
            return
        if xmin < 0 or ymin < 0 or xmax <= xmin or ymax <= ymin:
            QMessageBox.critical(self, self.tr("msg_error"), self.tr("roi_msg_coord_invalid"))
            return
        h_img, w_img = self.frame.shape[:2]
        if xmax > w_img or ymax > h_img:
            QMessageBox.critical(self, self.tr("msg_error"), self.tr("roi_msg_coord_out"))
            return
        item = filter_items[self.selected_filter_row]
        item["bbox"] = [xmin, ymin, xmax, ymax]
        item["template_th"] = new_template_th
        item["sift_ratio"] = new_sift
        new_crop = self.frame[ymin:ymax, xmin:xmax]
        cv2.imwrite(item["picture"], new_crop)
        self.write_config()
        self.on_list_select(self.list_widget.currentRow())
        QMessageBox.information(self, self.tr("msg_ok"), self.tr("roi_msg_saved_ok"))

    def save_roi(self):
        if self.frame is None or self.start_pt is None or self.end_pt is None:
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("roi_msg_no_frame"))
            return
        selected_project = self.cbo_project.currentData()
        if not selected_project:
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("roi_msg_pick_project"))
            return
        selected_page = self.cbo_page.currentData()
        if not selected_page or selected_page == "__NEW_PAGE__":
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("roi_msg_pick_page"))
            return
        roi_name = self.edit_roi_name.text().strip()
        if not roi_name:
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("roi_msg_input_roi_name"))
            return
        try:
            template_th = float(self.ed_th_template.text())
            sift_ratio = float(self.ed_th_sift.text())
        except ValueError:
            QMessageBox.critical(self, self.tr("msg_error"), self.tr("roi_msg_warn_input"))
            return
        x1, y1 = self.start_pt
        x2, y2 = self.end_pt
        xmin, xmax = min(x1, x2), max(x1, x2)
        ymin, ymax = min(y1, y2), max(y1, y2)
        save_dir = CAPTURE_ROOT / selected_project / selected_page
        save_dir.mkdir(parents=True, exist_ok=True)
        img_path = str(save_dir / f"{roi_name}.png").replace("\\", "/")
        roi_img = self.frame[ymin:ymax, xmin:xmax]
        cv2.imwrite(img_path, roi_img)
        item = {
            "project": selected_project,
            "page": selected_page,
            "roi": roi_name,
            "picture": img_path,
            "bbox": [xmin, ymin, xmax, ymax],
            "template_th": template_th,
            "sift_ratio": sift_ratio
        }
        self.roi_list.append(item)
        self.write_config()
        self.refresh_list()
        self._refresh_page_combobox()
        QMessageBox.information(self, self.tr("msg_ok"),
                                f"project:{selected_project} page:{selected_page} roi:{roi_name}")

    def load_config(self):
        if Path(CONFIG_FILE).exists():
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                self.roi_list = yaml.safe_load(f) or []
        self.selected_filter_row = -1

    def reload_config(self):
        self.load_config()
        self.refresh_list()
        self.lbl_roi_info.setText(self.tr("roi_label_info_default"))
        self.ed_xmin.setText("0")
        self.ed_ymin.setText("0")
        self.ed_xmax.setText("0")
        self.ed_ymax.setText("0")
        self.ed_th_template.setText("0.7")
        self.ed_th_sift.setText("0.75")
        self.match_rect = None
        self.match_score = None
        self.sift_matches = None
        self._refresh_page_combobox()
        QMessageBox.information(self, self.tr("msg_info"), self.tr("roi_msg_reload_ok"))

    def write_config(self):
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            yaml.dump(self.roi_list, f, sort_keys=False, allow_unicode=True)

    def refresh_list(self):
        self.list_widget.clear()
        filter_items = self.get_filtered_roi()
        for it in filter_items:
            self.list_widget.addItem(f"{it['roi']}")

    def del_selected(self):
        filter_items = self.get_filtered_roi()
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(filter_items):
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("roi_msg_no_select_roi"))
            return
        target_item = filter_items[row]
        self.roi_list.remove(target_item)
        self.selected_filter_row = -1
        self.lbl_roi_info.setText(self.tr("roi_label_info_default"))
        self.ed_xmin.setText("0")
        self.ed_ymin.setText("0")
        self.ed_xmax.setText("0")
        self.ed_ymax.setText("0")
        self.ed_th_template.setText("0.7")
        self.ed_th_sift.setText("0.75")
        self.match_rect = None
        self.match_score = None
        self.sift_matches = None
        self.write_config()
        self.refresh_list()
        self._refresh_page_combobox()

    def export_excel(self):
        if not self.roi_list:
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("roi_msg_no_data"))
            return
        path, _ = QFileDialog.getSaveFileName(self, self.tr("export_excel_title"), "roi_table.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        rows = []
        for d in self.roi_list:
            rows.append({
                "project": d.get("project", ""),
                "page": d["page"],
                "roi": d["roi"],
                "picture": d["picture"],
                "xmin": d["bbox"][0], "ymin": d["bbox"][1],
                "xmax": d["bbox"][2], "ymax": d["bbox"][3],
                "template_th": d.get("template_th", 0.7),
                "sift_ratio": d.get("sift_ratio", 0.75)
            })
        pd.DataFrame(rows).to_excel(path, index=False)
        QMessageBox.information(self, self.tr("msg_ok"), f"{path}")

    def test_match_template(self):
        filter_items = self.get_filtered_roi()
        if self.selected_filter_row < 0 or self.frame is None or self.selected_filter_row >= len(filter_items):
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("roi_msg_no_select_roi"))
            return
        item = filter_items[self.selected_filter_row]
        templ = cv2.imread(item["picture"])
        if templ is None:
            QMessageBox.critical(self, self.tr("msg_error"), self.tr("roi_msg_template_read_fail"))
            return
        th = item.get("template_th", 0.7)
        roi_bbox = tuple(item["bbox"])
        ok, max_val, (x, y, w_tpl, h_tpl) = template_match(self.frame, item["picture"], th, roi_bbox=roi_bbox)
        if ok:
            self.match_rect = (x, y, w_tpl, h_tpl)
            self.match_score = max_val
        else:
            self.match_rect = None
            self.match_score = None
        self.sift_matches = None

    def test_sift(self):
        filter_items = self.get_filtered_roi()
        if self.selected_filter_row < 0 or self.frame is None or self.selected_filter_row >= len(filter_items):
            QMessageBox.warning(self, self.tr("msg_info"), self.tr("roi_msg_no_select_roi"))
            return
        item = filter_items[self.selected_filter_row]
        templ = cv2.imread(item["picture"])
        if templ is None:
            QMessageBox.critical(self, self.tr("msg_error"), self.tr("roi_msg_template_read_fail"))
            return
        ratio_th = item.get("sift_ratio", 0.75)
        roi_bbox = tuple(item["bbox"])
        ok, pts, matched_kp, msg = sift_match(self.frame, item["picture"], ratio_th, roi_bbox=roi_bbox)
        if ok:
            self.sift_matches = matched_kp
        else:
            self.sift_matches = None
        self.match_rect = None
        self.match_score = None

    def clear_matches(self):
        self.match_rect = None
        self.match_score = None
        self.sift_matches = None

    def closeEvent(self, event):
        self.stop_camera()
        event.accept()


if __name__ == "__main__":
    from PyQt5.QtWidgets import QApplication
    app = QApplication(sys.argv)
    w = RoiCalibWidget()
    w.setWindowTitle("ROI Manager")
    w.show()
    sys.exit(app.exec_())
