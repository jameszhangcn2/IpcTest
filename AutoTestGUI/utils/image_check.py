import cv2
import numpy as np
import pyautogui
import time
from pathlib import Path
import logging
import os
from typing import List, Dict, Tuple

logger = logging.getLogger(__name__)


def get_page_rois(project_name: str, page_name: str, roi_list):
    return [r for r in roi_list if ((r["project"] == project_name) and (r["page"] == page_name))]


def template_match(frame, template_path: str, threshold: float, roi_bbox: Tuple[int, int, int, int] = None):
    """
    :param frame: 完整原图BGR
    :param template_path: 模板文件
    :param threshold: 匹配阈值
    :param roi_bbox: [xmin,ymin,xmax,ymax] 只在此ROI区域内匹配；None则整张图匹配
    :return: ok(bool), score(float), bbox_global (x,y,w,h) 原图全局坐标
    """
    templ = cv2.imread(template_path)
    if templ is None:
        raise FileNotFoundError(f"模板不存在：{template_path}")
    full_h, full_w = frame.shape[:2]
    gray_frame_full = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray_tpl = cv2.cvtColor(templ, cv2.COLOR_BGR2GRAY)
    h_tpl, w_tpl = gray_tpl.shape

    if roi_bbox is not None:
        xmin, ymin, xmax, ymax = roi_bbox
        xmin = max(0, xmin)
        ymin = max(0, ymin)
        xmax = min(full_w, xmax)
        ymax = min(full_h, ymax)
        roi_crop = gray_frame_full[ymin:ymax, xmin:xmax]
        # ROI裁剪区域小于模板尺寸，直接返回失败，不做匹配
        if roi_crop.shape[0] < h_tpl or roi_crop.shape[1] < w_tpl:
            return False, 0.0, (0, 0, 0, 0)
        search_img = roi_crop
        offset_x = xmin
        offset_y = ymin
    else:
        search_img = gray_frame_full
        offset_x = 0
        offset_y = 0

    res = cv2.matchTemplate(search_img, gray_tpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    loc_x, loc_y = max_loc
    global_x = loc_x + offset_x
    global_y = loc_y + offset_y
    return max_val >= threshold, max_val, (global_x, global_y, w_tpl, h_tpl)


def sift_match(frame, template_path: str, ratio_th: float, roi_bbox: Tuple[int, int, int, int] = None):
    """
    :param frame: 完整原图BGR
    :param template_path: 模板路径
    :param ratio_th: lowe ratio阈值
    :param roi_bbox: [xmin,ymin,xmax,ymax]；传入则**仅在ROI裁剪区域做SIFT匹配**，输出关键点自动转为原图全局坐标
    :return: ok, matched_pts(原图全局坐标list), matched_kp(原图关键点), msg
    """
    templ = cv2.imread(template_path)
    if templ is None:
        raise FileNotFoundError(f"模板不存在：{template_path}")

    full_h, full_w = frame.shape[:2]
    gray_frame_full = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray_tpl = cv2.cvtColor(templ, cv2.COLOR_BGR2GRAY)

    sift = cv2.SIFT_create()
    kp_tpl, des_tpl = sift.detectAndCompute(gray_tpl, None)
    if des_tpl is None:
        return False, [], [], "模板无特征点"

    offset_x = 0
    offset_y = 0
    if roi_bbox is not None:
        xmin, ymin, xmax, ymax = roi_bbox
        xmin = max(0, xmin)
        ymin = max(0, ymin)
        xmax = min(full_w, xmax)
        ymax = min(full_h, ymax)
        roi_crop = gray_frame_full[ymin:ymax, xmin:xmax]
        search_img = roi_crop
        offset_x = xmin
        offset_y = ymin
    else:
        search_img = gray_frame_full

    kp_search, des_search = sift.detectAndCompute(search_img, None)
    if des_search is None:
        return False, [], [], "搜索ROI区域无特征点"

    bf = cv2.BFMatcher()
    matches = bf.knnMatch(des_tpl, des_search, k=2)

    good = []
    # --------修复点：增加防御，跳过长度不等于2的匹配对，防止解包报错--------
    for pair in matches:
        if len(pair) != 2:
            continue
        m, n = pair
        if m.distance < ratio_th * n.distance:
            good.append(m)

    matched_kp = []
    matched_pts = []
    for m in good:
        kp = kp_search[m.trainIdx]
        new_kp = cv2.KeyPoint(
            kp.pt[0] + offset_x,
            kp.pt[1] + offset_y,
            kp.size, kp.angle, kp.response, kp.octave, kp.class_id
        )
        matched_kp.append(new_kp)
        matched_pts.append((new_kp.pt[0], new_kp.pt[1]))

    return len(good) > 0, matched_pts, matched_kp, f"匹配点数量: {len(good)}"
