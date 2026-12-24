import cv2
import numpy as np
import time
import os
from datetime import datetime
#from cv2_enumerate_cameras import enumerate_cameras
from utils.image_check import get_page_rois, template_match, sift_match
from config.config import roi_list
import logging
from pathlib import Path

# 状态常量，和CANoe变量映射
STATE_ERROR = "ERROR"
STATE_OFF = "OFF"
STATE_ON_NO_MATCH = "ON_NO_MATCH"
STATE_ON_MATCH = "ON_MATCH"

logger = logging.getLogger(__name__)

def scan_cameras(max_idx=5):
    print("==== 扫描摄像头（CAP_DSHOW） ====")
    available = []
    for idx in range(max_idx):
        cap = cv2.VideoCapture(idx, cv2.CAP_MSMF)
        if cap.isOpened():
            ret, _ = cap.read()
            if ret:
                print(f"✅ idx = {idx} 画面正常")
                available.append(idx)
            else:
                print(f"⚠️ idx = {idx} 打开但读不出画面")
            cap.release()
        else:
            print(f"❌ idx = {idx} 无法打开")
    print(f"可用摄像头索引列表: {available}")

    
    # 同时枚举 DSHOW 和 MSMF
    #for cam in enumerate_cameras(cv2.CAP_DSHOW):
    #    print(f"[DSHOW] idx={cam.index}, name={cam.name}")
    #for cam in enumerate_cameras(cv2.CAP_MSMF):
    #    print(f"[MSMF] idx={cam.index}, name={cam.name}")

    return available


class CameraHmiCheckerSIFT:
    def __init__(
        self,
        cam_idx: int,
        err_log_dir: log_dir,
        roi: tuple = None,
        bright_thresh: float = 18.0,
        std_thresh: float = 10.0,
        stable_times: int = 3,
        template_path: str = "logo_template.png",
        min_inlier_count: int = 6,
        lowe_ratio: float = 0.72,
        save_err_img: bool = True,
        vis_debug: bool = True,
        enable_canoe: bool = False
    ):
        self.cam_idx = cam_idx
        # 后端可切换 CAP_DSHOW / CAP_MSMF
        self.cap = cv2.VideoCapture(self.cam_idx, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            raise RuntimeError(f"摄像头 idx {self.cam_idx} 打开失败")
        print("PIC camera idx:", self.cam_idx)
        # 分辨率设置，不兼容就注释掉
        self._set_cam_prop_safe(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self._set_cam_prop_safe(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        self._set_cam_prop_safe(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
        self._set_cam_prop_safe(cv2.CAP_PROP_EXPOSURE, -6)
        self._set_cam_prop_safe(cv2.CAP_PROP_AUTO_WB, 0)

        self.roi = roi
        self.bright_thresh = bright_thresh
        self.std_thresh = std_thresh
        self.stable_times = stable_times
        self.min_inlier_count = min_inlier_count
        self.lowe_ratio = lowe_ratio
        self.save_err_img = save_err_img
        self.vis_debug = vis_debug
        self.enable_canoe = enable_canoe

        self.err_dir = err_log_dir
        if self.save_err_img and not os.path.exists(self.err_dir):
            os.makedirs(self.err_dir)

        # SIFT
        self.sift = cv2.SIFT_create(nfeatures=800)
        self.tpl_kp = None
        self.tpl_des = None
        self.tpl_img = None
        if os.path.exists(template_path):
            self.tpl_img = cv2.imread(template_path)
            gray_tpl = cv2.cvtColor(self.tpl_img, cv2.COLOR_BGR2GRAY)
            self.tpl_kp, self.tpl_des = self.sift.detectAndCompute(gray_tpl, None)
            print(f"✅ SIFT模板加载成功，模板关键点：{len(self.tpl_kp)}")
        else:
            print(f"⚠️ 模板文件不存在 {template_path}，SIFT匹配跳过")

        # FLANN
        FLANN_INDEX_KDTREE = 1
        index_params = dict(algorithm=FLANN_INDEX_KDTREE, trees=5)
        search_params = dict(checks=50)
        try:
            self.flann = cv2.FlannBasedMatcher(index_params, search_params)
        except Exception:
            self.flann = None
            print("⚠️ FLANN初始化失败，SIFT匹配不可用")

        self._stable_counter = 0
        self._last_result = None

        self.canoe_app = None
        self.sys_var = None
        if self.enable_canoe:
            self._init_canoe()

        # 鼠标框选全局变量
        self.drawing = False
        self.ix, self.iy = -1, -1
        self.selection = None

    def _set_cam_prop_safe(self, prop, value):
        ret = self.cap.set(prop, value)
        if not ret:
            print(f"[WARN] 属性 {prop} 不支持，跳过")

    def _init_canoe(self):
        try:
            import win32com.client
            self.canoe_app = win32com.client.Dispatch("CANoe.Application")
            self.sys_var = self.canoe_app.SystemVariables
            print("✅ CANoe COM 连接成功")
        except Exception as e:
            print(f"❌ CANoe COM 连接失败: {e}")
            self.enable_canoe = False

    def _write_canoe_var(self, state):
        if not self.enable_canoe or self.sys_var is None:
            return
        val_map = {
            STATE_OFF: 0,
            STATE_ON_NO_MATCH: 1,
            STATE_ON_MATCH: 2
        }
        v = val_map.get(state, -1)
        try:
            self.sys_var.SetValue("HMI::ScreenState", v)
        except Exception as e:
            print(f"[CANoe Var Write Error] {e}")

    def capture(self):
        ret, frame = self.cap.read()
        if not ret:
            return None
        return frame

    def _mouse_callback(self, event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            self.drawing = True
            self.ix, self.iy = x, y
        elif event == cv2.EVENT_MOUSEMOVE:
            if self.drawing:
                self.selection = (min(self.ix, x), min(self.iy, y), abs(x - self.ix), abs(y - self.iy))
        elif event == cv2.EVENT_LBUTTONUP:
            self.drawing = False
            self.selection = (min(self.ix, x), min(self.iy, y), abs(x - self.ix), abs(y - self.iy))

    def calibrate_roi(self):
        """实时预览 + 鼠标拖拽选ROI，按空格确认，c退出"""
        print("==== ROI标定 ====")
        print("操作：鼠标拖拽画框 | 空格确认ROI | c 取消退出")
        win_name = "ROI Preview"
        cv2.namedWindow(win_name)
        cv2.setMouseCallback(win_name, self._mouse_callback)

        # 预热丢帧，等曝光稳定
        for _ in range(25):
            self.cap.read()

        while True:
            f = self.capture()
            if f is None:
                print("摄像头读取失败")
                cv2.destroyWindow(win_name)
                return

            disp = f.copy()
            if self.selection is not None:
                x, y, w, h = self.selection
                cv2.rectangle(disp, (x, y), (x + w, y + h), (0, 255, 0), 2)

            cv2.imshow(win_name, disp)
            key = cv2.waitKey(20) & 0xFF
            if key == ord(' '):
                # 空格确认
                if self.selection is not None:
                    x, y, w, h = self.selection
                    if w > 10 and h > 10:
                        self.roi = (x, y, x + w, y + h)
                        print(f"标定ROI成功：{self.roi}")
                        break
                    else:
                        print("框太小，请重新画")
                else:
                    print("请先拖拽鼠标画框")
            elif key == ord('c'):
                print("取消ROI标定")
                break
        cv2.destroyWindow(win_name)

    def sift_match(self, screen_bgr_img):
        if self.flann is None or self.tpl_des is None or len(self.tpl_des) < 4:
            return False, 0, screen_bgr_img.copy()
        gray_scene = cv2.cvtColor(screen_bgr_img, cv2.COLOR_BGR2GRAY)
        scene_kp, scene_des = self.sift.detectAndCompute(gray_scene, None)
        if scene_des is None or len(scene_des) < 4:
            return False, 0, screen_bgr_img.copy()

        try:
            matches = self.flann.knnMatch(self.tpl_des, scene_des, k=2)
        except Exception:
            return False, 0, screen_bgr_img.copy()

        good = []
        for m, n in matches:
            if m.distance < self.lowe_ratio * n.distance:
                good.append(m)
        if len(good) < 4:
            return False, len(good), screen_bgr_img.copy()

        src_pts = np.float32([self.tpl_kp[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
        dst_pts = np.float32([scene_kp[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
        H, mask = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC, 5.0)
        inlier_mask = mask.ravel()
        inlier_count = int(np.sum(inlier_mask))

        debug_img = screen_bgr_img.copy()
        if H is not None and inlier_count >= self.min_inlier_count:
            h_t, w_t = self.tpl_img.shape[:2]
            pts = np.float32([[0, 0], [0, h_t-1], [w_t-1, h_t-1], [w_t-1, 0]]).reshape(-1,1,2)
            dst = cv2.perspectiveTransform(pts, H)
            debug_img = cv2.polylines(debug_img, [np.int32(dst)], True, (0,255,0), 2)
        return inlier_count >= self.min_inlier_count, inlier_count, debug_img

    def single_check(self):
        frame = self.capture()
        if frame is None:
            return STATE_ERROR, 0, 0, 0, None
        if self.roi is not None:
            x1, y1, x2, y2 = self.roi
            img = frame[y1:y2, x1:x2]
        else:
            img = frame
        cv2.imshow("SIFT single_check:", frame)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        avg_bright = np.mean(gray)
        gray_std = np.std(gray)

        if avg_bright < self.bright_thresh and gray_std < self.std_thresh:
            return STATE_OFF, avg_bright, gray_std, 0, frame

        match_ok, inlier_num, debug_view = self.sift_match(img)
        if self.vis_debug:
            cv2.imshow("SIFT Debug View", debug_view)
            cv2.waitKey(1)

        if match_ok:
            return STATE_ON_MATCH, avg_bright, gray_std, inlier_num, frame
        else:
            return STATE_ON_NO_MATCH, avg_bright, gray_std, inlier_num, frame

    def check_stable(self):
        state, b, s, inlier, frame = self.single_check()
        print("check_stable:",state, b, s, inlier)
        if state == self._last_result:
            self._stable_counter += 1
        else:
            self._stable_counter = 1
            self._last_result = state

        if self._stable_counter >= self.stable_times:
            if self.save_err_img:
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                if state == STATE_OFF:
                    cv2.imwrite(f"{self.err_dir}/screen_off_{ts}.jpg", frame)
                elif state == STATE_ON_NO_MATCH:
                    cv2.imwrite(f"{self.err_dir}/screen_on_nomatch_{ts}.jpg", frame)
                else:
                    cv2.imwrite(f"{self.err_dir}/screen_on_match_{ts}.jpg", frame)
            self._write_canoe_var(state)
            return state, b, s, inlier
        return None, b, s, inlier

    def release(self):
        if self.cap is not None:
            self.cap.release()
        cv2.destroyAllWindows()

def is_hmi_turn_on(cam_pic_idx, log_dir, logo_png, in_roi):
    checker = CameraHmiCheckerSIFT(
            cam_idx=cam_pic_idx,
            err_log_dir=log_dir,
            roi=in_roi,
            template_path=logo_png,
            min_inlier_count=6,
            stable_times=3,
            vis_debug=True,
            enable_canoe=False
        )
    
    # 预热丢帧，等曝光稳定
    for _ in range(45):
        checker.cap.read()
    time.sleep(10)
    res, bright, std, inlier = checker.check_stable()

    for _ in range(10):
        res, bright, std, inlier = checker.check_stable()
        if res is not None:
            print(f"【状态】{res:12s} | Bright={bright:6.2f} | Std={std:6.2f} | Inliers={inlier:2d}")
        time.sleep(0.5)

    checker.release()
    if res is not None:
        print(f"【状态】{res:12s} | Bright={bright:6.2f} | Std={std:6.2f} | Inliers={inlier:2d}")
        if res is STATE_ON_MATCH:
            return True
    return False

'''
@pytest.mark.parametrize("page_name, method", [
    ("homePage01", "template"),
    # ("page1", "sift"),
])
'''
def check_page_match(case_logger_dir, cam_picture, selected_project_name, page_name, method):
    
    page_rois = get_page_rois(selected_project_name, page_name, roi_list.data)
    assert page_rois, f"配置里没有 page = {page_name} 的 ROI"

    fail_list = []
    logger.info(f"check_page_match start.")
    ROI_MATCH_FAIL_SNAP_DIR = Path(case_logger_dir) / "fail_snapshots"
    ROI_MATCH_PASS_RESULT_DIR = Path(case_logger_dir) / "pass_results"
    ROI_MATCH_FAIL_SNAP_DIR.mkdir(parents=True, exist_ok=True)
    ROI_MATCH_PASS_RESULT_DIR.mkdir(parents=True, exist_ok=True)
    logger.info(f"test_page_match cam picture.")
    camera_frame = cam_picture.camera_capture_one()
    for roi in page_rois:
        roi_name = roi["roi"]
        template_file = roi["picture"]

        if method == "template":
            th = roi.get("template_th", 0.7)
            ok, score, bbox = template_match(camera_frame, template_file, th)
            if ok:
                x, y, w, h = bbox
                result_img = camera_frame.copy()
                cv2.rectangle(result_img, (x, y), (x + w, y + h), (0, 255, 255), 2)
                cv2.putText(result_img, f"score:{score:.3f}",
                            (x, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
                result_path = ROI_MATCH_PASS_RESULT_DIR / f"{page_name}_{roi_name}_template_pass.png"
                cv2.imwrite(str(result_path), result_img)
                logging.info(f"✅ [{roi_name}] template match ok, th={th:.3f}, score={score:.3f}")
                print(f"✅ [{roi_name}] template match ok, th={th:.3f}, score={score:.3f}")
                print(f"  匹配包围盒 (x,y,w,h): {bbox}")
                print(f"  结果图: {result_path}")
            else:
                snap_path = ROI_MATCH_FAIL_SNAP_DIR / f"{page_name}_{roi_name}_template_fail.png"
                cv2.imwrite(str(snap_path), camera_frame)
                fail_list.append(f"{roi_name} | template score={score:.3f} < th={th:.3f} | snap:{snap_path}")
                logging.info(f"✅ [{roi_name}] template match nok, th={th:.3f}, score={score:.3f}")


        elif method == "sift":
            ratio_th = roi.get("sift_ratio", 0.75)
            ok, pts, matched_kp, msg = sift_match(camera_frame, template_file, ratio_th)
            if ok:
                result_img = camera_frame.copy()
                for kp in matched_kp:
                    pt = (int(kp.pt[0]), int(kp.pt[1]))
                    cv2.circle(result_img, pt, 4, (255, 0, 255), -1)
                result_path = ROI_MATCH_PASS_RESULT_DIR / f"{page_name}_{roi_name}_sift_pass.png"
                cv2.imwrite(str(result_path), result_img)

                print(f"✅ [{roi_name}] sift match ok, ratio_th={ratio_th:.3f}")
                print(f"  匹配坐标列表：{pts}")
                print(f"  结果图: {result_path}")
            else:
                snap_path = ROI_MATCH_FAIL_SNAP_DIR / f"{page_name}_{roi_name}_sift_fail.png"
                cv2.imwrite(str(snap_path), camera_frame)
                fail_list.append(f"{roi_name} | sift {msg} | snap:{snap_path}")

    return  fail_list


'''

if __name__ == "__main__":
    cams = scan_cameras(5)
    if len(cams) == 0:
        raise Exception("没有找到可用摄像头")
    target_cam_idx = cams[1]

    checker = CameraHmiCheckerSIFT(
        cam_idx=target_cam_idx,
        template_path="logo_template.png",
        min_inlier_count=6,
        stable_times=3,
        vis_debug=True,
        enable_canoe=False
    )
    checker.calibrate_roi()

    try:
        while True:
            res, bright, std, inlier = checker.check_stable()
            if res is not None:
                print(f"【状态】{res:12s} | Bright={bright:6.2f} | Std={std:6.2f} | Inliers={inlier:2d}")
            time.sleep(0.5)
    except KeyboardInterrupt:
        checker.release()
'''
