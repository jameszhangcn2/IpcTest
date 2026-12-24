import os
import json
import time
import io
import sys
import pytest
from pathlib import Path

RESULT_JSON = "latest_result.json"


class TestRunner:
    def __init__(self):
        self._running = False
        self._paused = False
        self.results = []
        self.case_list = None
        self._start_ts_map = dict()
        # 不再使用 self._proc，移除subprocess相关

        # 回调：必须绑定Qt信号，禁止直接操作UI控件
        self.log_callback = None
        self.case_start_callback = None
        self.case_result_callback = None
        self.on_finish = None
        self.on_pause_callback = None
        self.pause_on_fail = False

    def set_pause_enable(self, enable: bool):
        self.pause_on_fail = enable

    def _log(self, msg: str):
        if self.log_callback:
            self.log_callback(msg)

    def _save_result_json(self):
        data = {
            "saved_at": time.time(),
            "results": self.results
        }
        with open(RESULT_JSON, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load_saved_results(self):
        if not os.path.exists(RESULT_JSON):
            return []
        try:
            with open(RESULT_JSON, "r", encoding="utf-8") as f:
                return json.load(f).get("results", [])
        except Exception:
            return []

    def _wait_resume(self):
        """子线程阻塞等待恢复"""
        while self._paused and self._running:
            time.sleep(0.2)

    def resume_test(self):
        """GUI调用，解除暂停"""
        self._paused = False

    def run(self, case_list: list, selected_project: str, log_dir: str = "testlogs"):
        """
        注意：阻塞函数，必须放到QThread运行，禁止主线程调用
        不再使用subprocess，直接调用pytest.main()
        """
        self.case_list = case_list
        self._running = True
        self._paused = False
        self.results.clear()
        self._start_ts_map.clear()
        self._save_result_json()
        self._log(f"[INFO] 选中项目：{selected_project}")
        self._log(f"[INFO] 待执行用例数量：{len(case_list)}")
        Path(log_dir).mkdir(parents=True, exist_ok=True)

        for case_path in case_list:
            if not self._running:
                break

            case_name = os.path.basename(case_path)
            self._start_ts_map[case_path] = time.time()
            if self.case_start_callback:
                self.case_start_callback(case_path)

            # 重定向stdout/stderr，捕获pytest输出
            cap_stdout = io.StringIO()
            cap_stderr = io.StringIO()
            old_stdout = sys.stdout
            old_stderr = sys.stderr
            sys.stdout = cap_stdout
            sys.stderr = cap_stderr

            ret = -1
            try:
                pytest_args = [
                    case_path,
                    "--selected-project", selected_project,
                    "--log-dir", log_dir,
                    "-v", "--tb=short", "--capture=no",
                    "--log-cli-level=INFO"
                ]
                ret = pytest.main(pytest_args)
            except Exception as e:
                self._log(f"[ERROR] run case failed: {e}")
            finally:
                # 恢复系统标准输出
                sys.stdout = old_stdout
                sys.stderr = old_stderr

            # 将捕获的输出逐行发送给GUI日志
            out_content = cap_stdout.getvalue()
            err_content = cap_stderr.getvalue()
            for line in out_content.splitlines():
                if line.strip():
                    self._log(line)
            for line in err_content.splitlines():
                if line.strip():
                    self._log(line)

            passed = ret == 0
            duration = time.time() - self._start_ts_map.get(case_path, time.time())
            record = {
                "path": case_path,
                "name": case_name,
                "status": "PASS" if passed else "FAIL",
                "duration": round(duration, 3),
                "exit_code": ret,
                "timestamp": time.time()
            }
            self.results.append(record)
            self._save_result_json()
            if self.case_result_callback:
                self.case_result_callback(case_path, passed, duration)

            # =====用例失败 + 开启失败暂停=====
            if not passed and self.pause_on_fail:
                self._paused = True
                self._log("[PAUSE] 用例执行失败，进入暂停状态，等待GUI继续信号")
                print("[DEBUG] call on_pause_callback")
                if self.on_pause_callback:
                    self.on_pause_callback()
                else:
                    print("[DEBUG] on_pause_callback is None !")
                self._wait_resume()

        self._running = False
        if self.on_finish:
            self.on_finish()

    def stop(self):
        """外部停止测试
        注意：pytest.main运行在本线程，无法kill子进程；靠self._running标记，循环会在下一轮case退出
        """
        self._running = False
        self._paused = False
        self._save_result_json()
