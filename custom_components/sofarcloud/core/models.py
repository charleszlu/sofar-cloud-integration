from __future__ import annotations

from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import (
    AccountType,
    AlarmLevel,
    AlarmStatus,
    ChargeSource,
    DeviceStatisticsTimeType,
    DeviceType,
    EnergyStorageWorkMode,
    GridType,
    OnOffState,
    PassiveModeType,
    PowerMode,
    RuleEnableState,
    StationHistoryTimeType,
    StationState,
    StationType,
    SvgMode,
)
from .alarm import AlarmMetadata, get_alarm_metadata


class SofarBaseModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class CommonResponse(SofarBaseModel):
    traceId: Optional[str] = None
    code: Union[str, int]
    message: Optional[str] = None
    data: Any = None


class Pageable(SofarBaseModel):
    page: Optional[Union[int, str]] = None
    pageSize: Optional[Union[int, str]] = None


class TokenRequest(SofarBaseModel):
    appId: Union[str, int]
    appSecret: str
    accountName: str
    accountType: Union[AccountType, int]
    password: str


class TokenData(SofarBaseModel):
    token: str
    refreshToken: str


class InterfaceData(SofarBaseModel):
    interface: List[str] = Field(default_factory=list)


class DeviceListRequest(SofarBaseModel):
    deviceSn: Optional[str] = None
    deviceType: Optional[Union[DeviceType, int]] = None
    pageable: Optional[Pageable] = None


class FieldValue(SofarBaseModel):
    key: Optional[str] = None
    name: Optional[str] = None
    value: Optional[str] = None
    unit: Optional[str] = None


class DeviceRow(SofarBaseModel):
    deviceId: Optional[Union[int, str]] = None
    deviceSn: Optional[str] = None
    deviceName: Optional[str] = None
    deviceModel: Optional[str] = None
    deviceModelName: Optional[str] = None
    deviceType: Optional[Union[DeviceType, int]] = None
    deviceState: Optional[Union[AlarmStatus, int]] = None
    stationId: Optional[Union[int, str]] = None


class DevicePageData(SofarBaseModel):
    total: Union[int, str] = 0
    rows: List[DeviceRow] = Field(default_factory=list)


class DeviceSnRequest(SofarBaseModel):
    deviceSn: str


class DeviceRealTimeData(SofarBaseModel):
    updateTime: Optional[Union[int, str]] = None
    deviceType: Optional[Union[DeviceType, int]] = None
    fieldList: List[FieldValue] = Field(default_factory=list)


class DeviceStatisticsRequest(SofarBaseModel):
    deviceSn: str
    timeType: Union[DeviceStatisticsTimeType, int]
    startTime: str
    endTime: str
    params: List[str]


class DeviceAlarmRequest(SofarBaseModel):
    deviceSn: str
    startTimestamp: int
    endTimestamp: int
    pageable: Pageable


class AlarmRow(SofarBaseModel):
    triggerTime: Optional[Union[int, str]] = None
    resolveTime: Optional[Union[int, str]] = None
    status: Optional[Union[AlarmStatus, int]] = None
    alarmCode: Optional[str] = None
    alarmFaultNum: Optional[str] = None
    alarmLevel: Optional[Union[AlarmLevel, int]] = None

    @property
    def alarm_metadata(self) -> AlarmMetadata:
        return get_alarm_metadata(self.alarmCode or "", self.alarmFaultNum)

    @property
    def alarm_code_label(self) -> str:
        return self.alarm_metadata.name if self.alarmCode else ""

    @property
    def alarm_solution(self) -> Optional[str]:
        return self.alarm_metadata.solution


class DeviceAlarmPageData(SofarBaseModel):
    total: Union[int, str] = 0
    rows: List[AlarmRow] = Field(default_factory=list)


class DeviceTreeRequest(SofarBaseModel):
    deviceSn: Optional[str] = None
    deviceId: Optional[int] = None

    @model_validator(mode="after")
    def validate_identifier(self) -> "DeviceTreeRequest":
        if self.deviceSn is None and self.deviceId is None:
            raise ValueError("Either deviceSn or deviceId must be provided")
        return self


class StationListRequest(SofarBaseModel):
    name: Optional[str] = None
    pageable: Optional[Pageable] = None


class StationRow(SofarBaseModel):
    id: Optional[Union[int, str]] = None
    stationName: Optional[str] = None
    stationState: Optional[Union[StationState, int]] = None
    stationType: Optional[Union[StationType, int]] = None
    gridType: Optional[Union[GridType, int]] = None


class StationPageData(SofarBaseModel):
    total: Union[int, str] = 0
    rows: List[StationRow] = Field(default_factory=list)


class StationDeviceListRequest(SofarBaseModel):
    stationId: int
    deviceType: Optional[Union[DeviceType, int]] = None
    pageable: Optional[Pageable] = None


class StationIdRequest(SofarBaseModel):
    stationId: int


class StationHistoryRequest(SofarBaseModel):
    stationId: int
    time: str
    paramList: Union[List[str], str]
    timeType: Union[StationHistoryTimeType, int]


class StationDeviceInfo(SofarBaseModel):
    snNum: str
    deviceType: Union[DeviceType, int]
    deviceName: Optional[str] = None


class CreateStationRequest(SofarBaseModel):
    stationPhoto: str
    stationAddress: str
    stationTimezone: str
    latitude: float
    longitude: float
    stationType: Union[StationType, int]
    gridType: Union[GridType, int]
    installCapacity: float
    productTime: Union[int, str]
    deviceInfo: List[StationDeviceInfo]
    stationName: Optional[str] = None
    generationRevenue: Optional[float] = None
    monetaryUnit: Optional[str] = None
    totalCost: Optional[float] = None
    ownerName: Optional[str] = None
    ownerId: Optional[int] = None
    ownerCorpId: Optional[int] = None
    servicePhoneNum: Optional[str] = None
    managerName: Optional[str] = None
    managerEmail: Optional[str] = None


class ModifyStationRequest(SofarBaseModel):
    id: int
    stationName: Optional[str] = None
    stationPhoto: Optional[str] = None
    stationAddress: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    stationType: Optional[Union[StationType, int]] = None
    gridType: Optional[Union[GridType, int]] = None
    installCapacity: Optional[float] = None
    productTime: Optional[Union[int, str]] = None
    generationRevenue: Optional[float] = None
    monetaryUnit: Optional[str] = None
    totalCost: Optional[float] = None
    ownerName: Optional[str] = None
    ownerId: Optional[int] = None
    ownerCorpId: Optional[int] = None
    servicePhoneNum: Optional[str] = None
    managerName: Optional[str] = None
    managerEmail: Optional[str] = None


class PowerOnOffRequest(SofarBaseModel):
    deviceSn: str
    onOff: Union[OnOffState, int]
    callBackUrl: Optional[str] = None


class PowerControlRequest(SofarBaseModel):
    deviceSn: str
    callBackUrl: Optional[str] = None
    activePowerEnable: Optional[int] = None
    activePowerExportLimit: Optional[str] = None
    activePowerImportLimit: Optional[str] = None
    activePowerLimitSpeed: Optional[str] = None
    powerMode: Optional[Union[PowerMode, int]] = None
    powerFactorSetting: Optional[str] = None
    reactivePowerEnableSetting: Optional[Union[RuleEnableState, int]] = None
    reactivePowerResponseTime: Optional[str] = None
    reactivePowerSetting: Optional[str] = None
    svgEnable: Optional[Union[RuleEnableState, int]] = None
    svgMode: Optional[Union[SvgMode, int]] = None
    svgFixedReactivePowerSetting: Optional[str] = None


class CommandResponseData(SofarBaseModel):
    requestId: Optional[Union[str, int]] = None


class TimeOfUseRule(SofarBaseModel):
    ruleNo: int
    enable: Optional[Union[RuleEnableState, int]] = None
    startTime: Optional[str] = None
    endTime: Optional[str] = None
    stopSoc: Optional[int] = None
    chargePower: Optional[int] = None
    ruleStartDate: Optional[str] = None
    ruleEndDate: Optional[str] = None
    weekDay: Optional[List[int]] = None


class TimingRule(SofarBaseModel):
    ruleNo: int
    chargeEnable: Optional[Union[RuleEnableState, int]] = None
    disChargeEnable: Optional[Union[RuleEnableState, int]] = None
    chargeStartTime: Optional[str] = None
    chargeEndTime: Optional[str] = None
    dischargeStartTime: Optional[str] = None
    dischargeEndTime: Optional[str] = None
    chargePower: Optional[int] = None
    dischargePower: Optional[int] = None


class PassiveModeParams(SofarBaseModel):
    type: Union[PassiveModeType, int]
    chargePower: Optional[int] = None


class PeakShavingParams(SofarBaseModel):
    purchasePowerLimit: int


class OffGridParams(SofarBaseModel):
    chargeSource: Union[ChargeSource, int]
    generatorMaxPower: Optional[int] = None
    gridMaxPower: Optional[int] = None


class GeneratorParams(SofarBaseModel):
    maxPower: int


class EnergyStorageParams(SofarBaseModel):
    timeOfUse: Optional[List[TimeOfUseRule]] = None
    timing: Optional[List[TimingRule]] = None
    passive: Optional[PassiveModeParams] = None
    peakShaving: Optional[PeakShavingParams] = None
    offGrid: Optional[OffGridParams] = None
    generator: Optional[GeneratorParams] = None


class EnergyStorageReadResult(SofarBaseModel):
    deviceSn: str
    mode: int = Field(strict=True)
    params: Optional[EnergyStorageParams] = None


class EnergyStorageSetRequest(SofarBaseModel):
    deviceSn: str
    mode: Union[EnergyStorageWorkMode, int]
    callBackUrl: Optional[str] = None
    params: Optional[EnergyStorageParams] = None
