# case_status_panel.py
import os
import csv
from datetime import datetime
from typing import Dict, Any, Optional
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem,
                             QPushButton, QLabel, QGroupBox, QHeaderView, QMessageBox)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor

REPORTS_FOLDER = "reports"
os.makedirs(REPORTS_FOLDER, exist_ok=True)

try:
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False


class LiveCaseExcelWriter:
    """实时写入Excel，每一步save；文件锁定自动降级CSV兜底"""
    def __init__(self, report_meta: Dict[str, Any]):
        self.meta = report_meta
        self.base_name = f"case_result_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        self.xlsx_path = os.path.join(REPORTS_FOLDER, f"{self.base_name}.xlsx")
        self.csv_path = os.path.join(REPORTS_FOLDER, f"{self.base_name}.csv")
        self.wb: Optional[Workbook] = None
        self.ws = None
        self.row_map: Dict[str, int] = dict()  # case_full_path -> excel行号
        self.use_csv_fallback = False
        self.csv_f = None
        self.csv_writer = None
        self.header = [
            "序号", "用例名称", "开始时间", "结束时间", "耗时(s)", "运行结果", "用例完整路径"
        ]

        self._init_file()

    def _init_file(self):
        if HAS_OPENPYXL:
            try:
                self.wb = Workbook()
                self.ws = self.wb.active
                # 写入元信息
                self.ws.append(["报告元信息"])
                for k, v in self.meta.items():
                    self.ws.append([str(k), str(v)])
                self.ws.append([])
                self.ws.append(self.header)
                self.wb.save(self.xlsx_path)
                return
            except Exception:
                pass
        # openpyxl不可用 / xlsx创建失败，切csv兜底
        self.use_csv_fallback = True
        self.csv_f = open(self.csv_path, "w", encoding="utf‑8", newline="")
        self.csv_writer = csv.writer(self.csv_f)
        self.csv_writer.writerow(["报告元信息"])
        for k, v in self.meta.items():
            self.csv_writer.writerow([str(k), str(v)])
        self.csv_writer.writerow([])
        self.csv_writer.writerow(self.header)
        self.csv_f.flush()

    def case_start(self, case_full_path: str, case_name: str, start_dt: datetime):
        start_str = start_dt.strftime("%Y‑%m‑%d %H:%M:%S")
        row_data = [None, case_name, start_str, "", "", "RUNNING", case_full_path]
        if not self.use_csv_fallback and self.wb and self.ws:
            row_idx = self.ws.max_row + 1
            self.ws.append(row_data)
            self.row_map[case_full_path] = row_idx
            try:
                self.wb.save(self.xlsx_path)
            except Exception:
                # excel锁定，切换csv兜底
                self._switch_to_csv_fallback()
                self.csv_writer.writerow(row_data)
                self.csv_f.flush()
        else:
            self.csv_writer.writerow(row_data)
            self.csv_f.flush()

    def case_done(self, case_full_path: str, end_dt: datetime, duration: float, pass_flag: bool):
        end_str = end_dt.strftime("%Y‑%m‑%d %H:%M:%S")
        res_text = "PASS" if pass_flag else "FAIL"
        if not self.use_csv_fallback and self.wb and self.ws and case_full_path in self.row_map:
            r = self.row_map[case_full_path]
            self.ws.cell(row=r, column=4, value=end_str)
            self.ws.cell(row=r, column=5, value=round(duration, 2))
            self.ws.cell(row=r, column=6, value=res_text)
            try:
                self.wb.save(self.xlsx_path)
            except Exception:
                self._switch_to_csv_fallback()
        else:
            # csv模式直接追加一行完成记录
            self.csv_writer.writerow([None, "", "", end_str, round(duration,2), res_text, case_full_path])
            self.csv_f.flush()

    def case_stopped(self, case_full_path: str, end_dt: datetime):
        end_str = end_dt.strftime("%Y‑%m‑%d %H:%M:%S")
        if not self.use_csv_fallback and self.wb and self.ws and case_full_path in self.row_map:
            r = self.row_map[case_full_path]
            self.ws.cell(row=r, column=4, value=end_str)
            self.ws.cell(row=r, column=6, value="STOPPED")
            try:
                self.wb.save(self.xlsx_path)
            except Exception:
                self._switch_to_csv_fallback()
        else:
            self.csv_writer.writerow([None, "", "", end_str, "", "STOPPED", case_full_path])
            self.csv_f.flush()

    def _switch_to_csv_fallback(self):
        if self.use_csv_fallback:
            return
        self.use_csv_fallback = True
        if self.csv_f is None:
            self.csv_f = open(self.csv_path, "w", encoding="utf‑8", newline="")
            self.csv_writer = csv.writer(self.csv_f)

    def finalize(self):
        if not self.use_csv_fallback and self.wb:
            try:
                self.wb.save(self.xlsx_path)
                self.wb.close()
            except Exception:
                pass
        if self.csv_f:
            self.csv_f.flush()
            self.csv_f.close()

    def get_report_file(self):
        if self.use_csv_fallback:
            return self.csv_path
        return self.xlsx_path


class CaseStatusPanel(QWidget):
    sig_request_export = pyqtSignal()
    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_win = None
        self.excel_writer: Optional[LiveCaseExcelWriter] = None
        self._records: list[Dict] = []
        self._case_row_map: Dict[str, int] = dict()  # fullpath -> table row index
        self._total = 0
        self._pass_cnt = 0
        self._fail_cnt = 0
        self._running_cnt = 0

        self._build_ui()

    def tr(self, key):
        if self.main_win and hasattr(self.main_win, "tr_text"):
            return self.main_win.tr_text(key)
        return key

    def showEvent(self, event):
        super().showEvent(event)
        p = self.parent()
        while p is not None:
            if hasattr(p, "tr_text"):
                self.main_win = p
                break
            p = p.parent()
        self.retranslate_ui()

    def retranslate_ui(self):
        self.gb_stat.setTitle(self.tr("stat_panel_title"))
        self.btn_clear.setText(self.tr("stat_btn_clear"))
        self.btn_export.setText(self.tr("stat_btn_export"))
        headers = [
            self.tr("stat_col_idx"),
            self.tr("stat_col_name"),
            self.tr("stat_col_start"),
            self.tr("stat_col_end"),
            self.tr("stat_col_dur"),
            self.tr("stat_col_result")
        ]
        self.table.setHorizontalHeaderLabels(headers)

    def _build_ui(self):
        lay = QVBoxLayout(self)
        top_lay = QHBoxLayout()
        self.gb_stat = QGroupBox("")
        self.lbl_stat = QLabel("total:0 pass:0 fail:0 running:0")
        top_lay.addWidget(self.lbl_stat)
        top_lay.addStretch()
        self.btn_clear = QPushButton("")
        self.btn_export = QPushButton("")
        self.btn_clear.clicked.connect(self._clear_table)
        self.btn_export.clicked.connect(self.sig_request_export.emit)
        top_lay.addWidget(self.btn_clear)
        top_lay.addWidget(self.btn_export)
        lay.addLayout(top_lay)

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setRowCount(0)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Stretch)
        lay.addWidget(self.table)

        self.lbl_filehint = QLabel("")
        lay.addWidget(self.lbl_filehint)

    def start_new_run(self, total_count: int, meta: Dict):
        """一轮测试开始，初始化表格+初始化实时excel"""
        self._records.clear()
        self._case_row_map.clear()
        self.table.setRowCount(0)
        self._total = total_count
        self._pass_cnt = 0
        self._fail_cnt = 0
        self._running_cnt = 0
        self._update_stat_label()
        # 初始化实时写入器
        self.excel_writer = LiveCaseExcelWriter(meta)
        self.lbl_filehint.setText(f"📄 {self.excel_writer.get_report_file()}")

    def on_case_start(self, case_fullpath: str, case_name: str, start_dt: datetime):
        if self.excel_writer:
            self.excel_writer.case_start(case_fullpath, case_name, start_dt)
        row = self.table.rowCount()
        self.table.insertRow(row)
        self._case_row_map[case_fullpath] = row
        self._running_cnt +=1
        self._update_stat_label()

        self.table.setItem(row,0, QTableWidgetItem(str(row+1)))
        self.table.setItem(row,1, QTableWidgetItem(case_name))
        self.table.setItem(row,2, QTableWidgetItem(start_dt.strftime("%Y‑%m‑%d %H:%M:%S")))
        self.table.setItem(row,3, QTableWidgetItem(""))
        self.table.setItem(row,4, QTableWidgetItem(""))
        item_res = QTableWidgetItem("RUNNING")
        item_res.setBackground(QColor(255,255,180))
        self.table.setItem(row,5, item_res)

    def on_case_done(self, case_fullpath: str, end_dt: datetime, duration: float, is_pass: bool):
        if self.excel_writer:
            self.excel_writer.case_done(case_fullpath, end_dt, duration, is_pass)
        row_idx = self._case_row_map.get(case_fullpath)
        if row_idx is None:
            return
        self._running_cnt -=1
        if is_pass:
            self._pass_cnt +=1
        else:
            self._fail_cnt +=1
        self._update_stat_label()

        self.table.setItem(row_idx,3, QTableWidgetItem(end_dt.strftime("%Y‑%m‑%d %H:%M:%S")))
        self.table.setItem(row_idx,4, QTableWidgetItem(f"{duration:.2f}"))
        res_item = QTableWidgetItem("PASS" if is_pass else "FAIL")
        if is_pass:
            res_item.setBackground(QColor(220,255,220))
        else:
            res_item.setBackground(QColor(255,220,220))
        self.table.setItem(row_idx,5, res_item)

    def on_case_stopped(self, case_fullpath: str, end_dt: datetime):
        if self.excel_writer:
            self.excel_writer.case_stopped(case_fullpath, end_dt)
        row_idx = self._case_row_map.get(case_fullpath)
        if row_idx is None:
            return
        self._running_cnt -=1
        self._update_stat_label()
        self.table.setItem(row_idx,3, QTableWidgetItem(end_dt.strftime("%Y‑%m‑%d %H:%M:%S")))
        res_item = QTableWidgetItem("STOPPED")
        res_item.setBackground(QColor(220,220,220))
        self.table.setItem(row_idx,5, res_item)

    def finalize_report(self):
        if self.excel_writer:
            self.excel_writer.finalize()

    def _update_stat_label(self):
        txt = f"Total:{self._total} | PASS:{self._pass_cnt} | FAIL:{self._fail_cnt} | RUNNING:{self._running_cnt}"
        self.lbl_stat.setText(txt)

    def _clear_table(self):
        self.table.setRowCount(0)
        self._records.clear()
        self._case_row_map.clear()
        self.lbl_filehint.setText("")
        self.excel_writer = None
        self._total=self._pass_cnt=self._fail_cnt=self._running_cnt=0
        self._update_stat_label()
