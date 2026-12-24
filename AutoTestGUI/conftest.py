# conftest.py
import pytest
from pathlib import Path
from utils.camera_recorder import CameraRecorder
from utils.camera_picture import CameraPicture
from utils.canoe_api import CanoeApi
from utils.serial_kl15 import SerialKL15
from utils.serial_logs import SerialBgMonitor
import pythoncom
import win32com.client
import time
import datetime
import cv2
import os
import subprocess
import numpy as np
from skimage.metrics import structural_similarity
from pathlib import Path
from typing import Optional
import threading
import sys
import logging
from datetime import datetime
from openpyxl import Workbook, load_workbook
from config.config import CAMERA_INDEX_VIDEO, CAMERA_INDEX_PICTURE, KL15COM_PORT, SERIAL_PORT,canoe_projects,config_base_dir,resolve_config_relative_path
import atexit

# ---------------- 摄像头全局实例 + atexit兜底释放 ----------------
_global_cam_recorder = None
_global_cam_picture = None

@atexit.register
def _camera_atexit_clean():
    """进程退出兜底：Ctrl‑C / pytest崩溃也会执行，释放摄像头硬件句柄"""
    global _global_cam_recorder, _global_cam_picture
    if _global_cam_recorder is not None:
        try:
            _global_cam_recorder.release()
            print("[atexit] cam_recorder: 摄像头已释放")
        except Exception as e:
            print(f"[atexit] cam_recorder release except: {e}")
    if _global_cam_picture is not None:
        try:
            _global_cam_picture.release()
            print("[atexit] cam_picture: 摄像头已释放")
        except Exception as e:
            print(f"[atexit] cam_picture release except: {e}")


def pytest_addoption(parser):
    parser.addoption("--selected-project", action="store", default="", help="selected project name from GUI")
    parser.addoption("--log-dir", action="store", default="testlogs")
    parser.addoption(
        "--log-root",
        action="store",
        default="./testlogs",  # 默认日志根目录
        help="顶层日志根目录路径，例：--log-root=C:/AutoTest/logs"
    )
@pytest.fixture(scope="session")
def vehicle(request):
    return request.config.getoption("--vehicle")
@pytest.fixture(scope="session")
def can_project(request):
    return request.config.getoption("--can-project")
@pytest.fixture(scope="session")
def dbc(request):
    return request.config.getoption("--dbc")
@pytest.fixture(scope="session")
def baudrate(request):
    return int(request.config.getoption("--baudrate"))
@pytest.fixture(scope="session")
def channel(request):
    return int(request.config.getoption("--channel"))
@pytest.fixture(scope="session")
def log_dir(request):
    return request.config.getoption("--log-dir")
# 2. session级全局fixture：拿到根目录
@pytest.fixture(scope="session")
def log_root(pytestconfig):
    log_root = Path(pytestconfig.getoption("--log-root")).resolve()
    log_root.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = log_root / f"session_{timestamp}"
    session_dir.mkdir(parents=True, exist_ok=True)
    return session_dir
# 3. session日志总目录（带时间戳，所有用例共用）
@pytest.fixture(scope="session")
def dir_session(log_root):
    session_dir = log_root
    session_dir.mkdir(parents=True, exist_ok=True)
    print(f"✅ Session全局日志目录：{session_dir}")
    return session_dir
@pytest.fixture(scope="function")
def case_logger_dir(request, dir_session):
    # 获取当前用例完整名称，处理非法文件名字符
    case_name = request.node.nodeid.replace("/", "_").replace("\\", "_").replace(":", "_")
    log_dir = Path(dir_session)
    os.makedirs(log_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(log_dir, f"{case_name}_{timestamp}")
    print(f"===== this case log dir：{log_path} =====")
    yield log_path
    print(f"===== this case log end：{log_path} =====")
@pytest.fixture(autouse=True)
def logging_logger(request, case_logger_dir):
    """
    case_logger_dir：你原有fixture，每个用例专属输出目录
    每个用例追加独立日志文件 case.log
    """
    case_log_path = os.path.join(case_logger_dir, f"case_log.log")
    fmt = logging.Formatter(
        "%(asctime)s.%(msecs)03d | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    case_handler = logging.FileHandler(str(case_log_path), encoding="utf-8")
    case_handler.setFormatter(fmt)
    root = logging.getLogger()
    root.addHandler(case_handler)
    yield
    root.removeHandler(case_handler)

@pytest.fixture(scope="function")
def print_logger(case_logger_dir, request):
    log_dir = Path(case_logger_dir)
    print("case_logger 文件夹是否存在：", log_dir.exists())
    os.makedirs(log_dir, exist_ok=True)
    time.sleep(1)
    print("case_logger 文件夹是否存在：", log_dir.exists())

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(case_logger_dir, f"ScriptLog_{timestamp}.log")
    log_fp = open(log_path, "w", encoding="utf-8")
    # 保存原始输出流
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    class DualOutput:
        def write(self, text):
            old_stdout.write(text)
            log_fp.write(text)
            log_fp.flush()
        def flush(self):
            old_stdout.flush()
    stream = DualOutput()
    sys.stdout = stream
    sys.stderr = stream
    print(f"===== 测试用例开始：{request.node.nodeid} =====")
    yield log_path
    # 用例执行完成后恢复流，关闭文件
    print(f"===== 测试用例结束：{request.node.nodeid} =====")
    sys.stdout = old_stdout
    sys.stderr = old_stderr
    log_fp.close()
    print(f"本条用例日志已保存：{log_path}")
# 全局变量：excel路径，会话启动时初始化
excel_save_path: Path = None
@pytest.fixture(autouse=True, scope="session")
def setup_logging(dir_session):
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    # 避免重复添加handler（pytest重跑会重复）
    if root_logger.handlers:
        root_logger.handlers.clear()
    log_format = logging.Formatter(
        "%(asctime)s.%(msecs)03d | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    # 1. 控制台输出
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(log_format)
    root_logger.addHandler(console_handler)
    # 2. 全局日志文件，放在项目根目录
    log_file = dir_session / "session_log.log"
    file_handler = logging.FileHandler(str(log_file), encoding="utf-8")
    file_handler.setFormatter(log_format)
    root_logger.addHandler(file_handler)
    yield
    # session结束清理所有handler
    root_logger.handlers.clear()
def init_excel_file(file_path: Path):
    """创建Excel并写入表头（文件不存在时执行）"""
    if file_path.exists():
        return
    wb = Workbook()
    ws = wb.active
    ws.title = "List of Failed Cases"
    headers = ["CaseNodeID", "DateTime", "CaseLogPath", "FailureInfo"]
    ws.append(headers)
    # 列宽
    widths = [60, 20, 80, 100]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + idx)].width = w
    wb.save(file_path)
def append_failed_case_to_excel(file_path: Path, data: dict):
    """实时追加一行失败记录"""
    if not file_path.exists():
        init_excel_file(file_path)
    # 打开文件追加
    wb = load_workbook(file_path)
    ws = wb.active
    row = [
        data["nodeid"],
        data["execute_time"],
        data["case_log_path"],
        data["error_info"]
    ]
    ws.append(row)
    wb.save(file_path)
    wb.close()
@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    setattr(item, "rep_" + rep.when, rep)
    global excel_save_path
    if excel_save_path is None:
        return
    # 只捕获call阶段失败
    if rep.when == "call" and rep.failed:
        case_nodeid = item.nodeid
        error_msg = str(rep.longrepr) if rep.longrepr else "未知异常"
        exec_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        case_dir = ""
        if hasattr(item, "funcargs") and "case_log_dir" in item.funcargs:
            case_dir = str(item.funcargs["case_log_dir"])
        record = {
            "nodeid": case_nodeid,
            "execute_time": exec_time,
            "case_log_path": case_dir,
            "error_info": error_msg[:1500]
        }
        # ✅ 实时写入
        append_failed_case_to_excel(excel_save_path, record)
        print(f"[实时记录] 失败用例已写入Excel：{case_nodeid}")
@pytest.fixture(scope="session", autouse=True)
def setup_excel_path(dir_session):
    """when session started, init the excel path."""
    global excel_save_path
    excel_save_path = dir_session / "failed_cases_list.xlsx"
    init_excel_file(excel_save_path)
    print(f"Failed case excel path：{excel_save_path}")
    yield
    # the failed case is realtime added.

# ========= 修改后的摄像头fixture =========
@pytest.fixture(scope="session")
def cam_recorder():
    global _global_cam_recorder
    rec = CameraRecorder(camera_id=CAMERA_INDEX_VIDEO)
    _global_cam_recorder = rec
    yield rec
    # session会话结束后置释放
    rec.release()
    _global_cam_recorder = None


@pytest.fixture(scope="session")
def cam_picture():
    global _global_cam_picture
    rec = CameraPicture(camera_id=CAMERA_INDEX_PICTURE)
    _global_cam_picture = rec
    yield rec
    # session会话结束后置释放
    rec.release()
    _global_cam_picture = None


@pytest.fixture(scope="function", autouse=True)
def auto_camera_record(cam_recorder, request, case_logger_dir, print_logger):
    case_name = request.node.name
    stop_event = threading.Event()
    # 开启摄像头录像
    cam_recorder.start_record(case_name, case_logger_dir)
    # 后台线程持续取帧
    def frame_loop():
        interval = 1.0 / cam_recorder.fps
        while not stop_event.is_set():
            cam_recorder.grab_frame()
            time.sleep(interval)
    rec_thread = threading.Thread(target=frame_loop, daemon=True)
    rec_thread.start()
    yield  # 执行测试用例
    # 用例结束，停止录制
    stop_event.set()
    rec_thread.join()
    cam_recorder.stop_record()

@pytest.fixture(scope="session")
def selected_project_name(request):
    return request.config.getoption("--selected-project")
@pytest.fixture(scope="session")
def project_cfg(selected_project_name):
    """返回完整项目配置 dict：canoe_cfg，channels字典，已经还原好绝对路径"""
    proj_data = canoe_projects[selected_project_name]
    abs_cfg = resolve_config_relative_path(config_base_dir, proj_data["canoe_cfg"])
    proj_data["_abs_canoe_cfg"] = abs_cfg
    # 把每个channel的dbc也还原绝对路径
    for ch_key, ch_val in proj_data["channels"].items():
        ch_val["_abs_dbc"] = resolve_config_relative_path(config_base_dir, ch_val["dbc"])
    return proj_data
def kill_canoe_process():
    try:
        subprocess.run(["taskkill", "/F", "/IM", "CANoe64.exe"], capture_output=True, shell=False)
        time.sleep(1.5)
    except Exception:
        pass

@pytest.fixture(scope="session")
def canoe_api(kl15, project_cfg):
    abs_canoe_cfg = project_cfg["_abs_canoe_cfg"]
    if not abs_canoe_cfg or not os.path.exists(abs_canoe_cfg):
        raise FileNotFoundError(f"CANoe工程不存在：{abs_canoe_cfg}")

    """
    session级别fixture：所有用例执行前启动CANoe，全部跑完关闭CANoe
    yield之前=前置；yield之后=后置清理，就算用例失败也执行
    """
    canoeApi = CanoeApi()
    kill_canoe_process()
    time.sleep(5)
    print("\n==== 连接CANoe COM ====")
    canoeApi.app = win32com.client.Dispatch("CANoe.Application")
    canoeApi.app.Visible = True   # True显示CANoe窗口；False后台运行
    print("\n Current COM CANOE version:", canoeApi.app.version)

    assert os.path.exists(abs_canoe_cfg)
    time.sleep(2)

    # 打开工程配置
    canoeApi.app.Open(abs_canoe_cfg)
    # 确认已加载
    config = canoeApi.app.Configuration
    print(f"✅ 已加载配置: {config.Name}")  # 应该显示你工程里的配置名（如 Configuration 1）
    yield canoeApi   # 把canoe对象传给测试用例

    # --------后置清理：全部用例跑完执行--------
    print("\n==== 关闭CANoe ====")
    if canoeApi.app.Measurement.Running:
        canoeApi.app.Measurement.Stop()
        kl15.kl15off() #keyon KL15
    canoeApi.app.Quit()

@pytest.fixture(scope="session")
def kl15():
    """
    session级别fixture：所有用例执行前启动CANoe，全部跑完关闭CANoe
    yield之前=前置；yield之后=后置清理，就算用例失败也执行
    """
    kl15 = SerialKL15(KL15COM_PORT)

    assert kl15.isKl15Open()
    time.sleep(2)

    yield kl15   # 把canoe对象传给测试用例

    # --------后置清理：全部用例跑完执行--------
    print("\n==== 关闭KL15 serial port ====")
    kl15.ser.close()
