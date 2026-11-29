from datetime import datetime

TITLE = '港区冷藏箱滞期复核'
MODEL_LABEL = 'Huber 稳健回归'
TARGET_NAME = '滞留小时'
CLASSIFIER = False
TARGET_MAX = 132
HIGH_FIRST = True
QUANTILE = None
EXPOSURE_LIMIT = 79.2
SIGNALS = (('gate_hours', '闸口等待/小时', 0.0, 36.0), ('yard_hours', '堆场停留/小时', 0.0, 80.0), ('reefer_kw', '制冷负荷/kW', 2.0, 18.0))
COHORTS = ('海关待放', '堆存预冷', '班轮甩柜')
CROSS_FIELDS = (0, 1)
MIN_GROUP = 6
CHANNELS = ('闸口交班', '单证席位', '箱位核验')
CHANNEL_LIMITS = (8, 7, 8)
CAPACITY_LABEL = '闸口交班'
AREA_LIMIT = 2
MAX_AREA_SHARES = {}
RESERVE_COVERAGE = .9
RESERVE_MIN_SHIFTS = 3
RESERVE_FLOOR_RATE = .25
DEFAULT_BUDGET = 15
HISTORIC_SNAPSHOT_HOURS = 3
EMBARGO_HOURS = 48
VALIDATION_START = datetime.fromisoformat('2026-09-16T00:00:00+00:00')
EVALUATION_END = datetime.fromisoformat('2026-10-10T00:00:00+00:00')
FREEZE = datetime.fromisoformat('2026-10-15T12:00:00+00:00')
