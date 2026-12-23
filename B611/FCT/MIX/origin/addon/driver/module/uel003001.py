# -*- coding: utf-8 -*-
import sys
import time
from ads1115 import ADS1115
from rt_mix_board import RTMIXBoard
from mix.driver.smartgiant.common.ic.ad56x7r import AD5667R
from mix.driver.core.ic.cat9555 import CAT9555, CAT9555Def


eload_calibration_info = {
    "ch0": {
        'voltage_measure': {
            'level1': {"limit": [1000, "mV"], 'unit_index': 0},
            'level2': {"limit": [2500, "mV"], 'unit_index': 1},
            'level3': {"limit": [5100, "mV"], 'unit_index': 2},
            'level4': {"limit": [7500, "mV"], 'unit_index': 3}
        },
        'current_measure': {
            'level1': {"limit": [110, "mA"], 'unit_index': 4},
            'level2': {"limit": [510, "mA"], 'unit_index': 5},
            'level3': {"limit": [1100, "mA"], 'unit_index': 6},
            'level4': {"limit": [2100.0, "mA"], 'unit_index': 20},
            'level5': {"limit": [3100.0, "mA"], 'unit_index': 21},
        },
        'current_output': {
            'level1': {"limit": [110.0, "mA"], 'unit_index': 7},
            'level2': {"limit": [510.0, "mA"], 'unit_index': 8},
            'level3': {"limit": [1100.0, "mA"], 'unit_index': 9},
            'level4': {"limit": [2100.0, "mA"], 'unit_index': 22},
            'level5': {"limit": [3100.0, "mA"], 'unit_index': 23},
        }
    },
    "ch1": {
        'voltage_measure': {
            'level1': {"limit": [1000, "mV"], 'unit_index': 10},
            'level2': {"limit": [2500, "mV"], 'unit_index': 11},
            'level3': {"limit": [5100, "mV"], 'unit_index': 12},
            'level4': {"limit": [7500, "mV"], 'unit_index': 13}
        },
        'current_measure': {
            'level1': {"limit": [110, "mA"], 'unit_index': 14},
            'level2': {"limit": [510, "mA"], 'unit_index': 15},
            'level3': {"limit": [1100, "mA"], 'unit_index': 16},
            'level4': {"limit": [2100.0, "mA"], 'unit_index': 24},
            'level5': {"limit": [3100.0, "mA"], 'unit_index': 25},
        },
        'current_output': {
            'level1': {"limit": [110.0, "mA"], 'unit_index': 17},
            'level2': {"limit": [510.0, "mA"], 'unit_index': 18},
            'level3': {"limit": [1100.0, "mA"], 'unit_index': 19},
            'level4': {"limit": [2100.0, "mA"], 'unit_index': 26},
            'level5': {"limit": [3100.0, "mA"], 'unit_index': 27},
        }
    }
}


class EloadException(Exception):
    def __init__(self, err_str):
        self.err_reason = '%s.' % (err_str)

    def __str__(self):
        return self.err_reason


class ELoadDef:

    RETURN_DONE = "done"
    RETURN_ERROR = "error"
    ENABLE = 1
    DISABLE = 0
    CAT9555_PINS = 16
    CH0_ELOAD_SNS_OUT_EN = 0
    CH0_ELOAD_OUT_EN = 1
    OCP_RESET_CH1 = 2
    CH1_ELOAD_SNS_OUT_EN = 3
    CH1_ELOAD_OUT_EN = 4
    OCP_RESET_CH2 = 5
    PWR_FAN_EN_H = 6
    VOLTAGE_CHANNEL = {"ch0": 0, "ch1": 2}
    CURRENT_CHANNEL = {"ch0": 1, "ch1": 3}
    CURRENT_SCOPE = {'400ma': 'fs3', '1000ma': 'fs1'}

    CURRENT_CHANNEL_DAC = 0
    IOCP_CHANNEL_DAC = 1

    EMULATOR_REG_SIZE = 256
    VOLTAGE_GAIN = 3.0
    CURRENT_MEASURE_GAIN = 1.0/0.1/ 5.125
    CURRENT_OUTPUT_GAIN = 5.125*0.1
    CURRENT_OUTPUT_OFFSET = 2.5
    CURRENT_OUTPUT_GAIN_GAIN = 21/10.0

    IOCP_CURRENT_OUTPUT_GAIN = 2.5
    # CURRENT_OUTPUT_GAIN = 0.55
    # CURRENT_OUTPUT_OFFSET = 27.5
    PWR_IIC_ADDR = {
        "cat9555": [0x20],
        "ads1115": [0x48],
        "ad5667R": [0x0e, 0x0f],
    }


class UEL003001(RTMIXBoard):
    """
    ELoad function class.

    Args:
        i2c_bus (I2C): I2C bus instance.
        eeprom (Eeprom): Eeprom instance.

    Attributes:
        dac (list): List of AD5667R instances.
        adc (ADS1115): ADS1115 ADC instance.
        cat9555 (CAT9555): CAT9555 IO expander instance.
        fs (str): Current full scale range for ADC.
    
    Example:
    
        ```python
        from mix.driver.module.eloadlite import ELoad
        from mix.driver.bus.soft_i2c import rtSoftI2CBus
        from mix.driver.ic.cat24cxx import CAT24C256

        # eload init
        _i2c = rtSoftI2CBus(15, 14, 100000)
        _eeprom = CAT24C256(50, _i2c)
        eload = ELoad(_i2c, _eeprom)

        # eload reset
        eload.reset()

        # eload fan enable
        eload.enable()

        # set eload IOCP current value.
        # channel (int/str): Channel 0/1.
        # curr (int): Current value (0~2000mA).
        eload.set_eload_iocp_current_ma(0,1000)

        # set eload output current value.
        # channel (int/str): Channel 0/1.
        # curr (int): Current value (0~1000mA).
        eload.set_eload_current_ma(0, 100)
        eload.enable()

        # eload measure
        # channel (int/str): Channel 0/1.
        curr = eload.get_eload_current_ma(0)
        print('current={}'.format(curr))
        eload.volt_measure_enable()
        volt = eload.get_eload_volt_mv(0)
        eload.volt_measure_disable()
        print('volt={}'.format(volt))

        # eload disable
        eload.disable()

        # eload fan disable
        eload.fan_disable()

        #  simulator CR mode.
        # channel (int/str): Channel 0/1.
        # res (float): Resistance value [0.5, 1000].
        eload.cr_set0, 100)

        # write and read write cal data.
        # unit_index (int): Calibration unit index.
        # gain (float): Calibration gain.
        # offset (float): Calibration offset.
        # threshold (float): If value < threshold, use this calibration unit data.
        eload.write_cal(1, 1.0, 0.0, 1000)
        cal_data = eload.read_cal(1)
        print('cal_data={} current={}'.format(cal_data))
        ```

    """
    rpc_public_api = ['reset', 'fan_enable', 'fan_disable', 'enable', 'disable',
                      'volt_measure_enable', 'volt_measure_disable', 'set_eload_current_ma',
                      'get_eload_current_ma', 'get_eload_volt_mv', 'cr_set', 'set_io_switch'] + RTMIXBoard.rpc_public_api

    def __init__(self, i2c_bus=None, eeprom=None):
        super(UEL003001, self).__init__(eeprom)
        dac_ch0 = AD5667R(ELoadDef.PWR_IIC_ADDR.get("ad5667R")[0], i2c_bus, "INTERNAL", 2500.0)
        dac_ch1 = AD5667R(ELoadDef.PWR_IIC_ADDR.get("ad5667R")[1], i2c_bus, "INTERNAL", 2500.0)
        self.dac = [dac_ch0, dac_ch1]
        self.adc = ADS1115(ELoadDef.PWR_IIC_ADDR.get("ads1115")[0], i2c_bus, "fs1")
        self.fs = "fs1"
        self.cat9555 = CAT9555(ELoadDef.PWR_IIC_ADDR.get("cat9555")[0], i2c_bus)

    def reset(self):
        """
        Reset the module, equivalent to post_power_on_init.

        Returns:
            str: "done" if successful, "error" otherwise.
        """
        return self._module_init()

    def post_power_on_init(self, timeout=0):
        """
        Init module after power on.

        Args:
            timeout (int): Timeout in seconds. Default 0.
        """
        self._module_init()

    def _module_init(self):
        """
        Init eload board ic mode.

        Returns:
            str: "done" if successful, "error" otherwise.
        """
        try:    
            self.set_calibration_mode("raw")
            for i in range(2):
                self.set_eload_iocp_current_ma(i, 3500)
            for pin in range(ELoadDef.CAT9555_PINS):
                self.cat9555.set_pin_dir(pin, CAT9555Def.PIN_DIR_OUTPUT)
                state = self.cat9555.get_pin_dir(pin)
                if state != CAT9555Def.PIN_DIR_OUTPUT:
                    raise EloadException("cat9555 init failed!")
            self.cat9555.set_ports([0x00, 0x00])
            time.sleep(0.05)
            # init ad5667 ref INTERNAL; normal work mode
            for i in range(2):
                self.dac[i].set_reference(ref_mode="INTERNAL")
                self.dac[i].select_work_mode(0, mode="NORMAL")
                self.dac[i].select_work_mode(1, mode="NORMAL")
            # init eload
            # self.ad7175.config = {
            #     "ch0": {"P": "AIN0", "N": "AIN4"},
            #     "ch1": {"P": "AIN1", "N": "AIN4"},
            #     "ch2": {"P": "AIN2", "N": "AIN4"},
            #     "ch3": {"P": "AIN3", "N": "AIN4"}
            # }
            # if hasattr(self.ad7175, 'ic_init'):
            #     self.ad7175.ic_init()
            # self.ad7175.set_sampling_rate("ch0", 100)
            # self.ad7175.set_sampling_rate("ch1", 100)
            # self.ad7175.set_sampling_rate("ch2", 100)
            # self.ad7175.set_sampling_rate("ch3", 100)
            self.adc.set_sampling_rate(0, 8)
            self.set_calibration_mode("cal")
        except:
            ELoadDef.RETURN_ERROR
        return ELoadDef.RETURN_DONE

    def set_io_switch(self, io_list):
        """
        ELoad set io switch.

        Set io then get io compare the result if they are same return True else return False.

        Args:
            io_list (list): List of [io_pin, level]. e.g. [[9,1],[10,0],[12,1]]

        Returns:
            bool: True if successful, False otherwise.
        """
        assert isinstance(io_list, list)
        for item in io_list:
            assert isinstance(item, list)
            io, level = item
            self.cat9555.set_pin(io, level)
            bit_level = self.cat9555.get_pin_state(io)
            if bit_level != level:
                return False
        return True

    def ocp_reset(self, channel):
        """
        OCP reset.

        Args:
            channel (int/str): Channel 0/1.

        Returns:
            str: "done" if successful, "error" otherwise.
        """
        if str(channel) == "0":
            self.cat9555.set_pin(ELoadDef.OCP_RESET_CH1, 1)
            time.sleep(0.05)
            self.cat9555.set_pin(ELoadDef.OCP_RESET_CH1, 0)
        elif str(channel) == "1":
            self.cat9555.set_pin(ELoadDef.OCP_RESET_CH2, 1)
            time.sleep(0.05)
            self.cat9555.set_pin(ELoadDef.OCP_RESET_CH2, 0)
        else:
            return "error"
        return ELoadDef.RETURN_DONE

    def fan_enable(self):
        """
        Turn on fan.

        Returns:
            str: "done" if successful, "error" otherwise.
        """
        result = "done"
        io_list = [[ELoadDef.PWR_FAN_EN_H, ELoadDef.ENABLE]]
        if not self.set_io_switch(io_list):
            result = "error"
        return result

    def fan_disable(self):
        """
        Turn off fan.

        Returns:
            str: "done" if successful, "error" otherwise.
        """
        result = "done"
        io_list = [[ELoadDef.PWR_FAN_EN_H, ELoadDef.DISABLE]]
        if not self.set_io_switch(io_list):
            result = "error"
        return result

    def enable(self, channel):
        """
        Turn on eload.

        Args:
            channel (int/str): Channel 0/1.

        Returns:
            str: "done" if successful, "channel error" or "error" otherwise.
        """
        result = "done"
        if str(channel) == "0":
            io_list = [[ELoadDef.CH0_ELOAD_OUT_EN, ELoadDef.ENABLE]]
        elif str(channel) == "1":
            io_list = [[ELoadDef.CH1_ELOAD_OUT_EN, ELoadDef.ENABLE]]
        else:
            return "channel error"
        if not self.set_io_switch(io_list):
            result = "error"
        return result
    
    def disable(self, channel):
        """
        Turn off eload.

        Args:
            channel (int/str): Channel 0/1.

        Returns:
            str: "done" if successful, "channel error" or "error" otherwise.
        """
        result = "done"
        self.set_eload_current_ma(0,0)
        self.set_eload_current_ma(1,0)
        if str(channel) == "0":
            io_list = [[ELoadDef.CH0_ELOAD_OUT_EN, ELoadDef.DISABLE]]
        elif str(channel) == "1":
            io_list = [[ELoadDef.CH1_ELOAD_OUT_EN, ELoadDef.DISABLE]]
        else:
            return "channel error"
        if not self.set_io_switch(io_list):
            result = "error"

        return result
    
    def volt_measure_enable(self, channel):
        """
        Turn on volt measure switch.

        Args:
            channel (int/str): Channel 0/1.

        Returns:
            str: "done" if successful, "error" otherwise.
        """
        result = "done"
        if str(channel) == "0":
            io_list = [[ELoadDef.CH0_ELOAD_SNS_OUT_EN, ELoadDef.ENABLE]]
        elif str(channel) == "1":
            io_list = [[ELoadDef.CH1_ELOAD_SNS_OUT_EN, ELoadDef.ENABLE]]
        if not self.set_io_switch(io_list):
            result = "error"
        return result

    def volt_measure_disable(self, channel):
        """
        Turn off volt measure switch.

        Args:
            channel (int/str): Channel 0/1.

        Returns:
            str: "done" if successful, "error" otherwise.
        """
        result = "done"
        if str(channel) == "0":
            io_list = [[ELoadDef.CH0_ELOAD_SNS_OUT_EN, ELoadDef.DISABLE]]
        elif str(channel) == "1":
            io_list = [[ELoadDef.CH1_ELOAD_SNS_OUT_EN, ELoadDef.DISABLE]]
        if not self.set_io_switch(io_list):
            result = "error"
        return result

    def set_eload_current_ma(self, channel, curr):
        """
        Set eload output current value.

        Args:
            channel (int/str): Channel 0/1.
            curr (int): Current value (0~1000mA).

        Returns:
            str: "done" if successful.

        Raises:
            AssertionError: If curr is not in range 0-1000.
        """
        assert 0 <= curr <= 3000
        result = "done"
        voltage = curr
        if curr == 0:
            self.dac[int(channel)].output_volt_dc(ELoadDef.CURRENT_CHANNEL_DAC, 0)
            return result
        # voltage = curr * ELoadDef.CURRENT_OUTPUT_GAIN + ELoadDef.CURRENT_OUTPUT_OFFSET
        if self.is_use_cal_data():
            cal_info = eload_calibration_info.get("ch{}".format(channel))["current_output"]
            if cal_info:
                curr = self.cal_pipe(cal_info, voltage)
                voltage = (curr * ELoadDef.CURRENT_OUTPUT_GAIN + ELoadDef.CURRENT_OUTPUT_OFFSET) * ELoadDef.CURRENT_OUTPUT_GAIN_GAIN
        else:
            voltage = (curr * ELoadDef.CURRENT_OUTPUT_GAIN + ELoadDef.CURRENT_OUTPUT_OFFSET) * ELoadDef.CURRENT_OUTPUT_GAIN_GAIN
        self.dac[int(channel)].output_volt_dc(ELoadDef.CURRENT_CHANNEL_DAC, voltage)
        return result

    def set_eload_iocp_current_ma(self, channel, curr):
        """
        Set eload OCP current value.

        Args:
            channel (int/str): Channel 0/1.
            curr (int): Current value (0~2000mA).

        Returns:
            str: "done" if successful.

        Raises:
            AssertionError: If curr is not in range 0-2000.
        """
        assert 0 <= curr < 5000
        result = "done"
        voltage = curr * ELoadDef.IOCP_CURRENT_OUTPUT_GAIN
        # voltage = curr * ELoadDef.CURRENT_OUTPUT_GAIN + ELoadDef.CURRENT_OUTPUT_OFFSET
        # if self.is_use_cal_data():
        #     voltage = self.cal_pipe(
        #         eload_calibration_info['current_output'], voltage)
        self.dac[int(channel)].output_volt_dc(ELoadDef.IOCP_CHANNEL_DAC, voltage)
        self.ocp_reset(channel)
        return result

    def get_eload_current_ma(self, channel, scope="1000ma"):
        """
        Get eload output current value.

        Args:
            channel (int/str): Channel 0/1.
            scope (str): "400ma" or "1000ma".

        Returns:
            list: [current_value, unit_string] e.g. [1000, 'mA'].

        Raises:
            AssertionError: If channel is invalid or scope is not supported.
        """
        assert 0 <= channel <= 1
        assert scope in ELoadDef.CURRENT_SCOPE.keys()
        fs = ELoadDef.CURRENT_SCOPE.get(scope)
        if fs != self.fs:
            self.adc.set_measure_path(fs)
            self.fs = fs
        current_channel = "ch{}".format(channel)
        voltage = self.adc.read_volt(5 + channel)
        current = voltage * ELoadDef.CURRENT_MEASURE_GAIN
        if self.is_use_cal_data():
            cal_info = eload_calibration_info.get(current_channel)["current_measure"]
            if cal_info:
                current = self.cal_pipe(cal_info, current)

        return [current, 'mA']

    def get_eload_volt_mv(self, channel):
        """
        Get eload external voltage value.

        Args:
            channel (int/str): Channel 0/1.

        Returns:
            list: [voltage_value, unit_string] e.g. [1000, 'mV'].

        Raises:
            AssertionError: If channel is invalid.
        """
        assert 0 <= channel <= 1
        self.adc.set_measure_path('fs1')
        self.fs = 'fs1'
        volt_channel = "ch{}".format(channel)
        voltage = self.adc.read_volt(4 if channel == 0 else 7)
        voltage *= ELoadDef.VOLTAGE_GAIN
        if self.is_use_cal_data():
            cal_info = eload_calibration_info.get(volt_channel)["voltage_measure"]
            if cal_info:
                voltage = self.cal_pipe(cal_info, voltage)
        return [voltage, 'mV']

    def write_cal(self, unit_index, gain, offset, threshold):
        """
        MIXBoard calibration data write.

        Calibration unit format:
            Meaning:    Gain,     Offset,   threshold value, Use flag
            Mem size:   4Bytes,   4Bytes,   4Bytes,            Byte
            Data type:  float,    float,    float,            uint8_t
            Formula:    Y = Gain * X  + Offset

        Args:
            unit_index (int): Calibration unit index.
            gain (float): Calibration gain.
            offset (float): Calibration offset.
            threshold (float): If value < threshold, use this calibration unit data.

        Returns:
            str: "done" if successful.
        """

        self.write_calibration_cell(unit_index, gain, offset, threshold)
        return ELoadDef.RETURN_DONE

    def read_cal(self, unit_index):
        """
        MIXBoard read calibration data.

        Calibration unit format:
            Meaning:    Gain,     Offset,   threshold value, Use flag
            Mem size:   4Bytes,   4Bytes,   4Bytes,            Byte
            Data type:  float,    float,    float,            uint8_t
            Formula:    Y = Gain * X  + Offset

        Args:
            unit_index (int): Calibration unit index.

        Returns:
            dict: Calibration data.
        """
        return self.read_calibration_cell(unit_index)


    def cr_set(self, channel, res):
        """
        Simulator CR mode.

        Args:
            channel (int/str): Channel 0/1.
            res (float): Resistance value (0.5~1000).

        Returns:
            str: "done" if successful.

        Raises:
            AssertionError: If res is not in range 0.5-1000.0.
        """
        assert 0.5 <= res < 1000.0
        # enable volt_measure_enable
        self.volt_measure_enable(channel)
        # read eload voltage
        volt_mv, unit = self.get_eload_volt_mv(channel)
        curr_ma = volt_mv / res
        # print("curr_mA: {}\nvolt_mV: {}".format(curr_ma, volt_mv))
        result = self.set_eload_current_ma(channel, curr_ma)
        self.volt_measure_disable(channel)
        return result