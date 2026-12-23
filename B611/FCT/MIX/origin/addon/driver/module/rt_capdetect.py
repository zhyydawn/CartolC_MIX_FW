# -*- coding: utf-8 -*-
import time
from mix.addon.driver.module.rt_mix_board import RTMIXBoard
from mix.driver.core.ic.cat24cxx import CAT24C16
from mix.driver.core.ic.cat9555 import CAT9555


class rtCapDetectDef:
    CalibrateTable = {
        "CAP_MEASURE": {
            "level1": {"limit": [10000, "mV"], "unit_index": 0},
        },
    }
    

class rtCapDetect(RTMIXBoard):

    rpc_public_api = ['reset', 'cap_measure', 'switch','verify'] + RTMIXBoard.rpc_public_api

    def __init__(self, i2c_bus, signal_meter):
        eeprom = CAT24C16(0x50,i2c_bus)
        super(rtCapDetect, self).__init__(eeprom)
        self.signal_meter = signal_meter
        self.io = CAT9555(0x24, i2c_bus)
        self.i2c_bus = i2c_bus

    def verify(self):
        _str = ""
        self.i2c_bus.bind([0x24, 0x50], prefix="CapDetect")
        _str += self.i2c_bus.verify()
        return _str

    def reset(self):
        self.io.set_pins_dir([0x00, 0x00])
        self.io.set_ports([0x00, 0x00])
        # self.switch("LCR")
        self.set_calibration_mode("cal")
        return True

    def switch(self, mode="LCR"):
        if mode == "LCR":
            self.io.set_pin(1, 1)
        elif mode == "CAP":
            self.io.set_pin(1, 0)
        else:
            raise Exception("Invalid mode, only support LCR and CAP")

    def cap_measure(self, capOffset=0):
        """
        measure cap value
        :param capOffset:
            int, cap offset value, unit: pF, default 0
        :return:
            float, cap value, unit: pF
        """
        self.signal_meter.open()
        self.signal_meter.start_measure(500, 125000000)
        # "HP" measure high precision measure
        freq = self.signal_meter.measure_frequency("LP") # LP measure low precision measure
        # print("CAP,FREQ:",freq)
        cap =(((1.0/1000)/ freq)/(2 *0.167))*1000000000 /2 - capOffset
        # print("CAP:",cap)
        self.signal_meter.close()
        # if self.is_use_cal_data():
        #     cal_info = rtCapDetectDef.CalibrateTable["CAP_MEASURE"]
        #     cap = self.cal_pipe(cal_info, cap)
        return cap
        

        

        