# -*- coding: utf-8 -*-
import os
import re
import json
import copy
import time
import functools
import traceback
from mix.addon.driver.module.rt_eeprom import RTEeprom
from mix.addon.driver.module.rt_mix_board import RTMIXBoard


RETURN_PASS = True
RETURN_ERROR = False


DEFAULT_DELAY_S = 0.05
mixVersionPath = '/mix/version.json'
ioMapPath = '/mix/addon/test_function/io_map.json'
ADS1115_SAMPLING_RATE = [8, 16, 32, 64, 128, 250, 475, 860]
AD7175_SAMPLING_RATE = [
    5, 10, 20, 100, 200, 500, 1000, 2500, 5000,
    10000, 25000, 50000, 125000, 250000
]

CalibrateTable = {
    "CVS_CH0_5_CURRENT_INDEX": 100,
    "CVS_CH0_100_CURRENT_INDEX": 101,
    "CVS_CH0_10000_VOLTAGE_INDEX": 50,
    "CVS_CH0_10000_CURRENT_INDEX": 55,
    "CVS_CH1_10000_VOLTAGE_INDEX": 60,
    "CVS_CH1_10000_CURRENT_INDEX": 65,
    "BASE_INDEX": {
        "DAC_PWM_CAL_INDEX": 50
    }
}

class MixDevice(RTMIXBoard):
    """
    Wrapper Overall modules function
    :param  xObjects: all instance class will in xObjects

    :example:
    """
    rpc_public_api = [
        'reset', 'mixVersion', 'readChecksum', 'loadIOMap', 'relay', 'chargeEnable', 'chargeDisable', 'batteryEnable', 'batteryDisable',
        'setBatteryMeasurePath', 'setCurrentLimitWithOdin', 'measureVoltageWithOdin', 'measureCurrentWithOdin', 'dataloggerWithOdin',
        'setMeausrePathWithDMM', 'measureVoltageWithDMM', 'dataloggerWithDMM', 'enableEload', 'disableEload', 'measureWithEload', 'starlordEnable',
        'starlordDisable', 'starlordMeasure', 'i2cScan', 'getGPIOVal', 'getTemperature', 'dacEnable', 'dacDisable', 'measureFrequency', 'calibrate',
        'enablePDMSignal', 'disablePDMSignal', 'trboardSetRefVolt', 'trboardStartMeasure', 'trboardStopMeasure', 'enableLargeSource', 'disableLargeSource',
        'enableCVSOutput', 'disableCVSOutput', 'switchAllTP2GND', 'checkLeakage', 'startDatalogger' ,'getSamplingData' ,'stopDatalogger', 
        'checkDiode', 'enablePWM', 'disablePWM', 'enablePWMDAC', 'cap_measure', 'cap_measure_cal', 'openShort', 'openShortCal', 'openShortV2'
    ] + RTMIXBoard.rpc_public_api

    def __init__(self, xObjects):
        self.__xObjects = xObjects
        super(MixDevice, self).__init__(xObjects.get("eeprom_sib"))
        ## flag variable
        self.autoAujust = True
        self._chargeZeroCurrent = 0
        self._odinMeasurePath = None
        self._odinCurrentLimit = None
        self._dmmMeasurePath = None
        self._dmmSampleRate = {'ch0': 1000, 'ch1': 1000}
        self._odinSampleRate = {'charger': 8, 'battery': 1000}
        self.eepromDict = {'base': self.base_eeprom, 'sib': self.sib_eeprom, 'wib': self.wib_eeprom, 'psu': self.psu_eeprom, 'dmm': self.dmm_eeprom}
        self.ioMapMD5 = ""
        self.ioTable = {}
        self.loadIOMap()
        # self.autoCalibration()
        self.reset()

    def __getattr__(self, attr):
        attrObj = self.__xObjects.get(attr, None)
        if not attrObj:
            raise AttributeError("%s has no find in xObjects" % attr)
        return attrObj

    def autoCalibration(self):
        # self._chargeZeroCurrent = 0
        # self.psu.reset()
        # self.adg_relay.reset()
        # self.cat_relay.reset()
        # zero_current = self.measureCurrentWithOdin('charger')
        # if abs(zero_current) < 1:
        #     self._chargeZeroCurrent = zero_current

        CVS_CH0_10000_VOLTAGE_INDEX = 50
        CVS_CH0_10000_CURRENT_INDEX = 55
        CVS_CH1_10000_VOLTAGE_INDEX = 60
        CVS_CH1_10000_CURRENT_INDEX = 65
        self.adg_relay.reset()
        self.cat_relay.reset()
        self.dmm.reset()
        self.mcp4728_sib.init()
        self.mcp4728_sib.out_put('A', 2500)
        self.mcp4728_sib.out_put('B', 2500)
        self.mcp4728_sib.out_put('C', 2500)
        self.mcp4728_sib.out_put('D', 2500)
        self.set_calibration_mode("raw")
        self.relay("DCR_PDM_VOX_CLK_B_TO_CCSCVS_CH1")
        self.enableCVSOutput("ch0", 200, 100, 10000)
        time.sleep(0.5)
        ret = self.measureVoltageWithDMM("ch0", "7000mv", "DCR_PDM_VOX_CLK_B_TO_VIN_DMM_CH1_P")
        offset = 200 - ret
        if -50 <= offset <= 50:
            self.write_calibration_cell(CVS_CH0_10000_VOLTAGE_INDEX, 1, offset, 500)
        self.set_calibration_mode("cal")

        # cal cab_det_0V
        # eeprom = self.eepromDict.get("sib", None)
        # cal_data = eeprom.read_calibration_cell(141)
        # if cal_data['is_use'] != True:
        #     eeprom.write_calibration_cell(141, 1.0, 2.2, 500)

        self.disableCVSOutput()
        self.relay("DCR_PDM_VOX_CLK_B_TO_CCSCVS_CH1", "DISCONNECT")
        return True

    def reset(self):
        """
        reset the module
        Args tips:Not need args
        Returns:
            True/False
        Examples:
            mixdevice.reset()
        """
        # clear buffer

        self.psu.reset()
        self.eload.reset()
        self.dmm.reset()
        self.capdetect.reset()
        
        self.eload.set_eload_current_ma(0, 0)
        self.eload.set_eload_current_ma(1, 0)
        time.sleep(0.05)
        self._odinMeasurePath = None
        self._odinCurrentLimit = None
        self._dmmMeasurePath = None
        self.psu.set_sample_rate('charger', 8)
        self.psu.set_sample_rate('battery', 1000)
        self.dmm.set_sampling_rate("ch0", 1000)
        self.dmm.set_sampling_rate("ch1", 1000)
        self._dmmSampleRate = {'ch0': 1000, 'ch1': 1000}
        self._odinSampleRate = {'charger': 8, 'battery': 1000}

        self.mcp4728_base.init()
        self.mcp4728_sib.init()
        self.mcp4728_switch.init()
        self.mcp4728_wib.init()
        

        charger_ovp_threshold = 3400
        battery_ovp_threshold = 2350
        # self.mcp4728_base.out_put('D', charger_ovp_threshold)
        self.mcp4728_switch.out_put('D', battery_ovp_threshold)

        self.mcp4728_sib.out_put('A', 2500)
        self.mcp4728_sib.out_put('B', 2500)
        self.mcp4728_sib.out_put('C', 2500)
        self.mcp4728_sib.out_put('D', 2500)

        # self.ad5667_wib0.select_work_mode(2)
        # self.ad5667_wib0.set_reference("INTERNAL")
        # self.ad5667_wib1.select_work_mode(2)
        # self.ad5667_wib1.set_reference("INTERNAL")
        
        self.adg_relay.reset()
        self.cat_relay.reset()
        self.relay("USB_SEL_USB_TO_USB1","DISCONNECT")
        # self.relay('LID_DETECT_BTB_TO_GND', 'CONNECT')
        self.sht85.reset()
        time.sleep(0.05)
        # self.ad5667_wib0.output_volt_dc(0, 5000)
        # self.ad5667_wib0.output_volt_dc(1, 3000)
        time.sleep(0.05)
        self.relay('BASE_VBAT_OVP_RESET', 'DISCONNECT')
        # self.relay('BASE_VBUS_OVP_RESET', 'DISCONNECT')
        time.sleep(0.05)
        self.relay('BASE_VBAT_OVP_RESET', 'CONNECT')
        # self.relay('BASE_VBUS_OVP_RESET', 'CONNECT')
        
        return RETURN_PASS

    def mixVersion(self, key=None):
        """
        return: dict "MIX_FW_PACKAGE":"185",
                     "mix_lynx_os_MadagascarA":"7.0.114",
                     "PL_X2290_FCT_INVT":"33",
                     "Addon_X2290_FCT_INVT":"180",
                     "mix_rpc_MadagascarA":"2.0.44",
                     "mix_datapath_MadagascarA":"2.0.19",
                     "mix_launcher":"0.0.69",
                     "mix_lynx_core_driver_MadagascarA":"2.0.39",
                     "mix_rootfs_MadagascarA":"2.0.9",
                     "mix_kernel":"1.0.32",
                     "mix_uboot":"1.0.33",
                     "mix_petalinux":"1.0.90",
                     "fwup_compatibility_v5":"1.0.6",
                     "mix_fw_driver_sg_all_in_one":"v1423",
                     "mix_smartgiant_fwdl_MadagascarA":"2.1.17",
                     "mix_swd_programmer":"1.0.91",
                     "mix_dock_channel_2":"2.0.016"
        Args tips:key: string(e.g. MIX_FW_PACKAGE)
        Returns:
            dict or str or bool, full version dict or specific version string
        Examples:
            mixdevice.mixVersion()
            mixdevice.mixVersion('MIX_FW_PACKAGE')
        """
        verTab = {}
        if not os.path.exists(mixVersionPath):
            return RETURN_ERROR
        with open(mixVersionPath, "r") as f:
            verTab = json.load(f)
        return verTab.get(key, None) if key else verTab

    def calibrate(self, values, index, location="sib"):
        """
        param: values float or list
        param: index  int
        Args tips:values: float|list(e.g. 100.0), index: int(e.g. 50), location: string(e.g. sib)
        Returns:
            float or list, calibrated value(s)
        Examples:
            mixdevice.calibrate(100.0, 50)
            mixdevice.calibrate([100.0, 200.0], 50, 'base')
        """
        eeprom = self.eepromDict.get(location, None)
        if eeprom is None or not isinstance(eeprom, RTEeprom):
            return 'Error: Undefine eeprom with %s' % location
        if index is None or not self.is_use_cal_data():
            return values
        cal_data = eeprom.read_calibration_cell(index)
        if cal_data['is_use'] != True:
            retVal = values
        elif isinstance(values, list):
            retVal = map(lambda val, cal=cal_data: cal.get('gain', 1) * val + cal.get('offset', 0), values)
        elif isinstance(values, (float, int)):
            retVal = cal_data.get('gain', 1) * values + cal_data.get('offset', 0)
        else:
            raise RuntimeError("values must be in list or float, int type")
        return retVal

    def readChecksum(self):
        """
        Args tips:Not need args
        Returns:
            str, MD5 checksum string
        Examples:
            mixdevice.readChecksum()
        """
        return self.ioMapMD5

    def loadIOMap(self):
        """
        Args tips:Not need args
        Returns:
            str, MD5 checksum of the loaded IO map file
        Examples:
            mixdevice.loadIOMap()
        """
        with open(ioMapPath, 'r') as f:
            self.ioTable = json.load(f)
        retVal = os.popen('md5sum {}'.format(ioMapPath))
        self.ioMapMD5 = re.findall("([0-9a-zA-Z]{32})", retVal.read())[0]
        return self.ioMapMD5

    def relay(self, net, switch='CONNECT', duration=0.025):
        """
        Set io bit with iomap
        org:
            relay(self, net, switch="CONNECT")
        Args:
            net:     string; net of io table.
            switch:      str; switch name; CONNECT/DISCONNECT
        Args tips:net: string(e.g. I2C_PMU_TO_XAVIER), switch: string(e.g. CONNECT), duration: s(e.g. 0.025)
        Returns:
            bool;        True/False
        Examples:
                mixdevice.relay("I2C_PMU_TO_XAVIER","CONNECT")
        """
        ioList = self.ioTable.get(net, {}).get(switch, [])
        if ioList and isinstance(ioList[0][0], int):
            if len(ioList[0]) == 2:
                ret = self.cat_relay.set_io_switch(ioList)
            elif len(ioList[0]) == 3:
                ret = self.adg_relay.set_io_switch(ioList)
            else:
                raise RuntimeError("Error: {}@{} unknown ioList!".format(net, switch))
        elif ioList and isinstance(ioList[0][0], basestring):
            ## handle 2 step io table
            _catIOList = []
            _adgIOList = []
            for subList in ioList:
                if len(subList) != 2:
                    raise RuntimeError("Error: {} length not equal 2!".format(subList))
                subNet, subSwitch = subList
                subIOList = self.ioTable.get(subNet, {}).get(subSwitch, [])
                if len(subIOList[0]) == 2:
                    _catIOList.extend(subIOList)
                elif len(subIOList[0]) == 3:
                    _adgIOList.extend(subIOList)
                else:
                    raise RuntimeError("Error: {}@{} unknown ioList!".format(net, switch))
            ret = self.cat_relay.set_io_switch(_catIOList)
            ret = ret and self.adg_relay.set_io_switch(_adgIOList)
            _catIOList.extend(_adgIOList)
            ioList = _catIOList
        else:
            raise RuntimeError("Error: Please check {}@{} is correct!".format(net, switch))
        time.sleep(duration)

        return "%s <-<< %s" % (ioList, ret)

    ## ---------------------------------------------
    ## --- PSU Moudle API
    ## ---------------------------------------------

    def chargeEnable(self, voltage, currentLimit):
        """
        Enable charger power supply output
        Args:
            voltage: int, [0~7500], unit mV
            currentLimit: int, [0~1000], unit mA
        Args tips:voltage: mV(e.g. 4200), currentLimit: mA(e.g. 500)
        Returns:
            True/False
        Examples:
            mixdevice.chargeEnable(4200, 500)
        """
        assert 0 <= voltage <= 7500
        assert 0 <= currentLimit <= 1000
        module = 'charger'
        self.setCurrentLimitWithOdin(module, currentLimit)
        ret = self.psu.enable_charger_output(voltage)
        # time.sleep(DEFAULT_DELAY_S)
        return RETURN_PASS if ret == RETURN_PASS else RETURN_ERROR

    def chargeDisable(self):
        """
        Disable charger power supply output
        Args tips:Not need args
        Returns:
            True/False
        Examples:
            mixdevice.chargeDisable()
        """
        return self.psu.disable_charger_output()

    def batteryEnable(self, voltage, currentLimit, sense=True):
        """
        Enable battery simulator power supply output
        Args:
            voltage: int, [0~5000], unit mV
            currentLimit: int, [0~1000], unit mA
            sense: bool, optional, enable remote sensing, default True
        Args tips:voltage: mV(e.g. 3850), currentLimit: mA(e.g. 800), sense: bool(e.g. True)
        Returns:
            True/False
        Examples:
            mixdevice.batteryEnable(3850, 800)
        """
        assert 0 <= voltage <= 5000
        assert 0 <= currentLimit <= 1000
        module = 'battery'
        self.setCurrentLimitWithOdin(module, currentLimit)
        ret = self.psu.enable_battery_output(voltage, sense)
        # time.sleep(DEFAULT_DELAY_S)
        return RETURN_PASS if ret == RETURN_PASS else RETURN_ERROR

    def batteryDisable(self):
        """
        Disable battery simulator power supply output
        Args tips:Not need args
        Returns:
            True/False
        Examples:
            mixdevice.batteryDisable()
        """
        return self.psu.disable_battery_output()

    def setBatteryMeasurePath(self, ch, scope):
        """
        Set battery measurement path (channel and range)
        Args:
            ch: string, ['ch0', 'ch1'], ch0 for voltage, ch1 for current
            scope: string, voltage: '500mv'/'2500mv'/'5000mv'; current: '1ua'/'100ua'/'1ma'/'5ma'/'50ma'/'500ma'/'650ma'
        Args tips:ch: string(e.g. ch0), scope: string(e.g. 5000mv)
        Returns:
            True/False
        Examples:
            mixdevice.setBatteryMeasurePath('ch0', '5000mv')
        """
        module = 'battery'
        if self._odinMeasurePath != (ch, scope):
            self.psu.set_measure_path(module, ch, scope)
            self._odinMeasurePath = ch, scope
            time.sleep(DEFAULT_DELAY_S)
        return RETURN_PASS

    def setCurrentLimitWithOdin(self, module, currentLimit):
        """
        Set current limit for PSU module
        Args:
            module: string, ['charger', 'battery']
            currentLimit: int, [0~1000], unit mA
        Args tips:module: string(e.g. charger), currentLimit: mA(e.g. 500)
        Returns:
            True/False
        Examples:
            mixdevice.setCurrentLimitWithOdin('charger', 500)
        """
        if self._odinCurrentLimit != (module, currentLimit):
            self.psu.set_current_limit(module, currentLimit)
            self._odinCurrentLimit = module, currentLimit
            time.sleep(DEFAULT_DELAY_S)
        return RETURN_PASS

    def measureVoltageWithOdin(self, module, scope='5000mv', sample_rate=None, count=1, average=True, index=None):
        """
        Measure voltage using Odin

        Args:
            module: string, ['charger', 'battery']
            scope: string, optional, voltage range for battery, default '5000mv'
            sample_rate: int, optional, sampling rate SPS.
                         charger: [8, 16, 32, 64, 128, 250, 475, 860]
                         battery: [5, 10, 20, 100, 200, 500, 1000, 2500, 5000, 10000, 25000, 50000, 125000, 250000]
            count: int, optional, number of measurements, default 1
            average: bool, optional, return average if True, else return list, default True
            index: int, optional, calibration cell index, default None
        Args tips:module: string(e.g. charger), scope: string(e.g. 5000mv), sample_rate: SPS(e.g. 8), count: int(e.g. 1), average: bool(e.g. True), index: int(e.g. 50)
        Returns:
            float or list, measured voltage value(s) in mV
        Examples:
            mixdevice.measureVoltageWithOdin('charger')
            mixdevice.measureVoltageWithOdin('battery', '5000mv', 1000, 10, True)
        """
        assert isinstance(count, int) and count >= 1
        assert module in ('charger', 'battery')

        if sample_rate is None:
            sample_rate = 5 if module == 'battery' else 8

        assert sample_rate in AD7175_SAMPLING_RATE or\
               sample_rate in ADS1115_SAMPLING_RATE

        if sample_rate != self._odinSampleRate[module]:
            self.psu.set_sample_rate(module, sample_rate)
            self._odinSampleRate[module] = sample_rate

        if module == 'battery':
            self.setBatteryMeasurePath('ch0', scope)

        retList = []
        for _ in range(count):
            retList.append(self.psu.voltage_measure(module)[0])

        return self.calibrate(sum(retList) / len(retList), index) if average else retList

    def measureCurrentWithOdin(self, module, scope='500ma', sample_rate=None, count=1, average=True, index=None, retryCount=3):
        """
        Measure current using Odin

        Args:
            module: string, ['charger', 'battery']
            scope: string, optional, current range for battery, default '500ma'
                    '1ua'/'100ua'/'1ma'/'5ma'/'50ma'/'500ma'/'650ma'
            sample_rate: int, optional, sampling rate SPS.
                         charger: [8, 16, 32, 64, 128, 250, 475, 860]
                         battery: [5, 10, 20, 100, 200, 500, 1000, 2500, 5000, 10000, 25000, 50000, 125000, 250000]
            count: int, optional, number of measurements, default 1
            average: bool, optional, return average if True, else return list, default True
            index: int, optional, calibration cell index, default None
            retryCount: int, optional, max retry attempts on failure, default 3
        Args tips:module: string(e.g. charger), scope: string(e.g. 500ma), sample_rate: SPS(e.g. 8), count: int(e.g. 1), average: bool(e.g. True), index: int(e.g. 50), retryCount: int(e.g. 3)
        Returns:
            float or list, measured current value(s) in mA
        Examples:
            mixdevice.measureCurrentWithOdin('charger')
            mixdevice.measureCurrentWithOdin('battery', '500ma', 1000, 5, True)
        """
        assert isinstance(count, int) and count >= 1
        assert module in ('charger', 'battery')

        if sample_rate is None:
            sample_rate = 5 if module == 'battery' else 8

        assert sample_rate in AD7175_SAMPLING_RATE or\
               sample_rate in ADS1115_SAMPLING_RATE

        if sample_rate != self._odinSampleRate[module]:
            self.psu.set_sample_rate(module, sample_rate)
            self._odinSampleRate[module] = sample_rate

        if module == 'battery':
            self.setBatteryMeasurePath('ch1', scope)

        try:
            retList = []
            if module == 'battery' or count == 1:
                for _ in range(count):
                    retList.append(self.psu.current_measure(module)[0])
            else:
                retList = self.psu.measure_charger_current_list(count)
        except Exception as e:
            if module == 'battery':
                scopeList = ["1ua", "100ua", "1ma", "5ma", "50ma", "500ma", "650ma"]
                scopeIndex = scopeList.index(scope) + 1
                return self.measureCurrentWithOdin(module, scopeList[scopeIndex], sample_rate, count, average, index)
            elif retryCount > 0:
                retryCount -= 1
                time.sleep(0.025)
                return self.measureCurrentWithOdin(module, scope, sample_rate, count, average, index, retryCount)
            raise e
        if self.autoAujust and module == 'battery':
            self.setBatteryMeasurePath('ch1', '500ma')

        return self.calibrate(sum(retList) / len(retList), index) if average else retList

    def startDatalogger(self, module, channel, sample_rate):
        """
        Start datalogger with DMA

        Args:
            module: string, ['psu', 'dmm']
            channel: string, ['ch0', 'ch1']
            sample_rate: int, SPS, must be in AD7175_SAMPLING_RATE list
        Args tips:module: string(e.g. psu), channel: string(e.g. ch0), sample_rate: SPS(e.g. 1000)
        Returns:
            True/False
        Examples:
            mixdevice.startDatalogger('psu', 'ch0', 1000)
        """
        assert module in ('psu', 'dmm')
        assert channel in ('ch0', 'ch1')
        assert sample_rate in AD7175_SAMPLING_RATE

        if module == 'psu':
            return self.psu.start_datalogger(channel, sample_rate)
        elif module == 'dmm':
            return self.dmm.start_datalogger(channel, sample_rate)
        else:
            return "Error: Undefine %s Module" % module

    def getSamplingData(self, module, channel=None, isCal=True, index=None, psuIndex=None, dmmIndex=None):
        """
        Get sampled data from DMA buffer

        Args:
            module: string, ['psu', 'dmm']
            channel: string, optional, ['ch0', 'ch1', None], default None
            isCal: bool, optional, apply hardware calibration, default True
            index: int, optional, global calibration cell index, default None
            psuIndex: int, optional, PSU calibration cell index, default None
            dmmIndex: int, optional, DMM calibration cell index, default None
        Args tips:module: string(e.g. psu), channel: string(e.g. ch0), isCal: bool(e.g. True), index: int(e.g. 50), psuIndex: int(e.g. 50), dmmIndex: int(e.g. 50)
        Returns:
            list, sampled data list
        Examples:
            mixdevice.getSamplingData('psu', 'ch0')
        """
        assert module in ('psu', 'dmm')
        assert channel in (None, 'ch0', 'ch1')
        assert isinstance(isCal, bool)
        if module == 'psu':
            dataList = self.psu.sample_datalogging(channel, isCal)
            if isinstance(psuIndex, int):
                dataList = self.calibrate(dataList, psuIndex, module)
        elif module == 'dmm':
            dataList = self.dmm.sample_datalogging(isCal)
            if isinstance(dmmIndex, int):
                dataList = self.calibrate(dataList, dmmIndex, module)
        else:
            return "Error: Undefine %s Module" % module

        if isinstance(index, int):
            dataList = self.calibrate(dataList, index)
        return dataList

    def stopDatalogger(self, module):
        """
        Stop datalogger with DMA

        Args:
            module: string, ['psu', 'dmm']
        Args tips:module: string(e.g. psu)
        Returns:
            True/False
        Examples:
            mixdevice.stopDatalogger('psu')
        """
        assert module in ('psu', 'dmm')

        if module == 'psu':
            return self.psu.stop_datalogger()
        elif module == 'dmm':
            return self.dmm.stop_datalogger()
        else:
            return "Error: Undefine %s Module" % module

    def dataloggerWithOdin(self, module, channel, sample_rate, scope=None, sampling_time=1000, average=True, index=None):
        """
        Continuous data logging using Odin PSU (Madagascar DMA V1)

        Args:
            module: string, ['charger', 'battery']
            channel: string, ['current', 'voltage']
            sample_rate: int, SPS.
                         battery: [5, 10, 20, 100, 200, 500, 1000, 2500, 5000, 10000, 25000, 50000, 125000, 250000]
                         charger: [8, 16, 32, 64, 128, 250, 475, 860]
            scope: string, optional, measurement range for battery, default '500ma'/'5000mv'
            sampling_time: int, optional, sampling duration in ms, default 1000
            average: bool, optional, unused, default True
            index: int, optional, calibration cell index, default None
        Args tips:module: string(e.g. battery), channel: string(e.g. current), sample_rate: SPS(e.g. 10000), scope: string(e.g. 500ma), sampling_time: ms(e.g. 100), average: bool(e.g. True), index: int(e.g. 50)
        Returns:
            list, sampled data list
        Examples:
            mixdevice.dataloggerWithOdin('battery', 'current', 10000, scope='500ma', sampling_time=100)
        """
        assert module in ('charger', 'battery')
        assert channel in ('current', 'voltage')
        assert sample_rate in AD7175_SAMPLING_RATE + ADS1115_SAMPLING_RATE

        if module == "charger":
            rateList = [860, 475, 250, 128, 64, 32, 16, 8]
            realSampleRate = [rate for rate in rateList if rate <= sample_rate][0]
            self.psu.set_sample_rate(module, realSampleRate)
            self._odinSampleRate[module] = realSampleRate
            retList = []
            sampling_time /= 1000.0
            start = time.time()
            measure_func = self.psu.current_measure if channel == 'current' else self.psu.voltage_measure
            while time.time() - start <= sampling_time:
                retList.append(measure_func(module)[0])
        else:
            channel = 'ch0' if channel == 'voltage' else channel
            channel = 'ch1' if channel == 'current' else channel
            if scope is None:
                scope = '500ma' if channel == 'current' else '5000mv'
            self.psu.set_sample_rate(module, sample_rate)
            self._odinSampleRate[module] = sample_rate
            self.psu.set_measure_path(module, channel, scope)
            time.sleep(DEFAULT_DELAY_S)

            self.psu.start_datalogger(channel, sample_rate)
            time.sleep(sampling_time / 1000.0)
            retList = self.psu.sample_datalogging(channel, True)
            self.psu.stop_datalogger()

        return retList

    def __dataloggerWithOdin(self, channel, scope, sample_rate, sampling_time):
        """
        Dependon Morocco Data stream & DMA_V2
        """
        assert channel in ('ch0', 'ch1', 'current', 'voltage')
        assert sample_rate in AD7175_SAMPLING_RATE

        module = 'battery'
        channel = 'ch0' if channel == 'current' else channel
        channel = 'ch1' if channel == 'voltage' else channel

        if sample_rate != self._odinSampleRate['module']:
            self.psu.set_sample_rate(module, sample_rate)
            self._odinSampleRate[module] = sample_rate
        self.setBatteryMeasurePath(channel, scope)

        stream = self.psu.open_stream(channel, autostart=True, readraw=False)
        stream.read(-1)
        self.psu.enable_continuous_sampling(channel, sample_rate)

        dataList = []
        start = time.time()
        while time.time() - start <= sampling_time:
            dataList += stream.read(-1, 10)

        self.psu.disable_continuous_sampling()
        stream.close()

        return dataList

    ## ---------------------------------------------
    ## --- DMM Moudle API
    ## ---------------------------------------------

    def setMeausrePathWithDMM(self, channel, scope):
        """
        Set DMM measurement path (channel and range)

        Args:
            channel: string, ['ch0', 'ch1']
            scope: string, ch0: '20ua'/'200ua'/'500ua'/'2ma'/'5ma'/'50ma'/'10mv'/'100mv'/'1000mv'/'7000mv'
                           ch1: '0mv'/'100mv'/'1000mv'/'7000mv'
        Args tips:channel: string(e.g. ch0), scope: string(e.g. 7000mv)
        Returns:
            True/False
        Examples:
            mixdevice.setMeausrePathWithDMM('ch0', '7000mv')
        """
        assert channel in ('ch0', 'ch1')
        if self._dmmMeasurePath != (channel, scope):
            self.dmm.set_measure_path(channel, scope)
            self._dmmMeasurePath = (channel, scope)
            time.sleep(DEFAULT_DELAY_S)
        return RETURN_PASS

    def measureVoltageWithDMM(self, channel, scope='7000mv', netName=None, sample_rate=5, count=1, average=True, index=None):
        """
        Measure voltage using DMM

        Args:
            channel: string, ['ch0', 'ch1']
            scope: string, optional, default '7000mv'
            netName: string, optional, net name to connect before measurement, default None
            sample_rate: int, optional, SPS, must be in AD7175_SAMPLING_RATE, default 5
            count: int, optional, number of measurements, default 1
            average: bool, optional, return average if True, else return list, default True
            index: int, optional, calibration cell index, default None
        Args tips:channel: string(e.g. ch0), scope: string(e.g. 7000mv), netName: string(e.g. DCR_PDM_VOX_CLK_B_TO_VIN_DMM_CH1_P), sample_rate: SPS(e.g. 5), count: int(e.g. 1), average: bool(e.g. True), index: int(e.g. 50)
        Returns:
            float or list, measured voltage value(s) in mV
        Examples:
            mixdevice.measureVoltageWithDMM('ch0', '7000mv')
            mixdevice.measureVoltageWithDMM('ch1', '1000mv', 'NET_SIGNAL_TO_VIN_DMM_CH1_P', 1000, 10, True)
        """
        assert channel in ('ch0', 'ch1')
        assert isinstance(count, int) and count >= 1
        assert sample_rate in AD7175_SAMPLING_RATE

        if sample_rate != self._dmmSampleRate[channel]:
            self.dmm.set_sampling_rate(channel, sample_rate)
            self._dmmSampleRate[channel] = sample_rate
            time.sleep(DEFAULT_DELAY_S)
        self.setMeausrePathWithDMM(channel, scope)

        if "PP_VBAT_CONN" in netName:
            self.relay("BAT_NEG_TO_Y5_VIN_DMM_N", "CONNECT")
        else:
            self.relay('TP_DUT_GND_SNS_TO_Y5_VIN_DMM_N', 'CONNECT')
        self.relay('DMM_CH12_N', 'CONNECT')

        if netName:
            self.relay(netName, 'CONNECT')

        if channel == 'ch0':
            self.relay('DMM_VIN1_SEL_TO_ADG2128', 'CONNECT')
            retList = [self.dmm.measure()[0] for _ in range(count)]
            self.relay('DMM_VIN1_SEL_TO_ADG2128', 'DISCONNECT')
        else:
            self.relay('DMM_VIN2_SEL_TO_ADG2128', 'CONNECT')
            retList = [self.dmm.voltage_measure_mv()[0] for _ in range(count)]
            self.relay('DMM_VIN2_SEL_TO_ADG2128', 'DISCONNECT')

        if netName:
            self.relay(netName, 'DISCONNECT', duration=0)

        self.relay('DMM_CH12_N', 'DISCONNECT', duration=0)
        if "PP_VBAT_CONN" in netName:
            self.relay("BAT_NEG_TO_Y5_VIN_DMM_N", "DISCONNECT", duration=0)
        else:
            self.relay('TP_DUT_GND_SNS_TO_Y5_VIN_DMM_N', 'DISCONNECT', duration=0)

        return self.calibrate(sum(retList) / len(retList), index) if average else retList

    def dataloggerWithDMM(self, channel, scope, sample_rate, sampling_time, average=True, index=None):
        """
        Continuous data logging using DMM (stream-based)

        Args:
            channel: string, ['ch0', 'ch1']
            scope: string, measurement range
            sample_rate: int, SPS, must be in AD7175_SAMPLING_RATE
            sampling_time: float, sampling duration in seconds
            average: bool, optional, unused, default True
            index: int, optional, calibration cell index, default None
        Args tips:channel: string(e.g. ch0), scope: string(e.g. 7000mv), sample_rate: SPS(e.g. 1000), sampling_time: s(e.g. 1.0), average: bool(e.g. True), index: int(e.g. 50)
        Returns:
            list, sampled data list
        Examples:
            mixdevice.dataloggerWithDMM('ch0', '7000mv', 1000, 1.0)
        """
        assert channel in ('ch0', 'ch1')
        assert sample_rate in AD7175_SAMPLING_RATE

        if sample_rate != self._dmmSampleRate[channel]:
            self.dmm.set_sampling_rate(channel, sample_rate)
            self._dmmSampleRate[channel] = sample_rate
            time.sleep(DEFAULT_DELAY_S)
        self.setMeausrePathWithDMM(channel, scope)

        stream = self.dmm.open_stream(channel, autostart=True, readraw=False)
        stream.read(-1)
        self.dmm.enable_continuous_sampling(channel, sample_rate)

        dataList = []
        start = time.time()
        while time.time() - start <= sampling_time:
            dataList += stream.read(-1, 10)

        self.dmm.disable_continuous_sampling()
        stream.close()

        return dataList

    ## ---------------------------------------------
    ## --- Eload Moudle API
    ## ---------------------------------------------

    def enableEload(self, channel, current, step=0, duration=0.025):
        """
        Enable electronic load module with stepped current ramp

        Args:
            channel: string|int, ['0', '1', 0, 1]
            current: int, [0~1000], unit mA
            step: int, optional, current step size for ramp-up in mA, default 0 (full current)
            duration: float, optional, step delay in seconds, default 0.025
        Args tips:channel: string|int(e.g. 0), current: mA(e.g. 50), step: mA(e.g. 10), duration: s(e.g. 0.025)
        Returns:
            True/False
        Examples:
            mixdevice.enableEload(0, 50)
        """
        assert channel in ("0", "1", 0, 1)
        assert 0 <= current <= 3000
        self.eload.enable(channel)
        self.eload.volt_measure_enable(channel)
        time.sleep(duration)
        step = step if step > 0 else current
        stepList = [i * step for i in range(0, int(current / step))][1:] + [current]
        for curr in stepList:
            self.eload.set_eload_current_ma(channel, curr)
            time.sleep(duration)
        return RETURN_PASS


    def disableEload(self, channel):
        """
        Disable electronic load module

        Args:
            channel: string|int, ['0', '1', 0, 1]
        Args tips:channel: string|int(e.g. 0)
        Returns:
            True/False
        Examples:
            mixdevice.disableEload(0)
        """
        assert channel in ("0", "1", 0, 1)
        self.eload.volt_measure_disable(channel)
        self.eload.disable(channel)
        return RETURN_PASS

    def measureWithEload(self, channel, types, index=None, duration=0.025):
        """
        Measure current or voltage from electronic load

        Args:
            channel: string|int, ['0', '1', 0, 1]
            types: string, ['current', 'voltage']
            duration: float, optional, settling delay for voltage measurement in seconds, default 0.025
            index: int, optional, calibration cell index, default None
        Args tips:channel: string|int(e.g. 0), types: string(e.g. current), duration: s(e.g. 0.025), index: int(e.g. 50)
        Returns:
            float, measured current (mA) or voltage (mV)
        Examples:
            mixdevice.measureWithEload(0, "current")
        """
        assert channel in ("0", "1", 0, 1)
        assert types in ("current", "voltage")
        if types == "current":
            retVal = self.eload.get_eload_current_ma(channel)
        else:
            self.eload.volt_measure_enable(channel)
            time.sleep(duration)
            retVal = self.eload.get_eload_volt_mv(channel)
            # self.eload.volt_measure_disable(channel)
        if retVal and retVal[0]:
            # index = CalibrationTable['eload']['500ma']
            # value  = self.calData(index,retVal[0])
            # value = round(value,2)
            # return value
            return self.calibrate(retVal[0], index)
        return RETURN_ERROR

    ## ---------------------------------------------
    ## --- Starlord Moudle API
    ## ---------------------------------------------

    def starlordEnable(self, freq, vpp, audio_type, use_cal=True,index=None):
        """
        Enable audio signal output (CS5361) with sine waveform

        Args:
            freq: int, [5~50000], unit Hz, output signal frequency
            vpp: float, [0~6504], unit mV, output signal VPP
            audio_type: string, audio type identifier (e.g. 'MIC', 'REC')
            use_cal: bool, optional, apply calibration correction, default True
        Args tips:freq: Hz(e.g. 1000), vpp: mV(e.g. 500), audio_type: string(e.g. MIC), use_cal: bool(e.g. True)
        Returns:
            True/False
        Examples:
            mixdevice.starlordEnable(1000, 500, 'MIC')
        """
        # if use_cal:
        #     range_key = '{}_{}mv'.format(audio_type.upper(), str(vpp - vpp % 100))
        #     cal_data = self.base_eeprom.read_calibration_cell(index)
        #     gain = cal_data.get("gain", 1)
        #     offset = cal_data.get("offset", 0)
        #     vpp = vpp * gain + offset
        ret = self.starlord.enable_output(freq,vpp)
        return RETURN_PASS if "done" == ret else RETURN_ERROR

    def starlordDisable(self):
        """
        Disable audio signal output (CS5361)

        Args tips:Not need args
        Returns:
            True/False
        Examples:
            mixdevice.starlordDisable()
        """
        ret = self.starlord.disable_output()
        return RETURN_PASS if "done" == ret else RETURN_ERROR

    def starlordMeasure(self, channel, freq, scope, types=None, index=None):
        """
        Measure audio input signal characteristics using CS5361

        Args:
            channel: string, ['left', 'right'], input signal channel
            freq: string, ['300HZ', '1KHZ', '6KHZ', '10KHZ', '12KHZ', '20KHZ'], test frequency
            scope: string, ['2V', '20mV'], AD7175 measurement range
            types: string, optional, ['vpp', 'freq', 'thd', 'thdn', 'rms', 'noisefloor', None], default None
            index: int, optional, calibration cell index for RMS correction, default None
        Args tips:channel: string(e.g. left), freq: string(e.g. 1KHZ), scope: string(e.g. 2V), types: string(e.g. thdn), index: int(e.g. 50)
        Returns:
            dict or float, if types is None returns dict of all measurements
        Examples:
            mixdevice.starlordMeasure('left', '1KHZ', '2V')
            mixdevice.starlordMeasure('right', '10KHZ', '20mV', types='thdn')
        """
        if freq == "300HZ":
            bandwidth_hz = 2000
            decimation_type = 10
            sampling_rate = 48000
        elif freq == "1KHZ" or freq == "6KHZ":
            bandwidth_hz = 20000
            decimation_type = 1
            sampling_rate = 48000
        elif freq == "10KHZ":
            bandwidth_hz = 30000
            decimation_type = 1
            sampling_rate = 96000
        elif freq == "12KHZ":
            bandwidth_hz = 40000
            decimation_type = 1
            sampling_rate = 96000
        elif freq == "20KHZ":
            bandwidth_hz = 48000
            decimation_type = 1
            sampling_rate = 192000
        else:
            return RETURN_ERROR
        assert channel in ('left', 'right')
        assert scope in ('2V', '20mV')
        assert types in ('vpp', 'freq', 'thd', 'thdn', 'rms', 'noisefloor', None, False)
        try:
            ret = self.starlord.measure(channel, scope, bandwidth_hz, decimation_type, sampling_rate)
            if not isinstance(ret, dict):
                return RETURN_ERROR
            # do not show the frequency of the noise signal with RMS value
            # less than 50uV and THDN value greater than -5dB.
            if ret['rms'][0] < 0.05 or ret['thdn'][0] > -5:
                ret["freq"] = [False, 'Hz']
            elif isinstance(index, int) and index > 0:
                # print("before cal:", ret['rms'][0])
                ret["rms"] = [self.calibrate(ret['rms'][0], index, "base"), 'mV']
                # print("after cal:", ret['rms'][0])
            if not types:
                return {key: ret[key][0] for key in ret.keys()}
            value, unit = ret.get(types, RETURN_ERROR)
            return value
        except Exception as e:
            raise e

    ## ---------------------------------------------
    ## --- Magma Moudle API
    ## ---------------------------------------------

    def enableMagma(self, volt, curr):
        """
        Enable Magma Board output

        Args:
            volt:    int, [0~20470], unit mV.
            curr:    int, [0~6350], output max current, unit mA.
        Args tips:volt: mV(e.g. 7500), curr: mA(e.g. 3000)
        Returns:
            True/False
        Examples:
            mixdevice.enableMagma(7500, 3000)
        """
        self.magma.reset()
        time.sleep(0.15)
        self.magma.set_vrail_output_current_limit(curr)
        time.sleep(0.15)
        self.magma.set_vrail_output_voltage(volt)
        self.magma.mp8859_enable()
        time.sleep(0.15)

        haradware_config = self.magma.read_hardware_config()
        if haradware_config in ("02A", "03A"):
            self.magma.inductor_calibration_read('Lnom')
            time.sleep(0.15)
            self.magma.set_cap_io('Lnom')
            time.sleep(0.15)
        else:
            self.magma.io_set_dir("RLY_CTRL_1_IO", "output")
            time.sleep(0.15)
            self.magma.io_set("RLY_CTRL_1_IO", 1)
            time.sleep(0.15)

            self.magma.io_set_dir("RLY_CTRL_2_IO", "output")
            time.sleep(0.15)
            self.magma.io_set("RLY_CTRL_2_IO", 1)
            time.sleep(0.15)
            self.magma.io_set_dir("RLY_CTRL_3_IO", "output")
            time.sleep(0.15)
            self.magma.io_set("RLY_CTRL_3_IO", 1)
            time.sleep(0.15)
            self.magma.io_set_dir("RLY_CTRL_4_IO", "output")
            time.sleep(0.15)
            self.magma.io_set("RLY_CTRL_4_IO", 1)
            time.sleep(0.15)

        time.sleep(0.15)
        self.magma.io_set("EN_PP5V_FET_DRIVER_IO", 1)
        self.magma.pwm_output(128000, 0.5)
        time.sleep(0.3)
        return True

    def enablePWM(self, vpp, freq=128000, duty=40,index=None):
        assert 0 < vpp <= 12000

        self.signal_source.close()
        # dacSet = (8990.0 - vpp) / 1.5
        # dacSet = self.calibrate(dacSet, CalibrateTable["BASE_INDEX"]["DAC_PWM_CAL_INDEX"], "base")
        
        vpp = self.calibrate(vpp, index,"base")
        
        self.mcp4728_switch.out_put("A", vpp/3.2)
        # self.chargeEnable(7500,900)
        time.sleep(0.1)
        self.signal_source.set_signal_type('square')
        self.signal_source.set_signal_time(0xffffffff)
        self.signal_source.set_swg_paramter(125000000, freq, 0.5, duty / 100.0, 0)
        self.signal_source.open()
        self.signal_source.output_signal()
        return RETURN_PASS


    def enablePWMDAC(self, vpp, index=None):
        assert 0 < vpp <= 12000
        vpp = self.calibrate(vpp, index,"base")
        self.mcp4728_switch.out_put("A", vpp/3.2)
        time.sleep(0.1)
        return RETURN_PASS
    
    def disablePWM(self):
        self.signal_source.close()
        self.mcp4728_switch.out_put("A", 10)
        # self.chargeDisable()
        return RETURN_PASS

    ## ---------------------------------------------
    ## --- Helper API
    ## ---------------------------------------------

    def i2cScan(self, bus, addr, loop_times=1):
        """
        Scan I2C bus for a specific device address

        Args:
            bus: int, I2C bus number
            addr: int, [0x00~0xff], target device address
            loop_times: int, optional, number of detection attempts, default 1
        Args tips:bus: int(e.g. 1), addr: hex(e.g. 0x50), loop_times: int(e.g. 3)
        Returns:
            str, formatted scan result with detection status
        Examples:
            mixdevice.i2cScan(1, 0x50, loop_times=3)
        """
        assert isinstance(bus, int)
        assert isinstance(addr, int)
        assert 0x00 <= addr <= 0xff
        offset = 0
        bus += offset
        targetAddr = "{:02x}".format(addr)
        os.system('chmod 777 /mix/addon/test_function/i2cdetect')
        patt = re.compile('\s*([0-9a-zA-Z]{2})\s+')
        bRet = False
        retVal = ""
        for i in range(int(loop_times)):
            ret = os.popen("/mix/addon/test_function/i2cdetect -y -r %d" % bus)
            retVal = ret.read()
            recv_dev = patt.findall(retVal)
            if targetAddr in recv_dev:
                bRet = True
                break
        return "\n%s <-<< %s" % (retVal, bRet)

    def getGPIOVal(self):
        """
        Read current GPIO input level

        Args tips:Not need args
        Returns:
            int, GPIO level value (0 or 1)
        Examples:
            mixdevice.getGPIOVal()
        """
        # Morocco GPIO usege
        # return self.gpio_state.value
        return self.gpio_state.get_level()

    def getTemperature(self, key="temp"):
        """
        Read temperature or humidity from SHT85 sensor

        Args:
            key: string, optional, ['temp', 'rh'], measurement type, default 'temp'
        Args tips:key: string(e.g. temp)
        Returns:
            float, temperature (°C) or relative humidity (%RH)
        Examples:
            mixdevice.getTemperature()
            mixdevice.getTemperature('rh')
        """
        for i in range(10):
            retTab = self.sht85.single_measurement()
            print(retTab)
            if key == "temp":
                temp = retTab.get(key)
                if temp > 0:
                    return temp
                else:
                    self.sht85.reset()
                    time.sleep(0.1)
        retTab = self.sht85.single_measurement()
        return retTab.get(key)

    def dacEnable(self, dac_id, channel, voltage, index=None):
        """
        Enable DAC output voltage

        Args:
            dac_id: string, ['base', 'sib', 'ovp', '26m'], DAC module identifier
            channel: int|string, base: 'A'/'B'/'C'/'D'; sib/ovp/26m: [0, 1, 2]
            voltage: int, [0~5000], unit mV, output voltage
        Args tips:dac_id: string(e.g. base), channel: string|int(e.g. A), voltage: mV(e.g. 1000)
        Returns:
            True/False
        Examples:
            mixdevice.dacEnable('base', 'A', 1000)
        """
        assert dac_id in ('base', 'sib', 'ovp', '26m', 'wib')
        assert channel in (0, 1, 2) or channel in ('A', 'B', 'C', 'D')
        assert 0 <= voltage <= 5000
        
        voltage = self.calibrate(voltage, index, "base")
        voltage = int(voltage)
        if dac_id == 'base':
            self.mcp4728_base.out_put(channel, voltage)
        elif dac_id == 'sib':
            self.ad5667_sib.output_volt_dc(channel, voltage)
        elif dac_id == 'ovp':
            self.ad5667_base_ovp.output_volt_dc(channel, voltage)
        elif dac_id == '26m':
            self.ad5667_base_26m.output_volt_dc(channel, voltage)
        elif dac_id == 'wib':
            self.mcp4728_wib.out_put(channel, voltage)
        return RETURN_PASS

    def dacDisable(self, dac_id):
        """
        Disable DAC output (reset to safe state)

        Args:
            dac_id: string, ['base', 'sib', 'ovp', '26m'], DAC module identifier
        Args tips:dac_id: string(e.g. base)
        Returns:
            True/False
        Examples:
            mixdevice.dacDisable('base')
        """
        assert dac_id in ('base', 'sib', 'ovp', '26m', 'wib')
        if dac_id == 'base':
            self.mcp4728_base.init()
        elif dac_id == 'sib':
            self.ad5667_sib.select_work_mode(2)
            self.ad5667_sib.set_reference("INTERNAL")
        elif dac_id == 'ovp':
            self.ad5667_base_ovp.select_work_mode(2)
            self.ad5667_base_ovp.set_reference("INTERNAL")
        elif dac_id == '26m':
            self.ad5667_base_26m.select_work_mode(2)
            self.ad5667_base_26m.set_reference("INTERNAL")
        elif dac_id == 'wib':
            self.mcp4728_base.init()
        return RETURN_PASS


    def measureFrequency(self, channel, measure_time, types, precision='LP', sample_rate=125000000,index=None):
        """
        Measure frequency or duty cycle from signal meter

        Args:
            channel: int, [0, 1], signal meter channel
            measure_time: int, [1~2000], unit ms, measurement duration
            types: string, ['freq', 'duty'], measurement type
            precision: string, optional, ['LP', 'HP'], precision mode, default 'LP'
            sample_rate: int, optional, [1~125000000], unit SPS, default 125000000
        Args tips:channel: int(e.g. 0), measure_time: ms(e.g. 1000), types: string(e.g. freq), precision: string(e.g. LP), sample_rate: SPS(e.g. 125000000)
        Returns:
            float, measured frequency (Hz) or duty cycle (%)
        Examples:
            mixdevice.measureFrequency(0, 1000, 'freq', 'LP')
        """
        types = str(types).lower()
        precision = str(precision).upper()

        assert channel in [0, 1]
        assert types in ['freq', 'duty']
        assert precision in ['LP', 'HP']

        if channel == 0:
            signal_meter = self.signal_meter0
        else:
            signal_meter = self.signal_meter1

        for i in range(3):
            try:
                signal_meter.open()
                signal_meter.start_measure(measure_time, sample_rate)
                # "HP" measure high precision measure
                if types == 'freq':
                    freq = signal_meter.measure_frequency(precision)
                    if index:
                        return self.calibrate(freq, index, 'base')
                    return freq
                if types == 'duty':
                    duty = signal_meter.duty()
                    if index:
                        return self.calibrate(duty, index, 'base')
                    return duty
            except Exception as e:
                print(e)
                time.sleep(0.5)
            finally:
                signal_meter.close()
        return False

    def enablePDMSignal(self, frequency, dbfs, samplerate, edge='negetive'):
        """
        Enable PDM signal output

        Args:
            frequency: int, output signal frequency in Hz, e.g. 10000
            dbfs: int, signal amplitude in dBFS, e.g. 10
            samplerate: int, sampling rate in Hz, e.g. 10000
            edge: string, optional, ['negetive', 'positive'], GPIO edge polarity, default 'negetive'
        Args tips:frequency: Hz(e.g. 10000), dbfs: dBFS(e.g. 10), samplerate: Hz(e.g. 10000), edge: string(e.g. negetive)
        Returns:
            True/False
        Examples:
            mixdevice.enablePDMSignal(10000, 10, 10000)
        """
        # self.pdm_gpio.set_level(1)
        """vpp = 10 ^ (dbfs/20)"""
        assert edge in ('negetive', 'positive')

        ## morocco change io expander api
        # self.pdm_ip.gpio.set_pin_dir(8, 0)
        self.pdm_ip.gpio.set_pin_dir(8, "output")
        if edge == 'negetive':
            self.pdm_ip.gpio.set_pin(8, 0)
            # self.pdm_ip.gpio.set_pin_val(8, 0)
        else:
            self.pdm_ip.gpio.set_pin(8, 1)
            # self.pdm_ip.gpio.set_pin_val(8, 1)
        vpp = pow(10, (float(dbfs) / 20.0))
        # SG PDM IP core signal need multiply 2
        vpp = vpp * 2

        self.pdm_ip.signal_source.close()
        self.pdm_ip.signal_source.open()
        self.pdm_ip.signal_source.set_signal_type('sine')
        """always output"""
        self.pdm_ip.signal_source.set_signal_time(0xffffff)
        self.pdm_ip.signal_source.set_swg_paramter(float(samplerate), int(frequency), vpp, 0.5, 0)
        self.pdm_ip.signal_source.output_signal()
        return RETURN_PASS

    def disablePDMSignal(self):
        """
        Disable PDM signal output

        Args tips:Not need args
        Returns:
            True/False
        Examples:
            mixdevice.disablePDMSignal()
        """
        # self.pdm_gpio.set_level(0)
        self.pdm_ip.signal_source.close()
        return RETURN_PASS

    def trboardSetRefVolt(self, channel, volt):
        """
        Set trigger board DAC (AD56X7R) reference voltage

        Args:
            channel: string, ['dac_a', 'dac_b'], DAC channel
            volt: int, [0~5000], unit mV, output voltage
        Args tips:channel: string(e.g. dac_a), volt: mV(e.g. 100)
        Returns:
            True/False
        Examples:
            mixdevice.trboardSetRefVolt('dac_a', 100)
        """

        assert channel in ('dac_a', 'dac_b')
        return self.trboard.set_ref_volt(channel, volt)

    def trboardStartMeasure(self, channel, start_signal, stop_signal):
        """
        Start trigger board pulse width measurement

        Args:
            channel: int, [0, 1, 2, 3, 4], width meter channel
            start_signal: int, [1~15], start trigger signal enum
            stop_signal: int, [1~15], stop trigger signal enum
        Args tips:channel: int(e.g. 1), start_signal: int(e.g. 1), stop_signal: int(e.g. 2)
        Returns:
            True/False
        Examples:
            mixdevice.trboardStartMeasure(1, 1, 2)
        """
        assert channel in (0, 1, 2, 3)
        width_meter = [self.width_meter0, self.width_meter1, self.width_meter2, self.width_meter3][channel]

        width_meter.config(start_signal, stop_signal)
        width_meter.start_measure()
        return RETURN_PASS

    def trboardStopMeasure(self, channel, duration=0.2):
        """
        Stop trigger board measurement and get pulse width results

        Args:
            channel: int, [0, 1, 2, 3, 4], width meter channel
            duration: float, optional, delay to ensure capture completion in seconds, default 0.2
        Args tips:channel: int(e.g. 0), duration: s(e.g. 0.2)
        Returns:
            list, measured pulse widths in seconds
        Examples:
            mixdevice.trboardStopMeasure(0)
        """
        assert channel in (0, 1, 2, 3)
        width_meter = [self.width_meter0, self.width_meter1, self.width_meter2, self.width_meter3][channel]

        time.sleep(duration)
        ret = width_meter.get_width()
        width_meter.stop_measure()
        widthList = [value.width for value in ret]
        ## only save last one width result
        # return widthList[-1] if widthList else RETURN_ERROR
        return widthList

    def enableLargeSource(self, voltage, currentLimit):
        """
        Enable large source output

        Args:
            voltage: int, [0~5500], unit mV.
            currentLimit: int, [0~2000], unit mA.
        Args tips:voltage: mV(e.g. 3300), currentLimit: mA(e.g. 500)
        Returns:
            True/False
        Examples:
            mixdevice.enableLargeSource(3300, 500)
        """
        assert 0 <= voltage <= 5500
        assert 0 <= currentLimit <= 2000

        voltageIndex = CalibrateTable.get('LARGE_SRC_VOLTAGE_INDEX', None)
        currentIndex = CalibrateTable.get('LARGE_SRC_CURRENT_INDEX', None)
        ## calibrate
        voltage = self.calibrate(voltage, voltageIndex)
        voltage = (voltage * 1.0/3.0)
        currentLimit = self.calibrate(currentLimit, currentIndex)

        self.mcp4728_wib.out_put('C', voltage)
        self.mcp4728_wib.out_put('A', currentLimit)
        return RETURN_PASS

    def disableLargeSource(self):
        """
        Disable large source output

        Args tips:Not need args
        Returns:
            True/False
        Examples:
            mixdevice.disableLargeSource()
        """
        self.mcp4728_wib.out_put('A', 0)
        self.mcp4728_wib.out_put('C', 0)
        return RETURN_PASS

    def enableCVSOutput(self, channel, voltageLimit, currentLimit, ref_resistor=10000):
        """
        Enable constant voltage and current source (CVS) output

        Args:
            channel: string, ['ch0', 'ch1'], CVS channel
            voltageLimit: int, [-2500~2500], unit mV, voltage limit
            currentLimit: float, unit uA, current limit.
                          ref_resistor=100: [500, 10000]
                          ref_resistor=1000: [200, 2500]
                          ref_resistor=10000: [2.5, 250]
                          ref_resistor=1000000: [0.25, 2.5]
            ref_resistor: int, optional, [100, 1000, 10000, 1000000], reference resistor in ohms, default 10000
        Args tips:channel: string(e.g. ch0), voltageLimit: mV(e.g. 200), currentLimit: uA(e.g. 100), ref_resistor: ohm(e.g. 10000)
        Returns:
            True/False
        Examples:
            mixdevice.enableCVSOutput('ch0', 200, 100, 10000)
        """

        assert channel in ('ch0', 'ch1')
        assert -2500 <= voltageLimit <= 2500
        assert ref_resistor in (100, 1000, 10000, 1000000)

        if ref_resistor == 100:
            assert 500 <= currentLimit <= 10000, 'ref_resistor=100, currentLimit in [500, 10000]'
        elif ref_resistor == 1000:
            assert 200 <= currentLimit <= 2500, 'ref_resistor=1000, currentLimit in [200, 2500]'
        elif ref_resistor == 10000:
            assert 2.5 <= currentLimit <= 250, 'ref_resistor=10000, currentLimit in [2.5, 250]'
        elif ref_resistor == 1000000:
            assert 0.25 <= currentLimit <= 2.5, 'ref_resistor=1000000, currentLimit in [0.25, 2.5]'

        rangeTab = {
           100:     'CCSCVS_{}_OUTPUT_RANGE_SEL_100OHM_RANGE_0P5MA_TO_10MA',
           1000:    'CCSCVS_{}_OUTPUT_RANGE_SEL_1KOHM_RANGE_0P2MA_TO_2P5MA',
           10000:   'CCSCVS_{}_OUTPUT_RANGE_SEL_10KOHM_RANGE_2P5UA_TO_250UA',
           1000000: 'CCSCVS_{}_OUTPUT_RANGE_SEL_1MOHM_RANGE_0P25UA_TO_2P5UA',
        }
        self.relay(rangeTab[ref_resistor].format(channel[-1:]), 'CONNECT')

        currentIndex = CalibrateTable.get('CVS_{}_{}_CURRENT_INDEX'.format(channel.upper(), ref_resistor), None)
        currentLimit = self.calibrate(currentLimit, currentIndex)
        currentLimit = 2500 - currentLimit / 1000.0 * ref_resistor

        voltageIndex = CalibrateTable.get('CVS_{}_{}_VOLTAGE_INDEX'.format(channel.upper(), ref_resistor), None)
        voltageLimit = self.calibrate(voltageLimit, voltageIndex)
        voltageLimit = 2500 - voltageLimit

        ## A for current, B for voltage with dmm ch0
        ## C for current, D for voltage with dmm ch1
        currentLimit
        if channel == 'ch0':
            self.mcp4728_sib.out_put('A', currentLimit)
            self.mcp4728_sib.out_put('B', voltageLimit)
        else:
            self.mcp4728_sib.out_put('C', currentLimit)
            self.mcp4728_sib.out_put('D', voltageLimit)
        return RETURN_PASS

    def disableCVSOutput(self):
        """
        Disable CVS output and disconnect range relays

        Args tips:Not need args
        Returns:
            True/False
        Examples:
            mixdevice.disableCVSOutput()
        """
        self.mcp4728_sib.out_put('A', 2500)
        self.mcp4728_sib.out_put('B', 2500)
        self.mcp4728_sib.out_put('C', 2500)
        self.mcp4728_sib.out_put('D', 2500)
        self.relay('CCSCVS_0_OUTPUT_RANGE_SEL_100OHM_RANGE_0P5MA_TO_10MA', 'DISCONNECT')
        self.relay('CCSCVS_1_OUTPUT_RANGE_SEL_100OHM_RANGE_0P5MA_TO_10MA', 'DISCONNECT')
        return RETURN_PASS

    def switchAllTP2GND(self):
        """
        Switch all test points to GND via ADG relay matrix

        Args tips:Not need args
        Returns:
            True/False
        Examples:
            mixdevice.switchAllTP2GND()
        """
        self.adg_relay.set_pin_to_gnd()
        return RETURN_PASS

    def openShort(self, ccsnetName, dmmPnetName=None,dmmNnetName='TP_DUT_GND_SNS_TO_Y5_VIN_DMM_N', volt=200, curr=100, ref_resistor=10000, index=None,duration=0.2,targetValue=None):
        """
        Perform open/short test on switch matrix cross-point

        Args:
            ccsnetName: string, net name for CCS voltage measurement connection
            dmmnetName: string, net name for DMM voltage measurement connection
            ref_resistor: int, optional, [100, 1000, 10000, 1000000], reference resistor in ohms, default 10000
            index: int, optional, calibration cell index, default None
        Args tips:s_num: int(e.g. 1), x_num: int(e.g. 3), netName: string(e.g. NET_OPENSHORT_CH1), ref_resistor: ohm(e.g. 10000), index: int(e.g. 50)
        Returns:
            float, calculated resistance in ohms
        Examples:
            mixdevice.openshort('ccsnetName','dmmnetName', 200, 100, 10000)
        """
        assert 0 <= volt <= 1000
        assert 0 <= curr <= 1000

        self.relay(ccsnetName)
        if dmmPnetName:
            self.relay(dmmPnetName)

        self.relay(dmmNnetName)

        self.enableCVSOutput("ch0", volt, curr, ref_resistor)

        self.relay('DMM_CH12_N', 'CONNECT')
        time.sleep(0.1)
        self.relay('DMM_VIN2_SEL_TO_CCSCVS_1_CURR_MEAS', 'CONNECT')

        self.dmm.set_sampling_rate("ch1", 1000)
        self._dmmSampleRate["ch1"] = 1000
        self.setMeausrePathWithDMM("ch1", "7000mv")
        time.sleep(duration)

        retList = [self.dmm.voltage_measure_mv()[0] for _ in range(5)]
        retVal = sum(retList) / 5.0
        retVal = retVal / 2.0 / ref_resistor * 1000 ## uA unit

        print("current:",retVal)
        self.relay('DMM_VIN2_SEL_TO_ADG2128', 'CONNECT')
        time.sleep(0.05)
        
        retList_volt = [self.dmm.voltage_measure_mv()[0] for _ in range(5)]
        retVal_volt = sum(retList_volt) / 5.0   ## mv unit

        print("voltage:",retVal_volt)
        res = (retVal_volt / retVal) * 1000.0   ## ohm unit
        res = abs(res)
        print("res:",res)
        self.disableCVSOutput()
        self.relay('CCSCVS_PULL_DOWN', 'CONNECT', duration=0)
        time.sleep(0.05)
        self.relay('DMM_VIN2_SEL_TO_CCSCVS_1_CURR_MEAS', 'DISCONNECT', duration=0)
        self.relay('DMM_VIN2_SEL_TO_ADG2128', 'DISCONNECT', duration=0)
      
        self.relay('CCSCVS_PULL_DOWN', 'DISCONNECT', duration=0)
        self.relay(dmmNnetName, 'DISCONNECT', duration=0)
        self.relay(ccsnetName, "DISCONNECT", duration=0)
        if dmmPnetName:
            self.relay(dmmPnetName, "DISCONNECT", duration=0)

        if targetValue and index:
            offset = targetValue -  res
            if abs(offset) < targetValue*0.05:
                self.base_eeprom.write_calibration_cell(index,1.0,offset,1000)
        return self.calibrate(res, index, 'base')

    def openShortV2(self, ccsnetName, dmmPnetName=None,volt=200, curr=100, ref_resistor=10000, index=None,duration=0.2,dmmNnetName='TP_DUT_GND_SNS_TO_Y5_VIN_DMM_N',GNDNnetName=None,targetValue=None):
        """
        Perform open/short test on switch matrix cross-point

        Args:
            ccsnetName: string, net name for CCS voltage measurement connection
            dmmnetName: string, net name for DMM voltage measurement connection
            ref_resistor: int, optional, [100, 1000, 10000, 1000000], reference resistor in ohms, default 10000
            index: int, optional, calibration cell index, default None
        Args tips:s_num: int(e.g. 1), x_num: int(e.g. 3), netName: string(e.g. NET_OPENSHORT_CH1), ref_resistor: ohm(e.g. 10000), index: int(e.g. 50)
        Returns:
            float, calculated resistance in ohms
        Examples:
            mixdevice.openshort('ccsnetName','dmmnetName', 200, 100, 10000)
        """
        assert 0 <= volt <= 2400
        assert 0 <= curr <= 1000

        self.relay(ccsnetName)
        if dmmPnetName:
            self.relay(dmmPnetName)

        self.relay(dmmNnetName)

        if curr <= 5:
            cal_index = CalibrateTable["CVS_CH0_5_CURRENT_INDEX"]
            curr =  self.calibrate(curr, cal_index, 'sib')

        print("CCSCVS:",volt,curr)
        self.enableCVSOutput("ch0", volt, curr, ref_resistor)

        self.relay('DMM_CH12_N', 'CONNECT')
        time.sleep(0.1)
        self.relay('DMM_VIN2_SEL_TO_CCSCVS_1_CURR_MEAS', 'CONNECT')
        time.sleep(duration)
        self.dmm.set_sampling_rate("ch1", 1000)
        self._dmmSampleRate["ch1"] = 1000
        self.setMeausrePathWithDMM("ch1", "7000mv")

        retList = [self.dmm.voltage_measure_mv()[0] for _ in range(5)]
        retVal = sum(retList) / 5.0
        retVal = retVal / 2.0 / ref_resistor * 1000 ## uA unit

        if abs(retVal) < 0.01:
            retVal = 0.01
        print("current:",retVal)
        self.relay('DMM_VIN2_SEL_TO_ADG2128', 'CONNECT')
        time.sleep(0.05)
        
        retList_volt = [self.dmm.voltage_measure_mv()[0] for _ in range(5)]
        retVal_volt = sum(retList_volt) / 5.0   ## mv unit

        print("voltage:",retVal_volt)
        res = (retVal_volt / retVal) * 1000.0   ## ohm unit
        res = abs(res)
        print("res:",res)
        if res > 9999999999:
            res = 9999999999
        self.disableCVSOutput()

        self.relay('CCSCVS_PULL_DOWN', 'CONNECT', duration=0)

        if GNDNnetName:
            self.relay(GNDNnetName, 'CONNECT', duration=0.2)
            self.relay(GNDNnetName, 'DISCONNECT', duration=0)
        self.relay('DMM_VIN2_SEL_TO_CCSCVS_1_CURR_MEAS', 'DISCONNECT', duration=0)
        self.relay('DMM_VIN2_SEL_TO_ADG2128', 'DISCONNECT', duration=0)
      
        self.relay('CCSCVS_PULL_DOWN', 'DISCONNECT', duration=0)
        self.relay(dmmNnetName, 'DISCONNECT', duration=0)
        self.relay(ccsnetName, "DISCONNECT", duration=0)
        if dmmPnetName:
            self.relay(dmmPnetName, "DISCONNECT", duration=0)
        
        if targetValue and index:
            offset = targetValue -  res
            if abs(offset) < targetValue*0.05:
                self.base_eeprom.write_calibration_cell(index,1.0,offset,1000)
        # return res
        return self.calibrate(res, index, 'base')


    def openShortCal(self, ccsnetName, dmmPnetName=None,volt=200, curr=100, ref_resistor=10000, index=None,duration=0.2,dmmNnetName='TP_DUT_GND_SNS_TO_Y5_VIN_DMM_N',GNDNnetName=None,targetValue=None):
        """
        Perform open/short test on switch matrix cross-point

        Args:
            ccsnetName: string, net name for CCS voltage measurement connection
            dmmnetName: string, net name for DMM voltage measurement connection
            ref_resistor: int, optional, [100, 1000, 10000, 1000000], reference resistor in ohms, default 10000
            index: int, optional, calibration cell index, default None
        Args tips:s_num: int(e.g. 1), x_num: int(e.g. 3), netName: string(e.g. NET_OPENSHORT_CH1), ref_resistor: ohm(e.g. 10000), index: int(e.g. 50)
        Returns:
            float, calculated resistance in ohms
        Examples:
            mixdevice.openshort('ccsnetName','dmmnetName', 200, 100, 10000)
        """
        assert 0 <= volt <= 2400
        assert 0 <= curr <= 1000

        self.relay(ccsnetName)
        if dmmPnetName:
            self.relay(dmmPnetName)

        self.relay(dmmNnetName)
        
        if index and curr <= 5:
            cal_index = CalibrateTable["CVS_CH0_5_CURRENT_INDEX"]
            curr =  self.calibrate(curr, cal_index, 'sib')
        self.enableCVSOutput("ch0", volt, curr, ref_resistor)

        self.relay('DMM_CH12_N', 'CONNECT')
        time.sleep(0.1)
        self.relay('DMM_VIN2_SEL_TO_CCSCVS_1_CURR_MEAS', 'CONNECT')
        time.sleep(duration)
        self.dmm.set_sampling_rate("ch1", 1000)
        self._dmmSampleRate["ch1"] = 1000
        self.setMeausrePathWithDMM("ch1", "7000mv")

        retList = [self.dmm.voltage_measure_mv()[0] for _ in range(5)]
        retVal = sum(retList) / 5.0
        retVal = retVal / 2.0 / ref_resistor * 1000 ## uA unit

        print(retVal)

        return retVal
        # return self.calibrate(res, index, 'base')

    
    def checkLeakage(self, ccsnetName, dmmnetName=None, volt=200, curr=100, ref_resistor=10000, index=None,duration=0.2,targetValue=None):
        """
        Perform checkLeakage test on switch matrix cross-point
        Args:
            ccsnetName: string, net name for CCS voltage measurement connection
            dmmnetName: string, net name for DMM voltage measurement connection
            ref_resistor: int, optional, [100, 1000, 10000, 1000000], reference resistor in ohms, default 10000
            index: int, optional, calibration cell index, default None
        Args tips:s_num: int(e.g. 1), x_num: int(e.g. 3), netName: string(e.g. NET_OPENSHORT_CH1), ref_resistor: ohm(e.g. 10000), index: int(e.g. 50)
        Returns:
            float, calculated resistance in ohms
        Examples:
            mixdevice.checkLeakage('ccsnetName','dmmnetName', 200, 100, 10000)
        """
        assert 0 <= volt <= 1000
        assert 0 <= curr <= 1000

        self.relay(ccsnetName)
        if dmmnetName:
            self.relay(dmmnetName)
        self.enableCVSOutput("ch0", volt, curr, ref_resistor)
        
        self.relay('TP_DUT_GND_SNS_TO_Y5_VIN_DMM_N', 'CONNECT')
        self.relay('DMM_CH12_N', 'CONNECT')
        time.sleep(0.05)
        self.relay('DMM_VIN2_SEL_TO_CCSCVS_1_CURR_MEAS', 'CONNECT')

        self.dmm.set_sampling_rate("ch1", 1000)
        self._dmmSampleRate["ch1"] = 1000
        self.setMeausrePathWithDMM("ch1", "7000mv")
        time.sleep(duration)

        retList = [self.dmm.voltage_measure_mv()[0] for _ in range(5)]
        retVal = sum(retList) / 5.0
        retVal = retVal / 2.0 / ref_resistor * 1000 ## uA unit
        
        # self.relay('DMM_VIN2_SEL_TO_ADG2128', 'CONNECT')
        # time.sleep(0.05)
        
        # retList_volt = [self.dmm.voltage_measure_mv()[0] for _ in range(5)]
        # retVal_volt = sum(retList_volt) / 5.0   ## mv unit

        # res = (retVal_volt / retVal) * 1000.0   ## ohm unit
        # res = abs(res)
        self.disableCVSOutput()
        self.relay('CCSCVS_PULL_DOWN', 'CONNECT', duration=0)
        time.sleep(0.05)
        self.relay('DMM_VIN2_SEL_TO_CCSCVS_1_CURR_MEAS', 'DISCONNECT', duration=0)
        # self.relay('DMM_VIN2_SEL_TO_ADG2128', 'DISCONNECT', duration=0)
      
        self.relay('CCSCVS_PULL_DOWN', 'DISCONNECT', duration=0)
        self.relay('TP_DUT_GND_SNS_TO_Y5_VIN_DMM_N', 'DISCONNECT', duration=0)
        self.relay(ccsnetName, "DISCONNECT", duration=0)
        if dmmnetName:
            self.relay(dmmnetName, "DISCONNECT", duration=0)

        if targetValue and index:
            offset = targetValue -  retVal
            if abs(offset) < targetValue*0.05:
                self.base_eeprom.write_calibration_cell(index,1.0,offset,1000)
        return self.calibrate(retVal, index, 'base')
        
    def checkDiode(self,ccsnetName,dmmnetName,ref_resistor=10000, index=None):
        """
        Perform open/short test on switch matrix cross-point

        Args:
            s_num: int, switch number (1-based)
            x_num: int, X matrix number
            netName: string, net name for DMM voltage measurement connection
            ref_resistor: int, optional, [100, 1000, 10000, 1000000], reference resistor in ohms, default 10000
            index: int, optional, calibration cell index, default None
        Args tips:s_num: int(e.g. 1), x_num: int(e.g. 3), netName: string(e.g. NET_OPENSHORT_CH1), ref_resistor: ohm(e.g. 10000), index: int(e.g. 50)
        Returns:
            float, calculated resistance in ohms
        Examples:
            mixdevice.openshort(1, 3, 'NET_OPENSHORT_CH1')
        """
        # dmm_relay = netName + "_TO_VIN_DMM_CH1_P"
        # self.adg_relay.set_io_switch([[(s_num - 1) * 12 + x_num, 7, 0]])
        # self.cat_relay.set_io_switch([[97, 1]])
        # self.adg_relay.set_io_switch([[(s_num - 1) * 12 + x_num, 0, 1]])
        self.relay(ccsnetName)
        self.relay(dmmnetName, "CONNECT")
        self.enableCVSOutput("ch0", 200, 100, 10000)

        self.relay('TP_DUT_GND_SNS_TO_Y5_VIN_DMM_N', 'CONNECT')
        self.relay('DMM_CH12_N', 'CONNECT')
        time.sleep(0.1)

        # ch0
       
        self.dmm.set_sampling_rate("ch1", 1000)
        self._dmmSampleRate["ch1"] = 1000
        self.setMeausrePathWithDMM("ch1", "7000mv")
        time.sleep(0.05)

        
        # retList = [self.dmm.voltage_measure_mv()[0] for _ in range(5)]
        # retVal = sum(retList) / 5.0
        # retVal = retVal / 2.0 / ref_resistor * 1000 ## uA unit

        # print("1,current:",retVal)
        # # ch1
        self.relay('DMM_VIN2_SEL_TO_ADG2128', 'CONNECT')
        time.sleep(0.5)
        
        retList_volt = [self.dmm.voltage_measure_mv()[0] for _ in range(5)]

        print("1,voltage list:", retList_volt)
        retVal_volt = sum(retList_volt) / 5.0   ## mv unit

        print("2,voltage:",retVal_volt)

        # res = (retVal_volt / retVal) * 1000.0   ## ohm unit
        # print("1,res:",res)
        self.disableCVSOutput()
        self.relay('CCSCVS_PULL_DOWN', 'CONNECT', duration=0)
        time.sleep(0.05)
        self.relay('DMM_VIN2_SEL_TO_CCSCVS_1_CURR_MEAS', 'DISCONNECT', duration=0)
        self.relay('DMM_VIN2_SEL_TO_ADG2128', 'DISCONNECT', duration=0)
      
        self.relay('CCSCVS_PULL_DOWN', 'DISCONNECT', duration=0)
        self.relay(ccsnetName, "DISCONNECT")
        self.relay(dmmnetName, "DISCONNECT")
        return self.calibrate(retVal_volt, index, 'base')

    ## ---------------------------------------------
    ## --- cap detect
    ## ---------------------------------------------
    
    def cap_measure(self, netNameP=None,netNameN=None ,duration=0.25, capOffset=0, index=None):
        """
        Measure capacitance using the capdetect module.
        This function is used to detect the presence of capacitors or measure
        the capacitive load on a test point.

        :param netName: str/None - Optional relay network name to connect before measurement
        :param duration: float - Relay connection stabilization time in seconds (default 0.25)
        :param capOffset: int - Capacitance measurement offset value (default 0)
        :return: float - Measured capacitance value in the appropriate unit
        :example:
            >>> cap = mixdevice.cap_measure("DUT_OD_TANK_TO_DMMCH0")
        """
        if netNameP:
            self.relay(netNameP, 'CONNECT')
        if netNameN:
            self.relay(netNameN, 'CONNECT')
        self.mcp4728_base.out_put('A', 1000)
        self.mcp4728_base.out_put('B', 1000)
        time.sleep(duration)
        retVal = self.capdetect.cap_measure(capOffset)
        # print("CAP2:",retVal)
        retVal = retVal / 1.94
        self.mcp4728_base.init()
        if netNameP:
            self.relay(netNameP, 'DISCONNECT')
        if netNameN:
            self.relay(netNameN, 'DISCONNECT')
        time.sleep(duration)

        cap = self.calibrate(retVal, index, 'base')
        if cap < 0:
            return retVal
        return cap

    
    def cap_measure_cal(self, netNameP=None,netNameN=None,duration=0.25, capOffset=0,index=None,targetValue=None):
        """
        Measure capacitance using the capdetect module.
        This function is used to detect the presence of capacitors or measure
        the capacitive load on a test point.

        :param netName: str/None - Optional relay network name to connect before measurement
        :param duration: float - Relay connection stabilization time in seconds (default 0.25)
        :param capOffset: int - Capacitance measurement offset value (default 0)
        :return: float - Measured capacitance value in the appropriate unit
        :example:
            >>> cap = mixdevice.cap_measure("DUT_OD_TANK_TO_DMMCH0")
        """
        if netNameP:
            self.relay(netNameP, 'CONNECT')
        if netNameN:
            self.relay(netNameN, 'CONNECT')
        self.mcp4728_base.out_put('A', 1000)
        self.mcp4728_base.out_put('B', 1000)
        time.sleep(duration)
        retVal = self.capdetect.cap_measure(capOffset)
        retVal = retVal / 1.94
        offset = targetValue - retVal
        self.base_eeprom.write_calibration_cell(index, 1.0, offset, 1000)
        print(self.base_eeprom.read_calibration_cell(index))

        self.mcp4728_base.init()
        if netNameP:
            self.relay(netNameP, 'DISCONNECT')
        if netNameN:
            self.relay(netNameN, 'DISCONNECT')
        time.sleep(duration)
        return self.calibrate(retVal, index, 'base')
        # return retVal

    def clearCalCell(self,start=None,stop=None,name="base"):
        if not start or not stop:
            return "start or stop param Error"
        eeprom = self.eepromDict.get(name, None)
        for index in range(start,stop+1):
            eeprom.erase_calibration_cell(index)

