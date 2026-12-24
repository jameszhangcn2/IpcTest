import pytest
import time
from pathlib import Path
from utils.hmi_on_check import is_hmi_turn_on, check_page_match
from config.config import CAMERA_INDEX_PICTURE, TEMPLATE_139_HOMEPAGE_IMG, HOMEPAGE_01_139EL, ROI_MATCH_METHOD_139EL
import threading
import logging

logger = logging.getLogger(__name__)

class TestHMI:
    @pytest.mark.parametrize("loop_index", list(range(2)))     
    def test_check_hmi_on_139el(self, selected_project_name, cam_picture, cam_recorder, canoe_api, kl15, logging_logger, print_logger, case_logger_dir, loop_index):
        print(f"Round {loop_index+1} Excuting...")
        
        logger.info(f"Start using logger loop_index = {loop_index} .")
        
        canoeApi = canoe_api
        assert (canoeApi != None)
         
        print("Folder exist：", Path(case_logger_dir).exists())
        #set the CAN log directory
        blf_file_path = str(Path(case_logger_dir) / "bus_log.asc")
        canoe_api.set_logging_blf_path(blf_file_path, logger_index=1)
        time.sleep(2)
        measurement = canoe_api.app.Measurement
        #kl15.kl15on()
        print("KL15 ON")
        logger.info("KL15 ON.")
        # 启动测量
        if not measurement.Running:
            measurement.Start()
        print("Start the CANOE measurement.")
        logger.info("Start the CANOE measurement.")
        kl15.kl15on()
        time.sleep(2)  # 等待总线响应
        keyonState = canoeApi.get_sys_var("Sysv_IGWorkCondition", "Sysv_IGWorkCondition")
        
        print("\n Sysv_IGWorkCondition ", keyonState)
        canoeApi.set_sys_var("Sysv_IGWorkCondition", "Sysv_IGWorkCondition", 6)
        time.sleep(1) 
        print("\n Sysv_IGWorkCondition ", canoeApi.get_sys_var("Sysv_IGWorkCondition", "Sysv_IGWorkCondition"))
        time.sleep(30) 
        #ret = is_hmi_turn_on(CAMERA_INDEX_PICTURE,case_logger_dir, TEMPLATE_139_HOMEPAGE_IMG,(140,200,1110,650))
        ret = check_page_match(case_logger_dir, cam_picture, selected_project_name, HOMEPAGE_01_139EL, ROI_MATCH_METHOD_139EL)
        
        time.sleep(2)
        logger.info(f"HMI check result ret = {ret} .") 
        assert (ret == [])

        time.sleep(2)  # 等待总线响应
        canoeApi.set_sys_var("Sysv_IGWorkCondition", "Sysv_IGWorkCondition", 1)
        time.sleep(1) 
        #shut down KL15, stop the measurement
        kl15.kl15off()
        logger.info("KL15 OFF.")
        if measurement.Running:
            measurement.Stop()
            logger.info("Stop the CANOE measurement.")
        time.sleep(10)  # 等待总线响应
      
      
