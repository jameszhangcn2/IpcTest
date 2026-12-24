import yaml
import os
from pathlib import Path
import sys

class AppConfig:
    def __init__(self, path="camera_config.yaml"):
        self.path = path
        self.data = {}
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                self.data = yaml.safe_load(f) or {}

def resolve_config_relative_path(config_base_dir: str, rel_path: str) -> str:
    """
    从yaml读取相对路径，还原为真实绝对路径
    :param config_base_dir: config.yaml所在目录绝对路径
    :param rel_path: yaml读取到的相对路径，例如 "./demo/test.cfg"；空字符串直接返回空
    :return: 还原后的绝对路径
    """
    if not rel_path or not rel_path.strip():
        return ""
    # 拼接，自动处理./ ../
    print("config_base_dir:",config_base_dir,"rel_path:",rel_path);
    abs_path = os.path.abspath(os.path.join(config_base_dir, rel_path.strip()))
    return abs_path

camera_cfg = AppConfig("config/camera_config.yaml")

CAMERA_INDEX_PICTURE = camera_cfg.data["photo_camera_index"]   # 第0号摄像头，多摄像头可改成1,2
CAMERA_INDEX_VIDEO = camera_cfg.data["video_camera_index"]
CAMERA_PIC_WIDTH, CAMERA_PIC_HEIGHT = map(int, camera_cfg.data["photo_resolution"].split("x"))
CAMERA_VIDEO_WIDTH, CAMERA_VIDEO_HEIGHT = map(int, camera_cfg.data["video_resolution"].split("x"))

REC_FPS = 30
KL15COM_PORT="COM3"
SERIAL_PORT="COM4"

def get_app_root() -> Path:
    if hasattr(sys, "_MEIPASS"):
        # 打包运行：exe 所在目录
        return Path(sys.executable).parent
    else:
        # 开发环境：项目根目录，按需调整
        return Path(__file__).parent.parent
    
root_dir = get_app_root()
config_base_dir = root_dir / "config"

canoe_cfg = AppConfig("config/canoe_config.yaml")
canoe_projects = canoe_cfg.data.get("projects", {})
# ✅ channels 是dict，使用 .items()
for proj_name, proj in canoe_projects.items():
    channels_dict = proj.get("channels", {})
    for ch_name, ch_data in channels_dict.items():
        # 你的原有业务逻辑
        print(f"项目:{proj_name} channel:{ch_name}, channel_no={ch_data.get('channel_no')}")

ROI_CONFIG_PATH = Path("config/roi_config.yaml")
roi_list = AppConfig(ROI_CONFIG_PATH)
HOMEPAGE_01_139EL = "homePage01"
ROI_MATCH_METHOD_139EL = "template"

# ("page1", "sift"),

TEMPLATE_139_HOMEPAGE_IMG = str(config_base_dir / ".." / "templates" / "139HomePage.png")