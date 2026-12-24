# test_page_match_both.py
import cv2
import yaml
from pathlib import Path
import pytest
from config.config import roi_list
from utils.image_check import get_page_rois, template_match, sift_match
from utils.camera_picture import CameraPicture
import logging
logger = logging.getLogger(__name__)

@pytest.mark.parametrize("page_name, method", [
    ("homePage01", "template"),
    # ("page1", "sift"),
])

def test_page_match(case_logger_dir, cam_picture, selected_project_name, page_name, method):
    
    page_rois = get_page_rois(selected_project_name, page_name, roi_list.data)
    assert page_rois, f"配置里没有 page = {page_name} 的 ROI"

    fail_list = []
    logger.info(f"Start test_page_match.")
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

    assert not fail_list, f"Page {page_name} {method} 匹配失败项：\n" + "\n".join(fail_list)
