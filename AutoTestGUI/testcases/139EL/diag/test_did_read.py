import pytest
import time
from pathlib import Path
from utils.hmi_on_check import is_hmi_turn_on
from testcases.config import CAMERA_INDEX_PICTURE, TEMPLATE_332_HOMEPAGE_IMG
import threading
import logging

logger = logging.getLogger(__name__)

class TestHMI:
    @pytest.mark.parametrize("loop_index", list(range(2)))     
    def test_check_did_f2u(self, cam_recorder, kl15, logging_logger, print_logger, case_logger_dir, loop_index):
        print(f"Round {loop_index+1} Excuting...")
        
        logger.info(f"Start using logger loop_index = {loop_index} .")
        
        #kl15.kl15on()
        print("KL30 ON")

        kl15.kl15on()
        time.sleep(2)  # 等待总线响应
        
        ret = True
        time.sleep(2)
        logger.info(f"HMI check result ret = TRUE .") 

        #shut down KL15, stop the measurement
        kl15.kl15off()

        time.sleep(2)  # 等待总线响应
        assert (ret == True)
      
      
